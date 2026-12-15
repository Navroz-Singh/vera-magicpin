"""Rehearsal fixtures only. No file reads or global state at import time."""

from copy import deepcopy

from tools.data.corpus import FIX, ROOT, baseline, load, read


def empty_store():
    return {name: {} for name in ("category", "merchant", "customer", "trigger")}


def cases(split="development", *, folder=None, allow_holdout=False):
    """Yield isolated context copies. Unseen variants require explicit opt-in."""
    if split not in ("development", "holdout"):
        raise ValueError("Unknown split")
    if split == "holdout" and not allow_holdout:
        raise PermissionError("Reserve holdout for independent evaluation")
    data = load(folder if folder is not None else ROOT / "expanded")
    baseline(data)
    times = read(FIX / "scenario_times.json")
    tags = read(FIX / "manifest.json")["triggers"]
    variants = read(FIX / "heldout_variants.json") if split == "holdout" else {}
    for tid in read(FIX / "splits.json")[split]:
        t = data["triggers"][tid]
        m = data["merchants"][t["merchant_id"]]
        row = deepcopy(
            {
                "now": times[tid],
                "base_trigger_id": tid,
                "tags": tags[tid],
                "category": data["categories"][m["category_slug"]],
                "merchant": m,
                "trigger": t,
                "customer": data["customers"].get(t["customer_id"]),
            }
        )
        if split == "holdout":
            change = variants[tid]
            row["trigger"].update(change["trigger"])
            if "customer" in change:
                row["customer"].update(change["customer"])
            row["trigger"]["id"] = "heldout_" + tid
            row["trigger"]["suppression_key"] = "heldout:" + tid
        yield row
