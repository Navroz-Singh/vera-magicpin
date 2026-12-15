"""Allowlisted substitutions. A missing, malformed or unreviewed value uses the local baseline."""

import re

from vera.content.variants import APPROVED


def line(key, lang, baseline, *, catalog=APPROVED):
    try:
        option = catalog.get((key, lang))
        if not isinstance(option, str) or not option.strip() or option != APPROVED.get((key, lang)):
            return baseline
        if re.findall(r"\d+", option) != re.findall(r"\d+", baseline) or option.count(
            "?"
        ) != baseline.count("?"):
            return baseline
        if re.search(r"https?://|www\.|[<>\n]", option):
            return baseline
        return option
    except (TypeError, AttributeError, KeyError):
        return baseline


def customer_ask(plan, ask):
    if plan.language in ("en", "hi", "hi-en"):
        return ask
    count = sum(e.unit == "instant" for e in plan.claims)
    if count:
        return line("slots" if count == 2 else "slot", plan.language, ask)
    if plan.intent == "customer_lapsed_soft":
        return line("help", plan.language, ask)
    return ask


def localized_reply(result, plan, request, kind, lang, notes):
    if result.action != "send":
        return result
    body = result.body

    def replace(value):
        return result.model_copy(update={"body": value})

    if kind == "language":
        return replace(line("language", lang, body))
    if lang == "en":
        return result
    if kind in ("concern", "uncertain"):
        return replace(line("concern", lang, body))
    if not plan and kind == "approve" and not notes.get("recovery_offer"):
        return replace(line("missing", lang, body))
    if not plan:
        return result
    if plan.intent in ("perf_dip", "perf_spike", "seasonal_perf_dip") and kind == "question":
        if "payment" in body:
            return replace(line("cost", lang, body))
        if "why" in body:
            return replace(line("cause", lang, body))
        if lang in ("hi", "hi-en") and "performance record" in body:
            e = next(e for e in plan.claims if e.unit == "fraction")
            from vera.render import percent

            n = percent(e.value.unpack())
            metric = e.path.split(".")[-1].removesuffix("_pct")
            days = e.window[:-1]
            up = e.value.unpack() > 0
            if lang == "hi":
                return replace(
                    f"आपके रिकॉर्ड में {days} दिनों में {metric} में {n} की {'बढ़त' if up else 'गिरावट'} दिखती है।"
                )
            return replace(
                f"Aapke record mein {days} din mein {metric} mein {n} {'growth' if up else 'drop'} dikha hai."
            )
    if kind == "approve" and plan.intent == "perf_dip" and lang in ("hi", "hi-en") and "1)" in body:
        metric = next(e for e in plan.claims if e.unit == "fraction")
        days = metric.window[:-1]
        key = metric.path.split(".")[-1].removesuffix("_pct")
        hints = {
            "calls": ("दिए गए नंबर पर कॉल करके देखें", "Listed number par call karke dekhein"),
            "directions": ("मैप पिन जाँचें", "Map pin check karein"),
            "views": ("लिस्टिंग की श्रेणी जाँचें", "Listing category check karein"),
            "ctr": ("फ़ोटो और शीर्षक देखें", "Photo aur title check karein"),
        }
        h, m = hints.get(key, ("संपर्क बटन जाँचें", "Contact button check karein"))
        if lang == "hi":
            return replace(
                f"1) Google Business Profile का सत्यापन जाँचें। 2) {h}। 3) खुलने का समय जाँचें। {days} दिन बाद {key} की फिर तुलना करें।"
            )
        return replace(
            f"1) Google Business Profile verification check karein. 2) {m}. 3) Opening hours verify karein. {days} din baad {key} compare karein."
        )
    if result.cta == "none" and (
        lang.endswith("-en") and lang != "hi-en" or not plan.candidate.recipient.customer_id
    ):
        return replace(line("ready", lang, "Here are the details.") + " " + body)
    return result
