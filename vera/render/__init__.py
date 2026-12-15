"""Local registry of positional first-touch templates for the simulator."""

from decimal import Decimal
from types import MappingProxyType

from vera.content import content_draft, templates
from vera.contracts.domain import Draft
from vera.language.wording import line
from vera.strategies.common import new_strategy

TEMPLATES = MappingProxyType(
    {
        **templates(),
        "vera_metric_check_v1": "{0} fell {1} over {2}. {3} Reply YES or STOP.",
        "vera_renewal_review_v1": "{0} {1} Reply YES or STOP.",
    }
)


def expand(name, params):
    return TEMPLATES[name].format(*params)


def values(plan):
    return {e.path: e.value.unpack() for e in plan.claims}


def percent(value):
    text = format(abs(Decimal(str(value))) * 100, "f")
    return (text.rstrip("0").rstrip(".") if "." in text else text) + "%"


def amount(facts):
    return facts.get("subscription.renewal_amount", facts.get("payload.renewal_amount"))


def rupees(price):
    return "₹" + format(Decimal(str(price)).normalize(), ",f")


def draft(plan, *, fallback=False, anchored=True):
    if new_strategy(plan):
        return content_draft(plan, expand, fallback=fallback)
    facts = values(plan)
    name = facts.get("identity.name")
    prefix = f"{name} — " if name and not fallback else ""
    if plan.intent == "perf_dip":
        metric = next(e for e in plan.claims if e.unit == "fraction")
        label = metric.path.split(".")[-1].removesuffix("_pct")
        label = "Click-through rate" if label == "ctr" else label.capitalize()
        days = int(metric.window[:-1])
        window = f"{days} day" + ("s" if days != 1 else "")
        check = (
            " Profile verification is worth checking first."
            if facts.get("identity.verified") is False and not fallback
            else ""
        )
        params = (
            prefix + label,
            percent(metric.value.unpack()),
            window,
            check.lstrip()
            + (" " if check else "")
            + line(
                "check", plan.language if not fallback else "en", "Want the three-step checklist?"
            ),
        )
        reason = f"The {days}-day decline warrants a profile check. Its cause is unconfirmed."
    elif plan.intent == "renewal_due":
        days = facts["subscription.days_remaining"]
        title = f"Your {facts['subscription.plan']} plan"
        if anchored:
            title += (
                " is due for renewal today."
                if days == 0
                else f" has {days} day" + ("s" if days != 1 else "") + " left."
            )
        else:
            title += " is up for renewal."
        price = amount(facts)
        price_text = (
            f" The listed renewal amount is {rupees(price)}."
            if price is not None and not fallback
            else ""
        )
        params = (
            prefix + title + price_text,
            line(
                "renew",
                plan.language if not fallback else "en",
                "Want the renewal details before deciding?",
            ),
        )
        reason = "Offer a review of the active plan before any renewal decision."
    else:
        raise ValueError("No renderer for intent")
    return Draft(template_params=params, body=expand(plan.template_name, params), rationale=reason)


class Renderer:
    async def render(self, plan, *, fallback=False):
        return draft(plan, fallback=fallback)
