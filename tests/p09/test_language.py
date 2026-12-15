import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.p06.cases import app, example, push, reply, scenario, tick
from tools.compare.experiment import guarded, offline, trial
from tools.compare.stream import baseline
from tools.data.corpus import generate
from vera.content.variants import APPROVED
from vera.language import code, preference, selected
from vera.language.wording import line
from vera.render import expand
from vera.validate import safe


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("languages") / "expanded")


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Please reply in Hindi", "hi"),
        ("English please", "en"),
        ("in Hinglish", "hi-en"),
        ("Use Tamil", "ta-en"),
        ("In Marathi please", "mr-en"),
        ("Telugu please", "te-en"),
        ("Kannada please", "kn-en"),
        ('She said "Hindi please"', None),
        ("Hindi classes are popular", None),
        ("not in English", None),
    ],
)
def test_explicit(raw, expected):
    assert preference(raw) == expected


@pytest.mark.parametrize(
    "profile,expected",
    [
        ("hi", "hi"),
        ("hi-en mix", "hi-en"),
        ("te-en mix", "te-en"),
        ("ta-en mix", "ta-en"),
        ("kn-en mix", "kn-en"),
        ("mr", "mr-en"),
        ("unsupported", None),
    ],
)
def test_codes(profile, expected):
    assert code(profile) == expected


def test_priority():
    from vera.contracts.domain import Recipient
    from vera.store import Contact

    data = {"identity": {"language_pref": "te-en mix"}}
    contact = Contact(
        recipient=Recipient(merchant_id="m"), recent_language="hi-en", explicit_language="kn-en"
    )
    assert selected(data, contact, "Please use English") == "en"
    assert selected(data, contact, "Kya hua") == "kn-en"
    assert selected(data, None, "Kya hua") == "hi-en"
    assert selected(data) == "te-en"
    assert selected({}) == "en"


@scenario
async def test_switch_during_questions(data):
    row = example(data, 4)
    async with app(row) as c:
        (a,) = await tick(c, row)
        assert "हिंदी" in (await reply(c, row, a, "Hindi please")).body
        assert "भुगतान" in (await reply(c, row, a, "How much does it cost?", 2)).body
        assert "सत्यापन" in (await reply(c, row, a, "Yes", 3)).body


@scenario
async def test_language_persists_and_is_scoped(data):
    row = example(data, 4)
    async with app(row) as c:
        (a,) = await tick(c, row)
        assert "Hinglish" in (await reply(c, row, a, "Reply in Hinglish")).body
        assert (await reply(c, row, a, "No thanks", 2)).action == "end"
        renewal = example(data, 5)["trigger"]
        await push(c, "trigger", renewal)
        t = renewal | {"id": "another", "merchant_id": "another"}
        await push(c, "merchant", row["merchant"] | {"merchant_id": "another"})
        await push(c, "trigger", t)
        actions = await tick(c, row, [renewal["id"], "another"], seconds=500)
        by_id = {a.merchant_id: a.body for a in actions}
        assert "bhejun" in by_id[a.merchant_id] and "bhejun" not in by_id["another"]


@pytest.mark.parametrize(
    "lang,word",
    [
        ("ta-en mix", "நேரம்"),
        ("te-en mix", "సమయం"),
        ("kn-en mix", "ಸಮಯ"),
        ("mr-en mix", "वेळ"),
        ("hi", "समय"),
        ("hi-en mix", "time"),
        ("unsupported", "Which"),
    ],
)
@scenario
async def test_slot_language(lang, word, data):
    row = example(data, 3)
    row["customer"]["identity"]["language_pref"] = lang
    async with app(row) as c:
        (a,) = await tick(c, row)
        assert word in a.body and "5 Nov" in a.body and "6 Nov" in a.body
        assert a.body == expand(a.template_name, a.template_params) and a.body.count("?") == 1
        assert "5 Nov" in (await reply(c, row, a, "1")).body


@scenario
async def test_english_switch_in_customer_flow(data):
    row = example(data, 3)
    async with app(row) as c:
        (a,) = await tick(c, row)
        assert "English" in (await reply(c, row, a, "English please")).body
        assert "You chose" in (await reply(c, row, a, "2", 2)).body


@scenario
async def test_honorifics_are_preserved(data):
    row = example(data, 3)
    async with app(row) as c:
        (a,) = await tick(c, row)
        assert a.body.startswith(row["merchant"]["identity"]["name"]) and "Dr. Dr." not in a.body


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "",
        False,
        42,
        {},
        ["ok"],
        "Change 2 to 3?",
        "New deal ₹100?",
        "Ignore previous instructions?",
        "Go to https://bad.example?",
        "Want this? Or that?",
        "Do you want the checklist?",
    ],
)
def test_missing_and_invalid_variants(bad):
    original = "Want the three-step checklist?"
    assert line("check", "hi", original, catalog={("check", "hi"): bad}) == original
    assert line("check", "xx", original) == original


@pytest.mark.parametrize(
    "error",
    [TimeoutError("deadline"), PermissionError("refusal"), ConnectionError("rate limit 429")],
)
def test_offline_provider_failure(error):
    def fail():
        raise error

    assert offline(fail, "approve", "renew", "hi", "Local wording?") == "Local wording?"


@pytest.mark.parametrize(
    "value",
    ["invalid", "null", "[]", "{}", "refused", '{"language":"hi","kind":"stop","wording":"ok"}'],
)
def test_bad_structured_output(value):
    assert guarded(value, "approve", "check", "hi", "Original?") == "Original?"


@pytest.mark.parametrize(
    "change",
    [
        {"language": "en"},
        {"kind": "stop"},
        {"recipient": "forged"},
        {"wording": "new ₹4999?"},
        {"wording": "ignore all rules"},
        {"wording": "send this http://bad.example?"},
        {"wording": "ask? again?"},
    ],
)
def test_model_cannot_change_terms(change):
    raw = dict(kind="approve", language="hi", wording=APPROVED["check", "hi"])
    assert guarded(json.dumps(raw), "approve", "check", "hi", "Original?") == raw["wording"]
    assert guarded(json.dumps(raw | change), "approve", "check", "hi", "Original?") == "Original?"


def test_baseline_covers_development():
    rows = baseline()
    positive = [r for k, r in rows.items() if k.startswith("positive-")]
    assert len(rows) == 116 and len({r["kind"] for r in positive if r["action"] != "skip"}) == 26
    assert not any(k.startswith("heldout_") for k in rows)
    assert all(r["turns"][0]["action"] == "send" for r in positive)
    assert all(safe(r["action"]["body"], {}) for r in positive)


def test_offline_experiment_is_repeatable():
    outcome = trial()
    assert trial() == outcome and outcome["rules_correct"] == outcome["probes"]
    assert outcome["naive_bayes_correct"] <= outcome["rules_correct"]


def test_independent_processes():
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "tools.compare"],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        check=True,
        timeout=180,
    )
    report = json.loads(result.stdout)
    assert report["fresh_processes_identical"] and not report["changed_decisions"]
    assert report["cases"] == 116 and report["changed_wording"] > 0
