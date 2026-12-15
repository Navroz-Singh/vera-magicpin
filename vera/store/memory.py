"""In-memory store for a single worker. No disk, external calls or background tasks."""

import asyncio
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from vera.contracts import wire as w
from vera.contracts.domain import (
    Commit,
    Conversation,
    FrozenJSON,
    Key,
    Recipient,
    Record,
    Revision,
    Snapshot,
    Version,
)
from vera.contracts.ports import Clock

from .state import Contact, Event, Openings, Receipt, State, Thread, Transition, reply_key, tick_key


class SystemClock:
    def utcnow(self) -> datetime:
        return datetime.now(UTC)

    def monotonic(self) -> float:
        return time.monotonic()


class RunEnded(RuntimeError):
    """An operation belongs to a run that has already been cleared."""


@dataclass(frozen=True, slots=True)
class _Entry:
    record: Record
    owner: Recipient | None = None
    category: str | None = None
    suppression: str | None = None


@dataclass(slots=True)
class _Run:
    generation: int
    contexts: dict[Key, _Entry] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=lambda: dict.fromkeys(w.Counts.model_fields, 0))
    contacts: dict[Recipient, Contact] = field(default_factory=dict)
    revisions: dict[Recipient, int] = field(default_factory=dict)
    threads: dict[str, Thread] = field(default_factory=dict)
    turns: dict[tuple[str, int], Receipt] = field(default_factory=dict)
    ticks: set[str] = field(default_factory=set)


def _entry(push: w.ContextPush) -> _Entry:
    key = Key(scope=push.scope, context_id=push.context_id)
    body = push.payload
    record = Record(
        stamp=Version(key=key, version=push.version),
        payload=FrozenJSON.pack(body.model_dump(mode="json", exclude_unset=True)),
    )
    if isinstance(body, w.Trigger):
        return _Entry(
            record,
            Recipient(merchant_id=body.target_merchant, customer_id=body.target_customer),
            suppression=body.suppression_key,
        )
    if isinstance(body, w.Merchant):
        return _Entry(record, category=body.category_slug)
    if isinstance(body, w.Customer):
        return _Entry(record, Recipient(merchant_id=body.merchant_id, customer_id=body.customer_id))
    return _Entry(record)


def _key(scope, ident):
    return Key(scope=scope, context_id=ident)


def _targets(run, recipient):
    merchant = _key("merchant", recipient.merchant_id)
    yield merchant
    if entry := run.contexts.get(merchant):
        yield _key("category", entry.category)
    if recipient.customer_id:
        yield _key("customer", recipient.customer_id)


def _dependencies(run, ids):
    keys, recipients = {}, {}
    for ident in sorted(set(ids)):
        key = _key("trigger", ident)
        keys[key] = None
        if entry := run.contexts.get(key):
            recipients[entry.owner] = None
    for recipient in recipients:
        keys.update(dict.fromkeys(_targets(run, recipient)))
    return tuple(keys), tuple(recipients)


def _version(run, key):
    entry = run.contexts.get(key)
    return entry.record.stamp.version if entry else None


def _current(run, change):
    if change.generation != run.generation:
        return False
    keys = {v.key for v in change.expected_versions}
    if len(keys) != len(change.expected_versions) or any(
        _version(run, v.key) != v.version for v in change.expected_versions
    ):
        return False
    seen = set()
    for check in change.expected_revisions:
        target, cid = check.recipient, check.conversation_id
        if (target, cid) in seen or run.revisions.get(target, 0) != check.recipient_revision:
            return False
        seen.add((target, cid))
        if cid is not None:
            current = run.threads.get(cid)
            if current and current.conversation.recipient != target:
                return False
            if (current.conversation.revision if current else 0) != check.conversation_revision:
                return False
    return True


def _linked(run, recipient):
    for key in _targets(run, recipient):
        entry = run.contexts.get(key)
        if not entry or (key.scope == "customer" and entry.owner != recipient):
            return False
    return True


def _publish(run, contact, thread):
    target = contact.recipient
    run.contacts[target] = contact
    run.revisions[target] = run.revisions.get(target, 0) + 1
    run.threads[thread.conversation.conversation_id] = thread


def _open(run, change, delta, response):
    if change.receipt_key in run.ticks:
        return False
    keys, recipients = _dependencies(run, delta.triggers)
    if not set(keys).issubset(v.key for v in change.expected_versions) or not set(
        recipients
    ).issubset(r.recipient for r in change.expected_revisions):
        return False
    if delta.plans and len(delta.plans) != len(response.actions):
        return False
    staged = {}
    for i, action in enumerate(response.actions):
        target = Recipient(merchant_id=action.merchant_id, customer_id=action.customer_id)
        cid = action.conversation_id
        entry = run.contexts.get(_key("trigger", action.trigger_id))
        if (
            not entry
            or action.trigger_id not in delta.triggers
            or entry.owner != target
            or entry.suppression != action.suppression_key
            or cid in run.threads
            or target in staged
            or not _linked(run, target)
        ):
            return False
        contact = run.contacts.get(target) or Contact(recipient=target)
        if (
            contact.stopped
            or action.suppression_key in contact.suppressed
            or (contact.wait_until and delta.now < contact.wait_until)
        ):
            return False
        plan = delta.plans[i] if delta.plans else None
        if plan:
            c = plan.candidate
            if (
                c.recipient != target
                or c.trigger_id != action.trigger_id
                or c.suppression_key != action.suppression_key
                or plan.cta != action.cta
                or plan.template_name != action.template_name
                or plan.send_as != action.send_as
            ):
                return False
            for evidence in (*c.evidence, *plan.claims):
                if evidence.source not in change.expected_versions:
                    return False
        event = Event(
            kind="open",
            at=delta.now,
            conversation_id=cid,
            trigger_id=action.trigger_id,
            suppression_key=action.suppression_key,
        )
        updated = contact.model_copy(
            update={
                "history": (*contact.history, event),
                "suppressed": contact.suppressed | {action.suppression_key},
            }
        )
        thread = Thread(
            conversation=Conversation(
                conversation_id=cid, recipient=target, revision=1, pending=plan
            )
        )
        staged[target] = updated, thread
    # Nothing is visible until all winners have passed.
    for contact, thread in staged.values():
        _publish(run, contact, thread)
    run.ticks.add(change.receipt_key)
    return True


def _turn(run, change, delta, response):
    request, target = delta.request, delta.recipient
    cid, number = request.conversation_id, request.turn_number
    if not any(
        r.recipient == target and r.conversation_id == cid for r in change.expected_revisions
    ):
        return False
    if not set(_targets(run, target)).issubset(v.key for v in change.expected_versions):
        return False
    thread = run.threads.get(cid)
    if not thread:
        if (
            target.customer_id
            or request.merchant_id != target.merchant_id
            or not _version(run, _key("merchant", target.merchant_id))
        ):
            return False
        thread = Thread(
            conversation=Conversation(conversation_id=cid, recipient=target, revision=0)
        )
    conversation = thread.conversation
    if conversation.verify_reply(request) != target:
        return False
    contact = run.contacts.get(target) or Contact(recipient=target)
    if contact.stopped:
        return False
    prior = thread.last_turn or 0
    if delta.stop:
        # A verified opt-out is monotone, even if a conflicting turn won a race.
        if response.action != "end":
            return False
    elif thread.closed or number <= prior or (cid, number) in run.turns:
        return False
    if response.action == "send" and not _linked(run, target):
        return False
    if delta.automatic_signature and delta.genuine:
        return False
    at = request.received_at
    inbound = conversation.last_inbound
    if delta.genuine:
        inbound = max(at, inbound) if inbound else at
    wait = contact.wait_until
    if response.action == "wait":
        wait = at.astimezone(UTC) + timedelta(seconds=response.wait_seconds)
    elif delta.genuine:
        wait = None
    event = Event(
        at=at,
        conversation_id=cid,
        kind=response.action,
        turn=number,
        genuine=delta.genuine,
        automatic_signature=delta.automatic_signature,
    )
    declined = contact.declined | ({delta.decline} if delta.decline else set())
    updated = contact.model_copy(
        update={
            "history": (*contact.history, event),
            "declined": declined,
            "stopped": delta.stop,
            "wait_until": wait,
            "explicit_language": (delta.explicit_language or contact.explicit_language)
            if delta.genuine
            else contact.explicit_language,
            "recent_language": (delta.recent_language or contact.recent_language)
            if delta.genuine
            else contact.recent_language,
        }
    )
    closed = response.action == "end"
    conv = Conversation(
        conversation_id=cid,
        recipient=target,
        revision=conversation.revision + 1,
        last_inbound=inbound,
        pending=None if closed or delta.fulfilled else conversation.pending,
    )
    next_thread = Thread(
        conversation=conv,
        last_turn=max(prior, number),
        closed=closed,
        notes=delta.notes or thread.notes,
    )
    receipt = Receipt(key=change.receipt_key, turn=number, response=change.response)
    _publish(run, updated, next_thread)
    run.turns[cid, number] = receipt
    return True


class MemoryStore:
    def __init__(self, clock: Clock | None = None):
        self.clock = clock if clock is not None else SystemClock()
        self._run = _Run(0)
        self._lock = asyncio.Lock()
        self._bound = ContextVar("vera_generation", default=None)

    @property
    def generation(self) -> int:
        return self._run.generation

    @contextmanager
    def request_scope(self):
        """Pin the run before the first request byte or handler await."""
        self._check()
        generation = self.generation
        token = self._bound.set(generation)
        try:
            yield generation
        finally:
            self._bound.reset(token)

    def _check(self):
        if self._bound.get() not in (None, self.generation):
            raise RunEnded

    async def upsert(self, push: w.ContextPush) -> w.Accepted | w.Conflict:
        self._check()
        entry = _entry(push)
        key = entry.record.stamp.key
        async with self._lock:
            self._check()
            run = self._run
            if conflict := w.version_conflict(push, _version(run, key)):
                return conflict
            ack = w.Accepted(
                accepted=True, ack_id="ack_" + uuid4().hex, stored_at=self.clock.utcnow()
            )
            if key not in run.contexts:
                run.counts[key.scope] += 1
            run.contexts[key] = entry
            return ack

    async def counts(self) -> w.Counts:
        async with self._lock:
            self._check()
            return w.Counts(**self._run.counts)

    async def read(
        self,
        keys: tuple[Key, ...],
        *,
        recipients: tuple[Recipient, ...] = (),
        conversation_id: str | None = None,
    ) -> Snapshot:
        return await self._read(keys, recipients, conversation_id)

    async def read_tick(self, request: w.TickRequest) -> Snapshot:
        """Include losing candidates, absent IDs and all reachable owners in one read."""
        return await self._read((), (), None, tick=request)

    async def read_reply(self, request: w.ReplyRequest) -> Snapshot:
        return await self._read((), (), request.conversation_id, reply=request)

    async def _read(self, keys, recipients, cid, *, tick=None, reply=None):
        token = tick_key(tick) if tick else None
        async with self._lock:
            self._check()
            run = self._run
            thread = run.threads.get(cid)
            receipt = None
            if tick:
                keys, recipients = _dependencies(run, tick.available_triggers)
            if thread:
                owner = thread.conversation.recipient
                if recipients and owner not in recipients:
                    raise ValueError("Wrong conversation owner")
                if reply:
                    thread.conversation.verify_reply(reply)
                recipients = (owner,) if not recipients else recipients
            if reply:
                if not thread and reply.from_role == "merchant" and reply.merchant_id:
                    recipients = (Recipient(merchant_id=reply.merchant_id),)
                if recipients:
                    owner = recipients[0]
                    keys = tuple(_targets(run, owner))
                    if thread and thread.conversation.pending:
                        trigger = thread.conversation.pending.candidate.trigger_id
                        keys = (*keys, _key("trigger", trigger))
                    contact = run.contacts.get(owner)
                    if thread and contact and not contact.stopped:
                        candidate = run.turns.get((cid, reply.turn_number))
                        if candidate and candidate.key == reply_key(reply, owner):
                            receipt = candidate
            records = tuple((key, run.contexts.get(key)) for key in dict.fromkeys(keys))
            rows = tuple(
                (r, run.contacts.get(r), run.revisions.get(r, 0)) for r in dict.fromkeys(recipients)
            )
            generation, seen = run.generation, token in run.ticks
        # Serialize immutable references outside the critical section.
        view = State(
            contacts=tuple(c or Contact(recipient=r) for r, c, _ in rows),
            thread=thread,
            receipt=receipt,
            tick_seen=seen,
        )
        revisions = []
        for recipient, _, revision in rows:
            bound = cid is not None and (not thread or recipient == thread.conversation.recipient)
            revisions.append(
                Revision(
                    recipient=recipient,
                    recipient_revision=revision,
                    conversation_id=cid if bound else None,
                    conversation_revision=(thread.conversation.revision if thread else 0)
                    if bound
                    else None,
                )
            )
        return Snapshot(
            generation=generation,
            records=tuple(
                entry.record if entry else Record(stamp=Version(key=k, version=None), payload=None)
                for k, entry in records
            ),
            revisions=tuple(revisions),
            state=FrozenJSON.pack(view.model_dump(mode="json")),
        )

    async def commit(self, change: Commit) -> bool:
        try:
            if change.operation == "tick":
                delta = Openings.model_validate_json(change.changes.encoded)
                response = w.TickResponse.model_validate_json(change.response.encoded)
                if tick_key(delta.request()) != change.receipt_key:
                    return False
                apply = _open
            else:
                delta = Transition.model_validate_json(change.changes.encoded)
                response = w.REPLY.validate_json(change.response.encoded)
                if reply_key(delta.request, delta.recipient) != change.receipt_key:
                    return False
                apply = _turn
            async with self._lock:
                self._check()
                run = self._run
                return _current(run, change) and apply(run, change, delta, response)
        except (RunEnded, ValueError, OverflowError):
            return False

    async def clear(self) -> None:
        async with self._lock:
            self._check()
            self._run = _Run(self.generation + 1)
