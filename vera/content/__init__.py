"""Registered positional templates and recipient-specific copy."""

from vera.contracts.domain import Draft
from vera.strategies.merchant import KINDS


def template_name(scope, kind):
    return ("vera_" if scope == "merchant" else "merchant_") + kind + "_v1"


def templates():
    from vera.strategies.customer import PURPOSES

    return {
        template_name(scope, k): "{0} — {1} {2}"
        for scope, kinds in (("merchant", (*KINDS, "verified_update")), ("customer", PURPOSES))
        for k in kinds
    }


def content_draft(plan, expand, *, fallback=False):
    is_customer = plan.candidate.recipient.customer_id is not None
    name = next(
        e.value.unpack()
        for e in plan.claims
        if e.path == "identity.name" and e.source.key.scope == "merchant"
    )
    if is_customer:
        from .customer import copy

        hook, ask = copy(plan)
        if not fallback:
            from vera.language.wording import customer_ask

            ask = customer_ask(plan, ask)
        reason = "Offer one permitted next step for the existing customer relationship."
    else:
        from .merchant import copy

        hook, ask, _ = copy(plan)
        if fallback:
            name = "Quick update"
        if plan.cta == "binary_yes_stop":
            ask += " Reply YES or STOP."
        reason = (
            "Use the current " + plan.intent.replace("_", " ") + " to offer a specific follow-up."
        )
    params = (name, hook, ask)
    return Draft(body=expand(plan.template_name, params), template_params=params, rationale=reason)
