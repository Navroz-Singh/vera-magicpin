"""Typed views and transaction builders for the Phase 02 Snapshot and Commit ports."""

import hashlib
from datetime import UTC
from typing import Literal

from pydantic import StrictBool

from vera.contracts.domain import (
    Commit,
    Conversation,
    FrozenJSON,
    Plan,
    Recipient,
    Snapshot,
    Value,
)
from vera.contracts.wire import (
    ID,
    REPLY,
    Positive,
    ReplyRequest,
    ReplyResponse,
    Text,
    TickRequest,
    TickResponse,
    Timestamp,
)


def _digest(data) -> str:
    return hashlib.sha256(FrozenJSON.pack(data).encoded).hexdigest()


def tick_key(request: TickRequest) -> str:
    return "tick_" + _digest(
        [request.now.astimezone(UTC).isoformat(), sorted(set(request.available_triggers))]
    )


def reply_key(request: ReplyRequest, target: Recipient) -> str:
    # Omitted identity and a matching explicit identity mean the same thing.
    fields = request.model_dump(mode="json", exclude_unset=True)
    fields.update(target.model_dump())
    fields["received_at"] = request.received_at.astimezone(UTC).isoformat()
    return "reply_" + _digest(fields)


class Event(Value):
    at: Timestamp
    conversation_id: ID
    kind: Literal["open", "send", "wait", "end"]
    trigger_id: ID | None = None
    suppression_key: Text | None = None
    turn: Positive | None = None
    genuine: StrictBool = False
    automatic_signature: Text | None = None


class Contact(Value):
    recipient: Recipient
    history: tuple[Event, ...] = ()
    suppressed: frozenset[Text] = frozenset()
    declined: frozenset[Text] = frozenset()
    stopped: StrictBool = False
    wait_until: Timestamp | None = None
    explicit_language: ID | None = None
    recent_language: ID | None = None


class Thread(Value):
    conversation: Conversation
    last_turn: Positive | None = None
    closed: StrictBool = False
    # Private dialogue data, e.g. slot IDs or a delivered promise.
    notes: FrozenJSON = FrozenJSON.pack({})


class Receipt(Value):
    key: ID
    turn: Positive
    response: FrozenJSON

    def result(self) -> ReplyResponse:
        return REPLY.validate_json(self.response.encoded)


class State(Value):
    contacts: tuple[Contact, ...] = ()
    thread: Thread | None = None
    receipt: Receipt | None = None
    tick_seen: StrictBool = False

    @classmethod
    def of(cls, snapshot: Snapshot) -> State:
        return cls.model_validate_json(snapshot.state.encoded)

    def contact(self, recipient: Recipient) -> Contact:
        return next(item for item in self.contacts if item.recipient == recipient)


class Openings(Value):
    now: Timestamp
    triggers: tuple[ID, ...]
    plans: tuple[Plan, ...] = ()

    def request(self) -> TickRequest:
        return TickRequest(now=self.now, available_triggers=list(self.triggers))


class Transition(Value):
    request: ReplyRequest
    recipient: Recipient
    stop: StrictBool = False
    decline: Text | None = None
    genuine: StrictBool = True
    automatic_signature: Text | None = None
    fulfilled: StrictBool = False
    explicit_language: ID | None = None
    recent_language: ID | None = None
    notes: FrozenJSON | None = None


def tick_commit(
    snapshot: Snapshot,
    request: TickRequest,
    response: TickResponse,
    *,
    plans: tuple[Plan, ...] = (),
) -> Commit:
    delta = Openings(
        now=request.now, triggers=tuple(sorted(set(request.available_triggers))), plans=plans
    )
    return Commit.capture(
        snapshot,
        receipt_key=tick_key(request),
        changes=delta.model_dump(mode="json"),
        response=response,
    )


def reply_commit(
    snapshot: Snapshot,
    request: ReplyRequest,
    response: ReplyResponse,
    *,
    recipient: Recipient | None = None,
    **options,
) -> Commit:
    thread = State.of(snapshot).thread
    if recipient is None:
        if thread is None:
            raise ValueError("Standalone replies require an explicit recipient")
        recipient = thread.conversation.recipient
    delta = Transition(request=request, recipient=recipient, **options)
    return Commit.capture(
        snapshot,
        receipt_key=reply_key(request, recipient),
        changes=delta.model_dump(mode="json", exclude_unset=True),
        response=response,
    )
