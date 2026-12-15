"""Delivery of existing proposals, routed by the shared transition policy."""

from vera.contracts.domain import TurnResult
from vera.policy import normalized
from vera.render import amount, rupees, values
from vera.resolve import lookup
from vera.resolve.facts import instant, local, renewal
from vera.validate import safe

from .transitions import advance


def finish(why):
    return TurnResult(action="end", rationale=why)


def details(plan, merchant, snapshot, at):
    original = values(plan)
    tr = lookup(snapshot, "trigger", plan.candidate.trigger_id)
    if not tr:
        return "The original renewal terms are no longer available. Please check the subscription page before deciding."
    trigger = tr.payload.unpack()
    payload = trigger["payload"]
    if (
        trigger.get("kind") != "renewal_due"
        or trigger.get("source") != "internal"
        or (trigger.get("merchant_id") or payload.get("merchant_id"))
        != plan.candidate.recipient.merchant_id
        or trigger.get("suppression_key") != plan.candidate.suppression_key
        or at >= instant(trigger["expires_at"])
        or at >= plan.candidate.expires_at
    ):
        return "The original renewal terms are no longer current. Please check the subscription page for a fresh quote."
    terms = renewal(merchant, tr, payload, local(at, merchant.payload.unpack()))
    current = {e.path: e.value.unpack() for e in terms}
    if not terms or current["subscription.plan"] != original["subscription.plan"]:
        return "The plan information has changed. Please check the current plan and amount before renewing."
    price = amount(current)
    days = current["subscription.days_remaining"]
    if price is None:
        quote = (
            "The original amount is no longer confirmed."
            if amount(original) is not None
            else "No renewal price was supplied."
        )
    elif price != amount(original):
        quote = f"The updated renewal amount is {rupees(price)}."
    else:
        quote = f"The listed renewal amount is {rupees(price)}."
    return (
        f"{current['subscription.plan']} plan, {days} day"
        + ("s" if days != 1 else "")
        + f" remaining in the latest plan record. {quote} Check the billing period and taxes before confirming. Nothing has been renewed."
    )


class Router:
    async def route(self, reply, conversation, snapshot):
        return advance(reply, conversation, snapshot, fulfill, details)


def fulfill(reply, conversation, snapshot, decision):
    plan = conversation.pending
    merchant = lookup(snapshot, "merchant", conversation.recipient.merchant_id)
    cat = lookup(snapshot, "category", merchant.payload.unpack()["category_slug"])
    if not cat:
        return finish("Category unavailable.")
    if plan.promised_action.startswith("follow_"):
        from .followup import follow_up

        return follow_up(plan, reply, snapshot, decision, cat.payload.unpack())
    if decision != "approve":
        return finish("No clear approval for the proposed action.")
    if plan.intent == "perf_dip" and "renewal" in normalized(reply.message):
        return finish("Approval concerns another topic.")
    if plan.intent == "renewal_due" and "checklist" in normalized(reply.message):
        return finish("Approval concerns another topic.")
    if plan.promised_action == "share_checklist":
        event = lookup(snapshot, "trigger", plan.candidate.trigger_id)
        if not event:
            return finish("Original trigger unavailable.")
        tr = event.payload.unpack()
        if (
            tr.get("kind") != plan.intent
            or tr.get("scope") != "merchant"
            or (tr.get("merchant_id") or tr["payload"].get("merchant_id"))
            != conversation.recipient.merchant_id
            or tr.get("suppression_key") != plan.candidate.suppression_key
        ):
            return finish("Original proposal changed.")
        metric = next(
            e.path.split(".")[-1].removesuffix("_pct") for e in plan.claims if e.unit == "fraction"
        )
        second = {
            "calls": "test the listed phone number from another phone",
            "directions": "check the map pin and entrance",
            "views": "check the category and search listing",
            "ctr": "review the cover photo and listing title",
        }.get(metric, "check the primary contact button")
        window = next(e.window for e in plan.claims if e.unit == "fraction")
        days = int(window[:-1])
        period = f"{days} day" + ("s" if days != 1 else "")
        body = f"1) Check verification in Google Business Profile. 2) {second[0].upper() + second[1:]}. 3) Confirm your opening hours. Compare {metric.upper() if metric == 'ctr' else metric} again after {period}."
    elif plan.promised_action == "share_renewal":
        body = details(plan, merchant, snapshot, reply.received_at)
    else:
        return finish("No supported follow-up.")
    if not safe(body, cat.payload.unpack()):
        return finish("Reply failed the category checks.")
    return TurnResult(
        action="send",
        body=body,
        cta="none",
        rationale="Deliver the saved request without taking external action.",
    )
