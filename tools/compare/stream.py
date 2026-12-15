"""Replay only development records and the 26 positive strategy fixtures."""

import asyncio
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from tests.fixtures.loader import cases
from tests.p06.cases import CUSTOMER, MERCHANT, example
from tools.data.corpus import generate
from vera.contracts.wire import CONTEXT, ReplyRequest, TickRequest
from vera.engine import Engine, bindings
from vera.store import MemoryStore

BASE = Path(__file__).with_name("baseline-v0.8.json")


async def trace(row):
    store = MemoryStore()
    engine = Engine(bindings(store))
    at = datetime.fromisoformat(row["now"])
    for key, scope in [
        ("slug", "category"),
        ("merchant_id", "merchant"),
        ("customer_id", "customer"),
        ("id", "trigger"),
    ]:
        payload = row[scope]
        if payload is not None:
            push = CONTEXT.validate_python(
                dict(
                    context_id=payload[key],
                    scope=scope,
                    payload=payload,
                    version=1,
                    delivered_at=at,
                )
            )
            await store.upsert(push)
    request = TickRequest(now=at, available_triggers=[row["trigger"]["id"]])
    response = await engine.tick(request, store)
    result = dict(kind=row["trigger"]["kind"], action="skip")
    if not response.actions:
        return result
    (action,) = response.actions
    from vera.store import State

    saved = State.of(
        await store.read((), conversation_id=action.conversation_id)
    ).thread.conversation.pending
    data = saved.model_dump(mode="json")
    # Keep evidence once. The public subset is referenced by index.
    data["claims"] = [saved.candidate.evidence.index(e) for e in saved.claims]
    result.update(plan=data, action=action.model_dump(mode="json"), turns=[])
    for i, msg in enumerate(("1" if saved.cta == "multi_choice_slot" else "YES", "STOP"), 1):
        req = ReplyRequest(
            conversation_id=action.conversation_id,
            turn_number=i,
            received_at=at + timedelta(minutes=i),
            message=msg,
            from_role="customer" if action.customer_id else "merchant",
        )
        result["turns"].append((await engine.reply(req, store)).model_dump(mode="json"))
    return result


async def build():
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp) / "expanded"
        data = generate(folder)
        rows = {r["base_trigger_id"]: r for r in cases("development", folder=folder)}
        assert len(rows) == 90
        for i in (*MERCHANT, *CUSTOMER):
            row = example(data, i)
            assert row["trigger"]["id"] in rows
            rows[f"positive-{i}"] = row
        return {key: await trace(row) for key, row in rows.items()}


def capture():
    return asyncio.run(build())


def decisions(record):
    if record["action"] == "skip":
        return record
    return {
        "kind": record["kind"],
        "plan": {k: v for k, v in record["plan"].items() if k not in ("language", "template_name")},
        "action": {
            k: v
            for k, v in record["action"].items()
            if k not in ("body", "template_name", "template_params", "rationale")
        },
        "turns": [
            {k: v for k, v in turn.items() if k not in ("body", "rationale")}
            for turn in record["turns"]
        ],
    }


def compare(old, new):
    if old.keys() != new.keys():
        raise ValueError("Development case inventory changed")
    changes = [k for k in old if decisions(old[k]) != decisions(new[k])]
    return dict(
        cases=len(old),
        sends=sum(r["action"] != "skip" for r in new.values()),
        changed_decisions=changes,
        changed_wording=sum(old[k] != new[k] for k in old),
    )


def baseline():
    return json.loads(BASE.read_text(encoding="utf-8"))["records"]
