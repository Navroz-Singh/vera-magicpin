from datetime import timedelta

from vera.policy import history
from vera.store import State


class Ranker:
    def rank(self, candidates, snapshot, event_time):
        contacts = {c.recipient: c for c in State.of(snapshot).contacts}
        merchants = {
            r.stamp.key.context_id: r
            for r in snapshot.records
            if r.stamp.key.scope == "merchant" and r.payload
        }

        def ordering(c):
            owner = c.recipient
            data = merchants[owner.merchant_id].payload.unpack()
            if owner.customer_id:
                data = next(
                    r.payload.unpack()
                    for r in snapshot.records
                    if r.stamp.key.scope == "customer"
                    and r.stamp.key.context_id == owner.customer_id
                )
            ignored = history(data, contacts[owner], event_time).ignored
            days = next(
                (e.value.unpack() for e in c.evidence if e.path == "subscription.days_remaining"),
                None,
            )
            deadline = c.expires_at
            if days is not None:
                deadline = min(deadline, event_time + timedelta(days=days))
            from datetime import datetime

            times = [
                datetime.fromisoformat(e.window)
                for e in c.evidence
                if e.unit in ("booking", "reminder date", "match time", "instant")
            ]
            if times:
                deadline = min(deadline, *times)
            if c.purpose == "supply_alert":
                tier = 0
            elif c.purpose == "active_planning_intent":
                tier = 1
            elif (days is not None and days <= 2) or (
                times and deadline - event_time <= timedelta(hours=48)
            ):
                tier = 2
            elif c.purpose in ("research_digest", "curious_ask_due"):
                tier = 4
            else:
                tier = 3
            return tier, c.purpose in ignored, -c.urgency, deadline, -len(c.evidence), c.trigger_id

        return tuple(sorted(candidates, key=ordering))
