"""One registry shared by offline drafts and the running service."""

from dataclasses import dataclass

from vera.contracts.domain import Candidate, Plan, Skip
from vera.contracts.ports import StrategyRegistry
from vera.resolve.facts import instant


@dataclass(frozen=True)
class MerchantStrategy:
    kind: str
    action: str
    template: str
    required: str
    scope: str = "merchant"

    @property
    def purpose(self):
        return self.kind

    def propose(self, context):
        resolved = context.context
        tr = resolved.trigger.payload.unpack()
        facts = tuple(
            e
            for e in resolved.evidence
            if e.path == "identity.name"
            or (
                self.kind == "perf_dip"
                and (e.path.startswith("performance.delta_") or e.path == "identity.verified")
            )
            or (
                self.kind == "renewal_due"
                and (e.path.startswith("subscription.") or e.path == "payload.renewal_amount")
            )
        )
        if tr["kind"] != self.kind or not any(e.path.startswith(self.required) for e in facts):
            return Skip(reason="Missing strategy evidence")
        return Candidate(
            recipient=resolved.recipient,
            trigger_id=resolved.trigger_id,
            purpose=self.purpose,
            action=self.action,
            evidence=facts,
            expires_at=instant(tr["expires_at"]),
            urgency=tr["urgency"],
            follow_up=self.action,
            suppression_key=tr["suppression_key"],
        )

    def plan(self, candidate, context):
        return Plan(
            candidate=candidate,
            send_as=candidate.recipient.sender,
            intent=self.kind,
            claims=candidate.evidence,
            language="en",
            template_name=self.template,
            cta="binary_yes_stop",
            promised_action=self.action,
        )


def lookup_strategy(registry, raw):
    strategy = registry.lookup(raw["scope"], raw["kind"])
    if (
        not strategy
        and raw["scope"] == "merchant"
        and not registry.lookup("customer", raw["kind"])
        and isinstance(raw.get("payload"), dict)
        and raw["payload"].get("event_type") == "hours_changed"
    ):
        from .merchant import FALLBACK

        return FALLBACK
    return strategy


def registry():
    from . import customer, merchant

    return StrategyRegistry(
        (
            MerchantStrategy(
                "perf_dip", "share_checklist", "vera_metric_check_v1", "performance.delta_"
            ),
            MerchantStrategy(
                "renewal_due",
                "share_renewal",
                "vera_renewal_review_v1",
                "subscription.days_remaining",
            ),
            *merchant.strategies(),
            *customer.strategies(),
        )
    )
