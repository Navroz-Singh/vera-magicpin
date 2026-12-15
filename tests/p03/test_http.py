import asyncio
import json
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from tools.data.corpus import generate
from vera.bootstrap import create_app, serve
from vera.contracts import wire as w
from vera.contracts.ports import Settings
from vera.contracts.schema import ROUTES, openapi
from vera.store import MemoryStore, RunEnded

from .conftest import scenario


class Clock:
    seconds = 100.5

    def utcnow(self):
        return datetime(2026, 5, 1, tzinfo=UTC)

    def monotonic(self):
        return self.seconds


async def empty(request, store):
    return w.TickResponse(actions=[])


async def end(request, store):
    return w.End(action="end", rationale="Test complete.")


def app_for(samples, **kwargs):
    opts = dict(metadata=w.Metadata.model_validate(samples["metadata"]), tick=empty, reply=end)
    return create_app(**(opts | kwargs))


def client(app):
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def counts(c):
    res = await c.get("/v1/healthz")
    assert res.status_code == 200
    return w.Health.model_validate(res.json()).contexts_loaded.model_dump()


ZERO = dict(category=0, merchant=0, customer=0, trigger=0)


@scenario
async def test_full_warmup(samples, tmp_path):
    data = generate(tmp_path / "expanded")
    app = app_for(samples)
    async with client(app) as c:
        assert await counts(c) == ZERO

        async def push(scope, ident, payload):
            res = await c.post(
                "/v1/context",
                json=dict(
                    scope=scope,
                    context_id=ident,
                    payload=payload,
                    version=1,
                    delivered_at="2026-04-26T08:00:00Z",
                ),
            )
            assert res.status_code == 200
            return w.Accepted.model_validate(res.json()).ack_id

        ids = await asyncio.gather(
            *(
                push(scope, ident, payload)
                for group, scope in (
                    ("categories", "category"),
                    ("merchants", "merchant"),
                    ("customers", "customer"),
                )
                for ident, payload in data[group].items()
            )
        )
        assert len(set(ids)) == 255
        warm = dict(category=5, merchant=50, customer=200, trigger=0)
        assert await counts(c) == warm
        assert await counts(c) == warm
        for ident, payload in data["triggers"].items():
            await push("trigger", ident, payload)
        assert await counts(c) == warm | {"trigger": 100}
        assert (await c.post("/v1/teardown")).json() == samples["cleared"]
        assert await counts(c) == ZERO
        assert (await c.post("/v1/context", json=samples["merchant"])).status_code == 200


@scenario
async def test_version_sequence(samples, db):
    from vera.contracts.domain import Key

    async with client(app_for(samples, store=db)) as c:
        original = samples["category"]
        status = []
        for version in (1, 1, 3, 2):
            obj = original | {"version": version}
            if version == 3:
                obj["payload"] = {"slug": original["context_id"], "new": [42]}
            res = await c.post("/v1/context", json=obj)
            status.append(res.status_code)
            if res.status_code == 409:
                assert w.Conflict.model_validate(res.json()).current_version == (
                    3 if version == 2 else 1
                )
        assert status == [200, 409, 200, 409]
        key = Key(scope="category", context_id=original["context_id"])
        saved = (await db.read((key,))).records[0]
        assert saved.stamp.version == 3 and saved.payload.unpack() == {
            "slug": original["context_id"],
            "new": [42],
        }
        assert await counts(c) == ZERO | {"category": 1}


@scenario
async def test_metadata_clock_routes(samples):
    clock = Clock()
    identity = w.Metadata.model_validate(samples["metadata"])
    app = app_for(samples, store=MemoryStore(clock), metadata=identity)
    identity.team_members.clear()
    assert app.openapi() == openapi()
    assert {(r.path, m) for r in app.routes for m in r.methods} == {
        (r.path, r.method) for r in ROUTES
    }
    async with client(app) as c:
        assert (await c.get("/v1/metadata")).json() == samples["metadata"]
        clock.seconds += 8.6
        res = await c.post("/v1/context", json=samples["customer"])
        assert w.Accepted.model_validate(res.json()).stored_at == clock.utcnow()
        assert (await c.get("/v1/healthz")).json()["uptime_seconds"] == 8
        assert (await c.post("/v1/teardown", json={})).status_code == 200
        assert (await c.get("/v1/healthz")).json()["uptime_seconds"] == 8


@pytest.mark.parametrize("variant", ["send", "wait", "end"])
@scenario
async def test_handler_injection(variant, samples, db):
    async def on_tick(req, store):
        assert store is db and req == w.TickRequest.model_validate(samples["tick"])
        return w.TickResponse.model_validate(samples["actions"])

    async def on_reply(req, store):
        assert store is db and req == w.ReplyRequest.model_validate(samples["short_reply"])
        return w.REPLY.validate_python(samples[variant])

    async with client(app_for(samples, tick=on_tick, reply=on_reply, store=db)) as c:
        assert (await c.post("/v1/tick", json=samples["tick"])).json() == samples["actions"]
        assert (await c.post("/v1/reply", json=samples["short_reply"])).json() == samples[variant]


@pytest.mark.parametrize("path", ["context", "tick", "reply", "teardown"])
@scenario
async def test_malformed(samples, path):
    async with client(app_for(samples)) as c:
        await c.post("/v1/context", json=samples["merchant"])
        for raw in (
            b'{"private":',
            bytes([255]),
            b"null",
            b"[]",
            b'{"private":NaN}',
            b'{"private":1,"private":2}',
        ):
            res = await c.post(
                "/v1/" + path, content=raw, headers={"Content-Type": "application/json"}
            )
            assert res.status_code == 400 and "private" not in res.text
            w.BadRequest.model_validate(res.json())
        assert await counts(c) == ZERO | {"merchant": 1}


@pytest.mark.parametrize(
    "change",
    [
        {"scope": "private"},
        {"context_id": "bad"},
        {"version": True},
        {"version": 0},
        {"delivered_at": "invalid"},
        {"payload": {"slug": "private"}},
    ],
)
@scenario
async def test_invalid_push(samples, change):
    async with client(app_for(samples)) as c:
        res = await c.post("/v1/context", json=samples["merchant"] | change)
        assert res.status_code == 400 and "private" not in res.text
        assert await counts(c) == ZERO


@scenario
async def test_envelope_limit(samples):
    raw = json.dumps(samples["category"], ensure_ascii=False).encode()

    async def chunks():
        yield raw[:10]
        yield raw[10:] + b" "

    async with client(app_for(samples, settings=Settings(max_context_bytes=len(raw)))) as c:
        assert (await c.post("/v1/context", content=chunks())).status_code == 400
        assert await counts(c) == ZERO
        assert (await c.post("/v1/context", content=raw)).status_code == 200


@scenario
async def test_streaming_push_crossing_teardown(samples):
    ready, go = asyncio.Event(), asyncio.Event()

    async def chunks():
        yield b" "
        ready.set()
        await go.wait()
        yield json.dumps(samples["merchant"]).encode()

    async with client(app_for(samples)) as c:
        task = asyncio.create_task(c.post("/v1/context", content=chunks()))
        await asyncio.wait_for(ready.wait(), 3)
        await c.post("/v1/teardown")
        go.set()
        assert (await task).status_code == 400
        assert await counts(c) == ZERO


@pytest.mark.parametrize("path", ["tick", "reply"])
@scenario
async def test_discard_inflight_output(samples, db, path):
    ready, go = asyncio.Event(), asyncio.Event()

    async def delayed(req, store):
        ready.set()
        await go.wait()
        with pytest.raises(RunEnded):
            await store.read(())
        return samples["actions" if path == "tick" else "send"]

    async with client(app_for(samples, store=db, **{path: delayed})) as c:
        task = asyncio.create_task(c.post("/v1/" + path, json=samples[path]))
        await asyncio.wait_for(ready.wait(), 3)
        await c.post("/v1/teardown")
        go.set()
        res = await task
        assert res.status_code == 200
        assert res.json() == samples["empty"] if path == "tick" else res.json()["action"] == "end"
        assert await counts(c) == ZERO


@pytest.mark.parametrize("name", ["tick", "reply"])
def test_fail_closed(name, samples):
    for invalid in (None, 42, lambda x, y: None):
        with pytest.raises(TypeError):
            app_for(samples, **{name: invalid})
    with pytest.raises(TypeError):
        serve(metadata=w.Metadata.model_validate(samples["metadata"]), **{name: empty})


def test_one_worker(samples):
    with patch("uvicorn.run") as run:
        serve(metadata=w.Metadata.model_validate(samples["metadata"]), tick=empty, reply=end)
    assert run.call_args.kwargs["workers"] == 1
    assert not run.call_args.kwargs["reload"] and not run.call_args.kwargs["access_log"]


@scenario
async def test_shutdown(samples, db):
    app = app_for(samples, store=db)
    async with app.router.lifespan_context(app):
        await db.upsert(w.CONTEXT.validate_python(samples["category"]))
    assert db.generation == 1 and (await db.counts()).model_dump() == ZERO


@scenario
async def test_interleaved_http_update_and_tick(samples):
    from vera.store import tick_commit

    ready, release = asyncio.Event(), asyncio.Event()

    async def render(req, store):
        snapshot = await store.read_tick(req)
        ready.set()
        await release.wait()
        result = w.TickResponse.model_validate(samples["actions"])
        if await store.commit(tick_commit(snapshot, req, result)):
            return result
        return w.TickResponse(actions=[])

    async with client(app_for(samples, tick=render)) as c:
        for name in ("category", "merchant", "trigger"):
            assert (await c.post("/v1/context", json=samples[name])).status_code == 200
        task = asyncio.create_task(c.post("/v1/tick", json=samples["tick"]))
        await asyncio.wait_for(ready.wait(), 3)
        update = await asyncio.wait_for(c.post("/v1/context", json=samples["new_category"]), 3)
        release.set()
        assert update.status_code == 200
        assert (await task).json() == samples["empty"]
        assert await counts(c) == ZERO | dict(category=1, merchant=1, trigger=1)
        assert (await c.post("/v1/tick", json=samples["tick"])).json() == samples["actions"]
        assert (await c.post("/v1/tick", json=samples["tick"])).json() == samples["empty"]


@scenario
async def test_default_exact_byte_boundary(samples):
    raw = json.dumps(samples["category"], ensure_ascii=False).encode().ljust(500_000)
    async with client(app_for(samples)) as c:
        assert (await c.post("/v1/context", content=raw + b" ")).status_code == 400
        assert (await c.post("/v1/context", content=raw)).status_code == 200


@scenario
async def test_invalid_nested_unicode_rejected_before_storage(samples):
    record = samples["category"]
    record["payload"]["extra"] = {"unpaired": chr(0xD800)}
    async with client(app_for(samples)) as c:
        result = await c.post("/v1/context", content=json.dumps(record).encode())
        assert result.status_code == 400
        assert await counts(c) == ZERO
