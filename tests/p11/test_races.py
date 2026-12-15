import asyncio

import pytest

from tests.p06.cases import app, example, push, reply, scenario, tick
from tools.data.corpus import generate
from tools.replay.lab import reset, seed
from vera.dialogue.core import Router
from vera.render import Renderer


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("race") / "expanded")


def pause(monkeypatch, owner, method):
    entered, release = asyncio.Event(), asyncio.Event()
    real = getattr(owner, method)

    async def delayed(self, *args, **kwargs):
        if not entered.is_set():
            entered.set()
            await asyncio.wait_for(release.wait(), 5)
        return await real(self, *args, **kwargs)

    monkeypatch.setattr(owner, method, delayed)
    return entered, release


@pytest.mark.parametrize("during", ["replace", "clear", "duplicate", "consent"])
@scenario
async def test_render_barrier(data, monkeypatch, during):
    row = example(data, 3 if during == "consent" else 4)
    async with app(row) as c:
        entered, resume = pause(monkeypatch, Renderer, "render")
        pending = asyncio.create_task(tick(c, row))
        await asyncio.wait_for(entered.wait(), 5)
        if during == "clear":
            await reset(c)
            await seed(c, row)
        if during == "duplicate":
            assert len(await tick(c, row)) == 1
        if during == "consent":
            row["customer"]["consent"]["revoked"] = True
            await push(c, "customer", row["customer"], 2)
        if during == "replace":
            row["merchant"]["performance"]["delta_7d"]["calls_pct"] = -0.33
            await push(c, "merchant", row["merchant"], 2)
            from tools.replay.lab import envelope

            v = await c.post("/v1/context", json=envelope("merchant", row["merchant"], row["now"]))
            assert v.status_code == 409 and v.json()["current_version"] == 2
        resume.set()
        result = await pending
        if during == "replace":
            assert len(result) == 1 and "33%" in result[0].body and "50%" not in result[0].body
        else:
            assert not result
        assert len(await tick(c, row)) == int(during == "clear")


@scenario
async def test_stop_during_approval(data, monkeypatch):
    row = example(data, 4)
    async with app(row) as c:
        (a,) = await tick(c, row)
        entered, resume = pause(monkeypatch, Router, "route")
        pending = asyncio.create_task(reply(c, row, a, "YES"))
        await asyncio.wait_for(entered.wait(), 5)
        assert (await reply(c, row, a, "STOP", 2)).action == "end"
        resume.set()
        assert (await pending).action == "end"
        assert (await reply(c, row, a, "yes", 3)).action == "end"


@scenario
async def test_primary_render_timeout(data, monkeypatch):
    real = Renderer.render
    visits = []

    async def offline(self, plan, *, fallback=False):
        visits.append(fallback)
        if not fallback:
            raise TimeoutError
        return await real(self, plan, fallback=True)

    monkeypatch.setattr(Renderer, "render", offline)
    row = example(data, 4)
    async with app(row) as c:
        (a,) = await tick(c, row)
        assert visits == [False, True] and "50%" in a.body
        assert not await tick(c, row)
