"""Continue the exact saved promise. Never renumber original appointment choices."""

import re
from datetime import UTC

from vera.content import customer, merchant
from vera.contracts.domain import Eligible, Skip, TurnResult
from vera.policy import normalized
from vera.resolve import Resolver
from vera.resolve.facts import instant
from vera.strategies.common import Facts, unchanged
from vera.strategies.customer import slots
from vera.validate import safe


def choice(message, original, approved):
    value = normalized(message).removesuffix(" please")
    if approved and len(original) == 1:
        return 0
    for i, e in enumerate(original):
        if value in (
            str(i + 1),
            f"option {i + 1}",
            f"slot {i + 1}",
            ("first", "second")[i],
            ("first one", "second one")[i],
            ("first slot", "second slot")[i],
            ("pehla", "doosra")[i],
            normalized(customer.time_label(e)),
        ):
            return i
    return None


def slot_answer(plan, resolved, request, approved):
    original = customer.options(plan)
    field = "available_slots" if plan.intent == "recall_due" else "next_session_options"
    current = {instant(e.value.unpack()).astimezone(UTC) for e in slots(Facts(resolved), field)}
    available = {
        i: customer.time_label(e)
        for i, e in enumerate(original)
        if instant(e.value.unpack()).astimezone(UTC) in current
    }
    selected = choice(request.message, original, approved)

    def say(*args):
        return customer.phrase(plan, *args)

    if selected in available:
        label = available[selected]
        return say(
            f"You chose {label}. Please confirm with the team before visiting. No booking has been made.",
            f"Aapne {label} chuna hai. Visit se pehle team se confirm karein. Abhi booking nahi hui hai.",
            f"आपने {label} चुना है। आने से पहले टीम से पुष्टि करें। बुकिंग अभी नहीं हुई है।",
        ), "none"
    if not available:
        return say(
            "The earlier times are no longer available. Please check fresh times with the team.",
            "Pehle wale times ab available nahi hain. Team se naye timings check karein.",
            "पहले के समय अब उपलब्ध नहीं हैं। टीम से नया समय पूछें।",
        ), "none"
    lead = (
        say(
            "That time is no longer available. ",
            "Woh time ab available nahi hai. ",
            "वह समय अब उपलब्ध नहीं है। ",
        )
        if selected is not None
        else ""
    )
    listed = " · ".join(f"{i + 1}) {label}" for i, label in available.items())
    ask = (
        say("Which option would you prefer?", "Kaunsa option chahiye?", "कौन सा विकल्प चाहिए?")
        if len(available) > 1
        else say(
            "Would this work? Reply with its number.",
            "Yeh chalega? Iska number bhejein.",
            "क्या यह समय ठीक है? इसका नंबर भेजें।",
        )
    )
    return lead + listed + ". " + ask, "multi_choice_slot"


def follow_up(plan, request, snapshot, decision, category):
    def end():
        return TurnResult(
            action="end", rationale="The original proposal cannot be safely continued."
        )

    candidate = plan.candidate
    now = request.received_at
    ctx = Resolver().resolve(snapshot, candidate.trigger_id, now)
    if isinstance(ctx, Skip) or ctx.recipient != candidate.recipient:
        return end()
    tr = ctx.trigger.payload.unpack()
    if (tr["kind"] != plan.intent and plan.intent != "verified_update") or tr[
        "suppression_key"
    ] != candidate.suppression_key:
        return end()
    if now >= min(instant(tr["expires_at"]), candidate.expires_at) or not unchanged(plan, snapshot):
        return end()
    cta = "none"
    is_customer = ctx.customer is not None
    approved = (
        decision == "approve"
        or normalized(request.message) in ("confirm", "yes confirm", "ji haan")
        or request.message.strip() in ("हाँ", "हां")
    )
    from vera.strategies.base import lookup_strategy, registry

    strategy = lookup_strategy(registry(), tr)
    if not strategy:
        return end()
    refreshed = strategy.propose(Eligible(context=ctx, purpose=candidate.purpose))
    if isinstance(refreshed, Skip):
        return end()
    if any(
        e.unit == "offer"
        and not any(v.unit == "offer" and v.value == e.value for v in refreshed.evidence)
        for e in plan.claims
    ):
        return end()
    if is_customer:
        if customer.options(plan):
            body, cta = slot_answer(plan, ctx, request, approved)
        elif approved:
            body = customer.answer(plan)
        else:
            return end()
    elif plan.intent == "curious_ask_due":
        noun = normalized(request.message)
        if approved:
            body = merchant.copy(plan)[2]
        elif re.fullmatch(r"[a-z]{2,20}( [a-z]{2,20}){0,2}", noun) and not re.search(
            r"ignore|prompt|system|password|guarantee|https|instructions|money|payment", noun
        ):
            body = f"Draft for review — “Interested in {noun}? Message us to check details and availability.”"
        else:
            return end()
    elif approved:
        body = merchant.copy(plan)[2]
    else:
        return end()
    if not safe(body, category):
        return end()
    return TurnResult(
        action="send",
        body=body,
        cta=cta,
        rationale="Respond to the original request using current information.",
    )
