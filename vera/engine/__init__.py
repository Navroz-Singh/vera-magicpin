"""Single deterministic selection path. The store owns every mutation."""

import asyncio
import hashlib

from vera.contracts.domain import Conversation, FrozenJSON, Skip
from vera.contracts.ports import Bindings, Settings
from vera.contracts.wire import End, TickResponse
from vera.dialogue.core import Router
from vera.dialogue.intents import classify
from vera.dialogue.transitions import record
from vera.language import choose_plan, meaningful, preference
from vera.policy import Policy
from vera.rank import Ranker
from vera.render import Renderer
from vera.resolve import Resolver, lookup
from vera.store import State, reply_commit, tick_commit
from vera.strategies.base import lookup_strategy, registry
from vera.strategies.customer import purpose_for
from vera.validate import Validator, safe


def bindings(store, settings=None):
    return Bindings(
        clock=store.clock,
        settings=settings or Settings(),
        store=store,
        resolver=Resolver(),
        policy=Policy(),
        registry=registry(),
        ranker=Ranker(),
        renderer=Renderer(),
        validator=Validator(),
        reply_router=Router(),
    )


def conversation_id(candidate):
    key = [candidate.recipient.model_dump(), candidate.trigger_id, candidate.suppression_key]
    return "conv_" + hashlib.sha256(FrozenJSON.pack(key).encoded).hexdigest()[:32]


def end(reason):
    return End(action="end", rationale=reason)


class Engine:
    def __init__(self, components):
        self.b = components

    async def select(self, snapshot, request, deadline):
        b = self.b
        choices = {}
        for tid in sorted(set(request.available_triggers)):
            if b.clock.monotonic() >= deadline:
                break
            record = lookup(snapshot, "trigger", tid)
            if not record:
                continue
            raw = record.payload.unpack()
            strategy = lookup_strategy(b.registry, raw)
            if not strategy:
                continue
            resolved = b.resolver.resolve(snapshot, tid, request.now)
            if isinstance(resolved, Skip):
                continue
            allowed = b.policy.authorize(resolved, snapshot, purpose_for(strategy, resolved))
            if isinstance(allowed, Skip):
                continue
            candidate = strategy.propose(allowed)
            if not isinstance(candidate, Skip):
                choices[tid] = (candidate, allowed, strategy)
        ranked = b.ranker.rank(tuple(x[0] for x in choices.values()), snapshot, request.now)
        winners = {}
        recipients = {c.recipient: c for c in State.of(snapshot).contacts}
        for candidate in ranked:
            if len(winners) >= b.settings.max_actions or b.clock.monotonic() >= deadline:
                break
            if candidate.recipient in winners:
                continue
            _, allowed, strategy = choices[candidate.trigger_id]
            plan = strategy.plan(candidate, allowed)
            if isinstance(plan, Skip):
                continue
            plan = choose_plan(plan, allowed.context, recipients.get(candidate.recipient))
            for fallback in (False, True):
                try:
                    draft = await b.renderer.render(plan, fallback=fallback)
                    valid = b.validator.validate(plan, draft, snapshot)
                    if isinstance(valid, Skip):
                        continue
                    output = valid.as_action(plan, conversation_id(candidate))
                    winners[candidate.recipient] = (output, plan)
                    break
                except (ValueError, OverflowError, TimeoutError):
                    continue
        return TickResponse(actions=[x[0] for x in winners.values()]), tuple(
            x[1] for x in winners.values()
        )

    async def tick(self, request, store):
        if store is not self.b.store:
            raise ValueError("Wrong application store")
        empty = TickResponse(actions=[])
        deadline = self.b.clock.monotonic() + self.b.settings.budget_seconds
        generation = store.generation
        try:
            async with asyncio.timeout(self.b.settings.budget_seconds):
                for _ in range(2):
                    snapshot = await store.read_tick(request)
                    if snapshot.generation != generation or State.of(snapshot).tick_seen:
                        return empty
                    response, plans = await self.select(snapshot, request, deadline)
                    if self.b.clock.monotonic() >= deadline:
                        return empty
                    if await store.commit(tick_commit(snapshot, request, response, plans=plans)):
                        return response
        except (TimeoutError, OverflowError):
            pass
        return empty

    async def reply(self, request, store):
        if store is not self.b.store:
            raise ValueError("Wrong application store")
        try:
            async with asyncio.timeout(self.b.settings.budget_seconds):
                return await self._reply(request, store)
        except (TimeoutError, ValueError, OverflowError):
            return end("Cannot safely verify the request.")

    async def _reply(self, request, store):
        generation = store.generation
        signal = classify(request.message)
        decision = signal.kind
        stop = decision == "stop"
        for _ in range(2):
            snapshot = await store.read_reply(request)
            state = State.of(snapshot)
            if snapshot.generation != generation or not snapshot.revisions:
                return end("Unknown conversation.")
            target = snapshot.revisions[0].recipient
            thread = state.thread
            conv = (
                thread.conversation
                if thread
                else Conversation(
                    conversation_id=request.conversation_id, recipient=target, revision=0
                )
            )
            conv.verify_reply(request)
            if state.contact(target).stopped:
                return end("Recipient opted out.")
            if not stop:
                if self.b.policy.allow_reply(request, conv, snapshot):
                    return end("Reply not authorized.")
                if state.receipt:
                    if thread.last_turn != request.turn_number:
                        return end("Superseded turn.")
                    cached = state.receipt.result()
                    if cached.action == "send":
                        notes = thread.notes.unpack()
                        if notes.get("dependencies") and notes.get("turn") == request.turn_number:
                            # The saved plan has already been consumed. Recheck its price sources.
                            from vera.contracts.domain import Key

                            keys = tuple(
                                Key(scope=s, context_id=i) for s, i, _ in notes["dependencies"]
                            )
                            current = await store.read(
                                keys, recipients=(target,), conversation_id=request.conversation_id
                            )
                            if (
                                current.generation != snapshot.generation
                                or current.revisions != snapshot.revisions
                                or any(
                                    row.stamp.version != fact[2]
                                    for row, fact in zip(
                                        current.records, notes["dependencies"], strict=True
                                    )
                                )
                            ):
                                return end("Context changed. The earlier response is unavailable.")
                        m = lookup(snapshot, "merchant", target.merchant_id)
                        cat = lookup(snapshot, "category", m.payload.unpack()["category_slug"])
                        if not cat or not safe(cached.body, cat.payload.unpack()):
                            return end("Reply no longer available.")
                    return cached
                if thread and (thread.closed or request.turn_number <= (thread.last_turn or 0)):
                    return end("Closed or conflicting turn.")
                if conv.last_inbound and request.received_at < conv.last_inbound:
                    return end("Older reply.")
            result = await self.b.reply_router.route(request, conv, snapshot)
            response = result.to_wire()
            decline = (
                conv.pending.candidate.purpose if decision == "decline" and conv.pending else None
            )
            notes = record(state, request, signal, result, conv)
            if response.action == "send" and conv.pending and conv.pending.intent != "perf_dip":
                notes["dependencies"] = [
                    [r.stamp.key.scope, r.stamp.key.context_id, r.stamp.version]
                    for r in snapshot.records
                    if r.stamp.key.scope in ("trigger", "merchant", "customer", "category")
                ]
            change = reply_commit(
                snapshot,
                request,
                response,
                recipient=target,
                stop=stop,
                genuine=signal.kind != "automatic",
                automatic_signature=signal.signature,
                explicit_language=preference(request.message),
                recent_language=meaningful(request.message),
                decline=decline,
                fulfilled=response.action == "send" and response.cta == "none",
                notes=FrozenJSON.pack(notes),
            )
            if await store.commit(change):
                return response
        return end("Conversation changed. No action taken.")
