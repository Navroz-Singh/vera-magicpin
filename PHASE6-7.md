# Vera · Phases 6 and 7

Extract over the existing Phase 5 project. Merge the folders and replace the nine included updates. If you edited them locally, save those edits before merging. No new dependency, API key or setup step is required.

## Verify with your Python 3.14 environment

```powershell
.\.venv\Scripts\python.exe -m tools.test_phase 07 --through
.\.venv\Scripts\python.exe -X utf8 -m tests.p07.demo
.\.venv\Scripts\python.exe -X utf8 bot.py
```

The demo runs separately from the server. It uses temporary generated contexts and simulated dates for a match reminder and a two-slot recall. The live server starts empty at http://127.0.0.1:8080/v1/healthz by default. The real judge and deployment remain later phases.

## Changes

The nine updates are bot.py, vera/strategies/base.py, vera/engine/__init__.py, vera/engine/compose.py, vera/policy/__init__.py, vera/rank/__init__.py, vera/render/__init__.py, vera/dialogue/core.py and tests/p05/test_live.py. Phase 5 still verifies selection for the original two strategies. The new full-corpus test checks mixed selection, ownership, action limits and retry behavior.

The new strategy and content modules cover 17 more merchant kinds and seven customer kinds. Customer previews and date-sensitive previews require a timezone-aware trigger.now or trigger.event_time. Live traffic uses tick.now and reply.received_at. Incomplete evidence can legitimately yield silence. Customer messages use the matching merchant identity. Slot choices preserve original positions and ISO instants. Choosing a time never books an appointment.

## Implementation choices

- The first customer language set is English, Hindi and Hinglish. Other preferences fall back to English. Parent and family routes use neutral copy.
- Business rules use conservative initial windows. Recall is within 30 days of the due date, refill is within seven days before the supplied estimate, and trial follow-up is within 30 days. Evening re-engagement uses 17:00–21:59 local time. Merchant proximity is within 10 km and 60 days of opening. A festival can be up to 200 days away. Unrecognized merchant events only qualify when a recent opening-hours change is independently confirmed. Unknown customer events are blocked.
- A research example cites an October issue but expires in May. The original is skipped. Its positive test uses a later valid event window. Appointment and soft-lapse positives use explicit test-only booking and consent facts. Test cases never change the supplied corpus.
- Merchant text can reference the supplied evidence. Customer text excludes merchant metrics, private medical details, and invented prices or availability. Use only the simulated judge. No bookings, real messages, payments or external account changes are performed.
