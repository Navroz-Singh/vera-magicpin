"""Merchant copy uses only the selected claims. External content is attributed."""

from datetime import datetime
from decimal import Decimal


def action(slug):
    return {
        "dentists": "check the appointment contact details",
        "salons": "review the service menu and photos",
        "restaurants": "review the menu and delivery hours",
        "gyms": "check the trial enquiry process",
        "pharmacies": "verify the pharmacy hours and contact number",
    }.get(slug, "review your listing details")


def interest(slug):
    return {
        "dentists": "appointment type",
        "salons": "salon service",
        "restaurants": "dish",
        "gyms": "class",
        "pharmacies": "counter service",
    }.get(slug, "service")


def copy(plan):
    k = plan.intent
    data = {e.path: e.value.unpack() for e in plan.claims}

    def event(name):
        return data["payload." + name]

    def unit(name):
        return next(e for e in plan.claims if e.unit == name)

    slug = data["slug"]
    if k in ("perf_spike", "seasonal_perf_dip", "dormant_with_vera", "winback_eligible"):
        e = unit("fraction")
        metric = e.path.split(".")[-1].removesuffix("_pct").replace("ctr", "click-through rate")
        pct = format((abs(Decimal(str(e.value.unpack()))) * 100).normalize(), "f")
        trend = f"{metric.capitalize()} {'rose' if k == 'perf_spike' else 'fell'} {pct}% over {e.window[:-1]} days."
        if k == "perf_spike":
            hint = data.get("payload.likely_driver", "").replace("_", " ")
            line = f" The {hint} may have helped." if hint else ""
            return (
                trend + line,
                "Want a way to test whether the lift holds?",
                f"Keep the timing and audience steady. Repeat one post, then compare {metric} over the same {e.window[:-1]}-day window before scaling.",
            )
        if k == "seasonal_perf_dip":
            n = data["customer_aggregate.total_active_members"]
            return (
                trend + f" You still have {n} active members to support.",
                "Want a check-in draft for opted-in members?",
                "Draft for review — “How is your routine going this week? Reply with a time that works and we can discuss your next visit.”",
            )
        if k == "winback_eligible":
            line = f"Your plan expired {data['subscription.days_since_expiry']} days ago. "
        else:
            line = "A quick update on your listing. "
        return (
            line + trend,
            "Want a quick check you can run on the listing?",
            f"First, {action(slug)}. Test the call button and compare calls after seven days. This change alone cannot establish a cause.",
        )
    if k == "review_theme_emerged":
        theme = next(v for path, v in data.items() if path.endswith(".theme")).replace("_", " ")
        sentiment = next(v for path, v in data.items() if path.endswith(".sentiment"))
        count = unit("reviews").value.unpack()
        tone = {"neg": "negative", "pos": "positive"}.get(sentiment, sentiment)
        topic = {"delivery late": "late delivery", "wait time": "waiting time"}.get(theme, theme)
        answer = {
            "negative": f"Sorry to hear about the {topic}. Please share the visit or order reference privately so our team can look into it.",
            "positive": f"Thank you for highlighting {topic}. We appreciate you taking the time to tell us.",
            "neutral": f"Thank you for the feedback about {topic}. We’ll share it with the team.",
        }[tone]
        return (
            f"{count} {tone} mentions of {topic} in 30 days.",
            "Want a reply you can adapt to the review?",
            f"Suggested reply — “{answer}”",
        )
    if k == "milestone_reached":
        n, goal = event("value_now"), event("milestone_value")
        label = event("metric").replace("review_count", "reviews")
        status = (
            f"{goal - n} short of {goal}"
            if n < goal
            else f"past the {goal} mark"
            if n > goal
            else "target reached"
        )
        return (
            f"{n} {label}, {status}.",
            "Want a thank-you note that invites honest feedback?",
            "Draft — “Thanks for visiting us. What went well, and what could we improve? We welcome honest feedback.”",
        )
    if k == "gbp_unverified":
        return (
            "Your Google Business Profile is marked unverified.",
            "Want the steps to check which verification method Google offers?",
            "Open the business profile with the owner account. Check the name and address, select Get verified and follow the method Google offers. Check the status again after review.",
        )
    if k in ("research_digest", "regulation_change", "cde_opportunity", "supply_alert"):
        item = unit("source item").value.unpack()
        source = item["source"]
        title = item["title"]
        if k == "research_digest":
            segment = data.get("customer_aggregate.high_risk_adult_count")
            note = f" Your records flag {segment} adults in that risk group." if segment else ""
            return (
                f"{source} reports “{title}”.{note}",
                "Want the findings and their limits in plain language?",
                f"From {source} — {item['summary']} Review applicability with the original study before changing practice.",
            )
        if k == "regulation_change":
            deadline = event("deadline_iso")
            when = "" if deadline in title else " Deadline " + deadline + "."
            return (
                f"{source} — {title}.{when}",
                "Want a checklist to see if this applies to your equipment?",
                f"Check the original notice from {source}. Identify which equipment and procedures it covers, confirm the deadline with the responsible professional and record any required changes.",
            )
        if k == "cde_opportunity":
            when = datetime.fromisoformat(item["date"]).strftime("%d %b, %H:%M %z")
            return (
                f"{title} on {when}. {item['credits']} credits. {item['actionable']} ({source}).",
                "Want the checks to make before registering?",
                f"Check the event on the {source}. Verify your membership, applicable fee and credit eligibility before registering. Save the attendance certificate.",
            )
        batches = ", ".join(event("affected_batches"))
        return (
            f"{source} lists a recall for specific {event('molecule')} batches. Check {batches} against the original alert.",
            "Want a batch verification checklist?",
            f"Compare the product, manufacturer and batch IDs with the original {source} and stock records. Resolve discrepancies with the pharmacist before inferring any customer impact.",
        )
    if k == "category_seasonal":
        name = (
            next(v for p, v in data.items() if p.startswith("payload.trends."))
            .split("_demand_")[0]
            .replace("_", " ")
        )
        return (
            f"Demand for {name} is rising across the category for {event('season').replace('_', ' ')}.",
            "Want a checklist to compare that trend with your own stock?",
            f"Check recent {name} sales at your own store, current quantities and expiry dates before deciding whether to reorder.",
        )
    if k == "active_planning_intent":
        if event("intent_topic") == "kids_yoga_summer_camp":
            sample = "Planning a kids’ yoga summer group. Parents, share the age band and preferred time to help shape the schedule."
            step = "Group replies by age and preferred time. Confirm instructor coverage, safeguarding arrangements, capacity and pricing before opening enrolment."
        else:
            sample = "Planning office thali lunches. Share your headcount, location and preferred lunch time for a proposed menu and quote."
            step = "Confirm delivery radius, kitchen capacity and minimum headcount. Price one sample menu including packing and delivery before sharing a quote."
        return (
            f"Draft for review — “{sample}”",
            "Want a checklist for turning this draft into a proposal?",
            step,
        )
    if k == "competitor_opened":
        price = data.get("payload.their_offer")
        extra = f" Their listed offer is {price}." if price else ""
        return (
            f"{event('competitor_name')} opened {event('distance_km')} km from your {data['identity.locality']} location.{extra}",
            "Want a way to stand out without matching their price?"
            if price
            else "Want a way to highlight what makes your business different?",
            f"First, {action(slug)}. Add a current photo and track enquiries over the next week before changing prices.",
        )
    if k == "curious_ask_due":
        noun = interest(slug)
        return (
            f"A quick question for your {data['identity.locality']} team.",
            f"Which {noun} are people asking about most this week?",
            f"Draft idea — “Curious about our most requested {noun}? Message us with what you need and we’ll share the details.”",
        )
    if k == "ipl_match_today":
        when = datetime.fromisoformat(unit("match time").window).strftime("%H:%M")
        offer = next((e.value.unpack() for e in plan.claims if e.unit == "offer"), None)
        detail = f" Current offer — {offer}." if offer else ""
        return (
            f"{event('match')} starts at {when} in {event('city')}.{detail}",
            "Want a delivery reminder to share before the match?",
            f"Draft — “Watching {event('match')}? Message us before the match for the menu and today’s delivery estimate.”",
        )
    if k == "festival_upcoming":
        fest = event("festival")
        return (
            f"{fest} is on your calendar for {event('date')}. First, {action(slug)}.",
            "Want a short prep note for your team?",
            f"Before announcing {fest} plans, confirm opening hours, staff cover and any applicable terms. Publish only confirmed details.",
        )
    if k == "verified_update":
        return (
            "Your opening hours were updated.",
            "Want a quick consistency check?",
            "Compare the listing, storefront sign and customer messages. Correct any conflicting hours before sharing the update.",
        )
    raise ValueError("Unsupported copy")
