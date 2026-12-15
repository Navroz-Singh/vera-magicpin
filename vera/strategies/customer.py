"""Purpose-bound customer events. Clinical and private fields never become public claims."""

from datetime import UTC, timedelta

from vera.policy import PURPOSES as MAPPED
from vera.resolve.facts import instant, items, local, obj

from .common import Strategy, day, positive, require

PURPOSES = {**MAPPED, "trial_followup": "program_updates"}


def purpose_for(strategy, resolved):
    if strategy.scope != "customer" or strategy.kind != "trial_followup":
        return strategy.purpose
    c = resolved.customer.payload.unpack()
    if obj(c.get("preferences")).get("channel") == "whatsapp_via_parent":
        return "kids_program_updates"
    scopes = items(obj(c.get("consent")).get("scope"))
    return "trial_followup" if "trial_followup" in scopes else "program_updates"


def preference(when, pref):
    tests = []
    if "weekday" in pref:
        tests.append(when.weekday() < 5)
    if "weekend" in pref:
        tests.append(when.weekday() >= 5)
    for i, name in enumerate(
        ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    ):
        if name in pref:
            tests.append(when.weekday() == i)
    for name, start, end in (
        ("morning", 5, 12),
        ("afternoon", 12, 17),
        ("evening", 17, 22),
        ("after_3pm", 15, 24),
        ("night", 19, 24),
    ):
        if name in pref:
            tests.append(start <= when.hour < end)
    return (-sum(tests), when.astimezone(UTC))


def slots(f, field):
    pref = str(obj(f.c.get("preferences")).get("preferred_slots", "")).lower()
    by_time = {}
    for e in f.ctx.evidence:
        if e.unit != "instant" or not e.path.startswith("payload." + field + "."):
            continue
        when = local(instant(e.value.unpack()), f.m)
        item = f.p[field][int(e.path.split(".")[2])]
        if item.get("status", "available") not in ("available", "open"):
            continue
        if "merchant_id" in item and item["merchant_id"] != f.ctx.recipient.merchant_id:
            continue
        if "customer_id" in item and item["customer_id"] != f.ctx.recipient.customer_id:
            continue
        if when <= f.at:
            continue
        by_time[when.astimezone(UTC)] = (when, e)
    return [e for when, e in sorted(by_time.values(), key=lambda row: preference(row[0], pref))]


def select(f, k):
    require(f.t["source"] == "internal")
    p, c = f.p, f.c
    rel = obj(c.get("relationship"))
    prefs = obj(c.get("preferences"))
    f.existing("delivery route")
    channel = prefs.get("channel")
    if channel == "whatsapp_via_parent":
        require(k == "trial_followup")
    if channel == "whatsapp_via_son":
        require(k == "chronic_refill_due")
    if k == "appointment_tomorrow":
        confirmed = obj(c.get("appointment") or rel.get("appointment"))
        event = obj(p.get("appointment"))
        raw = p.get("appointment_iso", event.get("iso", confirmed.get("iso")))
        status = p.get("status", event.get("status", confirmed.get("status")))
        require(status in ("confirmed", "booked"))
        for record in (event, confirmed):
            require(record.get("status", status) in ("confirmed", "booked"))
            require(
                record.get("merchant_id", f.ctx.recipient.merchant_id)
                == f.ctx.recipient.merchant_id
            )
            require(
                record.get("customer_id", f.ctx.recipient.customer_id)
                == f.ctx.recipient.customer_id
            )
            require(instant(record.get("iso", raw)) == instant(raw))
        when = local(instant(raw), f.m)
        require(when.date() == f.today + timedelta(days=1))
        if "appointment_iso" in p:
            f.event("appointment_iso", "booking", when.isoformat())
        elif "iso" in event:
            f.event("appointment.iso", "booking", when.isoformat())
        else:
            f.use(
                "customer",
                "appointment.iso" if "appointment" in c else "relationship.appointment.iso",
                "booking",
                when.isoformat(),
            )
        return
    require(positive(rel.get("visits_total")) and day(rel["last_visit"]) <= f.today)
    services = items(rel.get("services_received"))
    if k == "recall_due":
        due = day(f.event("due_date", "date"))
        last = day(p["last_service_date"])
        require(last <= day(rel["last_visit"]) and last < due and -30 <= (due - f.today).days <= 30)
        service = f.label("service_due", 55)
        require(
            any(
                isinstance(s, str) and len(s) > 2 and (service == s or service.endswith("_" + s))
                for s in services
            )
        )
        require(all(part.isalnum() for part in service.split("_")))
        f.out.extend(slots(f, "available_slots")[:2])
    elif k == "chronic_refill_due":
        require(f.slug == "pharmacies")
        when = local(instant(p["stock_runs_out_iso"]), f.m)
        require(f.at < when <= f.at + timedelta(days=7) and day(p["last_refill"]) <= f.today)
        require(
            any(str(s).startswith("chronic_rx_") for s in services)
            or positive(rel.get("refill_count"))
        )
        f.event("stock_runs_out_iso", "reminder date", when.isoformat())
    elif k == "wedding_package_followup":
        require(
            f.slug == "salons"
            and "bridal_trial" in services
            and p["wedding_date"] == prefs.get("wedding_date")
        )
        when = day(f.event("wedding_date", "date"))
        require(day(p["trial_completed"]) == day(rel["last_visit"]) and f.today < when)
    elif k == "trial_followup":
        require(any("trial" in str(s).lower() for s in services))
        if any("kids" in str(s).lower() for s in services):
            require(channel == "whatsapp_via_parent")
        when = day(f.event("trial_date", "date"))
        require(when == day(rel["last_visit"]) and 0 <= (f.today - when).days <= 30)
        f.out.extend(slots(f, "next_session_options")[:2])
    else:
        require(c.get("state") == k.removeprefix("customer_"))
        last = day(f.use("customer", "relationship.last_visit", "date"))
        age = (f.today - last).days
        require(age >= 1 and p.get("days_since_last_visit", age) == age)
        if "evening" in str(prefs.get("preferred_slots", "")):
            f.use("customer", "preferences.preferred_slots", internal=True)
            require(17 <= f.at.hour < 22)
        if "weekday" in str(prefs.get("preferred_slots", "")) and prefs.get(
            "contact_weekdays_only"
        ):
            require(f.today.weekday() < 5)


def strategies():
    return tuple(Strategy("customer", kind, purpose, select) for kind, purpose in PURPOSES.items())
