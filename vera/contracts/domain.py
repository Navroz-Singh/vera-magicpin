"""Immutable internal values. Never serialize an internal model as an HTTP response."""

import json
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, JsonValue, TypeAdapter, model_validator

from .wire import (
    CTA,
    ID,
    Action,
    Count,
    End,
    Positive,
    ReplyRequest,
    ReplyResponse,
    Scope,
    Send,
    Sender,
    Text,
    TickResponse,
    Timestamp,
    Urgency,
    Wait,
)


class Value(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


_JSON = TypeAdapter(JsonValue)


class FrozenJSON(Value):
    """Own a stable copy, even if the caller later changes nested lists and dictionaries."""

    encoded: bytes

    @model_validator(mode="after")
    def validate_json(self) -> Self:
        value = _JSON.validate_json(self.encoded)
        json.dumps(value, allow_nan=False)
        return self

    @classmethod
    def pack(cls, value: JsonValue) -> Self:
        return cls(
            encoded=json.dumps(
                value, allow_nan=False, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
        )

    def unpack(self) -> JsonValue:
        return _JSON.validate_json(self.encoded)


class Recipient(Value):
    merchant_id: ID
    customer_id: ID | None = None

    @property
    def sender(self) -> Sender:
        return "vera" if self.customer_id is None else "merchant_on_behalf"


class Key(Value):
    scope: Scope
    context_id: ID


class Version(Value):
    key: Key
    version: Positive | None  # None is a recorded absence, checked again at commit.


class Record(Value):
    stamp: Version
    payload: FrozenJSON | None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (self.stamp.version is None) != (self.payload is None):
            raise ValueError("Missing records need both null version and null payload")
        if self.payload is not None and not isinstance(self.payload.unpack(), dict):
            raise ValueError("Context records require an object")
        return self


class Revision(Value):
    recipient: Recipient
    recipient_revision: Count
    conversation_id: ID | None = None
    conversation_revision: Count | None = None

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if (self.conversation_id is None) != (self.conversation_revision is None):
            raise ValueError("A conversation needs both ID and revision")
        return self


class Snapshot(Value):
    generation: Count
    records: tuple[Record, ...]
    revisions: tuple[Revision, ...] = ()
    # Internal state only. The store serializes histories, cooldowns and receipts here.
    state: FrozenJSON = FrozenJSON.pack({})

    @model_validator(mode="after")
    def unique_keys(self) -> Self:
        if len({r.stamp.key for r in self.records}) != len(self.records):
            raise ValueError("Duplicate context in snapshot")
        keys = [(r.recipient, r.conversation_id) for r in self.revisions]
        if len(set(keys)) != len(keys):
            raise ValueError("Duplicate state revision")
        if len({(r.recipient, r.recipient_revision) for r in self.revisions}) != len(
            {r.recipient for r in self.revisions}
        ):
            raise ValueError("Conflicting recipient revisions")
        return self


class Evidence(Value):
    source: Version
    path: Text
    value: FrozenJSON
    unit: Text | None = None
    window: Text | None = None
    allowed_use: Literal["merchant", "customer", "both", "internal"]

    @model_validator(mode="after")
    def exists(self) -> Self:
        if self.source.version is None:
            raise ValueError("Missing records cannot substantiate a claim")
        return self


class Resolved(Value):
    recipient: Recipient
    event_time: Timestamp
    trigger_id: ID
    category: Record
    merchant: Record
    trigger: Record
    customer: Record | None = None
    evidence: tuple[Evidence, ...] = ()

    @model_validator(mode="after")
    def check_records(self) -> Self:
        if (self.customer is None) != (self.recipient.customer_id is None):
            raise ValueError("Customer record and recipient disagree")
        expected = {
            "merchant": self.recipient.merchant_id,
            "trigger": self.trigger_id,
            "customer": self.recipient.customer_id,
        }
        for scope in ("category", "merchant", "trigger", "customer"):
            record = getattr(self, scope)
            if record is None:
                continue
            key = record.stamp.key
            if (
                record.payload is None
                or key.scope != scope
                or key.context_id != expected.get(scope, key.context_id)
            ):
                raise ValueError("Resolved record does not match its role")
        return self


class Eligible(Value):
    context: Resolved
    purpose: ID


class Skip(Value):
    reason: Text
    trigger_id: ID | None = None


class Candidate(Value):
    recipient: Recipient
    trigger_id: ID
    purpose: ID
    action: ID
    evidence: tuple[Evidence, ...]
    expires_at: Timestamp
    urgency: Urgency
    follow_up: ID
    suppression_key: Text


class Plan(Value):
    candidate: Candidate
    send_as: Sender
    intent: ID
    claims: tuple[Evidence, ...]
    language: Text
    template_name: ID
    cta: CTA
    promised_action: ID

    @model_validator(mode="after")
    def permitted(self) -> Self:
        if self.send_as != self.candidate.recipient.sender:
            raise ValueError("Incorrect sender")
        if self.promised_action != self.candidate.action:
            raise ValueError("Promised action changed")
        role = "merchant" if self.send_as == "vera" else "customer"
        for claim in self.claims:
            if claim not in self.candidate.evidence or claim.allowed_use not in ("both", role):
                raise ValueError("Unsupported or restricted claim")
        return self


class Draft(Value):
    body: Text
    template_params: tuple[Text, ...]
    rationale: Text

    def as_action(self, plan: Plan, conversation_id: str) -> Action:
        candidate = plan.candidate
        return Action(
            conversation_id=conversation_id,
            merchant_id=candidate.recipient.merchant_id,
            customer_id=candidate.recipient.customer_id,
            trigger_id=candidate.trigger_id,
            send_as=plan.send_as,
            template_name=plan.template_name,
            template_params=list(self.template_params),
            body=self.body,
            cta=plan.cta,
            suppression_key=candidate.suppression_key,
            rationale=self.rationale,
        )


class Conversation(Value):
    conversation_id: ID
    recipient: Recipient
    revision: Count
    pending: Plan | None = None
    last_inbound: Timestamp | None = None

    @model_validator(mode="after")
    def check_pending(self) -> Self:
        if self.pending and self.pending.candidate.recipient != self.recipient:
            raise ValueError("Proposal belongs to another recipient")
        return self

    def verify_reply(self, reply: ReplyRequest) -> Recipient:
        target = self.recipient
        role = "customer" if target.customer_id else "merchant"
        if self.conversation_id != reply.conversation_id or reply.from_role != role:
            raise ValueError("Wrong conversation or role")
        for field in ("merchant_id", "customer_id"):
            if field in reply.model_fields_set and getattr(reply, field) != getattr(target, field):
                raise ValueError("Reply conflicts with stored identity")
        return target


class TurnResult(Value):
    action: Literal["send", "wait", "end"]
    rationale: Text
    body: Text | None = None
    cta: CTA | None = None
    wait_seconds: Positive | None = None

    @model_validator(mode="after")
    def check_variant(self) -> Self:
        if self.action == "send":
            if self.body is None or self.cta is None or self.wait_seconds is not None:
                raise ValueError("Send requires a body and CTA only")
        elif (
            self.body is not None
            or self.cta is not None
            or (self.action == "wait") != (self.wait_seconds is not None)
        ):
            raise ValueError("Wait requires seconds. End has no message or seconds.")
        return self

    def to_wire(self) -> ReplyResponse:
        model = {"send": Send, "wait": Wait, "end": End}[self.action]
        return model.model_validate(self.model_dump(exclude_none=True))


class Commit(Value):
    """All-or-nothing store input. Read versions include nonwinning candidates."""

    generation: Count
    expected_versions: tuple[Version, ...]
    expected_revisions: tuple[Revision, ...]
    operation: Literal["tick", "reply"]
    receipt_key: Text
    changes: FrozenJSON
    response: FrozenJSON

    @model_validator(mode="after")
    def check_response(self) -> Self:
        if self.operation == "tick":
            TickResponse.model_validate_json(self.response.encoded)
        else:
            from .wire import REPLY

            REPLY.validate_json(self.response.encoded)
        return self

    @classmethod
    def capture(
        cls,
        snapshot: Snapshot,
        *,
        receipt_key: str,
        changes: JsonValue,
        response: TickResponse | Send | Wait | End,
    ) -> Self:
        return cls(
            generation=snapshot.generation,
            expected_versions=tuple(r.stamp for r in snapshot.records),
            expected_revisions=snapshot.revisions,
            operation="tick" if isinstance(response, TickResponse) else "reply",
            receipt_key=receipt_key,
            changes=FrozenJSON.pack(changes),
            response=FrozenJSON.pack(response.model_dump(mode="json")),
        )
