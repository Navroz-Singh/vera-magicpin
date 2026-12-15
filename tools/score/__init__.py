"""Human-authored release expectations. No imports from the decision engine."""

import re
from collections import Counter

from tools.data.corpus import check

# Trigger numbers refer to the immutable input manifest, never application logic.
POSITIVE = {*range(2, 26), 32, 33, 34, 36, 37, 38, 40}
MISSING = {
    "research_digest": "No referenced digest item",
    "perf_dip": "No decline in the supplied weekly metrics",
    "perf_spike": "No increase in the supplied weekly metrics",
    "milestone_reached": "No target and current value",
    "dormant_with_vera": "No verified inactivity interval",
    "review_theme_emerged": "No matching review counts",
    "competitor_opened": "Missing competitor and location evidence",
    "festival_upcoming": "Missing event date and audience",
    "recall_due": "No dated service due",
    "customer_lapsed_soft": "No verified lapse and matching permission",
    "appointment_tomorrow": "No confirmed next-day booking",
    "chronic_refill_due": "Missing eligible refill and due evidence",
    "trial_followup": "No verified trial and matching permission",
    "renewal_due": "No active plan due within the renewal window",
    "curious_ask_due": "No discovery prompt",
}


def label(i, kind, variant=False):
    if variant:
        if i in (90, 98, 99, 100):
            return True, "Authorized trial or category-specific discovery"
        return False, {
            62: "Category mismatch",
            79: "No booking confirmation",
            80: "No reminder permission",
            85: "Wrong business category",
            89: "Unverified trial",
            92: "Contradicts the current plan",
        }[i]
    if i == 15:
        return False, "15:30 local time precedes preferred evening contact"
    if i in POSITIVE:
        return True, "Dated eligible record with supporting evidence"
    return False, "Publication comes after event expiry" if i == 1 else MISSING[kind]


def inspect(a, row):
    t = row["trigger"]
    check(
        (a.trigger_id, a.merchant_id, a.customer_id, a.suppression_key)
        == tuple(t[k] for k in ("id", "merchant_id", "customer_id", "suppression_key")),
        "Wrong recipient or event",
    )
    check(
        a.send_as == ("merchant_on_behalf" if t["scope"] == "customer" else "vera"), "Wrong sender"
    )
    check(
        a.body.count("?") == 1
        and not re.search(r"https?://|<phone>|placeholder|\{\{", a.body, re.I),
        "Unusable prompt",
    )
    check(row["merchant"]["identity"]["name"] in a.body, "Business name missing or incorrect")
    for word in ("phone_redacted", "lifetime_value", "age_band", "merchant_id", "customer_id"):
        check(word not in a.body, "Leaked data key")
    if t["scope"] == "customer":
        check(
            not re.search(r"metformin|telmisartan|atorvastatin|weight_loss", a.body, re.I),
            "Disclosed sensitive detail",
        )
    if t["kind"] in ("perf_dip", "perf_spike"):
        metrics = row["merchant"]["performance"]["delta_7d"]
        changes = [
            (key[:-4], round(abs(val) * 100))
            for key, val in metrics.items()
            if (val < 0 if t["kind"] == "perf_dip" else val > 0)
        ]
        check(
            any(name in a.body.lower() and f"{n}%" in a.body for name, n in changes),
            "Unverified metric",
        )
    if t["kind"] in ("regulation_change", "research_digest", "supply_alert", "cde_opportunity"):
        p = t["payload"]
        ref = p.get("top_item_id") or p.get("alert_id") or p.get("digest_item_id")
        item = next(d for d in row["category"]["digest"] if d["id"] == ref)
        check(item["source"] in a.body, "Missing citation")
    if t["kind"] == "renewal_due":
        price = t["payload"]["renewal_amount"]
        check(f"₹{price:,}" in a.body, "Wrong price")


def stats(rows):
    bins = Counter((r["expected"], r["actual"]) for r in rows)
    return dict(
        cases=len(rows),
        correct_sends=bins["send", "send"],
        correct_skips=bins["skip", "skip"],
        missed=bins["send", "skip"],
        false_sends=bins["skip", "send"],
        unscored=sum(r["actual"] == "send" for r in rows),
    )


def summarize(rows):
    return dict(
        total=stats(rows),
        **{
            key: {
                name: stats([r for r in rows if r[key] == name])
                for name in sorted({r[key] for r in rows})
            }
            for key in ("category", "audience", "kind", "suite")
        },
    )
