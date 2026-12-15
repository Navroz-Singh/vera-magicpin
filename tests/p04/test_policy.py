from copy import deepcopy
from datetime import datetime, timedelta

import pytest

from tools.data.corpus import generate
from vera.contracts.domain import (
    Conversation,
    Eligible,
    FrozenJSON,
    Key,
    Record,
    Skip,
    Snapshot,
    Version,
)
from vera.contracts.wire import ReplyRequest
from vera.policy import Policy
from vera.resolve import Resolver
from vera.resolve.facts import local, usable_offer
from vera.store import Contact, Event, State


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("phase4") / "data")


def case(data, prefix):
    t = next(t for k, t in data["triggers"].items() if k.startswith(prefix))
    m = data["merchants"][t["merchant_id"]]
    c = data["customers"].get(t.get("customer_id"))
    return deepcopy(
        dict(trigger=t, merchant=m, category=data["categories"][m["category_slug"]], customer=c)
    )


def snapshot(rows, contact=None):
    records = []
    for scope, key in [
        ("category", "slug"),
        ("merchant", "merchant_id"),
        ("customer", "customer_id"),
        ("trigger", "id"),
    ]:
        if rows[scope]:
            stamp = Version(key=Key(scope=scope, context_id=rows[scope][key]), version=1)
            records.append(Record(stamp=stamp, payload=FrozenJSON.pack(rows[scope])))
    state = State(contacts=(contact,) if contact else ())
    return Snapshot(
        generation=0, records=records, state=FrozenJSON.pack(state.model_dump(mode="json"))
    )


NOW = datetime.fromisoformat("2026-04-26T09:00:00Z")
NOV = datetime.fromisoformat("2026-11-01T09:00:00Z")


def resolve(rows, at=NOW):
    return Resolver().resolve(snapshot(rows), rows["trigger"]["id"], at)


def allowed(rows, at=NOV, purpose="recall_reminders", contact=None):
    result = resolve(rows, at)
    if isinstance(result, Skip):
        return False
    return isinstance(Policy().authorize(result, snapshot(rows, contact), purpose), Eligible)


@pytest.mark.parametrize(
    "problem", ["merchant", "category", "customer", "owner", "wrong_category", "unknown_trigger"]
)
def test_join_guards(data, problem):
    rows = case(data, "trg_003")
    if problem == "owner":
        rows["customer"]["merchant_id"] = "other"
    elif problem == "wrong_category":
        rows["trigger"]["payload"]["category"] = "other"
    elif problem == "unknown_trigger":
        assert isinstance(Resolver().resolve(snapshot(rows), "unknown", NOW), Skip)
        return
    else:
        rows[problem] = None
    assert not allowed(rows)


@pytest.mark.parametrize(
    "problem",
    [
        "revoked",
        "flag",
        "channel",
        "purpose",
        "date",
        "refused",
        "missing",
        "missing_date",
        "revoked_at",
        "wrong_purpose",
    ],
)
def test_consent(data, problem):
    rows = case(data, "trg_003")
    assert allowed(rows)
    c = rows["customer"]
    match problem:
        case "revoked":
            c["consent"]["revoked"] = True
        case "flag":
            c["preferences"]["reminder_opt_in"] = False
        case "channel":
            c["preferences"]["channel"] = "email"
        case "purpose":
            c["consent"]["scope"] = ["promotional_offers"]
        case "date":
            c["consent"]["opted_in_at"] = "2026-11-02"
        case "refused":
            c["opted_out"] = True
        case "missing":
            del c["consent"]
        case "missing_date":
            del c["consent"]["opted_in_at"]
        case "revoked_at":
            c["consent"]["revoked_at"] = "2026-10-31"
        case "wrong_purpose":
            assert not allowed(rows, purpose="appointment_reminders")
            return
    assert not allowed(rows)


def test_midnight_and_expiry(data):
    rows = case(data, "trg_003")
    rows["customer"]["consent"]["opted_in_at"] = "2026-11-01"
    start = datetime.fromisoformat("2026-10-31T18:30:00Z")
    assert allowed(rows, start) and not allowed(rows, start - timedelta(microseconds=1))
    expiry = datetime.fromisoformat(rows["trigger"]["expires_at"])
    assert allowed(rows, expiry - timedelta(microseconds=1)) and not allowed(rows, expiry)


def test_local_slots(data):
    rows = case(data, "trg_003")
    slots = [e for e in resolve(rows, NOV).evidence if e.unit == "instant"]
    assert len(slots) == 2 and datetime.fromisoformat(slots[0].window).weekday() == 3
    assert (
        len(
            [
                e
                for e in resolve(rows, datetime.fromisoformat(slots[0].window)).evidence
                if e.unit == "instant"
            ]
        )
        == 1
    )


def test_caregiver(data):
    rows = case(data, "trg_017")
    assert allowed(rows, NOW, "kids_program_updates")
    rows["customer"]["preferences"]["channel"] = "whatsapp"
    assert not allowed(rows, NOW, "kids_program_updates")
    rows = case(data, "trg_019")
    assert allowed(rows, NOW, "refill_reminders")
    rows["customer"]["preferences"]["channel"] = "whatsapp_via_parent"
    assert not allowed(rows, NOW, "refill_reminders")


def test_digest_paths(data):
    rows = case(data, "trg_001")
    result = resolve(rows)
    assert any(
        e.source.key.scope == "category" and e.unit == "source item" for e in result.evidence
    )
    p = rows["trigger"]["payload"]
    p["top_item_id"] = "missing"
    assert isinstance(resolve(rows), Skip)
    p["top_item"] = {"id": "missing", "source": "Journal", "title": "A new study"}
    assert any(e.path == "payload.top_item" for e in resolve(rows).evidence)
    p["top_item"]["id"] = "other"
    assert isinstance(resolve(rows), Skip)


@pytest.mark.parametrize(
    "change", ["wrong_direction", "missing", "external", "wrong_window", "market", "bool"]
)
def test_contradiction(data, change):
    rows = case(data, "trg_004")
    perf = rows["merchant"]["performance"]
    match change:
        case "wrong_direction":
            perf["delta_7d"]["calls_pct"] = 0.2
        case "missing":
            del perf["delta_7d"]["calls_pct"]
        case "external":
            rows["trigger"]["source"] = "external"
        case "wrong_window":
            rows["trigger"]["payload"]["window"] = "30d"
        case "market":
            rows["merchant"]["performance"] = {}
            rows["category"]["trend_signals"] = {"calls_pct": -0.6}
        case "bool":
            perf["delta_7d"]["calls_pct"] = False
    assert isinstance(resolve(rows), Skip)


def test_pure_and_latest(data):
    rows = case(data, "trg_004")
    rows["merchant"]["performance"]["delta_7d"]["calls_pct"] = -0.25
    before = deepcopy(rows)
    result = resolve(rows)
    assert rows == before
    assert any(
        e.value.unpack() == -0.25 and e.window == "7d" and e.source.version == 1
        for e in result.evidence
    )
    rows["merchant"]["irrelevant"] = True
    assert resolve(rows).evidence == result.evidence
    rows["trigger"]["payload"] = {"placeholder": True}
    assert not isinstance(resolve(rows), Skip)


def test_offer_dates_and_weekdays(data):
    offer = {
        "title": "Pizza (Tue-Thu)",
        "status": "active",
        "started": "2026-04-26",
        "ended": "2026-04-28",
    }
    at = local(NOW, {})
    assert not usable_offer(offer, at, "merchant")
    assert usable_offer(offer, at + timedelta(days=2), "merchant")
    assert not usable_offer(offer, at + timedelta(days=3), "merchant")
    assert not usable_offer(offer | {"audience": "customer"}, at + timedelta(days=2), "merchant")
    assert not usable_offer(offer | {"status": "expired"}, at + timedelta(days=2), "merchant")


def test_history_limits_and_duplicates(data):
    rows = case(data, "trg_004")
    history = rows["merchant"]["conversation_history"]
    history.extend([history[0].copy(), history[0] | {"ts": "2026-04-14T15:00:00Z"}])
    assert allowed(rows, NOW, "perf_dip")
    target = resolve(rows).recipient
    contact = Contact(
        recipient=target, history=(Event(kind="open", conversation_id="new", at=NOW),)
    )
    assert not allowed(rows, NOW, "perf_dip", contact)
    contact = contact.model_copy(
        update={
            "history": (
                *contact.history,
                Event(kind="send", at=NOW, conversation_id="new", genuine=False),
            )
        }
    )
    assert not allowed(rows, NOW, "perf_dip", contact)
    history.append({"ts": "2026-04-25T10:00:00Z", "from": "merchant", "body": "hello"})
    assert allowed(rows, NOW, "perf_dip", contact)


@pytest.mark.parametrize("field", ["suppressed", "wait_until", "declined", "stopped"])
def test_contact_guard(data, field):
    rows = case(data, "trg_004")
    target = resolve(rows).recipient
    value = {
        "suppressed": [rows["trigger"]["suppression_key"]],
        "wait_until": NOW + timedelta(hours=1),
        "declined": ["perf_dip"],
        "stopped": True,
    }[field]
    assert not allowed(rows, NOW, "perf_dip", Contact(recipient=target, **{field: value}))


def test_reply_distinct_from_proactive(data):
    rows = case(data, "trg_004")
    target = resolve(rows).recipient
    contact = Contact(recipient=target, suppressed=[rows["trigger"]["suppression_key"]])
    conv = Conversation(conversation_id="x", recipient=target, revision=1)
    req = ReplyRequest(
        conversation_id="x", turn_number=1, from_role="merchant", message="yes", received_at=NOV
    )
    assert Policy().allow_reply(req, conv, snapshot(rows, contact)) is None
    rows["merchant"]["opted_out"] = True
    assert Policy().allow_reply(req, conv, snapshot(rows, contact))
