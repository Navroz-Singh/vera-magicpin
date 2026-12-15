"""Use the original simulator scenarios. Keep heuristic fallback out of all scores."""

import contextlib
import io
import os
import re
from datetime import UTC, datetime
from unittest.mock import patch
from urllib import request

import judge_simulator as judge
from tools.data.corpus import check


class Offline(judge.LLMProvider):
    def name(self):
        return "Offline, no judge score"

    def complete(self, *args, **kwargs):
        raise RuntimeError("No provider selected")


class AprilClock(datetime):
    """Only the additional diagnostic pass receives a historical UTC clock."""

    @classmethod
    def utcnow(cls):
        return cls(2026, 4, 26, 12, 30)


def simulate(url, provider=None):
    # Only the caller's own disposable server is accepted.
    check(re.fullmatch(r"http://127\.0\.0\.1:\d+", url), "Expected disposable localhost")
    judge.BOT_URL = url
    llm = Offline()
    if provider:
        judge.LLM_PROVIDER = provider
        judge.LLM_API_KEY = os.getenv("JUDGE_API_KEY", "")
        judge.LLM_MODEL = os.getenv("JUDGE_MODEL", "")
        check(provider == "ollama" or judge.LLM_API_KEY, "Set JUDGE_API_KEY locally")
        llm = judge.create_provider()
    result = {}
    for key in ("all", "phase2_short", "full_evaluation", "dated_diagnostic"):
        dated = key == "dated_diagnostic"
        scenario = "full_evaluation" if dated else key
        with request.urlopen(
            request.Request(url + "/v1/teardown", data=b"{}"), timeout=5
        ) as response:
            check(response.status == 200, "Simulator reset failed")
        sim = judge.JudgeSimulator(llm)
        buf = io.StringIO()
        clock = patch.object(judge, "datetime", AprilClock) if dated else contextlib.nullcontext()
        with contextlib.redirect_stdout(buf), clock:
            ok = sim.run(scenario)
        clean = re.sub(r"\x1b\[[\d;]*m", "", buf.getvalue())
        notes = [s.strip() for s in clean.splitlines() if "[WARN]" in s or "[FAIL]" in s]
        check(ok and "[FAIL]" not in clean, f"{scenario} failed. Check the local simulator inputs.")
        valid = [
            s
            for s in sim.all_scores
            if provider
            and "fallback" not in s.specificity_reason.lower()
            and "heuristic" not in s.hint.lower()
        ]
        when = AprilClock.utcnow().replace(tzinfo=UTC) if dated else datetime.now(UTC)
        expiry = [
            datetime.fromisoformat(row["expires_at"]) for row in sim.dataset.triggers.values()
        ]
        check(len(expiry) == 25, "Unexpected seed inventory")
        if dated:
            check(sim.all_scores, "No actions on dated replay")
        result[key] = dict(
            scenario=scenario,
            clock=when.isoformat(),
            historical_diagnostic=dated,
            expired_seeds=sum(when >= d for d in expiry),
            dimensions={
                k: round(sum(getattr(item, k) for item in valid) / len(valid), 2)
                for k in (
                    "decision_quality",
                    "specificity",
                    "category_fit",
                    "merchant_fit",
                    "engagement_compulsion",
                )
            }
            if valid
            else None,
            messages=len(sim.all_scores),
            warnings=[
                "No provider selected. Fallback excluded."
                if "No provider selected" in x
                else x[:110]
                if x.startswith(
                    ("[WARN] No actions", "[WARN] Response unclear", "[WARN] No messages")
                )
                else "Simulator warning (details withheld)"
                for x in notes
            ],
            provider=provider or "none",
            scored=len(valid),
            unscored=len(sim.all_scores) - len(valid),
            mean_out_of_50=sum(s.total for s in valid) / len(valid) if valid else None,
        )
    return result
