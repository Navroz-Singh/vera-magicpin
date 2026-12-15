# Vera 0.9 · Conversations and language

Use your existing Python 3.14 environment. Stop the development server before copying the files. Save any local edits to the files listed below. Merge the ZIP contents into the project root alongside judge_simulator.py and replace the included updates. No dependency, dataset, credentials or configuration changes are needed.

## Verify and run

From PowerShell in the project root, run the commands below. The cumulative suite includes the two-process comparison and can take a little longer on Windows.

```powershell
.\.venv\Scripts\python.exe -m tools.test_phase 09 --through
.\.venv\Scripts\python.exe -X utf8 -m tests.p08.demo
.\.venv\Scripts\python.exe -X utf8 -m tools.compare
.\.venv\Scripts\python.exe -X utf8 bot.py
```

The demo uses isolated simulated traffic. The comparison prints a compact development report. The last command starts the local server at http://127.0.0.1:8080/v1/healthz. This process begins empty. Keep one worker. The metadata defaults remain local placeholders.

## Files replaced

- bot.py
- vera/content/__init__.py, customer.py and merchant.py
- vera/dialogue/core.py
- vera/engine/__init__.py and compose.py
- vera/policy/__init__.py and vera/render/__init__.py
- vera/store/memory.py and state.py

New dialogue, language, comparison and test modules accompany these updates. The existing wire models and API paths are unchanged.

## What to expect

A qualifying question or concern keeps the proposal available. A later acceptance delivers it once. A repeated HTTP request can replay the response without another state change. A different or older turn cannot replace it. A confirmed STOP takes priority. An explicit refusal of one topic leaves other topics available.

A new conversation ID can recover a known merchant only when the incoming identity matches stored context. Standalone approval without a proposal asks for the missing action. The bot never transfers a previous customer’s proposal to a new conversation. A business greeting waits four hours on first detection. Repeated automatic messages end the loop. Waiting never queues an outbound message. Free-form responses are generated only on genuine inbound requests. A new genuine inbound request reopens the reply window. Proactive sends still require a registered template.

Language preference is scoped to the recipient. A later explicit language instruction overrides earlier choices. English, Hindi and Hinglish have the broadest coverage. Tamil, Telugu, Kannada and Marathi have selected bilingual prompts. Some technical content stays in English. No translation service or remote model is used.

See docs/decisions/language-v0.9.md for the experiment and comparison boundaries. Phase 10 retains the unseen evaluation and official quality scoring.
