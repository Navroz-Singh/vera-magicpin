"""Pure offline preview. No live eligibility, reservation, store or clock."""

from vera.contracts.domain import Eligible, FrozenJSON, Key, Record, Skip, Snapshot, Version
from vera.contracts.wire import CONTEXT
from vera.language import choose_plan
from vera.policy import Policy
from vera.render import draft
from vera.resolve import Resolver
from vera.resolve.facts import instant
from vera.strategies.base import lookup_strategy, registry
from vera.strategies.customer import purpose_for
from vera.validate import Validator


def compose(category, merchant, trigger, customer=None):
    try:
        strategy = lookup_strategy(registry(), trigger)
        if not strategy or (customer is not None) != (trigger["scope"] == "customer"):
            return None
        anchor = trigger.get("now") or trigger.get("event_time")
        stamp = instant(anchor or trigger["expires_at"])
        records = []
        for scope, payload, key in (
            ("category", category, "slug"),
            ("merchant", merchant, "merchant_id"),
            ("trigger", trigger, "id"),
            ("customer", customer, "customer_id"),
        ):
            if payload is None:
                continue
            push = CONTEXT.validate_python(
                dict(
                    scope=scope,
                    context_id=payload[key],
                    version=1,
                    payload=payload,
                    delivered_at=stamp,
                )
            )
            records.append(
                Record(
                    stamp=Version(key=Key(scope=scope, context_id=push.context_id), version=1),
                    payload=FrozenJSON.pack(payload),
                )
            )
        snapshot = Snapshot(generation=0, records=records)
        resolved = Resolver().preview(snapshot, trigger["id"], stamp, undated=not anchor)
        if isinstance(resolved, Skip):
            return None
        purpose = purpose_for(strategy, resolved)
        if not anchor and (
            customer is not None
            or strategy.kind
            in (
                "festival_upcoming",
                "category_seasonal",
                "ipl_match_today",
                "regulation_change",
                "cde_opportunity",
                "research_digest",
                "active_planning_intent",
                "competitor_opened",
                "verified_update",
                "dormant_with_vera",
                "seasonal_perf_dip",
                "curious_ask_due",
            )
        ):
            return None
        allowed = (
            Policy().authorize(resolved, snapshot, purpose)
            if anchor
            else Eligible(context=resolved, purpose=purpose)
        )
        if isinstance(allowed, Skip):
            return None
        candidate = strategy.propose(allowed)
        if isinstance(candidate, Skip):
            return None
        plan = strategy.plan(candidate, allowed)
        plan = choose_plan(plan, resolved)
        for fallback in (False, True):
            preview = draft(plan, fallback=fallback, anchored=bool(anchor))
            if isinstance(
                Validator().validate(plan, preview, snapshot, anchored=bool(anchor)), Skip
            ):
                continue
            return dict(
                body=preview.body,
                cta=plan.cta,
                send_as=plan.send_as,
                suppression_key=candidate.suppression_key,
                rationale=preview.rationale,
            )
    except (ValueError, TypeError, KeyError, OverflowError, IndexError):
        return None
    return None
