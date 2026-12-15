from collections import Counter

import pytest

from tests.p06.cases import app, example, reply, scenario, tick
from tools.data.corpus import generate
from tools.replay.__main__ import evaluate_all
from tools.replay.cases import reserve
from tools.replay.lab import push
from tools.replay.window import schedule
from tools.score import stats


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("data10") / "expanded")


@scenario
async def test_gym_class_prompt_only_for_matching_category(data):
    for number in (98, 100):
        r = example(data, number)
        r["trigger"]["payload"] = {"ask_template": "what_class_in_demand_this_week"}
        async with app(r) as c:
            out = await tick(c, r)
            if number == 98:
                assert len(out) == 1 and "class" in out[0].body
            else:
                assert not out


@scenario
async def test_public_decisions(tmp_path):
    folder = tmp_path / "corpus"
    data = generate(folder)
    async with app() as c:
        result = await evaluate_all(c, data, folder, "test-only")
    rows = result["decisions"]
    assert not [r for r in rows if r["expected"] != r["actual"]]
    s = result["summary"]["suite"]
    assert s["pairs"]["cases"] == 30 and s["original"]["cases"] == 100
    assert s["reserve"]["correct_sends"] == s["reserve"]["correct_skips"] == 10
    assert s["variants"]["cases"] == 10
    for group in ("positive", "negative"):
        assert len({r["kind"] for r in rows if r["suite"] == group}) == 26
    assert result["simulated_hour"]["confirmed"] == 20
    assert len(result["turns"]) == 3


def test_injection_timing(data):
    jobs, expected = schedule(data)
    assert Counter(row[1] for row in jobs) == dict(category=5, customer=5, merchant=10, trigger=20)
    new = {p["customer_id"]: n for n, s, p, v in jobs if s == "customer"}
    for n, s, p, _v in jobs:
        if s == "trigger" and p["customer_id"]:
            assert n - new[p["customer_id"]] == 2
        if s == "category":
            assert len(p["digest"]) == len(data["categories"][p["slug"]]["digest"]) + 5
    assert len(expected) == 20


def test_reserve_independent_names_and_ids(data):
    a, b = [list(reserve(data, s)) for s in ("seed-a", "seed-b")]
    assert all(
        x[2]["merchant"]["merchant_id"] != y[2]["merchant"]["merchant_id"]
        for x, y in zip(a, b, strict=True)
    )
    assert len({(x[2]["category"]["slug"], x[2]["trigger"]["scope"]) for x in a}) == 10


def test_missed_cases_count_separately():
    v = stats([dict(expected="skip", actual="send"), dict(expected="send", actual="skip")])
    assert v["missed"] == v["false_sends"] == v["unscored"] == 1


@pytest.mark.parametrize("days,urgency,kind", [(12, 5, "perf_dip"), (1, 1, "renewal_due")])
@scenario
async def test_rank_adaptation(data, days, urgency, kind):
    row = example(data, 4)
    row["merchant"]["subscription"]["days_remaining"] = days
    t = example(data, 5)["trigger"]
    t["payload"]["days_remaining"] = days
    t["urgency"] = urgency
    async with app(row) as c:
        await push(c, "trigger", t, row["now"])
        (a,) = await tick(c, row, [t["id"], row["trigger"]["id"]])
        assert a.trigger_id == (t["id"] if kind == "renewal_due" else row["trigger"]["id"])


@scenario
async def test_two_same_owner_names(data):
    a = example(data, 4)
    from tools.load.probes import clone

    b = clone(data, 12)
    b["merchant"]["identity"]["name"] = "Lakeside Practice"
    b["merchant"]["performance"]["delta_7d"]["calls_pct"] = -0.41
    async with app(a) as c:
        for scope in ("merchant", "trigger"):
            await push(c, scope, b[scope], a["now"])
        actions = await tick(c, a, [r["trigger"]["id"] for r in (a, b)])
        assert len(actions) == 2
        for action in actions:
            assert (
                ("Lakeside Practice" in action.body)
                == ("41%" in action.body)
                == (action.merchant_id == "load_owner_12")
            )


@scenario
async def test_withdrawn_price(data):
    r = example(data, 5)
    async with app(r) as c:
        (a,) = await tick(c, r)
        r["trigger"]["payload"].pop("renewal_amount")
        await push(c, "trigger", r["trigger"], r["now"], 2)
        ans = await reply(c, r, a)
        assert "4,999" not in (getattr(ans, "body", "") + ans.rationale)


@pytest.mark.filterwarnings(r"ignore:datetime.datetime.utcnow.*:DeprecationWarning:judge_simulator")
def test_simulator_keeps_historical_separate():
    import judge_simulator as judge
    from tools.replay.lab import server
    from tools.replay.simulator import simulate

    original = judge.datetime
    with server() as (url, _):
        runs = simulate(url)
    assert judge.datetime is original
    assert set(runs) == {"all", "phase2_short", "full_evaluation", "dated_diagnostic"}
    dated = runs["dated_diagnostic"]
    assert dated["historical_diagnostic"] and dated["messages"] > 0
    assert not runs["full_evaluation"]["historical_diagnostic"]
    assert all(x["scored"] == 0 and x["mean_out_of_50"] is None for x in runs.values())
    with pytest.raises(ValueError):
        simulate("https://site.example")
