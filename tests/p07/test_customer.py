from copy import deepcopy

import pytest

from bot import compose
from tests.p06.cases import CUSTOMER, MERCHANT, app, example, push, reply, scenario, tick
from tools.data.corpus import generate
from vera.strategies.base import registry
from vera.strategies.customer import PURPOSES


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("p07") / "expanded")


def test_exact_registry(data):
    r = registry()
    expected = {
        (example(data, i)["trigger"]["scope"], example(data, i)["trigger"]["kind"])
        for i in (*MERCHANT, *CUSTOMER)
    }
    assert len(expected) == 26 and set(r._items) == expected
    assert (
        set(PURPOSES) == {kind for scope, kind in expected if scope == "customer"}
        and len(PURPOSES) == 7
    )
    assert not r.lookup("customer", "unknown")


@pytest.mark.parametrize("i", CUSTOMER)
@scenario
async def test_private_flow(i, data):
    row = example(data, i)
    async with app(row) as c:
        (a,) = await tick(c, row)
        assert (
            a.merchant_id == row["merchant"]["merchant_id"]
            and a.customer_id == row["customer"]["customer_id"]
        )
        assert a.send_as == "merchant_on_behalf" and row["merchant"]["identity"]["name"] in a.body
        msg = "1" if a.cta == "multi_choice_slot" else "YES"
        answer = await reply(c, row, a, msg)
        assert answer.action == "send" and await reply(c, row, a, msg) == answer
        all_copy = " ".join([a.body, a.rationale, answer.body, answer.rationale]).lower()
        for bad in (
            "diagnosis",
            "mg ",
            "₹",
            "metformin",
            "atorvastatin",
            "diabetes",
            "blood",
            "weight_loss",
            "lapsed",
            "calls",
            "verified",
            "performance",
            "revenue",
            "conversion",
            "guaranteed",
            "240 customers",
        ):
            assert bad not in all_copy
        if i == 17:
            assert "parent" in a.body and "Karthik" not in a.body
        if i == 19:
            assert "परिवार" in a.body and "28 Apr" in a.body
        if i == 15:
            assert "evening" in a.body
        if i == 7:
            assert "8 Nov" in a.body
        if i == "appointment":
            assert "11:15 am" in a.body
        if i == 3:
            assert "12 Nov" in a.body and "Aapki" in a.body
        await push(c, "customer", row["customer"] | {"opted_out": True}, version=2)
        assert (await reply(c, row, a, msg)).action == "end"


@pytest.mark.parametrize("i", CUSTOMER)
@pytest.mark.parametrize(
    "problem", ["owner", "channel", "purpose", "disabled", "revoked", "future"]
)
@scenario
async def test_denied(i, problem, data):
    row = example(data, i)
    cust = row["customer"]
    match problem:
        case "owner":
            cust["merchant_id"] = "other"
        case "channel":
            cust["preferences"]["channel"] = "sms"
        case "purpose":
            cust["consent"]["scope"] = ["promotional_offers"]
        case "disabled":
            cust["preferences"]["reminder_opt_in"] = False
        case "revoked":
            cust["consent"]["revoked"] = True
        case "future":
            cust["consent"]["opted_in_at"] = "2027-01-01"
    async with app(row) as c:
        assert not await tick(c, row)


@pytest.mark.parametrize("i", CUSTOMER)
@scenario
async def test_no_guess(i, data):
    row = example(data, i)
    cust = row["customer"]
    p = row["trigger"]["payload"]
    match i:
        case 3:
            cust["relationship"]["services_received"] = []
        case 7:
            cust["preferences"]["wedding_date"] = "2030-01-01"
        case 15:
            row["now"] = "2026-04-26T04:00:00Z"
        case 17:
            cust["preferences"]["channel"] = "whatsapp"
        case 19:
            p["stock_runs_out_iso"] = "2026-01-01T00:00:00+05:30"
        case "appointment":
            p.clear()
        case "soft":
            cust["state"] = "active"
    async with app(row) as c:
        assert not await tick(c, row)


@scenario
async def test_original_slot_identity(data):
    row = example(data, 3)
    async with app(row) as c:
        (a,) = await tick(c, row)
        assert (
            "1) 5 Nov, 6:00 pm" in a.body and "2) 6 Nov, 5:00 pm" in a.body and "Wed" not in a.body
        )
        t = row["trigger"]
        t["payload"]["available_slots"].pop(0)
        await push(c, "trigger", t, version=2)
        r = await reply(c, row, a, "1")
        assert r.action == "send" and "available nahi" in r.body and "2) 6 Nov" in r.body
        assert "chuna" not in r.body and "1) 6 Nov" not in r.body
        assert await reply(c, row, a, "1") == r
        second = await reply(c, row, a, "2", 2)
        assert "6 Nov" in second.body and "booking nahi" in second.body


@scenario
async def test_slots_reordered_and_equivalent_utc(data):
    row = example(data, 3)
    async with app(row) as c:
        (a,) = await tick(c, row)
        t = row["trigger"]
        slots = t["payload"]["available_slots"]
        slots.reverse()
        slots[1]["iso"] = "2026-11-05T12:30:00Z"
        await push(c, "trigger", t, version=2)
        r = await reply(c, row, a, "first")
        assert "5 Nov" in r.body and "6 Nov" not in r.body


@scenario
async def test_slot_preference_and_past(data):
    row = example(data, 3)
    row["trigger"]["payload"]["available_slots"][:0] = [
        {"iso": "2026-11-02T09:00:00+05:30"},
        {"iso": "2026-10-31T18:00:00+05:30"},
    ]
    async with app(row) as c:
        (a,) = await tick(c, row)
        assert "5 Nov" in a.body and "6 Nov" in a.body and "9:00 am" not in a.body
        r = await reply(c, row, a, "yes")
        assert r.cta == "multi_choice_slot" and "1)" in r.body and "2)" in r.body


@scenario
async def test_revocation_after_opening(data):
    row = example(data, 3)
    async with app(row) as c:
        (a,) = await tick(c, row)
        cust = row["customer"]
        cust["consent"]["scope"] = []
        await push(c, "customer", cust, version=2)
        assert (await reply(c, row, a, "1")).action == "end"


@scenario
async def test_recipient_scoped_stop(data):
    row = example(data, 3)
    async with app(row) as c:
        (a,) = await tick(c, row)
        assert (await reply(c, row, a, "STOP", customer_id="other")).action == "end"
        assert (await reply(c, row, a, "STOP")).action == "end"
        cust = row["customer"] | {"customer_id": "second"}
        t = row["trigger"]
        fresh = t | {"id": "new", "suppression_key": "new"}
        other = t | {"id": "other", "customer_id": "second"}
        merchant = t | {
            "id": "merchant",
            "scope": "merchant",
            "kind": "review_theme_emerged",
            "customer_id": None,
            "payload": {"theme": "wait_time", "occurrences_30d": 3},
        }
        await push(c, "customer", cust)
        for trigger in [fresh, other, merchant]:
            await push(c, "trigger", trigger)
        actions = await tick(c, row, ["new", "other", "merchant"], seconds=300)
        assert {a.customer_id for a in actions} == {"second", None}


@scenario
async def test_booking_cancelled(data):
    row = example(data, "appointment")
    async with app(row) as c:
        (a,) = await tick(c, row)
        row["trigger"]["payload"]["status"] = "cancelled"
        await push(c, "trigger", row["trigger"], version=2)
        assert (await reply(c, row, a, "confirm")).action == "end"


@scenario
async def test_adult_trial(data):
    row = example(data, 17)
    cust = row["customer"]
    cust["identity"] = {"age_band": "25-34", "language_pref": "en"}
    cust["relationship"]["services_received"] = ["yoga_trial"]
    cust["consent"]["scope"] = ["program_updates"]
    cust["preferences"]["channel"] = "whatsapp"
    async with app(row) as c:
        (a,) = await tick(c, row)
        assert "parent" not in a.body


def test_customer_preview_safety(data):
    row = example(data, 3)
    c = row["customer"]
    t = row["trigger"] | {"now": row["now"]}
    args = row["category"], row["merchant"], t, c
    before = deepcopy(args)
    result = compose(*args)
    assert result["send_as"] == "merchant_on_behalf" and before == args
    c["consent"]["scope"] = []
    assert compose(*args) is None
