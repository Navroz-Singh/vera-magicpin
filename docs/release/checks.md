# Release checks • 0.12.0

**Build SHA-256** `7b3e4494bcc8192953b1fa1a29234dfa0d2a6b0af618a92daa229ff6e2104f97`

The hash covers the normalized paths and LF contents of bot.py, .python-version, deploy/runtime.lock and the Vera Python modules. The release contains 42 runtime files. The service returns this hash in X-Vera-Release. It identifies the source and lockfile, not the host or environment variables. Save the staged folder before releasing. The native package replaces the container step in the original plan.

## Reproduce locally

Run from the project root in PowerShell. Each check starts disposable local services on available ports. No external URL or LLM credentials are used by default.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -m tools.test_phase 12 --through
& $python -X utf8 -m tools.replay --seed 183c2dc6549bd59a
& $python -X utf8 -m tools.load
& $python -X utf8 -m tools.load --soak
```

The final command takes about 62 minutes. It includes a burst, a one-minute settle, a real 60-minute window, regular probes, memory samples and a cold restart. Keep the machine awake. Check `reports/soak.json` for the same candidate, passed and soak_completed both true, and window.real_minutes equal to 60. The quick run writes a separate load.json and never counts as the hour. Compare measurements on the actual deployment machine. Run these commands before putting the bot online.

## Evaluation

[Quality report](quality.json) · [30 sanitized pair decisions](pairs.jsonl) · [Accelerated HTTP report](load.json) · [Local HTTPS rehearsal](tls-local.json)

| Local set | Sends | Skips | Wrong decisions |
| --- | ---: | ---: | ---: |
| Canonical pairs | 17 | 13 | 0 |
| Expanded triggers | 30 | 70 | 0 |
| One supported example per kind | 26 | 0 | 0 |
| One blocked example per kind | 0 | 26 | 0 |
| Held-out variants, now regression cases | 4 | 6 | 0 |
| Changed identities and consent controls | 10 | 10 | 0 |

These are overlapping fixture checks under locally assigned expectations, not an estimate of contest accuracy. The report includes the category, audience and kind breakdown. Trigger 98 exposed a gym discovery prompt that previously failed. The regression admits the class prompt only for gyms. A separate reserve exercises all five categories across both audiences. Omit `--seed` to generate new identities and amounts. This is a synthetic regression set and has not been independently judged.

Review of the ten eligible reserve examples found the changed price and appointment time reflected correctly. The refill reminder left out drug names. The trial follow-up used the parent route. A generic YES to an open-ended salon question produced a broad draft without a named service. The bilingual trial message still uses English for some details. These are qualitative observations. No numerical rating was assigned.

## Interpreting the simulator

The supplied simulator uses the wall clock and the 25 seeds. All had expired by 15 December 2026. Its full and short scenarios yielded zero actions. The “all” scenario focuses on replies. In addition, the original full scenario omits customer context uploads. The separate dated_diagnostic run feeds the simulator a 26 April 2026 clock in memory and produced 13 messages. It leaves the source, seed dates, eligibility rules and real service clock intact. All 13 provider warnings in that run came from offline scoring. The simulator’s fallback counts are excluded. A nonzero model score on the original current-date simulator remains unresolved. Ask the organizer for updated seeds or a supported evaluation timestamp if required.

For an optional local model check, install [Ollama for Windows](https://docs.ollama.com/windows), keep it running and use the [3B model](https://ollama.com/library/llama3.2:3b) if your machine has capacity for the roughly 2 GB download.

```powershell
ollama pull llama3.2:3b
$env:JUDGE_MODEL = "llama3.2:3b"
.\.venv\Scripts\python.exe -X utf8 -m tools.replay --provider ollama
```

Inspect `reports/quality.json` under simulator. Check scored and unscored for each pass. A historical local score cannot establish the official result. Vera itself never uses a model provider.

## Reliability and handover

The accelerated HTTP run on Linux and Python 3.14.11 handled 748 requests, including 100 calls at roughly 10/s and 500,000-byte bodies. There were zero failed health checks, timeouts, duplicate sends or budget overruns. A 24-recipient test returned 20 actions, none on an identical retry and 4 on the next tick. The simulated hour loaded 255 contexts and confirmed 20 new actions. See the raw timing distributions in load.json. These measurements exclude public internet latency.

A large upload followed by teardown exposed a context leak between requests on a reused connection. With fresh request contexts enabled, 100 consecutive reset cycles passed. The staged release also passed two synthetic flows over a local TLS connection with only the locked runtime packages installed, followed by a 60-second empty-state check. A local rollback from 0.12.0 to 0.9.0 and back succeeded with a fresh state each time. Use the new build for evaluation.

Public deployment, verification on the actual host, submission, receipt, monitoring and final cleanup remain operator steps. Record the URL, build hash, verification time and receipt privately. Follow [the runbook](../../PHASE10-12.md). Keep aggregate counts only. Never store judge payloads, API keys or personal contact details in the report.
