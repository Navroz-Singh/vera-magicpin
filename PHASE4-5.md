# Vera · Phases 4 and 5

Merge the archive into the existing project root beside judge_simulator.py. Keep the current Python 3.14 environment. All dependencies come from Phase 1.

## Verify and preview

Run in PowerShell from the project root.

```powershell
.\.venv\Scripts\python.exe -m tools.test_phase 05 --through
.\.venv\Scripts\python.exe -X utf8 -m tests.p05.demo
```

The demo uses an isolated HTTP app, generates temporary data and replays 26 April 2026. It shows Bharat's competing triggers, the winning checklist proposal, acceptance, STOP and a later tick. The date matters because the examples expire. The demo leaves a running service untouched.

## Run locally

```powershell
.\.venv\Scripts\python.exe -X utf8 bot.py
```

Open http://127.0.0.1:8080/v1/healthz in a browser. Initial counts are zero. Use a single worker. Stop with Ctrl+C. The service starts empty and consumes only pushed data. No model key is needed. Metadata defaults are for local development. Configure VERA_TEAM, VERA_MEMBER, VERA_EMAIL and VERA_SUBMITTED_AT before a future submission. PORT defaults to 8080.

## Integration

- vera/resolve joins records by ID and provides versioned evidence. ISO instants take precedence over labels. India uses UTC+05:30 even on Windows installations without a timezone database.
- vera/policy handles consent, authorized delivery routes, contact history and separate inbound checks. It does not send messages. The supported merchant strategies do not open customer conversations.
- vera/strategies/base.py registers perf_dip and renewal_due. The initial renewal window is 0 to 30 days for an active plan. Conflicting terms suppress the claim. An unmatched or unsupported trigger is skipped.
- vera/engine selects eligible proposals, ranks and validates them, and commits actions with their plans. The reply router fulfills saved proposals, waits 24 hours on LATER and blocks further outreach on STOP. Wait creates no scheduled message. Additional merchant kinds, customer strategies and broader dialogue are covered in Phases 6 through 8.
- Import compose from bot for a pure four-input preview. It returns the five public draft fields or None when unsupported. An optional trigger.now timestamp anchors relative language. Preview never reserves a send. Use the HTTP routes for delivery decisions, consent checks and retries.
- The packaged tests cover all five required routes and optional teardown. The full local benchmark and public deployment remain later phases.
