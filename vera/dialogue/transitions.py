"""Decisions, turn memory and response checks shared by all strategies."""

import hashlib
import re
from datetime import timedelta

from vera.contracts.domain import TurnResult
from vera.language import selected
from vera.language.wording import localized_reply
from vera.render import percent
from vera.resolve import lookup
from vera.resolve.facts import obj
from vera.store import State
from vera.validate import safe

from .intents import classify, unquoted, words
from .recovery import finish, recover, send


def digest(body):
    return hashlib.sha256(words(body).encode()).hexdigest()


def notes_for(state):
    return obj(state.thread.notes.unpack()) if state.thread else {}


def record(state, request, signal, result, conversation):
    old = notes_for(state)
    history = list(old.get("sent", []))
    if result.body:
        history.append(digest(result.body))
    notes = dict(
        old,
        decision=signal.kind,
        outcome=result.action,
        turn=request.turn_number,
        sent=history[-16:],
        redirected=old.get("redirected", False) or signal.kind == "offtopic",
        challenged=old.get("challenged", False) or signal.kind == "hostile",
    )
    if conversation.pending:
        notes["purpose"] = conversation.pending.candidate.purpose
    if not conversation.pending and result.body and "three-step listing check" in result.body:
        notes["recovery_offer"] = True
    if result.action == "send" and result.cta == "none":
        notes["delivered"] = True
        notes["recovery_offer"] = False
    return notes


def automatic(request, contact, signature):
    for e in reversed(contact.history):
        if e.genuine:
            break
        if e.automatic_signature and (
            e.automatic_signature == signature
            or abs(request.received_at - e.at) < timedelta(hours=24)
        ):
            return finish("Repeated automated response. End the loop.")
    return TurnResult(
        action="wait", wait_seconds=14400, rationale="Automatic greeting. Wait for a human message."
    )


def question(plan, request, merchant, snapshot, details):
    text = words(unquoted(request.message))
    if plan.intent == "renewal_due":
        if re.search(r"\b(cost|price|fee|amount|charge|how much|kitna|charges|कितना)\b", text):
            return send(
                details(plan, merchant, snapshot, request.received_at)
                + " Reply YES for the review steps."
            )
        if "auto" in text or "change" in text:
            return send(
                "This conversation cannot change your subscription or charge you. Reply YES to review the current terms."
            )
        return send(
            "The renewal review covers your current plan, remaining time and any listed amount. It does not place an order."
        )
    if plan.intent in ("perf_dip", "perf_spike", "seasonal_perf_dip"):
        e = next(e for e in plan.claims if e.unit == "fraction")
        name = e.path.split(".")[-1].removesuffix("_pct")
        current = obj(
            obj(merchant.payload.unpack().get("performance")).get("delta_" + e.window)
        ).get(name + "_pct")
        if type(current) not in (float, int) or current != e.value.unpack():
            return send(
                "The figures have changed since my message. The earlier comparison is no longer current. Reply YES for the practical steps."
            )
        if re.search(r"\b(cost|price|fee|charge|charges|kitna|paid|free|कितना)\b", text):
            return send(
                "Reading the steps here won’t start a campaign, renew a plan or authorize a payment."
            )
        if re.search(r"\b(why|cause|reason|kyun|verification|क्यों)\b", text):
            return send(
                "The numbers show a change, but they don’t tell us why. Profile verification is one thing to check, alongside the public contact details."
            )
        direction = "fell" if current < 0 else "rose"
        return send(
            f"Your performance record shows {name} {direction} {percent(current)} over {e.window[:-1]} days. That percentage refers to the change, not the total."
        )
    if re.search(r"\b(cost|price|charges|fee|pay|how much|amount)\b", text):
        return send(
            "I can’t confirm a final charge here. Please check the applicable terms with the business before paying."
        )
    if plan.candidate.recipient.customer_id:
        if plan.cta == "multi_choice_slot" and re.search(
            r"\b(?:when|times?|slots?|available|options?|timings?)\b", text
        ):
            # Recheck each proposed instant and preserve the original option numbers.
            from .followup import follow_up

            category = lookup(snapshot, "category", merchant.payload.unpack()["category_slug"])
            return follow_up(plan, request, snapshot, "question", category.payload.unpack())
        if plan.intent == "appointment_tomorrow" and re.search(
            r"\b(when|time|date|appointment)\b", text
        ):
            from vera.content.customer import time_label
            from vera.contracts.domain import Eligible, Skip
            from vera.resolve import Resolver
            from vera.strategies.base import registry

            fresh = Resolver().resolve(snapshot, plan.candidate.trigger_id, request.received_at)
            if isinstance(fresh, Skip) or fresh.recipient != plan.candidate.recipient:
                return finish("Booking cannot be verified.")
            tr = fresh.trigger.payload.unpack()
            if tr["kind"] != plan.intent or tr["suppression_key"] != plan.candidate.suppression_key:
                return finish("Booking changed.")
            check = (
                registry()
                .lookup("customer", plan.intent)
                .propose(Eligible(context=fresh, purpose=plan.candidate.purpose))
            )
            if isinstance(check, Skip):
                return finish("Booking cannot be verified.")
            booking = next(e for e in check.evidence if e.unit == "booking")
            before = next(e for e in plan.claims if e.unit == "booking")
            if booking.value != before.value:
                return send(
                    "The appointment time has changed. Please check directly with the business.",
                    keep=False,
                )
            return send(
                f"Your appointment is listed for {time_label(booking)}. Reply YES to confirm attendance or CANCEL to decline."
            )
        return send(
            "This is a reminder from the business. No booking or purchase has been made. You can reply STOP to end messages."
        )
    source = next((e.value.unpack() for e in plan.claims if e.unit == "source item"), None)
    if source and re.search(r"\b(source|where|who|verify)\b", text):
        return send(
            f"The earlier item was attributed to {source['source']}. Check the original before taking action."
        )
    return send(
        "I can prepare the suggested material here for your review. Nothing will be posted or sent to anyone else."
    )


def advance(request, conversation, snapshot, fulfill, details):
    signal = classify(request.message)
    kind = signal.kind
    if kind == "stop":
        return finish("Recipient opted out.")
    if conversation is None:
        return finish("Unverified identity.")
    state = State.of(snapshot)
    notes = notes_for(state)
    if kind == "automatic":
        return automatic(request, state.contact(conversation.recipient), signal.signature)
    if kind == "decline":
        return finish("This proposal was declined.")
    if kind == "later":
        return TurnResult(
            action="wait", wait_seconds=86400, rationale="Wait for the next inbound message."
        )
    if notes.get("delivered"):
        return finish("The requested action was already delivered.")
    merchant = lookup(snapshot, "merchant", conversation.recipient.merchant_id)
    if not merchant:
        return finish("Unknown merchant.")
    cat = lookup(snapshot, "category", merchant.payload.unpack()["category_slug"])
    if not cat:
        return finish("No verified category.")
    plan = conversation.pending
    target = conversation.recipient
    identity = lookup(snapshot, "customer", target.customer_id) if target.customer_id else merchant
    if not identity:
        return finish("Owner unavailable.")
    lang = selected(identity.payload.unpack(), state.contact(target), request.message)
    if plan:
        plan = plan.model_copy(update={"language": lang})
        conversation = conversation.model_copy(update={"pending": plan})
    if kind == "hostile":
        if notes.get("challenged"):
            return finish("End persistent abuse.")
        result = send(
            "I’m sorry this wasn’t useful. I’ll keep this to business support. Reply STOP if you want messages to end."
        )
    elif kind == "offtopic":
        if notes.get("redirected"):
            return finish("The request remains outside scope.")
        result = send(
            "I can’t handle that request. I can help with your business listing or customer messages."
            if not conversation.recipient.customer_id
            else "I can only help with the current reminder or appointment."
        )
    elif kind == "language":
        result = send("I’ll use that language where available. What would you like to know?")
    elif kind in ("concern", "uncertain"):
        result = send(
            "You’re in control. Nothing is booked, purchased or published here. I can explain the details before you decide."
        )
    elif not plan:
        result = recover(request, merchant.payload.unpack(), notes, kind)
    elif kind == "question":
        result = question(plan, request, merchant, snapshot, details)
    else:
        result = fulfill(request, conversation, snapshot, kind)
    if not result.body:
        return result
    styled = localized_reply(result, plan, request, kind, lang, notes)
    if safe(styled.body, cat.payload.unpack()):
        result = styled
    if not safe(result.body, cat.payload.unpack()):
        return finish("Unsafe response suppressed.")
    if digest(result.body) in notes.get("sent", []):
        return TurnResult(
            action="wait", wait_seconds=3600, rationale="Avoid repeating the same response."
        )
    return result
