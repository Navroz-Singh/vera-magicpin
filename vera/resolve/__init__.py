"""Resolve only the supplied snapshot. No wall clock, network or fixture access."""

from datetime import datetime

from vera.contracts.domain import Recipient, Resolved, Skip, Snapshot
from vera.contracts.wire import Trigger

from .facts import cite, digest, instant, items, local, metric, obj, renewal, usable_offer


def lookup(snapshot, scope, ident):
    return next(
        (
            r
            for r in snapshot.records
            if r.stamp.key.scope == scope
            and r.stamp.key.context_id == ident
            and r.payload is not None
        ),
        None,
    )


class Resolver:
    def resolve(self, snapshot: Snapshot, trigger_id: str, event_time: datetime) -> Resolved | Skip:
        try:
            return self._join(snapshot, trigger_id, instant(event_time))
        except (TypeError, ValueError, KeyError, IndexError, OverflowError):
            return Skip(reason="Invalid or conflicting context", trigger_id=trigger_id)

    def preview(self, snapshot, tid, stamp, *, undated=False):
        return self._join(snapshot, tid, stamp, undated=undated)

    def _join(self, snapshot, tid, at, *, undated=False):
        def skip(reason):
            return Skip(trigger_id=tid, reason=reason)

        t = lookup(snapshot, "trigger", tid)
        if not t:
            return skip("Missing trigger")
        tr = Trigger.model_validate(t.payload.unpack())
        p = tr.payload.model_dump(mode="json", exclude_unset=True)
        target = Recipient(merchant_id=tr.target_merchant, customer_id=tr.target_customer)
        m = lookup(snapshot, "merchant", target.merchant_id)
        if not m:
            return skip("Missing merchant")
        data = m.payload.unpack()
        slug = data.get("category_slug")
        cat = lookup(snapshot, "category", slug)
        if not cat:
            return skip("Missing category")
        if (
            tr.id != tid
            or data.get("merchant_id") != target.merchant_id
            or cat.payload.unpack().get("slug") != slug
            or p.get("category", slug) != slug
            or p.get("category_slug", slug) != slug
        ):
            return skip("Mismatched identity")
        c = None
        if target.customer_id:
            c = lookup(snapshot, "customer", target.customer_id)
            if not c:
                return skip("Missing customer")
            customer = c.payload.unpack()
            if (
                customer.get("merchant_id") != target.merchant_id
                or customer.get("customer_id") != target.customer_id
            ):
                return skip("Wrong customer owner")
        now = local(at, data)
        evidence = []
        identity = obj(data.get("identity"))
        if isinstance(identity.get("name"), str) and identity["name"].strip():
            evidence.append(cite(m, "identity.name", audience="both"))
        if type(identity.get("verified")) is bool:
            evidence.append(cite(m, "identity.verified", "boolean"))
        if c and isinstance(obj(customer.get("preferences")).get("channel"), str):
            evidence.append(
                cite(c, "preferences.channel", "delivery route", "consent snapshot", "internal")
            )
        item = digest(cat, t, p)
        if item:
            evidence.append(item)
        elif tr.kind in ("research_digest", "regulation_change", "supply_alert", "cde_opportunity"):
            return skip("Missing digest item")
        if tr.kind in ("perf_dip", "perf_spike", "seasonal_perf_dip", "renewal_due"):
            if tr.scope != "merchant" or tr.source != "internal":
                return skip("Incorrect audience or source")
            if tr.kind == "renewal_due":
                terms = renewal(m, t, p, None if undated else now)
                if not terms:
                    return skip("No current renewal terms")
                evidence.extend(terms)
            else:
                fact = metric(m, tr.kind, p)
                if not fact:
                    return skip("No matching performance change")
                evidence.append(fact)
        for i, offer in enumerate(items(data.get("offers"))):
            if not undated and usable_offer(offer, now, tr.scope):
                evidence.append(
                    cite(m, f"offers.{i}.title", "offer", now.date().isoformat(), tr.scope)
                )
        for field in ("available_slots", "next_session_options"):
            for i, slot in enumerate(items(p.get(field))):
                try:
                    when = instant(obj(slot).get("iso"))
                    if not undated and when > at and obj(slot).get("available", True) is True:
                        evidence.append(
                            cite(
                                t,
                                f"payload.{field}.{i}.iso",
                                "instant",
                                local(when, data).isoformat(),
                                tr.scope,
                            )
                        )
                except (TypeError, ValueError, OverflowError):
                    continue
        return Resolved(
            recipient=target,
            event_time=at,
            trigger_id=tid,
            merchant=m,
            category=cat,
            customer=c,
            trigger=t,
            evidence=tuple(evidence),
        )
