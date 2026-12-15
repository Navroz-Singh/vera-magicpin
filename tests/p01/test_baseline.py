import hashlib
import importlib
import re
import shutil
from collections import Counter
from copy import deepcopy
from datetime import datetime
from importlib.metadata import version

import pytest

from tests.fixtures.loader import cases, empty_store
from tools.data.corpus import (
    FIX,
    ROOT,
    SOURCES,
    baseline,
    digest,
    generate,
    load,
    manifest,
    read,
    validate,
    verify_sources,
)
from tools.data.prepare import prepare


@pytest.fixture(scope="module")
def clean(tmp_path_factory):
    folder = tmp_path_factory.mktemp("first run") / "expanded"
    return folder, generate(folder)


def test_sources():
    verify_sources()


def test_changed_source_blocks_generation(tmp_path):
    for line in SOURCES.read_text(encoding="utf-8").splitlines():
        name = line.split("  ", 1)[1]
        (tmp_path / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ROOT / name, tmp_path / name)
    f = tmp_path / "challenge-brief.md"
    f.write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
    verify_sources(tmp_path)
    f.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Source changed"):
        verify_sources(tmp_path)


def test_two_fresh_runs(clean, tmp_path):
    _, first = clean
    second = generate(tmp_path / "second output")
    baseline(first)
    baseline(second)
    for section in ("categories", "merchants", "customers", "triggers"):
        assert first[section].keys() == second[section].keys()
    assert first["pairs"] == second["pairs"]
    assert first == second
    assert digest(first) == read(FIX / "manifest.json")["corpus_sha256"]


def test_exact_manifest_and_counts(clean):
    m = manifest(clean[1])
    assert m == read(FIX / "manifest.json")
    assert len(m["kinds"]) == 26
    assert len(m["pairs"]) == 30
    assert len(m["triggers"]) == 100
    assert Counter(t["scope"] for t in m["triggers"].values()) == {"merchant": 70, "customer": 30}
    assert sum(t["placeholder"] for t in m["triggers"].values()) == 75
    assert sum(p["placeholder"] for p in m["pairs"]) == 13
    assert len({p["kind"] for p in m["pairs"]}) == 18
    assert [p["test_id"] for p in m["pairs"]] == [f"T{i:02d}" for i in range(1, 31)]
    assert len([k for k, v in m["kinds"].items() if not v["pair_ids"]]) == 8


def test_rehearsal_clocks(clean):
    triggers = clean[1]["triggers"]
    times = read(FIX / "scenario_times.json")
    assert times.keys() == triggers.keys()
    for tid, stamp in times.items():
        now = datetime.fromisoformat(stamp)
        assert now.tzinfo and now < datetime.fromisoformat(triggers[tid]["expires_at"])
    assert times["trg_003_recall_due_priya"].startswith("2026-11-01")


def test_empty_state_is_isolated():
    s = empty_store()
    s["merchant"]["fake"] = {}
    assert empty_store() == {"category": {}, "merchant": {}, "customer": {}, "trigger": {}}


def test_isolated_development_loader(clean):
    folder, _ = clean
    rows = list(cases(folder=folder))
    assert len(rows) == 90
    assert len({r["tags"]["pair_id"] for r in rows if r["tags"]["pair_id"]}) == 30
    first = rows[0]
    other = next(
        r for r in rows[1:] if r["merchant"]["merchant_id"] == first["merchant"]["merchant_id"]
    )
    first["merchant"]["identity"]["name"] = "modified"
    assert other["merchant"]["identity"]["name"] != "modified"
    baseline(load(folder))


def test_blind_split(clean):
    folder, d = clean
    splits = read(FIX / "splits.json")
    a, b = map(set, (splits["development"], splits["holdout"]))
    assert not a & b and a | b == set(d["triggers"])
    assert not b & {p["trigger_id"] for p in d["pairs"]}
    with pytest.raises(PermissionError):
        list(cases("holdout", folder=folder))
    assert set(read(FIX / "heldout_variants.json")) == b
    held = list(cases("holdout", allow_holdout=True, folder=folder))
    assert len(held) == len(b) == 10
    assert len({(r["category"]["slug"], r["trigger"]["scope"]) for r in held}) == 10
    for r in held:
        assert r["trigger"]["id"] not in d["triggers"]
        assert r["trigger"]["merchant_id"] == r["merchant"]["merchant_id"]
        if r["customer"]:
            assert r["customer"]["merchant_id"] == r["merchant"]["merchant_id"]
            assert r["customer"]["customer_id"] == r["trigger"]["customer_id"]


@pytest.mark.parametrize(
    "problem", ["category", "customer", "trigger", "owner", "digest", "pair", "order", "dupe"]
)
def test_broken_graph_rejected(clean, problem):
    d = deepcopy(clean[1])
    t = d["triggers"]["trg_003_recall_due_priya"]
    match problem:
        case "category":
            d["merchants"][t["merchant_id"]]["category_slug"] = "missing"
        case "customer":
            d["customers"][t["customer_id"]]["merchant_id"] = "missing"
        case "trigger":
            t["merchant_id"] = "missing"
        case "owner":
            t["customer_id"] = "c_005_kavya_for_m003"
        case "digest":
            d["triggers"]["trg_001_research_digest_dentists"]["payload"]["top_item_id"] = "missing"
        case "pair":
            d["pairs"][0]["merchant_id"] = "missing"
        case "order":
            d["pairs"].reverse()
        case "dupe":
            d["pairs"][0]["trigger_id"] = d["pairs"][1]["trigger_id"]
    with pytest.raises(ValueError):
        validate(d)


def test_no_destructive_rebuild(tmp_path):
    prepare(tmp_path)
    target = tmp_path / "expanded"
    pairs = target / "test_pairs.json"
    before = pairs.stat().st_mtime_ns
    prepare(tmp_path)
    assert pairs.stat().st_mtime_ns == before
    pairs.write_bytes(b'{"pairs":[]}')
    with pytest.raises(ValueError):
        prepare(tmp_path)
    assert pairs.read_bytes() == b'{"pairs":[]}'


def test_direct_dependencies():
    lock = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    for name, pin in re.findall(r"^([\w-]+)==(\S+)", (ROOT / "requirements.in").read_text(), re.M):
        assert version(name) == pin
        assert f"{name}=={pin} " in lock
        if name != "ruff":
            importlib.import_module(name)


def test_reference_files_present():
    lines = SOURCES.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 17
    assert lines[-1].startswith(
        hashlib.sha256(
            (ROOT / "judge_simulator.py").read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
    )
