"""Disposable loopback processes only. Never point teardown at a submitted host."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from tools.data.corpus import ROOT, baseline, check, generate
from vera.contracts import wire as w
from vera.release import VERSION
from vera.release import fingerprint as fingerprint

SCOPES = dict(category="slug", merchant="merchant_id", customer="customer_id", trigger="id")
ZERO = dict.fromkeys(SCOPES, 0)
CANARY = "lab-private-31092"
REPORTS = ROOT / "reports"


def save(name, result):
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / name
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(f"Wrote {path.name}", flush=True)


@contextmanager
def dataset():
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td) / "expanded"
        data = generate(folder)
        baseline(data)
        yield data, folder


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def ready(url, running=lambda: True):
    with httpx.Client(base_url=url, trust_env=False, timeout=2) as c:
        for _ in range(150):
            check(running(), "Server exited during startup")
            try:
                health = w.Health.model_validate(c.get("/v1/healthz").raise_for_status().json())
                check(health.contexts_loaded.model_dump() == ZERO, "Server did not start empty")
                identity = w.Metadata.model_validate(
                    c.get("/v1/metadata").raise_for_status().json()
                )
                check(identity.version == VERSION, "Unexpected release version")
                return identity
            except httpx.TransportError:
                time.sleep(0.2)
    raise RuntimeError("Server did not become ready")


@contextmanager
def server(root=ROOT, values=None):
    num = port()
    url = f"http://127.0.0.1:{num}"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("VERA_", "UVICORN_", "JUDGE_"))}
    with tempfile.TemporaryFile() as log:
        p = subprocess.Popen(
            [sys.executable, "-X", "utf8", "bot.py"],
            cwd=root,
            env=env | {"PORT": str(num)} | (values or {}),
            stdout=log,
            stderr=log,
        )
        try:
            ready(url, lambda: p.poll() is None)
            yield url, p.pid
        finally:
            p.terminate()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            log.seek(0)
            output = log.read()
            check(
                CANARY.encode() not in output and b"Traceback (" not in output, "Log check failed"
            )


def envelope(scope, payload, at, version=1):
    return dict(
        scope=scope,
        context_id=payload[SCOPES[scope]],
        payload=payload,
        version=version,
        delivered_at=at,
    )


def turn(a, at, msg, i=1):
    return dict(
        conversation_id=a.conversation_id,
        merchant_id=a.merchant_id,
        customer_id=a.customer_id,
        from_role="customer" if a.customer_id else "merchant",
        message=msg,
        turn_number=i,
        received_at=(datetime.fromisoformat(at) + timedelta(seconds=i)).isoformat(),
    )


async def request(c, path, data=None):
    r = await (c.get("/v1/" + path) if data is None else c.post("/v1/" + path, json=data))
    check(r.status_code == 200, f"{path} returned {r.status_code}")
    return r.json()


async def health(c, counts=None):
    value = w.Health.model_validate(await request(c, "healthz"))
    if counts is not None:
        check(value.contexts_loaded.model_dump() == counts, "Context counts disagree")
    return value


async def reset(c):
    w.TeardownResponse.model_validate(await request(c, "teardown", {}))
    await health(c, ZERO)


async def push(c, scope, payload, at, version=1):
    w.Accepted.model_validate(await request(c, "context", envelope(scope, payload, at, version)))


async def tick(c, at, ids):
    return w.TickResponse.model_validate(
        await request(c, "tick", dict(now=at, available_triggers=ids))
    ).actions


async def reply(c, *args):
    return w.REPLY.validate_python(await request(c, "reply", turn(*args)))


async def seed(c, row):
    for scope in SCOPES:
        if row[scope]:
            await push(c, scope, row[scope], row["now"])
