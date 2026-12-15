# Vera · Phase 02 contracts · v1.0.0

This archive is additive. Copy its three directories into the existing project root alongside dataset/, preserving your Python 3.14 environment and Phase 01 files. It adds no dependency, production server or application entry point.

## Verify from the project root

In Windows PowerShell use the interpreter already installed for Phase 01.

```powershell
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m tools.test_phase 02
.\.venv\Scripts\python.exe -m tools.test_phase 02 --through
```

The first suite has 75 tests. Combined with the original 19 Phase 01 cases this gives 94 tests. Custom Phase 01 tests can change the combined count. The setup script from the old 3.12 distribution is unnecessary. No key, network service or running Uvicorn process is needed. The contract tests use the existing FastAPI, Pydantic v2, HTTPX and pytest installation.

## File map

| New location | Responsibility |
|---|---|
| vera/__init__.py and vera/contracts/__init__.py | Side-effect-free package and interface version |
| vera/contracts/wire.py | Public Pydantic models, discriminated unions, version check and trigger/recipient consistency |
| vera/contracts/errors.py | Reusable FastAPI validation handlers. No server starts here |
| vera/contracts/domain.py | Immutable snapshots, evidence, decisions, dialogue and atomic commit inputs |
| vera/contracts/ports.py | Structural interfaces, validated settings, startup bindings and strategy registry |
| vera/contracts/schema.py | The method/path inventory and OpenAPI 3.1 generator |
| docs/api/openapi.v1.json | Reviewed public schema snapshot |
| tests/p02/ | JSON fixtures, in-process HTTP tests, complete corpus checks and internal contract tests |

## Public boundary

| Method and path | Input | Successful output | Other responses |
|---|---|---|---|
| GET /v1/healthz | No body | Health | — |
| GET /v1/metadata | No body | Metadata | — |
| POST /v1/context | ContextPush | Accepted | 400 BadRequest, 409 Conflict |
| POST /v1/tick | TickRequest | TickResponse, including an empty list | 400 BadRequest |
| POST /v1/reply | ReplyRequest | ReplyResponse, one of Send, Wait or End | 400 BadRequest |
| POST /v1/teardown | Optional empty object or no body | TeardownResponse | 400 BadRequest |

Teardown is optional. The testing brief does not specify a success body, so this project uses a single boolean named cleared. Public responses forbid undeclared fields. The actor and cross-record constraints in Python supplement the schema. Each tick action must have a customer_id field, null for a merchant. The sender is vera for merchant recipients and merchant_on_behalf for customers. One tick may contain up to 20 unique conversation IDs. Cross-tick uniqueness is a store responsibility.

Inputs retain new JSON fields. The context envelope and nested routing identifiers must agree. Supported trigger references may occur at the trigger level or inside its payload. Both vocab_taboo and taboos are retained. Voice.forbidden_words combines them. An omitted identity on a reply must be verified against stored conversation ownership. It is never permission to guess the recipient. Timestamps need an offset. Use model_dump(mode="json", exclude_unset=True) to preserve omission semantics. UTC strings may serialize with equivalent fractional-second precision.

## Phase 03 integration

1. Construct the app in Phase 03. Install install_error_handlers(app) from vera.contracts.errors before accepting requests. Use the types and HTTP status codes above for route annotations and response models. Never expose rejected bodies, raw exception details or private fields.
2. In the store use (push.scope, push.context_id) as the key. Compare via version_conflict(push, current_version) inside the same critical section as the replacement. If a conflict is returned, leave the record unchanged and explicitly send status 409. Both the equal and older versions follow example 1.5. Higher versions replace the entire record. The handler utility does not perform storage.
3. Read snapshots with versions for all dependencies including missing records and losing candidates. Freeze nested data with FrozenJSON.pack. Give each reader a fresh copy via unpack. Verify generation, versions, state revisions, receipt identity and suppression on commit. Run generation changes on teardown. Settings.max_context_bytes is the proposed 500,000-byte envelope cap. Enforce it on actual request bytes in Phase 03. Use simulated times for decisions, monotonic time for budgets.
4. Bind one implementation per port. StrategyRegistry keys are (scope, kind). Duplicate keys fail immediately. Register only existing strategies. Construct complete Bindings when real handlers are ready. Phase 03 may use test doubles for unavailable handlers in tests only. Structural protocol checks confirm presence of members. Their behavior is tested by the implementing phase.
5. Use Conversation.verify_reply with a trusted conversation before accepting omitted IDs. Resolve unknown conversation recovery separately. Draft.as_action and TurnResult.to_wire are explicit public conversions. Skip remains internal. The full runtime resolver, eligibility policies, composer and dialogue decisions belong to later phases.

## Example of using the contract without a server

```python
import json
from pathlib import Path
from vera.contracts.wire import CONTEXT, REPLY, TickResponse, version_conflict

examples = json.loads(Path("tests/p02/examples.json").read_text(encoding="utf-8"))
push = CONTEXT.validate_python(examples["trigger"])
assert push.payload.target_merchant == examples["merchant"]["context_id"]
assert version_conflict(push, push.version).reason == "stale_version"
assert TickResponse.model_validate(examples["empty"]).actions == []
assert REPLY.validate_python(examples["wait"]).wait_seconds == 14400
```

## Test and change policy

The complete input examples come from examples/api-call-examples.md. The abbreviated customer example is completed in the test fixture with the supplied Priya customer and a separate scenario timestamp. Examples verify transport shapes only. They are never approved factual claims or reusable outbound messages. The suite generates 355 full context pushes in a temporary directory and checks lossless parsing. It does not overwrite expanded/ or run the judge.

The snapshot test flags changes to the published schema. Inspect changes before accepting them. For a proposed revision run the following from the project root using a UTF-8 write rather than shell redirection.

```powershell
.\.venv\Scripts\python.exe -c "from vera.contracts.schema import openapi; import json, pathlib; pathlib.Path('openapi.proposed.json').write_text(json.dumps(openapi(), sort_keys=True, ensure_ascii=False, indent=2)+chr(10), encoding='utf-8')"
```

Review the diff against docs/api/openapi.v1.json, update the version and consumer tests together, and rerun the cumulative suite. Do not regenerate a passing snapshot blindly. The official portal defines the five public routes. challenge-testing-brief.md and the supplied examples define the detailed payloads.
