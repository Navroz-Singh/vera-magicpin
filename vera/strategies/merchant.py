"""The 17 merchant extensions and a restricted fallback for verified local events."""

import re
from datetime import timedelta

from vera.resolve.facts import instant, items, local, number, obj

from .common import Strategy, day, positive, require, text

OPS = (
    "perf_spike",
    "seasonal_perf_dip",
    "review_theme_emerged",
    "milestone_reached",
    "gbp_unverified",
    "dormant_with_vera",
    "winback_eligible",
)
KNOW = (
    "research_digest",
    "regulation_change",
    "cde_opportunity",
    "supply_alert",
    "category_seasonal",
)
SALES = (
    "active_planning_intent",
    "competitor_opened",
    "curious_ask_due",
    "ipl_match_today",
    "festival_upcoming",
)
KINDS = OPS + KNOW + SALES
EXTERNAL = KNOW + ("competitor_opened", "ipl_match_today", "festival_upcoming")


def month_matches(raw, month):
    months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    parts = re.findall(r"jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec", str(raw).lower())
    if not parts:
        return False
    start, end = months.index(parts[0]), months.index(parts[-1])
    return (month - 1 - start) % 12 <= (end - start) % 12


def operational(f, k):
    p, m = f.p, f.m
    if k in ("perf_spike", "seasonal_perf_dip"):
        f.existing("fraction")
        if k == "perf_spike":
            if p.get("likely_driver"):
                f.label("likely_driver", 55)
        else:
            require(
                p.get("is_expected_seasonal") is True
                and month_matches(f.label("season_note"), f.today.month)
            )
            require(
                positive(f.use("merchant", "customer_aggregate.total_active_members", "members"))
            )
    elif k == "review_theme_emerged":
        reviews = items(m.get("review_themes"))
        candidates = [i for i, r in enumerate(reviews) if obj(r).get("theme") == p.get("theme")]
        require(len(candidates) == 1)
        i = candidates[0]
        key = f"review_themes.{i}."
        text(f.use("merchant", key + "theme"), 52)
        sentiment = f.use("merchant", key + "sentiment")
        require(
            sentiment in ("neg", "negative", "pos", "positive", "neutral")
            and p.get("sentiment", sentiment) == sentiment
        )
        n = f.use("merchant", key + "occurrences_30d", "reviews", "30d")
        require(positive(n) and p.get("occurrences_30d", n) == n)
    elif k == "milestone_reached":
        metric = f.label("metric")
        require(
            metric
            in (
                "review_count",
                "orders",
                "views",
                "calls",
                "bookings",
                "followers",
                "visits",
                "members",
            )
        )
        current = f.event("value_now", "count")
        goal = f.event("milestone_value", "count")
        require(positive(current) and positive(goal) and current >= goal * 0.9)
        require(
            obj(m.get("performance")).get(metric, current) == current
            and m.get(metric, current) == current
        )
    elif k == "gbp_unverified":
        require(
            f.use("merchant", "identity.verified", "boolean") is False
            and p.get("verified", False) is False
        )
    elif k in ("dormant_with_vera", "winback_eligible"):
        if k == "dormant_with_vera":
            days = f.event("days_since_last_merchant_message", "days")
            require(positive(days) and days >= 14)
            last = [
                instant(r["ts"])
                for r in items(m.get("conversation_history"))
                if obj(r).get("from") == "merchant" and r.get("engagement") != "auto_reply"
            ]
            if last:
                require(abs((f.at - max(last)).days - days) <= 1)
            else:
                require(f"dormant_with_vera_{days}d" in items(m.get("signals")))
        else:
            require(f.use("merchant", "subscription.status") == "expired")
            days = f.use("merchant", "subscription.days_since_expiry", "days")
            require(positive(days) and p.get("days_since_expiry", days) == days)
        pct = f.use("merchant", "performance.delta_7d.calls_pct", "fraction", "7d")
        require(number(pct) and -1 <= pct < 0)


def knowledge(f, k):
    p = f.p
    if k == "category_seasonal":
        season = f.label("season")
        require(str(f.today.year) in season)
        beats = items(f.ctx.category.payload.unpack().get("seasonal_beats"))
        matches = [
            i
            for i, b in enumerate(beats)
            if month_matches(obj(b).get("month_range"), f.today.month)
            and season.split("_")[0].lower() in str(obj(b).get("note")).lower()
        ]
        require(matches)
        note = f.use("category", f"seasonal_beats.{matches[0]}.note")
        for i, trend in enumerate(items(p.get("trends"))):
            match = re.fullmatch(r"([A-Za-z_]+)_demand_([+-]\d{1,3})", str(trend))
            if match and match[1].lower().replace("_", " ") in note.lower() and int(match[2]) > 0:
                f.event(f"trends.{i}", "category trend", season)
                return
        raise ValueError("No confirmed trend")
    item = f.existing("source item")
    require(
        item.get("kind")
        in {
            "research_digest": ("research", "study"),
            "regulation_change": ("compliance", "regulation"),
            "cde_opportunity": ("cde", "education"),
            "supply_alert": ("alert", "supply_alert"),
        }[k]
    )
    require(item.get("audience", "merchant") in ("merchant", "both", f.slug))
    require(item.get("category", f.slug) == f.slug)
    source = text(item["source"])
    title = text(item["title"], 170)
    if item.get("published_at"):
        require(instant(item["published_at"]) <= f.at)
    if k == "research_digest":
        text(item["summary"], 320)
        segment = item.get("patient_segment")
        if segment:
            require(f.slug == "dentists" and segment == "high_risk_adults")
            require(
                positive(f.use("merchant", "customer_aggregate.high_risk_adult_count", "people"))
            )
        # A future issue cannot be represented as published research.
        month = re.search(r"\b([A-Za-z]{3})[a-z]* (20\d\d)\b", source)
        if month and month[1].lower() in "jan feb mar apr may jun jul aug sep oct nov dec".split():
            ix = (
                "jan feb mar apr may jun jul aug sep oct nov dec".split().index(month[1].lower())
                + 1
            )
            require((int(month[2]), ix) <= (f.today.year, f.today.month))
    elif k == "regulation_change":
        deadline = day(f.event("deadline_iso", "date"))
        require(deadline >= f.today and item.get("deadline_iso", str(deadline)) == str(deadline))
        for raw in re.findall(r"20\d\d-\d\d-\d\d", source):
            require(day(raw) <= f.today)
        if "effective" in title.lower() and re.search(r"20\d\d-\d\d-\d\d", title):
            require(str(deadline) in title)
    elif k == "cde_opportunity":
        require(
            instant(item["date"]) > f.at
            and positive(item["credits"])
            and p.get("credits", item["credits"]) == item["credits"]
        )
        terms = text(item["actionable"], 150)
        require(
            "member" in terms.lower()
            and p.get("fee", "free_for_members") == "free_for_members"
            and "free for" in terms.lower()
        )
    elif k == "supply_alert":
        molecule = f.label("molecule", 52)
        require(f.slug == "pharmacies" and molecule.lower() in title.lower())
        batches = f.event("affected_batches", "batch IDs")
        require(
            isinstance(batches, list)
            and 0 < len(batches) <= 6
            and all(re.fullmatch(r"[A-Za-z0-9-]{2,32}", v) for v in batches)
        )
        for field in ("affected_batches", "batches"):
            if field in item:
                require(set(item[field]) == set(batches))


def commercial(f, k):
    p, m = f.p, f.m
    if k == "active_planning_intent":
        topic = f.label("intent_topic", 68)
        messages = [
            r for r in items(m.get("conversation_history")) if obj(r).get("from") == "merchant"
        ]
        require(messages)
        last = max(messages, key=lambda r: instant(r["ts"]))
        require(timedelta(0) <= f.at - instant(last["ts"]) <= timedelta(days=14))
        require(p.get("merchant_last_message") == last.get("body") and bool(last.get("body")))
        require(not re.search(r"\b(no|stop|decline|cancel|not interested)\b", last["body"], re.I))
        require(
            (
                topic == "corporate_bulk_thali_package"
                and f.slug == "restaurants"
                and any(
                    "thali" in str(obj(x).get("body")).lower()
                    for x in items(m["conversation_history"])
                )
            )
            or (
                topic == "kids_yoga_summer_camp"
                and f.slug == "gyms"
                and "kids yoga" in last["body"].lower()
            )
        )
        f.event("merchant_last_message", internal=True)
    elif k == "competitor_opened":
        name = f.label("competitor_name", 65)
        require(name.casefold() != m["identity"]["name"].casefold())
        dist = f.event("distance_km", "km")
        require(
            number(dist)
            and 0 < dist <= 10
            and 0 <= (f.today - day(f.event("opened_date", "date"))).days <= 60
        )
        text(f.use("merchant", "identity.locality"), 65)
        if p.get("their_offer"):
            f.label("their_offer", 80)
    elif k == "curious_ask_due":
        prompt = f.label("ask_template")
        require(
            prompt == "what_service_in_demand_this_week"
            or (f.slug == "gyms" and prompt == "what_class_in_demand_this_week")
        )
        if p.get("last_ask_at"):
            require(f.at - instant(p["last_ask_at"]) >= timedelta(days=7))
        text(f.use("merchant", "identity.locality"), 65)
    elif k == "ipl_match_today":
        when = local(instant(p["match_time_iso"]), m)
        require(when.date() == f.today and when > f.at and f.slug == "restaurants")
        f.event("match_time_iso", "match time", when.isoformat())
        f.label("match", 65)
        require(f.label("city").casefold() == f.use("merchant", "identity.city").casefold())
        for e in f.ctx.evidence:
            if e.unit == "offer":
                text(e.value.unpack(), 100)
                f.out.append(e)
                break
    elif k == "festival_upcoming":
        f.label("festival", 55)
        when = day(f.event("date", "date"))
        require(0 <= (when - f.today).days <= 200 and f.slug in items(p.get("category_relevance")))
    elif k == "verified_update":
        require(
            f.t["source"] == "internal"
            and p.get("verified") is True
            and p.get("merchant_id") == m["merchant_id"]
        )
        require(p.get("event_type") == "hours_changed" and p.get("action") == "review_hours")
        changed = instant(f.event("changed_at", "timestamp"))
        require(timedelta(0) <= f.at - changed <= timedelta(days=2))
        require(m.get("hours_updated_at") == p["changed_at"])
        f.use("merchant", "hours_updated_at", "timestamp")


def select(f, k):
    require(f.t["source"] == ("external" if k in EXTERNAL else "internal"))
    if f.p.get("city"):
        require(f.p["city"].casefold() == f.m["identity"]["city"].casefold())
    if f.p.get("locality"):
        require(f.p["locality"].casefold() == f.m["identity"]["locality"].casefold())
    if k in OPS:
        operational(f, k)
    elif k in KNOW:
        knowledge(f, k)
    else:
        commercial(f, k)


def strategies():
    return tuple(Strategy("merchant", k, k, select) for k in KINDS)


FALLBACK = Strategy("merchant", "verified_update", "verified_update", select)
