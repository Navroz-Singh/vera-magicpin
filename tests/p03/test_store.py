import asyncio
from datetime import timedelta, timezone

import pytest
from pydantic import ValidationError

from vera.contracts import domain as d
from vera.contracts import wire as w
from vera.contracts.ports import Store
from vera.store import State, reply_commit, tick_commit, tick_key

from .conftest import load, scenario


async def open_one(db, samples, tick, actions):
    await load(db, samples)
    snapshot = await db.read_tick(tick)
    assert await db.commit(tick_commit(snapshot, tick, actions))
    return snapshot.revisions[0].recipient


@scenario
async def test_atomic_writer_race(db, samples, tick, actions):
    await load(db, samples)
    barrier = asyncio.Barrier(2)

    async def send(index):
        req = tick.model_copy(update={"now": tick.now + timedelta(seconds=index)})
        snap = await db.read_tick(req)
        response = actions.model_copy(deep=True)
        response.actions[0].conversation_id = f"c{index}"
        await barrier.wait()
        return await db.commit(tick_commit(snap, req, response))

    results = await asyncio.gather(send(0), send(1))
    assert sum(results) == 1
    after = await db.read_tick(tick)
    assert after.revisions[0].recipient_revision == 1
    contact = State.of(after).contacts[0]
    assert len(contact.history) == len(contact.suppressed) == 1
    assert contact.history[0].conversation_id == f"c{results.index(True)}"
    assert (await db.counts()).model_dump() == dict(category=1, merchant=1, customer=0, trigger=1)


@scenario
async def test_concurrent_version_updates(db, samples):
    barrier = asyncio.Barrier(40)

    async def push(n):
        obj = w.CONTEXT.validate_python(samples["category"] | {"version": n})
        await barrier.wait()
        return await db.upsert(obj)

    results = await asyncio.gather(*(push(i % 20 + 1) for i in range(40)))
    assert sum(result.accepted for result in results) >= 1
    assert (await db.counts()).category == 1
    conflict = await db.upsert(w.CONTEXT.validate_python(samples["category"]))
    assert conflict.current_version == 20


@scenario
async def test_isolation_and_missing(db, samples):
    assert isinstance(db, Store)
    push = w.CONTEXT.validate_python(samples["merchant"])
    merchant = d.Key(scope="merchant", context_id=push.context_id)
    category = d.Key(scope="category", context_id=push.context_id)
    await db.upsert(push)
    push.payload.identity.clear()
    snap = await db.read((merchant, category))
    assert snap.records[1].stamp.version is None and snap.records[1].payload is None
    snap.records[0].payload.unpack()["identity"].clear()
    with pytest.raises(ValidationError):
        snap.records[0].stamp.version = 3
    assert (await db.read((merchant,))).records[0].payload.unpack() == samples["merchant"][
        "payload"
    ]
    await db.upsert(
        w.CONTEXT.validate_python(
            samples["category"]
            | {"context_id": push.context_id, "payload": {"slug": push.context_id}}
        )
    )
    assert (await db.counts()).category == (await db.counts()).merchant == 1


@pytest.mark.parametrize("name", ["category", "merchant", "trigger", "absent", "competitor"])
@scenario
async def test_stale_read_set(db, samples, tick, actions, name):
    await load(db, samples)
    extra = samples["trigger"] | {
        "context_id": "other",
        "payload": samples["trigger"]["payload"] | {"id": "other"},
    }
    if name == "competitor":
        await db.upsert(w.CONTEXT.validate_python(extra))
    tick.available_triggers.append("other")
    snap = await db.read_tick(tick)
    next_push = extra if name in ("absent", "competitor") else samples[name]
    await db.upsert(w.CONTEXT.validate_python(next_push | {"version": 2}))
    assert not await db.commit(tick_commit(snap, tick, actions))
    fresh = await db.read_tick(tick)
    assert not State.of(fresh).contacts[0].history
    assert await db.commit(tick_commit(fresh, tick, actions))


@scenario
async def test_normalized_tick_and_empty_receipt(db, tick):
    tick.available_triggers.append("missing")
    retry = tick.model_copy(deep=True)
    retry.available_triggers = ["missing", *reversed(tick.available_triggers)]
    retry.now = tick.now.astimezone(timezone(timedelta(hours=5, minutes=30)))
    assert tick_key(tick) == tick_key(retry)
    empty = w.TickResponse(actions=[])
    assert await db.commit(tick_commit(await db.read_tick(tick), tick, empty))
    snap = await db.read_tick(retry)
    assert State.of(snap).tick_seen
    assert not await db.commit(tick_commit(snap, retry, empty))


@pytest.mark.parametrize(
    "bad",
    ["receipt", "target", "suppression", "versions", "revision", "batch", "trigger", "changes"],
)
@scenario
async def test_invalid_batch_never_writes(db, samples, tick, actions, bad):
    await load(db, samples)
    snap = await db.read_tick(tick)
    bad_response = actions.model_copy(deep=True)
    action = bad_response.actions[0]
    overrides = {}
    match bad:
        case "receipt":
            overrides["receipt_key"] = "wrong"
        case "target":
            action.merchant_id = "unknown"
        case "suppression":
            action.suppression_key = "other"
        case "versions":
            overrides["expected_versions"] = ()
        case "revision":
            overrides["expected_revisions"] = ()
        case "batch":
            bad_response.actions.append(action.model_copy(update={"conversation_id": "other"}))
        case "trigger":
            action.trigger_id = "unlisted"
        case "changes":
            overrides["changes"] = d.FrozenJSON.pack({})
    change = tick_commit(snap, tick, bad_response).model_copy(update=overrides)
    assert not await db.commit(change)
    assert snap == await db.read_tick(tick)
    assert await db.commit(tick_commit(snap, tick, actions))


@scenario
async def test_suppression_and_id_collision(db, samples, tick, actions, reply):
    target = await open_one(db, samples, tick, actions)
    tick.now += timedelta(minutes=1)
    await db.upsert(w.CONTEXT.validate_python(samples["trigger"] | {"version": 2}))
    actions.actions[0].conversation_id = "new"
    assert not await db.commit(tick_commit(await db.read_tick(tick), tick, actions))
    event = samples["trigger"]["payload"] | {"suppression_key": "new.key"}
    await db.upsert(
        w.CONTEXT.validate_python(samples["trigger"] | {"version": 3, "payload": event})
    )
    actions.actions[0].suppression_key = "new.key"
    actions.actions[0].conversation_id = reply.conversation_id
    assert not await db.commit(tick_commit(await db.read_tick(tick), tick, actions))
    actions.actions[0].conversation_id = "new"
    assert await db.commit(tick_commit(await db.read_tick(tick), tick, actions))
    assert len(State.of(await db.read_tick(tick)).contact(target).history) == 2


@scenario
async def test_reply_receipt_and_identity(db, samples, tick, actions, reply):
    target = await open_one(db, samples, tick, actions)
    snap = await db.read_reply(reply)
    response = w.REPLY.validate_python(samples["send"])
    change = reply_commit(snap, reply, response)
    assert not await db.commit(change.model_copy(update={"receipt_key": "bad"}))
    assert await db.commit(change)
    fresh = await db.read_reply(reply)
    assert not await db.commit(change)
    assert not await db.commit(reply_commit(fresh, reply, response))
    assert State.of(fresh).receipt.result() == response
    short = w.ReplyRequest.model_validate(
        {k: v for k, v in samples["reply"].items() if k not in ("merchant_id", "customer_id")}
    )
    assert State.of(await db.read_reply(short)).receipt.result() == response
    conflict = reply.model_copy(update={"message": "different"})
    older = reply.model_copy(update={"turn_number": 1})
    for req in (conflict, older):
        other = await db.read_reply(req)
        assert State.of(other).receipt is None
        assert not await db.commit(reply_commit(other, req, response))
    assert len(State.of(await db.read_reply(reply)).contact(target).history) == 2
    for patch in ({"merchant_id": "other"}, {"from_role": "customer", "customer_id": "other"}):
        wrong = reply.model_copy(update=patch)
        with pytest.raises(ValueError):
            await db.read_reply(wrong)
        assert not await db.commit(reply_commit(fresh, wrong, response))


@scenario
async def test_wait_and_update_preserve_history(db, samples, tick, actions, reply):
    target = await open_one(db, samples, tick, actions)
    snap = await db.read_reply(reply)
    wait = w.REPLY.validate_python(samples["wait"])
    assert await db.commit(
        reply_commit(snap, reply, wait, genuine=False, automatic_signature="auto")
    )
    await db.upsert(w.CONTEXT.validate_python(samples["merchant"] | {"version": 2}))
    state = State.of(await db.read_reply(reply))
    assert state.thread.conversation.last_inbound is None
    assert state.thread.conversation.revision == 2
    assert state.contact(target).wait_until == reply.received_at + timedelta(
        seconds=wait.wait_seconds
    )
    assert state.contact(target).history[-1].automatic_signature == "auto"
    actions.actions[0].suppression_key = "fresh"
    actions.actions[0].conversation_id = "fresh"
    await db.upsert(
        w.CONTEXT.validate_python(
            samples["trigger"]
            | {
                "version": 2,
                "payload": samples["trigger"]["payload"] | {"suppression_key": "fresh"},
            }
        )
    )
    tick.now = reply.received_at + timedelta(minutes=5)
    assert not await db.commit(tick_commit(await db.read_tick(tick), tick, actions))


@scenario
async def test_stop_blocks_stale_response_and_future_receipts(db, samples, tick, actions, reply):
    target = await open_one(db, samples, tick, actions)
    snap = await db.read_reply(reply)
    response = w.REPLY.validate_python(samples["send"])
    stale = reply_commit(snap, reply, response)
    stop = reply.model_copy(update={"message": "STOP", "turn_number": 3})
    assert not await db.commit(reply_commit(snap, stop, response, stop=True))
    assert await db.commit(
        reply_commit(snap, stop, w.REPLY.validate_python(samples["end"]), stop=True)
    )
    assert not await db.commit(stale)
    view = State.of(await db.read_reply(reply))
    assert view.thread.closed and view.contact(target).stopped and not view.receipt
    assert not await db.commit(reply_commit(await db.read_reply(reply), reply, response))


@scenario
async def test_teardown_prevents_aba(db, samples, tick, actions, reply):
    target = await open_one(db, samples, tick, actions)
    old = await db.read_reply(reply)
    pending = reply_commit(old, reply, w.REPLY.validate_python(samples["send"]))
    assert await db.commit(reply_commit(old, reply, w.REPLY.validate_python(samples["wait"])))
    await db.clear()
    fresh = await db.read((), recipients=(target,), conversation_id=reply.conversation_id)
    assert fresh.generation == old.generation + 1 and fresh.revisions[0].recipient_revision == 0
    assert State.of(fresh).thread is None and not State.of(fresh).contacts[0].history
    assert not State.of(await db.read_tick(tick)).tick_seen
    assert await open_one(db, samples, tick, actions) == target
    assert not await db.commit(pending)
    assert State.of(await db.read_reply(reply)).receipt is None


@scenario
async def test_pending_plan_survives_serialization(db, samples, tick, actions, reply):
    await load(db, samples)
    snap = await db.read_tick(tick)
    a = actions.actions[0]
    source = next(r.stamp for r in snap.records if r.stamp.key.scope == "merchant")
    fact = d.Evidence(
        source=source,
        path="merchant_id",
        value=d.FrozenJSON.pack(a.merchant_id),
        allowed_use="merchant",
    )
    candidate = d.Candidate(
        recipient=snap.revisions[0].recipient,
        trigger_id=a.trigger_id,
        purpose="research",
        action="summary",
        evidence=(fact,),
        expires_at=tick.now + timedelta(days=1),
        urgency=2,
        follow_up="summarize",
        suppression_key=a.suppression_key,
    )
    plan = d.Plan(
        candidate=candidate,
        send_as=a.send_as,
        intent="offer",
        claims=(fact,),
        language="en",
        template_name=a.template_name,
        cta=a.cta,
        promised_action="summary",
    )
    assert await db.commit(tick_commit(snap, tick, actions, plans=(plan,)))
    incoming = await db.read_reply(reply)
    assert State.of(incoming).thread.conversation.pending == plan
    response = w.REPLY.validate_python(samples["send"])
    assert await db.commit(
        reply_commit(
            incoming, reply, response, fulfilled=True, notes=d.FrozenJSON.pack({"done": True})
        )
    )
    saved = State.of(await db.read_reply(reply)).thread
    assert saved.conversation.pending is None and saved.notes.unpack() == {"done": True}


@scenario
async def test_customer_ownership_and_implicit_ids(db, samples):
    await load(db, samples)
    output = w.TickResponse.model_validate(samples["customer_actions"])
    action = output.actions[0]
    trigger = samples["trigger"]["payload"] | dict(
        scope="customer",
        id=action.trigger_id,
        customer_id=action.customer_id,
        suppression_key=action.suppression_key,
    )
    await db.upsert(
        w.CONTEXT.validate_python(
            samples["trigger"] | dict(payload=trigger, context_id=action.trigger_id)
        )
    )
    tick = w.TickRequest(now=samples["tick"]["now"], available_triggers=[action.trigger_id])
    wrong = samples["customer"]["payload"] | {"merchant_id": "someone_else"}
    await db.upsert(w.CONTEXT.validate_python(samples["customer"] | {"payload": wrong}))
    assert not await db.commit(tick_commit(await db.read_tick(tick), tick, output))
    await db.upsert(w.CONTEXT.validate_python(samples["customer"] | {"version": 2}))
    assert await db.commit(tick_commit(await db.read_tick(tick), tick, output))
    request = w.ReplyRequest.model_validate(
        samples["short_reply"] | dict(from_role="customer", conversation_id=action.conversation_id)
    )
    snapshot = await db.read_reply(request)
    assert snapshot.revisions[0].recipient.customer_id == action.customer_id
    assert await db.commit(
        reply_commit(snapshot, request, w.REPLY.validate_python(samples["send"]))
    )
    with pytest.raises(ValueError):
        await db.read_reply(request.model_copy(update={"customer_id": "wrong"}))


@scenario
async def test_standalone_merchant_reply_needs_explicit_owner(db, samples, reply):
    await load(db, samples)
    short = w.ReplyRequest.model_validate(samples["short_reply"])
    assert not (await db.read_reply(short)).revisions
    snapshot = await db.read_reply(reply)
    target = d.Recipient(merchant_id=reply.merchant_id)
    response = w.REPLY.validate_python(samples["wait"])
    assert not await db.commit(reply_commit(snapshot, short, response, recipient=target))
    assert await db.commit(reply_commit(snapshot, reply, response, recipient=target))
    assert State.of(await db.read_reply(reply)).thread.conversation.recipient == target
