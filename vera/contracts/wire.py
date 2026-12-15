"""JSON boundary. Extensible requests, closed responses and no stateful decisions."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    StrictInt,
    StringConstraints,
    TypeAdapter,
    field_validator,
    model_validator,
)

Audience = Literal["merchant", "customer"]
Scope = Literal["category", "merchant", "customer", "trigger"]
Sender = Literal["vera", "merchant_on_behalf"]
CTA = Literal[
    "none",
    "open_ended",
    "binary_yes_no",
    "binary_yes_stop",
    "binary_confirm_cancel",
    "multi_choice_slot",
]
Text = Annotated[str, StringConstraints(strict=True, min_length=1, pattern=r"\S")]
ID = Annotated[str, StringConstraints(strict=True, min_length=1, pattern=r"^\S+$")]
Count = Annotated[StrictInt, Field(ge=0)]
Positive = Annotated[StrictInt, Field(gt=0)]
Urgency = Annotated[StrictInt, Field(ge=1, le=5)]


def _timestamp(value: object) -> object:
    if isinstance(value, datetime) or (
        isinstance(value, str) and len(value) > 10 and value[10] in "Tt "
    ):
        return value
    raise ValueError("Expected a timestamp with a UTC offset")


Timestamp = Annotated[AwareDatetime, BeforeValidator(_timestamp)]


class Incoming(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)
    __pydantic_extra__: dict[str, JsonValue] = Field(init=False)


class Outgoing(BaseModel):
    @field_validator("accepted", "cleared", mode="before", check_fields=False)
    @classmethod
    def require_boolean(cls, value: object) -> bool:
        if not isinstance(value, bool):
            raise ValueError("Expected a JSON boolean")
        return value

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, revalidate_instances="always")


class Voice(Incoming):
    tone: Text | None = None
    vocab_taboo: list[Text] | None = None
    taboos: list[Text] | None = None

    @property
    def forbidden_words(self) -> tuple[str, ...]:
        # Preserve both original keys. A second list must not weaken restrictions.
        return tuple(dict.fromkeys([*(self.vocab_taboo or []), *(self.taboos or [])]))


class Category(Incoming):
    slug: ID
    voice: Voice | None = None


class Merchant(Incoming):
    merchant_id: ID
    category_slug: ID


class Customer(Incoming):
    customer_id: ID
    merchant_id: ID


class TriggerDetails(Incoming):
    merchant_id: ID | None = None
    customer_id: ID | None = None
    top_item_id: ID | None = None
    digest_item_id: ID | None = None
    alert_id: ID | None = None

    @model_validator(mode="after")
    def validate_digest_references(self) -> Self:
        identifiers = {v for v in (self.top_item_id, self.digest_item_id) if v is not None}
        inline = (self.model_extra or {}).get("top_item")
        if isinstance(inline, dict) and isinstance(inline.get("id"), str):
            identifiers.add(inline["id"])
        if len(identifiers) > 1:
            raise ValueError("Conflicting digest references")
        return self


class Trigger(Incoming):
    id: ID
    scope: Audience
    kind: ID
    source: Literal["external", "internal"]
    merchant_id: ID | None = None
    customer_id: ID | None = None
    payload: TriggerDetails
    urgency: Urgency
    suppression_key: Text
    expires_at: Timestamp

    @property
    def target_merchant(self) -> str:
        value = self.merchant_id or self.payload.merchant_id
        if value is None:
            raise ValueError("Missing merchant reference")
        return value

    @property
    def target_customer(self) -> str | None:
        return self.customer_id or self.payload.customer_id

    @model_validator(mode="after")
    def check_target(self) -> Self:
        for key in ("merchant_id", "customer_id"):
            if key in self.model_fields_set and key in self.payload.model_fields_set:
                if getattr(self, key) != getattr(self.payload, key):
                    raise ValueError(f"Conflicting {key} references")
        if not (self.merchant_id or self.payload.merchant_id):
            raise ValueError("A trigger needs a merchant")
        if (self.scope == "customer") != (self.target_customer is not None):
            raise ValueError("Trigger scope and customer reference disagree")
        return self


class _Push(Incoming):
    context_id: ID
    version: Positive
    delivered_at: Timestamp

    @model_validator(mode="after")
    def match_id(self) -> Self:
        field = {
            "category": "slug",
            "merchant": "merchant_id",
            "customer": "customer_id",
            "trigger": "id",
        }[self.scope]
        if self.context_id != getattr(self.payload, field):
            raise ValueError("Context ID and payload ID disagree")
        return self


class CategoryPush(_Push):
    scope: Literal["category"]
    payload: Category


class MerchantPush(_Push):
    scope: Literal["merchant"]
    payload: Merchant


class CustomerPush(_Push):
    scope: Literal["customer"]
    payload: Customer


class TriggerPush(_Push):
    scope: Literal["trigger"]
    payload: Trigger


ContextPush = Annotated[
    CategoryPush | MerchantPush | CustomerPush | TriggerPush, Field(discriminator="scope")
]
CONTEXT = TypeAdapter(ContextPush)


class Accepted(Outgoing):
    accepted: Literal[True]
    ack_id: ID
    stored_at: Timestamp


class Conflict(Outgoing):
    accepted: Literal[False]
    reason: Literal["stale_version"]
    current_version: Positive


class BadRequest(Outgoing):
    accepted: Literal[False]
    reason: Text
    details: Text


def version_conflict(incoming: ContextPush, current: int | None) -> Conflict | None:
    """Call inside the store's atomic write. This helper never mutates the record."""
    if current is not None and incoming.version <= current:
        return Conflict(accepted=False, reason="stale_version", current_version=current)
    return None


class Counts(Outgoing):
    category: Count
    merchant: Count
    customer: Count
    trigger: Count


class Health(Outgoing):
    status: Literal["ok"]
    uptime_seconds: Count
    contexts_loaded: Counts


class Metadata(Outgoing):
    team_name: Text
    team_members: Annotated[list[Text], Field(min_length=1)]
    model: Text
    approach: Text
    contact_email: Text
    version: Text
    submitted_at: Timestamp


class TickRequest(Incoming):
    now: Timestamp
    available_triggers: list[ID] = Field(default_factory=list)


class Action(Outgoing):
    conversation_id: ID
    merchant_id: ID
    customer_id: ID | None
    send_as: Sender
    trigger_id: ID
    template_name: ID
    template_params: list[Text]
    body: Text
    cta: CTA
    suppression_key: Text
    rationale: Text

    @model_validator(mode="after")
    def check_sender(self) -> Self:
        if (self.send_as == "vera") != (self.customer_id is None):
            raise ValueError("Sender and recipient disagree")
        return self

    def verify_target(self, trigger: Trigger) -> None:
        if (self.trigger_id, self.merchant_id, self.customer_id, self.suppression_key) != (
            trigger.id,
            trigger.target_merchant,
            trigger.target_customer,
            trigger.suppression_key,
        ):
            raise ValueError("Action does not belong to the supplied trigger")


class TickResponse(Outgoing):
    actions: Annotated[list[Action], Field(max_length=20)]

    @model_validator(mode="after")
    def distinct_conversations(self) -> Self:
        ids = [a.conversation_id for a in self.actions]
        if len(ids) != len(set(ids)):
            raise ValueError("Conversation reused within a tick")
        return self


class ReplyRequest(Incoming):
    conversation_id: ID
    merchant_id: ID | None = None
    customer_id: ID | None = None
    from_role: Audience
    message: Text
    received_at: Timestamp
    turn_number: Positive

    @model_validator(mode="after")
    def check_role(self) -> Self:
        if self.from_role == "merchant" and self.customer_id is not None:
            raise ValueError("Unexpected customer ID on merchant reply")
        if (
            self.from_role == "customer"
            and "customer_id" in self.model_fields_set
            and self.customer_id is None
        ):
            raise ValueError("Customer ID cannot be explicitly null for a customer reply")
        return self


class Send(Outgoing):
    action: Literal["send"]
    body: Text
    cta: CTA
    rationale: Text


class Wait(Outgoing):
    action: Literal["wait"]
    wait_seconds: Positive
    rationale: Text


class End(Outgoing):
    action: Literal["end"]
    rationale: Text


ReplyResponse = Annotated[Send | Wait | End, Field(discriminator="action")]
REPLY = TypeAdapter(ReplyResponse)


class TeardownRequest(Outgoing):
    """Optional extension. Accept no body or an empty object."""


class TeardownResponse(Outgoing):
    cleared: Literal[True]
