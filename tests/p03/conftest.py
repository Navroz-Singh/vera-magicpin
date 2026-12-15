import asyncio
import json
from functools import wraps
from pathlib import Path

import pytest

from vera.contracts import wire as w
from vera.store import MemoryStore


def scenario(fn):
    @wraps(fn)
    def run(*args, **kwargs):
        return asyncio.run(fn(*args, **kwargs))

    return run


@pytest.fixture
def samples():
    return json.loads(
        (Path(__file__).parents[1] / "p02" / "examples.json").read_text(encoding="utf-8")
    )


@pytest.fixture
def db():
    return MemoryStore()


@pytest.fixture
def tick(samples):
    return w.TickRequest.model_validate(samples["tick"])


@pytest.fixture
def actions(samples):
    return w.TickResponse.model_validate(samples["actions"])


@pytest.fixture
def reply(samples):
    return w.ReplyRequest.model_validate(samples["reply"])


async def load(db, samples):
    for name in ("category", "merchant", "trigger"):
        assert (await db.upsert(w.CONTEXT.validate_python(samples[name]))).accepted
