from copy import deepcopy

from tests.fixtures.loader import cases
from tests.p06.cases import CUSTOMER, MERCHANT, example
from tools.data.corpus import FIX, check, read
from tools.score import inspect, label

from .lab import reply, reset, seed, tick


def inventory(data, folder):
    times = read(FIX / "scenario_times.json")

    def base(key):
        t = data["triggers"][key]
        m = data["merchants"][t["merchant_id"]]
        r = dict(
            category=data["categories"][m["category_slug"]],
            merchant=m,
            customer=data["customers"].get(t["customer_id"]),
            trigger=t,
            now=times[key],
        )
        return (r, *label(int(key.split("_")[1]), t["kind"]))

    for pair in data["pairs"]:
        yield "pairs", pair["test_id"], *base(pair["trigger_id"])
    for key in sorted(data["triggers"]):
        yield "original", key[4:7], *base(key)
    for number in (*MERCHANT, *CUSTOMER):
        r = example(data, number)
        yield "positive", str(number), r, True, "Supported action"
        bad = deepcopy(r)
        if bad["customer"]:
            bad["customer"]["consent"]["scope"] = []
            cause = "Consent withdrawn"
        else:
            bad["trigger"]["payload"] = {}
            if number == 21:
                bad["merchant"]["identity"]["verified"] = True
            if number == 9:
                bad["merchant"]["subscription"]["status"] = "active"
            if number == 5:
                bad["merchant"]["subscription"]["status"] = "expired"
            cause = "Essential evidence missing or expired"
        yield "negative", str(number), bad, False, cause
    for r in cases("holdout", folder=folder, allow_holdout=True):
        i = int(r["base_trigger_id"].split("_")[1])
        yield "variants", str(i), r, *label(i, r["trigger"]["kind"], True)


async def evaluate(c, suite, key, r, expected, reason):
    t = r["trigger"]
    await seed(c, r)
    actions = await tick(c, r["now"], [t["id"]])
    check(len(actions) <= 1, "Duplicate action")
    row = dict(
        suite=suite,
        case=key,
        category=r["category"]["slug"],
        kind=t["kind"],
        audience=t["scope"],
        expected="send" if expected else "skip",
        actual="send" if actions else "skip",
        basis=reason,
    )
    if actions:
        a = actions[0]
        inspect(a, r)
        response = await reply(c, a, r["now"], "1" if a.cta == "multi_choice_slot" else "YES")
        check(response.action == "send", f"{key} approval was not delivered")
        check((await reply(c, a, r["now"], "STOP", 2)).action == "end", "STOP ignored")
        check(not await tick(c, r["now"], [t["id"]]), "Replay emitted twice")
    await reset(c)
    return row


def reserve(data, nonce):
    """Cross all five industries with both audiences using new synthetic identities."""
    import hashlib

    for index, number in enumerate((5, "appointment", 8, 7, 13, "soft", 16, 17, 21, 19)):
        row = example(data, number)
        t, m, c = row["trigger"], row["merchant"], row["customer"]
        token = hashlib.sha256(f"{nonce}-{index}".encode()).hexdigest()[:10]
        mid = "shop_" + token
        name = ["River Dental", "Terra Hair", "Cobalt Kitchen", "North Fitness", "Valley Pharmacy"][
            index // 2
        ]
        m.update(merchant_id=mid)
        m["identity"].update(
            name=name + " " + chr(65 + int(token[:2], 16) % 26), owner_first_name="Kiran"
        )
        t.update(id="event_" + token, suppression_key="topic_" + token, merchant_id=mid)
        if c:
            c.update(merchant_id=mid, customer_id="client_" + token)
            c["identity"]["name"] = "Dev"
            t["customer_id"] = c["customer_id"]
        if number == 5:
            t["payload"]["renewal_amount"] = 2700 + int(token[:3], 16)
        if number == "appointment":
            t["payload"]["appointment_iso"] = "2026-04-27T16:25:00+05:30"
        if number == 7:
            t["payload"]["wedding_date"] = c["preferences"]["wedding_date"] = "2026-11-19"
            t["expires_at"] = "2026-11-19T12:00:00Z"
            t["payload"].pop("days_to_wedding", None)
        if number in (13, 16):
            text = (
                "Can we plan an office thali menu?"
                if number == 13
                else "Please sketch a kids yoga camp"
            )
            last = next(x for x in reversed(m["conversation_history"]) if x["from"] == "merchant")
            t["payload"]["merchant_last_message"] = last["body"] = text
        yield "reserve", token, row, True, "New authorized identity and applicable facts"
        changed = deepcopy(row)
        if c:
            changed["customer"]["consent"]["revoked"] = True
        else:
            changed["merchant"]["opted_out"] = True
        yield "reserve", token + "-blocked", changed, False, "Consent revoked or contact stopped"
