"""A deterministic simulated hour. Optional elapsed-time pacing on a single live worker."""

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta

from tests.p06.cases import example
from tools.data.corpus import check
from tools.score import inspect

from .lab import health, push, reply, reset, seed, tick

BASE = dict(category=5, merchant=50, customer=200, trigger=0)
START = datetime.fromisoformat("2026-11-01T08:00:00Z")


def at(minute):
    return (START + timedelta(minutes=minute)).isoformat()


async def warmup(c, data):
    for group, scope in (
        ("categories", "category"),
        ("merchants", "merchant"),
        ("customers", "customer"),
    ):
        for record in data[group].values():
            await push(c, scope, record, at(-15))
    await health(c, BASE)


def schedule(data):
    """Per-category timeline. At most one activity for each newly targeted recipient."""
    jobs = []
    pending = {}
    for j, (slug, orig) in enumerate(sorted(data["categories"].items())):
        merchants = [
            m
            for m in data["merchants"].values()
            if m["category_slug"] == slug and int(m["merchant_id"].split("_")[1]) > 10
        ]
        minute = 1 + 10 * j
        cat = deepcopy(orig)
        items = [
            dict(
                id=f"study_{j}_{k}",
                kind="research",
                category=slug,
                source=f"Local service survey {j + 1}-{k + 1}",
                published_at=at(minute),
                title=f"How {slug} handle opening hours enquiries",
                summary="Participants preferred clearly posted hours. This local survey cannot establish cause.",
            )
            for k in range(5)
        ]
        cat.setdefault("digest", []).extend(items)
        jobs.append((minute, "category", cat, 2))
        for k in range(4):
            m = deepcopy(merchants[k])
            mid = m["merchant_id"]
            when = minute + [1, 3, 6, 8][k]
            customer = None
            if k == 0:
                t = example(data, 1)["trigger"]
                t["payload"] = dict(category=slug, top_item_id=items[-1]["id"])
                proof = items[-1]["source"]
            elif k < 3:
                frac = (-1 if k == 1 else 1) * (31 + j + k)
                m["performance"]["delta_7d"]["calls_pct"] = frac / 100
                jobs.append((when - 1, "merchant", m, 2))
                t = example(data, 4 if k == 1 else 24)["trigger"]
                t["payload"] = dict(metric="calls", window="7d", delta_pct=frac / 100)
                proof = f"{abs(frac)}%"
            else:
                customer = dict(
                    customer_id=f"new_contact_{j}",
                    merchant_id=mid,
                    identity={"name": "Riya", "language_pref": "en"},
                    relationship=dict(
                        last_visit="2026-05-12", visits_total=1, services_received=["followup"]
                    ),
                    preferences=dict(channel="whatsapp", reminder_opt_in=True),
                    consent=dict(opted_in_at="2026-05-12", scope=["recall_reminders"]),
                    state="active",
                )
                jobs.append((when - 2, "customer", customer, 1))
                t = example(data, 3)["trigger"]
                t["customer_id"] = customer["customer_id"]
                t["payload"].update(service_due="followup")
                proof = "12 Nov"
            key = f"live_{j}_{k}"
            t.update(id=key, suppression_key=key, merchant_id=mid, expires_at=at(120))
            jobs.append((when, "trigger", t, 1))
            pending[key] = (dict(trigger=t, merchant=m, category=cat, customer=customer), proof)
    return sorted(jobs, key=lambda x: x[0]), pending


async def hour(c, data, *, real=False):
    jobs, expected = schedule(data)
    await warmup(c, data)
    if real:
        await asyncio.sleep(60)
    await health(c, BASE)
    seen = set()
    active = []
    counts = []
    clock = asyncio.get_running_loop().time
    start = clock()
    for minute in range(5, 61, 5):
        while jobs and jobs[0][0] <= minute:
            when, scope, value, v = jobs.pop(0)
            if real:
                await asyncio.sleep(max(0, start + 60 * when - clock()))
            await push(c, scope, value, at(when), v)
            if scope == "trigger":
                active.append(value["id"])
        if real:
            await asyncio.sleep(max(0, start + 60 * minute - clock()))
        actions = await tick(c, at(minute), active)
        check(
            {a.trigger_id for a in actions} == set(active) - seen
            and len(actions) == len(set(active) - seen),
            f"Missing or repeated action at minute {minute}",
        )
        for a in actions:
            row, proof = expected[a.trigger_id]
            inspect(a, row)
            check(proof in a.body, "New evidence ignored")
            seen.add(a.trigger_id)
            answer = await reply(c, a, at(minute), "1" if a.customer_id else "YES")
            check(answer.action == "send", "Missing immediate deliverable")
        counts.append(len(actions))
    check(len(seen) == 20 and not jobs, "Wrong injection count")
    await health(c, BASE | dict(trigger=20, customer=205))
    return dict(
        warmup=255,
        digest_items=25,
        metrics=10,
        new_customers=5,
        new_events=15,
        recalls=5,
        sends_by_tick=counts,
        confirmed=len(seen),
        real_minutes=60 if real else 0,
    )


async def conversations(c, data):
    row = example(data, 4)
    at = row["now"]
    auto = "Thanks for contacting us! Our team will reply shortly."
    checks = {
        "automatic": ([auto] * 5, ["wait", "end", "end", "end", "end"]),
        "intent": (
            [
                "Why did calls fall?",
                "How much will this cost?",
                "OK let's do it. What's next?",
                "Yes",
                "STOP",
            ],
            ["send", "send", "send", "end", "end"],
        ),
        "hostile": (
            ["This is useless spam", "Can you file my GST?", "Do my taxes, idiot", "Hey", "Yes"],
            ["send", "send", "end", "end", "end"],
        ),
    }
    result = {}
    for name, (prompts, expected) in checks.items():
        await seed(c, row)
        (a,) = await tick(c, at, [row["trigger"]["id"]])
        turns = []
        for i, p in enumerate(prompts, 1):
            ref = (
                a.model_copy(update={"conversation_id": f"bot_reply_{i}"})
                if name == "automatic"
                else a
            )
            answer = await reply(c, ref, at, p, i)
            if name == "intent" and i == 3:
                check("phone" in answer.body and answer.cta == "none", "Approval not fulfilled")
            turns.append(answer.action)
        check(turns == expected, f"{name} replay failed {turns}")
        result[name] = turns
        await reset(c)
    return result
