# Phase 03 · HTTP service and in-memory store

Extract into the existing project root. Use your Phase 01 Python 3.14 environment. No new packages, API keys, data generation commands or configuration are needed.

```powershell
.\.venv\Scripts\python.exe -m tools.test_phase 03
.\.venv\Scripts\python.exe -m tools.test_phase 03 --through
```

## Application boundary

The application starts empty. The factory is available as `vera.bootstrap.create_app`. Supply a validated Phase 02 `Metadata` object and both async handlers as keyword arguments. Each handler accepts the validated wire request and the same `MemoryStore` instance. Return a `TickResponse` or one of `Send`, `Wait` and `End`. You can pass a store constructed with a custom clock and a `Settings` instance. No real handler is registered in this patch. Phase 05 will supply them through the application entry point. Test handlers stay inside the HTTP tests.

The single-worker launcher is `vera.bootstrap.serve`. It accepts the same dependencies plus host and port. Use exactly one running process and replica. A restart drops every record. The store never loads fixtures, writes judge records to disk or sends real messages. The health and metadata routes perform no model calls.

## State handoff for Phases 04 and 05

- Use `await store.read_tick(request)` for an atomic snapshot of the listed triggers and their linked contexts, including missing records and competing recipients. Use `await store.read_reply(request)` for the saved thread, current owner contexts and exact retry receipt. A conflicting identity raises ValueError. Unknown standalone merchant replies require a supplied merchant ID. Unknown customer threads yield no inferred identity.
- `snapshot.records` contains the versioned payload for each scope and ID. A missing dependency has a null version and payload. Call `record.payload.unpack()` on a present record for a private copy. Use `State.of(snapshot)` from `vera.store` for the recipient histories, suppression keys, waits, declines, STOP state and thread. Check `tick_seen` before rendering. A suppressed tick returns zero actions.
- Before using a reply receipt, recheck current ownership and authorization. Respect subsequent STOP or revocation. A receipt is returned only for a matching fingerprint. No receipt plus an old turn number is a conflict, with a verified STOP handled separately. Intent and consent decisions belong to the policy and dialogue layers.
- Prepare all output outside the lock. Call `await store.commit(tick_commit(snapshot, request, response, plans=plans))`. Supply the selected plans in action order so the next reply has the saved promise. Record even a valid empty result to prevent overflow on an identical retry.
- For a reply, use `await store.commit(reply_commit(snapshot, request, response))`. Optional transition fields include `stop`, `decline`, `genuine`, `automatic_signature`, `fulfilled` and `notes`. Use `genuine=False` for auto-replies. Use `stop=True` only for a verified opt-out with an End response. Use `recipient=` for a verified standalone merchant. A Wait records a deadline without scheduling a message.
- Return new output only after a successful commit. A false result means no mutation occurred. Recheck a fresh snapshot once if appropriate and within budget. Never retry across a generation change. Clear runs invalidate snapshots and in-flight HTTP operations. Ignore late results. The store handles transaction integrity. Resolution, eligibility, priority and retry decisions stay with the later layers.

## End of a confirmed run

POST /v1/teardown accepts an empty body or an empty JSON object. It clears every record, conversation, history, suppression, wait and receipt together. It preserves process uptime. Shutdown also clears the store. Health checks never clear it.

If the judge omits teardown, run the following **only after confirming judging is over**, on the machine hosting the active worker. Use the actual local port. The command contacts the running process on loopback and verifies all four counts are zero.

```powershell
.\.venv\Scripts\python.exe -m vera.bootstrap.cleanup --port 8080 --confirmed-end
```

No cleanup command is needed after the automated tests.
