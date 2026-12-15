"""Phase 01 developer tooling. Never imported by the deployed service."""

import hashlib
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures"
SOURCES = ROOT / "docs" / "decisions" / "sources.sha256"
KEYS = {
    "categories": "slug",
    "merchants": "merchant_id",
    "customers": "customer_id",
    "triggers": "id",
}
SIZES = dict(zip(KEYS, (5, 50, 200, 100), strict=True))


def check(value, message):
    if not value:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(data):
    normalized = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def verify_sources(root=ROOT):
    lines = SOURCES.read_text(encoding="utf-8").splitlines()
    check(len(lines) == 17, "Expected 17 source checksums")
    seen = set()
    for line in lines:
        checksum, name = line.split("  ", 1)
        p = root / name
        check(name not in seen and p.is_file(), f"Missing or duplicate source: {name}")
        seen.add(name)
        raw = p.read_bytes()
        if p.suffix != ".pdf":
            raw = raw.replace(b"\r\n", b"\n")
        check(
            hashlib.sha256(raw).hexdigest() == checksum,
            f"Source changed: {name}. Compare with the supplied original. No file was replaced.",
        )


def generate(path):
    check(not path.exists(), f"Generator requires an unused path: {path}")
    verify_sources()
    subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "dataset/generate_dataset.py",
            "--seed-dir",
            "dataset",
            "--out",
            str(path.resolve()),
        ],
        cwd=ROOT,
        check=True,
    )
    return load(path)


def load(folder):
    data = {}
    for group, field in KEYS.items():
        records = {}
        for f in sorted((folder / group).glob("*.json")):
            item = read(f)
            key = item[field]
            check(
                key and key == f.stem and key not in records, f"Invalid file or duplicate ID: {f}"
            )
            records[key] = item
        data[group] = records
    data["pairs"] = read(folder / "test_pairs.json")["pairs"]
    validate(data)
    return data


def validate(data):
    for group, field in KEYS.items():
        records = data[group]
        check(len(records) == SIZES[group], f"Wrong {group} count")
        for key, record in records.items():
            check(key == record[field], f"ID mismatch: {key}")
    cats, merchants, customers, triggers = (data[k] for k in KEYS)
    check(
        Counter(m["category_slug"] for m in merchants.values())
        == Counter({slug: 10 for slug in cats}),
        "Invalid category references or distribution",
    )
    for cid, c in customers.items():
        check(c["merchant_id"] in merchants, f"Orphan customer: {cid}")
    scopes = Counter()
    for tid, t in triggers.items():
        mid, cid = t["merchant_id"], t.get("customer_id")
        check(mid in merchants, f"Orphan trigger: {tid}")
        scope = t["scope"]
        scopes[scope] += 1
        if scope == "customer":
            check(
                cid in customers and customers[cid]["merchant_id"] == mid,
                f"Wrong customer owner: {tid}",
            )
        else:
            check(
                scope == "merchant" and cid is None, f"Invalid scope or unexpected customer: {tid}"
            )
        slug = merchants[mid]["category_slug"]
        payload = t["payload"]
        check(payload.get("category", slug) == slug, f"Wrong trigger category: {tid}")
        for field in ("top_item_id", "digest_item_id", "alert_id"):
            if field in payload:
                check(
                    payload[field] in {d["id"] for d in cats[slug]["digest"]},
                    f"Missing digest reference: {tid}",
                )
        check(
            datetime.fromisoformat(t["expires_at"]).tzinfo is not None, f"Missing timezone: {tid}"
        )
    check(scopes == {"merchant": 70, "customer": 30}, "Unexpected trigger scopes")
    check(len({t["kind"] for t in triggers.values()}) == 26, "Expected 26 trigger kinds")
    check(sum(placeholder(t) for t in triggers.values()) == 75, "Expected 75 placeholder triggers")
    pairs = data["pairs"]
    check(
        [p["test_id"] for p in pairs] == [f"T{i:02d}" for i in range(1, 31)],
        "Canonical pair IDs or order changed",
    )
    tids = [p["trigger_id"] for p in pairs]
    check(len(set(tids)) == 30, "Duplicate pair trigger")
    for p in pairs:
        t = triggers.get(p["trigger_id"])
        check(
            t and all(t[k] == p[k] for k in ("merchant_id", "customer_id")),
            f"Broken pair: {p['test_id']}",
        )
    check(len({triggers[i]["kind"] for i in tids}) == 18, "Expected 18 canonical kinds")
    check(sum(placeholder(triggers[i]) for i in tids) == 13, "Expected 13 placeholder pairs")
    check(sum(triggers[i]["scope"] == "customer" for i in tids) == 9, "Expected 9 customer pairs")


def placeholder(t):
    return t["payload"].get("placeholder") is True


def manifest(data):
    triggers = data["triggers"]
    lookup = {p["trigger_id"]: p["test_id"] for p in data["pairs"]}
    kinds = {}
    events = {}
    for tid, t in sorted(triggers.items()):
        info = kinds.setdefault(t["kind"], {"scope": t["scope"], "trigger_ids": [], "pair_ids": []})
        info["trigger_ids"].append(tid)
        if tid in lookup:
            info["pair_ids"].append(lookup[tid])
        events[tid] = {
            "kind": t["kind"],
            "scope": t["scope"],
            "placeholder": placeholder(t),
            "pair_id": lookup.get(tid),
        }
    pairs = [
        dict(p, **{k: events[p["trigger_id"]][k] for k in ("kind", "scope", "placeholder")})
        for p in data["pairs"]
    ]
    return {
        "version": 1,
        "seed": 20260426,
        "corpus_sha256": digest(data),
        "kinds": kinds,
        "triggers": events,
        "pairs": pairs,
    }


def baseline(data):
    check(
        manifest(data) == read(FIX / "manifest.json"),
        "Generated records or manifest differ from the committed Phase 01 baseline",
    )
    for group in ("customers", "merchants", "triggers"):
        for item in read(ROOT / "dataset" / f"{group}_seed.json")[group]:
            check(data[group][item[KEYS[group]]] == item, f"Seed changed: {item[KEYS[group]]}")
    for slug, obj in data["categories"].items():
        check(
            obj == read(ROOT / "dataset" / "categories" / f"{slug}.json"),
            f"Category changed: {slug}",
        )
