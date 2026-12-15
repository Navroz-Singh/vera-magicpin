"""Only observed facts can be cited. Dates without a time use the business calendar."""

import re
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from vera.contracts.domain import Evidence, FrozenJSON

INDIA = timezone(timedelta(hours=5, minutes=30), "Asia/Kolkata")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def obj(v):
    return v if isinstance(v, dict) else {}


def items(v):
    return v if isinstance(v, list) else []


def number(v):
    return type(v) in (int, float) and abs(v) < 1e15 and isfinite(v)


def instant(v):
    if isinstance(v, str):
        v = datetime.fromisoformat(v)
    if not isinstance(v, datetime) or v.utcoffset() is None:
        raise ValueError("timestamp needs offset")
    return v


def local(at, merchant):
    name = merchant.get("timezone", obj(merchant.get("identity")).get("timezone", "Asia/Kolkata"))
    if name in ("Asia/Kolkata", "Asia/Calcutta", "IST"):
        return instant(at).astimezone(INDIA)
    try:
        return instant(at).astimezone(ZoneInfo(name))
    except (TypeError, ZoneInfoNotFoundError) as e:
        raise ValueError("unsupported timezone") from e


def reached(raw, at, *, end=False):
    if isinstance(raw, str) and len(raw) == 10:
        day = date.fromisoformat(raw)
        return at.date() > day if end else at.date() >= day
    return at >= instant(raw)


def in_window(data, at):
    return all(
        reached(data[k], at)
        for k in ("started", "starts_at", "valid_from", "start_date")
        if k in data
    ) and not any(
        reached(data[k], at, end=True)
        for k in ("ended", "valid_until", "expires_at", "end_date", "ends_at")
        if k in data
    )


def usable_offer(offer, at, audience):
    if not isinstance(offer, dict) or offer.get("status") != "active":
        return False
    if offer.get("audience", "both") not in (audience, "both", "all"):
        return False
    try:
        if not in_window(offer, at):
            return False
        title = offer.get("title")
        if not isinstance(title, str) or not title.strip():
            return False
        text = title.casefold()
        day = at.weekday()
        allowed = offer.get("valid_days", offer.get("days_of_week"))
        if allowed is not None and DAYS[day] not in [str(v)[:3].lower() for v in items(allowed)]:
            return False
        if "weekday" in text and day > 4 or "weekend" in text and day < 5:
            return False
        pattern = r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\s*(?:-|–|to)\s*(mon|tue|wed|thu|fri|sat|sun)[a-z]*\b"
        ranges = re.findall(pattern, text)
        if not ranges:
            named = re.findall(
                r"\b(mon|tue|wed|thu|fri|sat|sun)(?:day|sday|nesday|rsday|urday|s)?\b", text
            )
            if named and DAYS[day] not in named:
                return False
        for start, end in ranges:
            if (day - DAYS.index(start)) % 7 > (DAYS.index(end) - DAYS.index(start)) % 7:
                return False
        return True
    except (TypeError, ValueError, OverflowError):
        return False


def value_at(data, path):
    for part in path.split("."):
        data = data[int(part)] if isinstance(data, list) else data[part]
    return data


def cite(record, path, unit="text", window="current snapshot", audience="merchant"):
    value = value_at(record.payload.unpack(), path)
    return Evidence(
        source=record.stamp,
        path=path,
        value=FrozenJSON.pack(value),
        unit=unit,
        window=window,
        allowed_use=audience,
    )


def metric(record, kind, payload):
    window = payload.get("window", "7d")
    if not isinstance(window, str) or not re.fullmatch(r"[1-9][0-9]{0,2}d", window):
        return None
    perf = obj(record.payload.unpack().get("performance"))
    raw = obj(perf.get("delta_" + window))
    changes = {}
    for name in (
        "calls",
        "leads",
        "directions",
        "views",
        "ctr",
        "bookings",
        "orders",
        "impressions",
    ):
        val = raw.get(name + "_pct")
        if number(val) and val >= -1 and (val > 0 if kind == "perf_spike" else val < 0):
            changes[name] = val
    name = payload.get("metric")
    if name is None and payload.get("placeholder") is True and changes:
        name = max(changes, key=lambda k: abs(changes[k]))
    if not isinstance(name, str) or name not in changes:
        return None
    if "delta_pct" in payload:
        old = payload["delta_pct"]
        if not number(old) or old * changes[name] <= 0:
            return None
    return cite(record, f"performance.delta_{window}.{name}_pct", "fraction", window)


def renewal(merchant, trigger, payload, at):
    sub = obj(merchant.payload.unpack().get("subscription"))
    plan = sub.get("plan")
    days = sub.get("days_remaining")
    if (
        sub.get("status") != "active"
        or not isinstance(plan, str)
        or not plan.strip()
        or type(days) is not int
        or not 0 <= days <= 30
        or payload.get("plan", plan) != plan
    ):
        return []
    if "days_remaining" in payload and (
        type(payload["days_remaining"]) is not int or days != payload["days_remaining"]
    ):
        return []
    if at:
        for source in (sub, payload):
            for key in ("expires_at", "due_date", "renewal_date"):
                if key not in source:
                    continue
                raw = source[key]
                if reached(raw, at, end=True):
                    return []
                day = (
                    date.fromisoformat(raw)
                    if len(raw) == 10
                    else instant(raw).astimezone(at.tzinfo).date()
                )
                if (day - at.date()).days != days:
                    return []
    out = [
        cite(merchant, "subscription.plan"),
        cite(merchant, "subscription.days_remaining", "days", "until renewal"),
    ]
    price = sub.get("renewal_amount", payload.get("renewal_amount"))
    if (
        number(price)
        and number(payload.get("renewal_amount", price))
        and price > 0
        and price == round(price, 2)
        and payload.get("renewal_amount", price) == price
        and all(o.get("currency", "INR") == "INR" for o in (sub, payload))
    ):
        out.append(
            cite(merchant, "subscription.renewal_amount", "INR", "renewal")
            if "renewal_amount" in sub
            else cite(trigger, "payload.renewal_amount", "INR", "renewal")
        )
    return out


def digest(category, trigger, payload):
    ids = {payload[k] for k in ("top_item_id", "digest_item_id", "alert_id") if payload.get(k)}
    inline = payload.get("top_item", payload.get("digest_item"))
    if isinstance(inline, dict) and inline.get("id"):
        ids.add(inline["id"])
    if len(ids) > 1:
        raise ValueError("digest conflict")
    if ids:
        matches = [
            (i, v)
            for i, v in enumerate(items(category.payload.unpack().get("digest")))
            if obj(v).get("id") in ids
        ]
        if len(matches) > 1:
            raise ValueError("ambiguous digest")
        if matches:
            i, data = matches[0]
            if inline is not None and any(
                k in data and data[k] != v for k, v in obj(inline).items()
            ):
                raise ValueError("conflicting digest")
            return cite(category, f"digest.{i}", "source item", "published digest")
    if (
        isinstance(inline, dict)
        and inline.get("source")
        and inline.get("title")
        and (not ids or inline.get("id") in ids)
    ):
        return cite(
            trigger,
            "payload." + ("top_item" if "top_item" in payload else "digest_item"),
            "source item",
            "inline",
        )
    if ids or inline is not None:
        raise ValueError("unknown digest")
    return None
