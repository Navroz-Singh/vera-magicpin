"""Use the production application, store, policy, renderer and reply router throughout."""

import asyncio
from copy import deepcopy
from functools import wraps
from inspect import signature

import pytest
from httpx import ASGITransport, AsyncClient

from bot import build_app, compose
from tools.data.corpus import generate
from vera.contracts.wire import REPLY, ReplyRequest, TickResponse
from vera.render import expand
from vera.store import State

NOW = "2026-04-26T10:00:00Z"
NEXT = "2026-04-26T10:05:00Z"


def scenario(fn):
    @wraps(fn)
    def run(*args, **kwargs):
        async def call():
            app = build_app()
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                kwargs.update(c=c, store=app.state.store)
                return await fn(*args, **kwargs)

        return asyncio.run(call())

    sig = signature(fn)
    run.__signature__ = sig.replace(
        parameters=[v for k, v in sig.parameters.items() if k not in ("c", "store")]
    )
    return run


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("phase5") / "expanded")


@pytest.fixture
def rows(corpus):
    def find(group, prefix):
        return deepcopy(next(v for k, v in corpus[group].items() if k.startswith(prefix)))

    return [
        find("categories", "dentists"),
        find("merchants", "m_002"),
        find("triggers", "trg_004"),
        find("triggers", "trg_005"),
    ]


async def post(c, row, version=1):
    field, scope = next(
        (key, kind)
        for key, kind in [("id", "trigger"), ("slug", "category"), ("merchant_id", "merchant")]
        if key in row
    )
    result = await c.post(
        "/v1/context",
        json=dict(
            scope=scope, version=version, context_id=row[field], payload=row, delivered_at=NOW
        ),
    )
    assert result.status_code == 200, result.text


async def push(c, rows):
    for row in rows:
        await post(c, row)


async def tick(c, rows, now=NOW):
    ids = [v["id"] for v in rows if "id" in v]
    result = await c.post("/v1/tick", json=dict(now=now, available_triggers=ids))
    assert result.status_code == 200, result.text
    return TickResponse.model_validate(result.json()).actions


def incoming(a, message="YES", n=1, at=NEXT, **kwargs):
    return (
        dict(
            conversation_id=a.conversation_id,
            from_role="merchant",
            message=message,
            turn_number=n,
            received_at=at,
        )
        | kwargs
    )


async def reply(c, a, *args, **kwargs):
    result = await c.post("/v1/reply", json=incoming(a, *args, **kwargs))
    assert result.status_code == 200, result.text
    return REPLY.validate_python(result.json())


async def start(c, rows):
    await push(c, rows)
    actions = await tick(c, rows)
    assert len(actions) == 1
    return actions[0]


@scenario
async def test_full_rehearsal(rows, c, store):
    runs = []
    for order in (rows, list(reversed(rows))):
        a = await start(c, order)
        assert a.trigger_id == rows[2]["id"] and a.send_as == "vera" and a.customer_id is None
        assert "50%" in a.body and "7 days" in a.body and "verification" in a.body
        assert "because" not in a.body and a.body.count("?") == 1
        assert expand(a.template_name, a.template_params) == a.body
        assert not await tick(c, rows + [rows[2]])
        response = await reply(c, a)
        assert (
            response.action == "send"
            and "1)" in response.body
            and "phone" in response.body
            and response.cta == "none"
        )
        assert await reply(c, a, merchant_id=a.merchant_id) == response
        state = State.of(await store.read_reply(ReplyRequest.model_validate(incoming(a))))
        assert len(state.contacts[0].history) == 2 and state.thread.conversation.revision == 2
        assert (await reply(c, a, "YES", 2)).action == "end"
        assert (await reply(c, a, "STOP", 3)).action == "end"
        assert (await reply(c, a)).action == "end"
        assert not await tick(c, [rows[-1]], "2026-04-28T10:00:00Z")
        runs.append((a, response))
        assert (await c.post("/v1/teardown")).json() == {"cleared": True}
    assert runs[0] == runs[1]


@scenario
async def test_renewal_only(rows, c, store):
    a = await start(c, [rows[0], rows[1], rows[3]])
    assert "Pro" in a.body and "12 days" in a.body and "₹4,999" in a.body
    answer = await reply(c, a, "Yes please")
    assert "₹4,999" in answer.body and "Nothing has been renewed" in answer.body


@pytest.mark.parametrize(
    "message",
    ["STOP", "yes but STOP", "please stop messaging me", "UNSUBSCRIBE", "do not contact me"],
)
@scenario
async def test_optout(rows, c, store, message):
    a = await start(c, rows)
    assert (await reply(c, a, message)).action == "end"
    assert not await tick(c, [rows[-1]], NEXT)


@scenario
async def test_later(rows, c, store):
    a = await start(c, rows)
    wait = await reply(c, a, "LATER")
    assert wait.action == "wait" and wait.wait_seconds > 0
    assert await reply(c, a, "LATER") == wait
    assert not await tick(c, [rows[-1]], NEXT)
    assert (await reply(c, a, "Yes", 2)).action == "send"


@scenario
async def test_matching_event_stays_suppressed(rows, c, store):
    a = await start(c, rows)
    changed = rows[2]
    changed["urgency"] = 5
    await post(c, changed, 2)
    assert not await tick(c, [changed], NEXT)
    assert (await reply(c, a, "no")).action == "end"
    changed["suppression_key"] = "fresh"
    await post(c, changed, 3)
    assert not await tick(c, [changed], "2026-04-27T10:00:00Z")
    assert len(await tick(c, [rows[3]], "2026-04-27T10:00:00Z")) == 1


@scenario
async def test_revoked_after_send(rows, c, store):
    a = await start(c, rows)
    assert (await reply(c, a)).action == "send"
    await post(c, rows[1] | {"opted_out": True}, 2)
    assert (await reply(c, a)).action == "end"


@pytest.mark.parametrize("change", ["removed", "updated", "expired", "plan"])
@scenario
async def test_terms_changed(rows, c, store, change):
    a = await start(c, [*rows[:2], rows[-1]])
    at = NEXT
    if change == "expired":
        at = "2026-05-09T10:00:00Z"
    elif change == "plan":
        rows[1]["subscription"]["plan"] = "Other"
        await post(c, rows[1], 2)
    else:
        del rows[-1]["payload"]["renewal_amount"]
        if change == "updated":
            rows[-1]["payload"]["renewal_amount"] = 3000
        await post(c, rows[-1], 2)
    answer = await reply(c, a, at=at)
    assert answer.action == "send" and "4,999" not in answer.body
    if change == "updated":
        assert "3,000" in answer.body


@scenario
async def test_unknown_and_conflicting_turn(rows, c, store):
    a = await start(c, rows)
    assert (await reply(c, a, merchant_id="other")).action == "end"
    assert (await reply(c, a, "yes", 2)).action == "send"
    assert (await reply(c, a, "later", 2)).action == "end"
    assert (await reply(c, a, "later", 1)).action == "end"
    assert (await reply(c, a, "STOP", 2)).action == "end"
    assert (await reply(c, a, "yes", 2)).action == "end"


@scenario
async def test_uncertain_approval(rows, c, store):
    a = await start(c, rows)
    assert (await reply(c, a, 'He said "YES"')).action == "end"


@scenario
async def test_no_trigger_or_unsupported(rows, c, store):
    rows[2]["kind"] = "unknown"
    await push(c, rows)
    assert not await tick(c, [])
    assert not await tick(c, [rows[2], {"id": "missing"}])
    assert not await tick(c, rows, "2026-05-10T00:00:00Z")


@pytest.mark.parametrize("field", ["status", "plan", "days_remaining", "amount"])
@scenario
async def test_incomplete_renewal(rows, c, store, field):
    if field == "amount":
        del rows[3]["payload"]["renewal_amount"]
    else:
        del rows[1]["subscription"][field]
    await push(c, rows)
    result = await tick(c, [rows[3]])
    if field == "amount":
        assert len(result) == 1 and "₹" not in result[0].body
        assert "₹" not in (await reply(c, result[0])).body
    else:
        assert not result


@scenario
async def test_fallback_and_backfill(rows, c, store):
    rows[1]["identity"]["name"] = "http://invalid.test"
    a = await start(c, rows)
    assert "http" not in a.body and "50%" in a.body
    await c.post("/v1/teardown")
    rows[0]["voice"]["vocab_taboo"] = ["checklist"]
    a = await start(c, rows)
    assert a.trigger_id == rows[3]["id"]


@scenario
async def test_imminence(rows, c, store):
    rows[1]["subscription"]["days_remaining"] = rows[3]["payload"]["days_remaining"] = 2
    a = await start(c, rows)
    assert a.trigger_id == rows[3]["id"]


@scenario
async def test_global_cap_and_retry(rows, c, store):
    cat, m, t, _ = rows
    await post(c, cat)
    batch = []
    for i in range(24):
        ident = f"merchant_{i}"
        await post(c, m | {"merchant_id": ident})
        event = t | {"id": f"event_{i:02}", "merchant_id": ident, "urgency": 5 if i == 23 else 3}
        await post(c, event)
        batch.append(event)
    result = await tick(c, batch)
    assert len(result) == 20 and len({a.conversation_id for a in result}) == 20
    assert result[0].trigger_id == "event_23"
    assert not await tick(c, batch[::-1])
    remaining = await tick(c, batch, NEXT)
    assert len(remaining) == 4 and not {a.merchant_id for a in remaining} & {
        a.merchant_id for a in result
    }


@scenario
async def test_parallel_ticks_and_replies(rows, c, store):
    await push(c, rows)
    batches = await asyncio.gather(*(tick(c, rows) for _ in range(5)))
    (a,) = [action for batch in batches for action in batch]
    answers = await asyncio.gather(*(reply(c, a) for _ in range(5)))
    assert all(x.action == "send" and x == answers[0] for x in answers)
    state = State.of(await store.read_reply(ReplyRequest.model_validate(incoming(a))))
    assert state.thread.conversation.revision == 2


def test_compose_is_pure(rows):
    before = deepcopy(rows)
    one = compose(*rows[:3])
    assert one == compose(*rows[:3], None)
    assert set(one) == {"body", "cta", "send_as", "suppression_key", "rationale"}
    assert "50%" in one["body"]
    assert "12 days" not in compose(*rows[:2], rows[-1])["body"]
    assert "12 days" in compose(*rows[:2], rows[-1] | {"now": NOW})["body"]
    assert rows == before and compose(*rows[:2], rows[-1] | {"kind": "unknown"}) is None


@scenario
async def test_full_corpus(corpus, c, store):
    for group in ("categories", "merchants", "customers", "triggers"):
        for item in corpus[group].values():
            if group == "customers":
                r = await c.post(
                    "/v1/context",
                    json=dict(
                        scope="customer",
                        version=1,
                        context_id=item["customer_id"],
                        payload=item,
                        delivered_at=NOW,
                    ),
                )
                assert r.status_code == 200
            else:
                await post(c, item)
    # Keep the original Phase 05 selection test scoped to its two strategies.
    actions = await tick(
        c, [t for t in corpus["triggers"].values() if t["kind"] in ("perf_dip", "renewal_due")]
    )
    assert 1 <= len(actions) <= 20
    for a in actions:
        t = corpus["triggers"][a.trigger_id]
        assert t["kind"] in ("perf_dip", "renewal_due") and a.merchant_id == t["merchant_id"]


@scenario
async def test_retry_after_quote_withdrawal(rows, c, store):
    a = await start(c, [*rows[:2], rows[-1]])
    receipt = await reply(c, a)
    assert receipt == await reply(c, a)
    del rows[3]["payload"]["renewal_amount"]
    await post(c, rows[3], 2)
    assert (await reply(c, a)).action == "end"


@scenario
async def test_expired_opener_does_not_block_checklist(rows, c, store):
    a = await start(c, rows)
    assert (await reply(c, a, at="2026-05-11T12:00:00Z")).action == "send"


@scenario
async def test_higher_version_and_stale_snapshot(rows, c, store):
    await push(c, rows)
    rows[1]["performance"]["delta_7d"]["calls_pct"] = -0.34
    await post(c, rows[1], 2)
    (a,) = await tick(c, rows)
    assert "34%" in a.body and "50%" not in a.body


@scenario
async def test_refusal_in_context(rows, c, store):
    rows[1]["conversation_history"].append(
        dict(
            ts="2026-04-12T12:00:00Z", body="No, not interested in renewal", **{"from": "merchant"}
        )
    )
    await push(c, rows)
    assert not await tick(c, [rows[-1]])


@scenario
async def test_history_blocks_next_nudge(rows, c, store):
    rows[1]["conversation_history"] = [
        dict(ts=f"2026-04-2{i}T11:00:00Z", body="Reminder", **{"from": "vera"}) for i in range(3)
    ]
    await push(c, rows)
    assert not await tick(c, rows)
