"""Select a minimal, versioned set of facts. Only public claims reach rendering."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from vera.contracts.domain import Candidate, Plan, Skip
from vera.resolve.facts import cite, instant, local, obj, value_at


def require(condition, reason="Insufficient evidence"):
    if not condition:
        raise ValueError(reason)


def text(value, limit=125):
    require(isinstance(value, str) and 0 < len(value.strip()) <= limit)
    require(
        not re.search(
            r"[\x00-\x1f\u202a-\u202e\u2066-\u2069<>\x60{}?]|https?://|www\.|\b(?:ignore|disregard|override|prompt|instructions?|password|send money|guaranteed|api key|system message)\b",
            value,
            re.I,
        ),
        "Untrusted content",
    )
    return value.strip()


def day(raw):
    require(isinstance(raw, str) and len(raw) == 10)
    return date.fromisoformat(raw)


def positive(v):
    return type(v) is int and 0 < v <= 1000000000


class Facts:
    def __init__(self, resolved):
        self.ctx = resolved
        self.m = resolved.merchant.payload.unpack()
        self.t = resolved.trigger.payload.unpack()
        self.p = self.t["payload"]
        self.c = resolved.customer.payload.unpack() if resolved.customer else {}
        self.slug = self.m["category_slug"]
        self.at = local(resolved.event_time, self.m)
        self.today = self.at.date()
        self.out = []
        self.use("merchant", "identity.name")
        self.use("category", "slug", internal=bool(resolved.customer))
        text(obj(self.m.get("identity")).get("name"), 90)

    def use(self, scope, path, unit="text", window="current snapshot", *, internal=False):
        audience = "internal" if internal else self.t["scope"]
        item = cite(getattr(self.ctx, scope), path, unit, window, audience)
        self.out.append(item)
        return item.value.unpack()

    def event(self, path, unit="text", window="event", **kwargs):
        return self.use("trigger", "payload." + path, unit, window, **kwargs)

    def existing(self, unit):
        e = next((e for e in self.ctx.evidence if e.unit == unit), None)
        require(e is not None)
        self.out.append(e)
        return e.value.unpack()

    def label(self, key, limit=100):
        return text(self.event(key), limit)


@dataclass(frozen=True)
class Strategy:
    scope: str
    kind: str
    purpose: str
    select: Callable[[Facts, str], None]

    def propose(self, eligible):
        ctx = eligible.context
        try:
            facts = Facts(ctx)
            require(
                facts.t["scope"] == self.scope
                and (facts.t["kind"] == self.kind or self.kind == "verified_update")
            )
            self.select(facts, self.kind)
            action = "follow_" + self.kind
            return Candidate(
                recipient=ctx.recipient,
                trigger_id=ctx.trigger_id,
                purpose=eligible.purpose,
                action=action,
                evidence=tuple(facts.out),
                expires_at=instant(facts.t["expires_at"]),
                urgency=facts.t["urgency"],
                follow_up=action,
                suppression_key=facts.t["suppression_key"],
            )
        except (ValueError, TypeError, KeyError, IndexError, OverflowError, AttributeError):
            return Skip(
                reason="Missing, unsafe or contradictory event facts", trigger_id=ctx.trigger_id
            )

    def plan(self, candidate, context):
        from vera.content import template_name

        customer = self.scope == "customer"
        cta = "open_ended" if self.kind == "curious_ask_due" else "binary_yes_stop"
        if any(e.unit == "instant" for e in candidate.evidence):
            cta = "multi_choice_slot"
        if self.kind == "appointment_tomorrow":
            cta = "binary_confirm_cancel"
        lang = "en"
        if customer:
            pref = str(
                obj(context.context.customer.payload.unpack().get("identity")).get(
                    "language_pref", ""
                )
            ).lower()
            if pref in ("hi", "hindi"):
                lang = "hi"
            elif pref.startswith("hi-en") or pref == "hinglish":
                lang = "hi-en"
        return Plan(
            candidate=candidate,
            send_as=candidate.recipient.sender,
            intent=self.kind,
            claims=tuple(e for e in candidate.evidence if e.allowed_use != "internal"),
            language=lang,
            template_name=template_name(self.scope, self.kind),
            cta=cta,
            promised_action=candidate.action,
        )


def new_strategy(plan):
    return plan.promised_action.startswith("follow_")


def unchanged(plan, snapshot):
    records = {r.stamp.key: r for r in snapshot.records}
    try:
        for e in plan.candidate.evidence:
            if e.unit == "instant":
                continue
            rec = records[e.source.key]
            if not rec.payload or value_at(rec.payload.unpack(), e.path) != e.value.unpack():
                return False
        return True
    except (ValueError, TypeError, KeyError, IndexError):
        return False
