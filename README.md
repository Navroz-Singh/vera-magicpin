# Vera • magicpin challenge

Vera decides whether a WhatsApp-style message would help a merchant or customer, drafts it and handles the simulated replies. The bot makes no external calls and sends no real messages.

## Run

Use Python 3.14. From a clean checkout run `py -3.14 setup_phase1.py` on Windows, or `python3.14 setup_phase1.py` on Linux. With the existing environment, run `.\.venv\Scripts\python.exe -X utf8 bot.py` for a local preview. Use `.venv/bin/python` on Linux. See [PHASE10-12.md](PHASE10-12.md) for the free HTTPS setup and release checks.

## API

| Method and route | Purpose |
| --- | --- |
| GET /v1/healthz | Uptime and counts for all four context types |
| GET /v1/metadata | Public entrant and release details |
| POST /v1/context | Store the latest version. Equal and older versions return 409 without changing state, per example 1.5. |
| POST /v1/tick | Rank eligible events and return up to 20 actions |
| POST /v1/reply | Continue the conversation with send, wait or end |
| POST /v1/teardown | Clear the whole run after evaluation or an isolated rehearsal |

## Decisions and trade-offs

The service joins pushed records by ID, checks consent, time and suppression, and ranks candidates before drafting. It rechecks versions before committing. STOP takes priority. Deterministic rules cover 19 merchant and 7 customer trigger kinds. The renderer can retry once with simpler phrasing. Unsupported claims or missing permissions can result in silence. This avoids model latency and charges. Unusual phrasing and languages beyond English, Hindi and Hinglish have more limited coverage.

One process holds all judge state in memory. Use one replica, no reload. Restarting loses all context. Public routes have no login. Treat the endpoint as temporary and use synthetic data only. Access logging is off in the bot. Hosting providers may keep separate traffic logs.

## Local evidence

455 tests passed on Linux with Python 3.14.11. Across 212 overlapping fixture checks, 87 sends and 125 skips matched local expectations. The accelerated run handled 748 HTTP requests without errors or timeouts. Both HTTPS rehearsals ran locally. The supplied simulator had no eligible seeds on 15 December 2026. A separate historical run produced 13 messages. No model score or official result is claimed. See [release evidence](docs/release/checks.md).
