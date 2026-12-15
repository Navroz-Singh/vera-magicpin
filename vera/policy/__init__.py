"""Authorization is separate from resolution and from message selection."""

import re
from dataclasses import dataclass
from datetime import UTC, timedelta

from vera.contracts.domain import Eligible, Skip
from vera.resolve import lookup
from vera.resolve.facts import instant, items, local, obj, reached
from vera.store import Contact, State

PURPOSES = {
    "recall_due": "recall_reminders",
    "appointment_tomorrow": "appointment_reminders",
    "chronic_refill_due": "refill_reminders",
    "wedding_package_followup": "bridal_package_followup",
    "customer_lapsed_soft": "winback_offers",
    "customer_lapsed_hard": "winback_offers",
}


def normalized(text):
    raw = re.sub(r'"[^"]*"|“[^”]*”|\x60[^\x60]*\x60|(?:^|\s)\x27[^\x27]+\x27', " ", str(text))
    return " ".join(re.findall(r"[\w]+", raw.casefold()))


def hard_stop(text):
    from vera.dialogue.intents import is_stop

    return is_stop(text)


def topic(text):
    text = normalized(text)
    if re.search(r"\b(renew\w*|subscription|expiry|expiring)\b", text):
        return "renewal_due"
    if re.search(r"\b(calls?|views?|directions?|drop|dip|performance|leads?)\b", text):
        return "perf_dip"
    return ""


def blocked(data):
    return (
        any(
            data.get(k) is True
            for k in (
                "stopped",
                "opted_out",
                "do_not_contact",
                "blocked",
                "revoked",
                "unsubscribed",
            )
        )
        or any(data.get(k) is not None for k in ("revoked_at", "opted_out_at"))
        or any(
            data.get(k) is not True
            for k in ("whatsapp_opt_in", "opted_in", "contact_allowed")
            if k in data
        )
        or data.get("status") in ("revoked", "opted_out", "blocked", "unsubscribed")
    )


def permission(merchant, customer, purpose, at):
    now = local(at, merchant)
    for account in (merchant, customer):
        if account is None:
            continue
        prefs = obj(account.get("preferences"))
        consent = obj(account.get("consent"))
        if any(blocked(section) for section in (account, prefs, consent)):
            return "Opt-out or revoked consent"
        if account.get("state") in ("opted_out", "blocked", "unsubscribed"):
            return "Recipient unavailable"
        channel = prefs.get("channel", "whatsapp" if account is merchant else None)
        if channel not in ("whatsapp", "whatsapp_via_parent", "whatsapp_via_son"):
            return "Unauthorized channel"
        if "channel" in consent and consent["channel"] != channel:
            return "Consent route mismatch"
        if "channels" in consent and channel not in items(consent["channels"]):
            return "Channel excluded"
        if any(prefs.get(k, True) is not True for k in ("allow_whatsapp", "whatsapp_enabled")):
            return "Messaging disabled"
        if any(consent.get(k, True) is not True for k in ("active", "granted")):
            return "Inactive consent"
        if "expires_at" in consent and reached(consent["expires_at"], now, end=True):
            return "Consent expired"
        if "opted_in_at" in consent and not reached(consent["opted_in_at"], now):
            return "Consent starts later"
        if account is merchant:
            if channel != "whatsapp":
                return "Invalid merchant route"
            if purpose == "renewal_due" and prefs.get("reminder_opt_in", True) is not True:
                return "Reminders disabled"
            continue
        if "opted_in_at" not in consent or purpose not in items(consent.get("scope")):
            return "Missing purpose consent"
        if prefs.get("reminder_opt_in", True) is not True:
            return "Reminders disabled"
        if purpose in ("winback_offers", "promotional_offers", "bridal_package_followup") and any(
            prefs.get(key, True) is not True
            for key in ("promotional_opt_in", "marketing_opt_in", "offers_opt_in")
        ):
            return "Offers disabled"
        identity = obj(customer.get("identity"))
        child = (
            str(identity.get("age_band", "")).startswith("child")
            or identity.get("is_minor") is True
        )
        if purpose == "kids_program_updates" and channel != "whatsapp_via_parent":
            return "Parent authorization required"
        if child or channel == "whatsapp_via_parent":
            if channel != "whatsapp_via_parent" or purpose != "kids_program_updates":
                return "Parent authorization required"
        if channel == "whatsapp_via_son" and purpose not in (
            "refill_reminders",
            "delivery_notifications",
            "recall_alerts",
        ):
            return "Unsupported caregiver purpose"
    return None


@dataclass(frozen=True)
class History:
    unanswered: int
    ignored: frozenset
    declined: frozenset
    stopped: bool
    active: bool
    sent: frozenset


def history(data, contact, at):
    events = {}
    for row in items(data.get("conversation_history")):
        if not isinstance(row, dict):
            continue
        try:
            when = instant(row.get("ts", row.get("at"))).astimezone(UTC)
        except (TypeError, ValueError, OverflowError):
            continue
        if when > at:
            continue
        body = row.get("body", "")
        sender = row.get("from")
        kind = row.get("kind") or row.get("topic") or topic(body)
        if kind in ("renewal", "subscription", "subscription_expiry"):
            kind = "renewal_due"
        if not isinstance(kind, str):
            kind = ""
        key = row.get("suppression_key")
        cid = row.get("conversation_id")
        engagement = row.get("engagement")
        if sender in ("vera", "merchant_on_behalf") or (
            sender == "merchant" and contact.recipient.customer_id
        ):
            if row.get("proactive") is False:
                continue
            event = (
                "answered"
                if engagement in ("merchant_replied", "customer_replied", "replied")
                else "open"
            )
        elif sender == ("customer" if contact.recipient.customer_id else "merchant"):
            if engagement in ("auto_reply", "canned", "automatic") or row.get("automatic"):
                continue
            event = (
                "stop"
                if hard_stop(body)
                else "decline"
                if re.match(r"^(?:no\b|not interested|don t renew|do not renew)", normalized(body))
                else "reply"
            )
        else:
            continue
        marker = (
            when,
            "out" if event in ("open", "answered") else "in",
            str(key or cid or normalized(body) or kind),
        )
        events[marker] = (event, kind, str(key or ""), str(cid or ""))
    for e in contact.history:
        when = e.at.astimezone(UTC)
        if when > at:
            continue
        if e.kind == "open":
            key = e.suppression_key or ""
            kind = topic(key.replace("_", " ").replace(":", " "))
            if any(
                m[0] == when
                and m[1] == "out"
                and (v[2] == key or v[3] == e.conversation_id or (kind and v[1] == kind))
                for m, v in events.items()
            ):
                continue
            events[when, "out", key] = ("open", kind, key, e.conversation_id)
        elif e.genuine:
            events[when, "in", e.conversation_id] = (e.kind, "", "", e.conversation_id)
    count = 0
    stopped = contact.stopped
    ignored = set()
    declined = set(contact.declined)
    sent = set(contact.suppressed)
    previous = ""
    active = False
    for marker in sorted(events, key=lambda k: (k[0], k[1] == "in", k[2])):
        event, kind, key, cid = events[marker]
        if event == "open":
            count += 1
            previous = kind
            if kind:
                ignored.add(kind)
            if key:
                sent.add(key)
        elif event == "stop":
            stopped = True
        else:
            count = 0
            if event == "decline":
                declined.add(kind or previous)
            if event in ("answered", "reply", "send", "wait"):
                ignored.discard(kind or previous)
            if event in ("send", "wait", "end"):
                active = event == "send" and at - marker[0] < timedelta(hours=24)
    return History(count, frozenset(ignored), frozenset(declined), stopped, active, frozenset(sent))


def get_contact(snapshot, recipient):
    state = State.of(snapshot)
    return next(
        (c for c in state.contacts if c.recipient == recipient), Contact(recipient=recipient)
    )


class Policy:
    def authorize(self, context, snapshot, purpose):
        def skip(reason):
            return Skip(reason=reason, trigger_id=context.trigger_id)

        try:
            tr = context.trigger.payload.unpack()
            kind = tr["kind"]
            at = context.event_time
            if at >= instant(tr["expires_at"]):
                return skip("Expired trigger")
            for field in ("starts_at", "valid_from", "not_before"):
                if field in tr and not reached(
                    tr[field], local(at, context.merchant.payload.unpack())
                ):
                    return skip("Not started")
            m = context.merchant.payload.unpack()
            c = context.customer.payload.unpack() if context.customer else None
            if c is not None:
                if kind in PURPOSES and PURPOSES[kind] != purpose:
                    return skip("Wrong purpose")
                if kind == "trial_followup" and purpose not in (
                    "program_updates",
                    "kids_program_updates",
                    "trial_followup",
                ):
                    return skip("Wrong trial purpose")
                if kind not in PURPOSES and kind != "trial_followup":
                    return skip("Unknown customer purpose")
            reason = permission(m, c, purpose, at)
            if reason:
                return skip(reason)
            contact = get_contact(snapshot, context.recipient)
            view = history(c if c is not None else m, contact, at)
            if kind == "dormant_with_vera" and any(
                e.genuine and e.at <= at for e in contact.history
            ):
                return skip("Already engaged during this run")
            if view.stopped:
                return skip("Recipient stopped")
            if contact.wait_until and at < contact.wait_until:
                return skip("Waiting")
            if view.unanswered >= 3:
                return skip("Three unanswered messages")
            if kind in view.declined or purpose in view.declined:
                return skip("Topic declined")
            if tr["suppression_key"] in view.sent:
                return skip("Duplicate event")
            if view.active and kind != "supply_alert":
                return skip("Active conversation")
            return Eligible(context=context, purpose=purpose)
        except (ValueError, TypeError, KeyError, OverflowError):
            return skip("Ambiguous permission or timing")

    def allow_reply(self, reply, conversation, snapshot):
        try:
            target = conversation.verify_reply(reply)
            m = lookup(snapshot, "merchant", target.merchant_id)
            if not m:
                return Skip(reason="Missing owner")
            merchant = m.payload.unpack()
            customer = None
            if target.customer_id:
                c = lookup(snapshot, "customer", target.customer_id)
                if not c or c.payload.unpack().get("merchant_id") != target.merchant_id:
                    return Skip(reason="Invalid customer owner")
                customer = c.payload.unpack()
            thread = State.of(snapshot).thread
            prior = thread.notes.unpack() if thread else {}
            purpose = (
                conversation.pending.candidate.purpose
                if conversation.pending
                else obj(prior).get("purpose", "")
            )
            reason = permission(merchant, customer, purpose, reply.received_at)
            if reason:
                return Skip(reason=reason)
            if history(
                customer or merchant, get_contact(snapshot, target), reply.received_at
            ).stopped:
                return Skip(reason="Stopped")
            return None
        except (ValueError, KeyError, TypeError, OverflowError):
            return Skip(reason="Unverified reply")
