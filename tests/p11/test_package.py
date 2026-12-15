import json
import re

import pytest

from tests.p06.cases import app, scenario
from tools.data.corpus import ROOT, generate
from tools.load.probes import burst, distribution, large
from tools.load.release import stage
from tools.replay.lab import CANARY
from vera.release import fingerprint, identity


def test_stage(tmp_path):
    stage(tmp_path)
    actual = {f.relative_to(tmp_path).as_posix() for f in tmp_path.rglob("*") if f.is_file()}
    assert {"bot.py", "deploy/runtime.lock", ".python-version", "vera/engine/__init__.py"} <= actual
    assert all(
        p in ("bot.py", "deploy/runtime.lock", ".python-version")
        or p.startswith("vera/")
        and p.endswith(".py")
        for p in actual
    )
    assert fingerprint(tmp_path) == fingerprint()
    with pytest.raises(ValueError):
        stage(tmp_path)
    (tmp_path / "bot.py").write_text("changed")
    assert fingerprint(tmp_path) != fingerprint()


def test_exact_lock_subset():
    full = (ROOT / "requirements.lock").read_text()
    small = (ROOT / "deploy/runtime.lock").read_text()
    pins = re.findall(r"^([a-z0-9-]+)==", small, re.M)
    assert len(pins) == 14 and not {"pytest", "ruff", "httpx"}.intersection(pins)
    assert all(
        block.strip() in full and "--hash=sha256:" in block
        for block in re.split(r"\n(?=[a-z])", small)
    )


def test_load_payload():
    body = large("2026-04-26T12:30:00Z", 100)
    assert len(body) == 500_000 and CANARY in json.loads(body)["payload"]["memo"]
    assert distribution([0.001] * 99 + [2]) == dict(
        n=100, p50_ms=1, p95_ms=1, p99_ms=1, p100_ms=2000
    )


@scenario
async def test_burst(tmp_path):
    async with app() as c:
        result = await burst(c, generate(tmp_path / "load"), seconds=1)
        assert result["calls"] == 10 and result["batches"] == [20, 4]


def test_public_identity(monkeypatch):
    for key, val in zip(
        ("VERA_TEAM", "VERA_MEMBER", "VERA_EMAIL"),
        ("Test team", "Solo", "a@example.com"),
        strict=True,
    ):
        monkeypatch.setenv(key, val)
    assert identity()["VERA_EMAIL"] == "a@example.com"
    monkeypatch.setenv("VERA_EMAIL", "local@example.invalid")
    with pytest.raises(ValueError):
        identity()


@scenario
async def test_keep_alive_new_generation():
    from tools.load.probes import Meter
    from tools.replay.lab import reset, server

    with server() as (url, _):
        async with Meter(url) as client:
            for _ in range(10):
                await client.post(
                    "/v1/context",
                    content=large("2026-04-26T12:30:00Z", 1),
                    headers={"Content-Type": "application/json"},
                )
                await reset(client)
