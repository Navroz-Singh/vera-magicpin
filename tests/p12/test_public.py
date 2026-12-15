import asyncio

import httpx
import pytest

from tests.p06.cases import scenario
from tools.public import client, monitor, origin, verify
from tools.replay.lab import ZERO, health, push, reset, server
from vera.release import fingerprint


@pytest.mark.parametrize(
    "bad",
    [
        "http://site.example",
        "https://site.example/v1",
        "https://site.example/?token=1",
        "https://user@site.example",
        "https://site.example/#test",
        "file:///tmp/x",
        "https://",
    ],
)
def test_no_ambiguous_targets(bad):
    with pytest.raises(ValueError):
        origin(bad)
    assert origin("https://site.example/") == "https://site.example"


@pytest.mark.parametrize(
    "status,content,build",
    [(301, "application/json", True), (200, "text/html", True), (200, "application/json", False)],
)
@scenario
async def test_preflight_no_writes_if_wrong_service(status, content, build):
    history = []

    def respond(req):
        history.append(req.method)
        return httpx.Response(
            status,
            headers={"content-type": content, "x-vera-release": fingerprint() if build else "old"},
            json={},
        )

    async with client("https://site.example", transport=httpx.MockTransport(respond)) as c:
        with pytest.raises(ValueError):
            await verify(c)
    assert history == ["GET"]


@scenario
async def test_monitor_reads_only(monkeypatch):
    history = []

    def respond(req):
        history.append((req.method, req.url.path))
        return httpx.Response(200, json=dict(status="ok", uptime_seconds=72, contexts_loaded=ZERO))

    async def stop(delay):
        assert delay == 60
        raise asyncio.CancelledError()

    monkeypatch.setattr(asyncio, "sleep", stop)
    async with httpx.AsyncClient(
        base_url="https://site.example", transport=httpx.MockTransport(respond)
    ) as c:
        with pytest.raises(asyncio.CancelledError):
            await monitor(c)
    assert history == [("GET", "/v1/healthz")]


@scenario
async def test_rehearsal_and_nonempty_guard():
    values = dict(
        VERA_PUBLIC="1", VERA_MEMBER="Demo", VERA_EMAIL="qa@example.org", VERA_TEAM="Example"
    )
    with server(values=values) as (url, _):
        async with httpx.AsyncClient(base_url=url, trust_env=False) as actual:
            requests = []

            async def relay(req):
                requests.append(req.method)
                response = await actual.request(
                    req.method,
                    req.url.path,
                    content=req.content,
                    headers={"Content-Type": "application/json"},
                )
                if req.url.path == "/v1/healthz":
                    return httpx.Response(
                        200,
                        json=response.json() | {"uptime_seconds": clock[0]},
                        headers=response.headers,
                    )
                return httpx.Response(
                    response.status_code, content=response.content, headers=response.headers
                )

            clock = [0]

            async def advance(seconds):
                clock[0] += seconds

            async with client("https://site.example", transport=httpx.MockTransport(relay)) as c:
                result = await verify(c, sleep=advance)
                assert result["empty"] and clock == [60] and result["flows"] == 2
                await push(c, "category", {"slug": "dentists"}, "2026-04-26T12:30:00Z")
                requests.clear()
                with pytest.raises(ValueError, match="Context counts"):
                    await verify(c, sleep=advance)
                assert requests == ["GET"]
                await health(c, ZERO | {"category": 1})
                await reset(c)
