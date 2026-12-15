"""Public rehearsal uses invented records only. Monitoring never sends a POST."""

import asyncio
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

from tools.data.corpus import check
from tools.replay.lab import ZERO, envelope, health, push, reply, request, reset, tick
from vera.contracts import wire as w
from vera.release import VERSION, fingerprint, identity

AT = "2026-11-01T10:00:00Z"
MERCHANT = {
    "merchant_id": "demo_office",
    "category_slug": "dentists",
    "identity": {
        "name": "Cedar Demo Dental",
        "owner_first_name": "Asha",
        "city": "Delhi",
        "locality": "Sample Park",
        "languages": ["en"],
        "verified": False,
    },
    "performance": {"delta_7d": {"calls_pct": -0.25}},
}
CUSTOMER = {
    "merchant_id": "demo_office",
    "customer_id": "demo_client",
    "identity": {"name": "Tara", "language_pref": "en"},
    "relationship": {
        "last_visit": "2026-05-12",
        "visits_total": 1,
        "services_received": ["cleaning"],
    },
    "preferences": {"channel": "whatsapp", "reminder_opt_in": True},
    "consent": {"opted_in_at": "2026-05-12", "scope": ["recall_reminders"]},
    "state": "active",
}


def event(key, personal=False):
    payload = (
        {
            "service_due": "cleaning",
            "last_service_date": "2026-05-12",
            "due_date": "2026-11-12",
            "available_slots": [
                {"iso": "2026-11-05T18:00:00+05:30"},
                {"iso": "2026-11-06T17:00:00+05:30"},
            ],
        }
        if personal
        else {"metric": "calls", "delta_pct": -0.25, "window": "7d"}
    )
    return dict(
        id=key,
        kind="recall_due" if personal else "perf_dip",
        scope="customer" if personal else "merchant",
        merchant_id="demo_office",
        customer_id="demo_client" if personal else None,
        source="internal",
        urgency=3,
        suppression_key=key,
        expires_at="2026-11-30T00:00:00Z",
        payload=payload,
    )


def origin(value):
    parsed = urlsplit(value)
    check(
        parsed.scheme == "https"
        and parsed.hostname
        and not parsed.username
        and not parsed.password
        and "@" not in parsed.netloc
        and not parsed.query
        and not parsed.fragment
        and parsed.path in ("", "/")
        and not any(c.isspace() or c == "\\" for c in value),
        "Paste just the HTTPS base URL without /v1, credentials or other paths.",
    )
    return value.rstrip("/")


def client(url, **kwargs):
    expected = fingerprint()

    async def validate(response):
        check(
            response.status_code == response.request.extensions.get("vera_expected", 200),
            f"{response.request.url.path} returned HTTP {response.status_code}",
        )
        check(
            response.headers.get("content-type", "").lower().split(";")[0].strip()
            == "application/json",
            "Expected JSON. Check the public URL and hosting settings.",
        )
        check(
            response.headers.get("x-vera-release") == expected,
            "Different build. Use python bot.py with this release.",
        )

    return httpx.AsyncClient(
        base_url=origin(url),
        follow_redirects=False,
        timeout=12,
        trust_env=False,
        event_hooks={"response": [validate]},
        **kwargs,
    )


async def metadata(c):
    meta = w.Metadata.model_validate(await request(c, "metadata"))
    check(meta.version == VERSION and len(meta.team_members) == 1, "Unexpected server identity")
    identity(
        dict(
            VERA_TEAM=meta.team_name,
            VERA_MEMBER=meta.team_members[0],
            VERA_EMAIL=meta.contact_email,
        )
    )
    return meta


async def flow(c):
    await push(c, "category", {"slug": "dentists"}, AT)
    await push(c, "merchant", MERCHANT, AT)
    retry = await c.post(
        "/v1/context", json=envelope("merchant", MERCHANT, AT), extensions={"vera_expected": 409}
    )
    check(
        retry.status_code == 409 and w.Conflict.model_validate(retry.json()).current_version == 1,
        "Context retry failed",
    )
    await push(c, "trigger", event("demo_drop"), AT)
    ids = ["demo_drop"]
    (a,) = await tick(c, AT, ids)
    check(
        a.send_as == "vera"
        and "25%" in a.body
        and a.merchant_id == "demo_office"
        and a.customer_id is None,
        "Merchant flow failed",
    )
    check(not await tick(c, AT, ids), "Duplicate message")
    yes = await reply(c, a, AT, "YES")
    check(
        yes.action == "send"
        and "phone" in yes.body.lower()
        and yes == await reply(c, a, AT, "YES"),
        "Approval/retry failed",
    )
    check((await reply(c, a, AT, "STOP", 2)).action == "end", "Merchant opt-out failed")
    await push(c, "customer", CUSTOMER, AT)
    recall = event("demo_recall", True)
    await push(c, "trigger", recall, AT)
    (b,) = await tick(c, AT, ["demo_recall"])
    check(
        b.send_as == "merchant_on_behalf"
        and b.customer_id == "demo_client"
        and "5 Nov" in b.body
        and "6 Nov" in b.body,
        "Customer flow failed",
    )
    recall["payload"]["available_slots"].pop(0)
    await push(c, "trigger", recall, AT, 2)
    changed = await reply(c, b, AT, "1")
    check(
        changed.action == "send" and "6 Nov" in changed.body and "2)" in changed.body,
        "Slot update failed",
    )
    check((await reply(c, b, AT, "STOP", 2)).action == "end", "Customer opt-out failed")
    for key, personal in [("demo_next", False), ("demo_later", True)]:
        await push(c, "trigger", event(key, personal), AT)
    check(
        not await tick(c, "2026-11-01T10:05:00Z", ["demo_next", "demo_later"]),
        "STOP did not suppress new events",
    )
    await health(c, dict(category=1, merchant=1, customer=1, trigger=4))


async def verify(c, *, sleep=asyncio.sleep):
    first = await health(c, ZERO)
    meta = await metadata(c)
    # Explicit pre-submission run only. Never clear an already populated bot.
    await health(c, ZERO)
    try:
        await flow(c)
        await reset(c)
        # Reuse the identical IDs after teardown. STOP, tick and turn receipts must be gone.
        await flow(c)
    finally:
        await reset(c)
    print(
        "Both rehearsals passed. Checking for restarts and empty state in 60 seconds.", flush=True
    )
    await sleep(60)
    final = await health(c, ZERO)
    check(
        final.uptime_seconds >= first.uptime_seconds + 59 and await metadata(c) == meta,
        "Service restarted or metadata changed",
    )
    return dict(
        release=fingerprint(),
        checked_utc=datetime.now(UTC).isoformat(),
        empty=True,
        flows=2,
        delay_seconds=60,
        submitted=False,
    )


async def monitor(c):
    errors = 0
    prior = None
    while True:
        try:
            value = await health(c)
            if prior is not None and value.uptime_seconds < prior:
                print("WARNING: uptime dropped. Check for lost session state.", flush=True)
            prior = value.uptime_seconds
            print(
                datetime.now(UTC).isoformat(),
                "OK",
                prior,
                value.contexts_loaded.model_dump(),
                flush=True,
            )
            errors = 0
        except (ValueError, httpx.HTTPError) as exc:
            errors += 1
            print("Health failures in a row", errors, type(exc).__name__, flush=True)
        await asyncio.sleep(60)
