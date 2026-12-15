import argparse
import asyncio
import json
import secrets

import httpx

from tools.data.corpus import check
from tools.score import summarize

from .cases import evaluate, inventory, reserve
from .lab import REPORTS, dataset, fingerprint, reset, save, server
from .simulator import simulate
from .window import conversations, hour


async def evaluate_all(c, data, folder, nonce):
    rows = []
    for case in (*inventory(data, folder), *reserve(data, nonce)):
        rows.append(await evaluate(c, *case))
    turns = await conversations(c, data)
    sim = await hour(c, data)
    await reset(c)
    return dict(
        seed=nonce, summary=summarize(rows), turns=turns, simulated_hour=sim, decisions=rows
    )


async def run(url, data, folder, nonce):
    async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=30) as c:
        await reset(c)
        return await evaluate_all(c, data, folder, nonce)


def replay(url, data, folder, nonce, provider=None):
    judge = simulate(url, provider)
    result = asyncio.run(run(url, data, folder, nonce))
    result.update(simulator=judge, candidate=fingerprint(), official_score=None)
    save("quality.json", result)
    pairs = sorted(
        (r for r in result["decisions"] if r["suite"] == "pairs"), key=lambda x: x["case"]
    )
    (REPORTS / "pairs.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in pairs), encoding="utf8"
    )
    for name, counts in result["summary"]["suite"].items():
        print(
            f"{name:<10} {counts['correct_sends']} sends, {counts['correct_skips']} skips of {counts['cases']} decisions"
        )
    for key, item in judge.items():
        print(
            key,
            item["messages"],
            "messages,",
            item["scored"],
            "scored. Mean / 50",
            item["mean_out_of_50"] if item["scored"] else "unscored",
        )
    if not judge["full_evaluation"]["messages"]:
        print(
            "No live-clock score. Expired seeds",
            judge["full_evaluation"]["expired_seeds"],
            "of 25. The dated pass is diagnostic only.",
        )
    t = result["summary"]["total"]
    errors = [r["case"] for r in result["decisions"] if r["expected"] != r["actual"]]
    check(
        len(pairs) == 30 and t["cases"] == 212 and t["correct_sends"] > 0 and not errors,
        f"Coverage failed {errors}",
    )
    if provider and not any(run["scored"] for run in judge.values()):
        raise SystemExit(
            "Provider produced no usable scores. Check your provider and model. No fallback scores counted."
        )
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--provider", choices="openai anthropic gemini deepseek groq ollama openrouter".split()
    )
    parser.add_argument("--seed", default=secrets.token_hex(8))
    args = parser.parse_args()
    with dataset() as (data, folder), server() as (url, _):
        replay(url, data, folder, args.seed, args.provider)


if __name__ == "__main__":
    main()
