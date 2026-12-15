"""Real HTTP timings include input encoding, response body and transport."""

import asyncio
import json
import math
import time
from collections import defaultdict

import httpx

from tests.p06.cases import example
from tools.data.corpus import check
from tools.replay.lab import CANARY, envelope, health, push, request, reset, tick, turn
from tools.replay.window import hour, warmup
from vera.contracts import wire as w

LIMITS = dict(healthz=2, metadata=2, context=5, tick=10, reply=10, teardown=5)


def distribution(samples):
    s = sorted(samples)
    return {
        f"p{p}_ms": round(s[math.ceil(len(s) * p / 100) - 1] * 1000, 3) for p in (50, 95, 99, 100)
    } | dict(n=len(s))


class Meter(httpx.AsyncClient):
    def __init__(self, url):
        super().__init__(base_url=url, timeout=30, trust_env=False)
        self.times = defaultdict(list)
        self.timeouts = self.errors = self.over = self.health_failures = 0
        self.decisions = defaultdict(int)

    async def request(self, method, url, **kwargs):
        route = url.rsplit("/", 1)[-1]
        start = time.perf_counter()
        try:
            async with asyncio.timeout(30):
                response = await super().request(method, url, **kwargs)
                response.raise_for_status()
                body = response.json()
                if route == "tick":
                    value = w.TickResponse.model_validate(body)
                    self.decisions["sends"] += len(value.actions)
                    self.decisions["empty_ticks"] += int(not value.actions)
                elif route == "reply":
                    self.decisions[w.REPLY.validate_python(body).action] += 1
                else:
                    {
                        "context": w.Accepted,
                        "metadata": w.Metadata,
                        "healthz": w.Health,
                        "teardown": w.TeardownResponse,
                    }[route].model_validate(body)
                return response
        except Exception as exc:
            self.errors += 1
            self.timeouts += isinstance(exc, (httpx.TimeoutException, TimeoutError))
            self.health_failures += route == "healthz"
            raise
        finally:
            elapsed = time.perf_counter() - start
            self.times[route].append(elapsed)
            self.over += elapsed >= LIMITS[route]

    def summary(self):
        return dict(
            latency={k: distribution(v) for k, v in self.times.items()},
            observations=dict(self.decisions),
            requests=sum(map(len, self.times.values())),
            errors=self.errors,
            timeouts=self.timeouts,
            over_budget=self.over,
            health_failures=self.health_failures,
        )


def clone(data, i):
    r = example(data, 4)
    mid = f"load_owner_{i}"
    r["merchant"].update(merchant_id=mid)
    r["trigger"].update(merchant_id=mid, id=f"load_{i}", suppression_key=f"topic_{i}")
    return r


async def capacity(c, data):
    rows = [clone(data, i) for i in range(24)]
    at = rows[0]["now"]
    await push(c, "category", rows[0]["category"], at)
    ids = []
    for r in rows:
        await push(c, "merchant", r["merchant"], at)
        await push(c, "trigger", r["trigger"], at)
        ids.append(r["trigger"]["id"])
    first = await tick(c, at, ids)
    check(len(first) == 20, "Action limit test did not fill 20 slots")
    check(not await tick(c, at, ids), "Identical tick re-sent")
    extra = await tick(c, "2026-04-26T12:35:00Z", ids)
    check(
        len(extra) == 4
        and {a.trigger_id for a in first + extra} == set(ids)
        and len({a.merchant_id for a in first + extra}) == 24,
        "Duplicate or missing recipient",
    )
    return first, ids, at


def large(at, version):
    body = envelope("category", dict(slug="load_category", memo=CANARY), at, version)
    raw = json.dumps(body).encode()
    return raw.replace(CANARY.encode(), CANARY.encode() + b"x" * (500_000 - len(raw)))


async def burst(c, data, seconds=10):
    first, ids, at = await capacity(c, data)
    starts = []

    async def call(i):
        starts.append(time.perf_counter())
        if i in (0, 1):
            return await request(c, "reply", turn(first[0], at, "YES"))
        if i in (2, 3):
            actions = await tick(c, at, ids)
            check(not actions, "Duplicate opening under load")
        if i in (4, 5):
            return await request(c, "reply", turn(first[1 + i % 2], at, "YES"))
        if i == 6:
            await health(c)
        if i == 7:
            await request(c, "metadata")
        if i == 8:
            check(not await tick(c, "2026-04-26T12:45:00Z", ids), "Repeated event sent")
        if i == 9:
            await c.post(
                "/v1/context",
                content=large(at, second + 1),
                headers={"Content-Type": "application/json"},
            )

    start = time.perf_counter()
    for second in range(seconds):
        await asyncio.sleep(max(0, start + second - time.perf_counter()))
        batch = await asyncio.gather(*(call(i) for i in range(10)))
        check(
            batch[0] == batch[1] and all(batch[i]["action"] == "send" for i in (0, 1, 4, 5)),
            "Non-idempotent concurrent replies",
        )
    await asyncio.sleep(max(0, start + seconds - time.perf_counter()))
    elapsed = time.perf_counter() - start
    check(
        len(starts) == seconds * 10 and elapsed <= seconds * 1.1,
        "Could not sustain the target stream",
    )
    return dict(
        target_rps=10,
        observed_rps=round(len(starts) / elapsed, 2),
        calls=len(starts),
        payload_bytes=500_000,
        batches=[20, 4],
        duplicates=0,
    )


async def exercise(c, data, memory, real=False):
    samples = []
    start = time.monotonic()

    async def sample():
        await health(c)
        rss = await asyncio.to_thread(memory)
        samples.append((round(time.monotonic() - start, 2), rss))

    await reset(c)
    await sample()
    mix = await burst(c, data)
    await sample()
    await reset(c)

    async def watch():
        for index in range(1, 62):
            await asyncio.sleep(max(0, start + 60 * index - time.monotonic()))
            await sample()
            print(f"Health OK at minute {index} of 61", flush=True)

    async with asyncio.TaskGroup() as group:
        if real:
            group.create_task(watch())
        result = await hour(c, data, real=real)
    await sample()
    await reset(c)
    await warmup(c, data)
    await sample()
    # Leave real context in memory for an independent cold-start check.
    values = [v for _, v in samples if v is not None]
    if real:
        check(len(values) == len(samples) and samples[-1][0] >= 3600, "Incomplete soak")
    return dict(
        stream=mix,
        window=result,
        soak_completed=real,
        elapsed_s=round(time.monotonic() - start, 2),
        rss_kib=samples,
        growth_kib=values[-1] - values[0] if values else None,
    )


async def measure(url, data, memory, real, report):
    async with Meter(url) as client:
        try:
            report.update(await exercise(client, data, memory, real))
        finally:
            report.update(client.summary())
        check(not client.errors and not client.over, "Failed timing or response gate")


async def cold(url, data):
    async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=10) as c:
        await health(c, dict(category=0, merchant=0, customer=0, trigger=0))
        await warmup(c, data)
        await reset(c)
