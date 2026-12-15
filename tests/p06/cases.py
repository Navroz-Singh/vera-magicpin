"""Dated test scenarios. No test data is imported by the application."""

import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime, timedelta
from functools import wraps

from httpx import ASGITransport, AsyncClient

from bot import build_app
from vera.contracts.wire import REPLY, TickResponse
from vera.render import expand

MERCHANT = (4, 5, 24, 14, 11, 12, 21, 25, 9, 1, 2, 22, 18, 20, 13, 23, 8, 10, 6)
CUSTOMER = (3, 7, 15, 17, 19, "appointment", "soft")
NOW = "2026-04-26T12:30:00Z"
NOV = "2026-11-01T10:00:00Z"


def scenario(fn):
    @wraps(fn)
    def run(*args, **kwargs):
        return asyncio.run(fn(*args, **kwargs))

    return run


def example(corpus, number):
    def lookup(group, prefix):
        return deepcopy(next(v for k, v in corpus[group].items() if k.startswith(prefix)))

    base = {"appointment": 3, "soft": 15}.get(number, number)
    t = lookup("triggers", f"trg_{base:03}_")
    if number == "appointment":
        c = lookup("customers", "c_002_")
        t.update(
            kind="appointment_tomorrow",
            customer_id=c["customer_id"],
            payload={"appointment_iso": "2026-04-27T11:15:00+05:30", "status": "confirmed"},
        )
    elif number == "soft":
        c = lookup("customers", "c_008_")
        c["consent"]["scope"] = ["winback_offers"]
        t.update(
            kind="customer_lapsed_soft",
            merchant_id=c["merchant_id"],
            customer_id=c["customer_id"],
            payload={"days_since_last_visit": 111},
        )
    else:
        c = deepcopy(corpus["customers"].get(t["customer_id"]))
    m = deepcopy(corpus["merchants"][t["merchant_id"]])
    cat = deepcopy(corpus["categories"][m["category_slug"]])
    at = {3: NOV, 2: "2026-11-10T10:00:00Z"}.get(number, NOW)
    if number == 1:
        # Test after publication using a new event window. Original expires before publication.
        t["expires_at"] = "2026-11-15T10:00:00Z"
        at = NOV
    return dict(category=cat, merchant=m, customer=c, trigger=t, now=at)


async def push(client, scope, payload, version=1):
    key = {
        "trigger": "id",
        "merchant": "merchant_id",
        "customer": "customer_id",
        "category": "slug",
    }[scope]
    r = await client.post(
        "/v1/context",
        json=dict(
            scope=scope, context_id=payload[key], version=version, payload=payload, delivered_at=NOW
        ),
    )
    assert r.status_code == 200, r.text


@asynccontextmanager
async def app(rows=None):
    async with AsyncClient(
        transport=ASGITransport(app=build_app()), base_url="http://test"
    ) as client:
        if rows:
            for scope in ("category", "merchant", "customer", "trigger"):
                if rows[scope]:
                    await push(client, scope, rows[scope])
        yield client


async def tick(client, rows, ids=None, seconds=0):
    at = datetime.fromisoformat(rows["now"]) + timedelta(seconds=seconds)
    res = await client.post(
        "/v1/tick", json=dict(now=at.isoformat(), available_triggers=ids or [rows["trigger"]["id"]])
    )
    assert res.status_code == 200
    actions = TickResponse.model_validate(res.json()).actions
    for a in actions:
        assert expand(a.template_name, a.template_params) == a.body and a.body.count("?") == 1
    return actions


async def reply(client, rows, action, msg="YES", n=1, **kwargs):
    at = datetime.fromisoformat(rows["now"]) + timedelta(minutes=n)
    payload = dict(
        conversation_id=action.conversation_id,
        from_role="customer" if action.customer_id else "merchant",
        message=msg,
        turn_number=n,
        received_at=at.isoformat(),
    )
    res = await client.post("/v1/reply", json=payload | kwargs)
    assert res.status_code == 200
    return REPLY.validate_python(res.json())
