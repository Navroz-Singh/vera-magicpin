import asyncio
import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import TypeAdapter, ValidationError

from vera.contracts import wire as w
from vera.contracts.errors import install_error_handlers
from vera.contracts.schema import ROUTES, openapi

ROOT = Path(__file__).resolve().parents[2]

EXAMPLES = {
    "category": w.ContextPush,
    "merchant": w.ContextPush,
    "trigger": w.ContextPush,
    "customer": w.ContextPush,
    "new_category": w.ContextPush,
    "accepted": w.Accepted,
    "conflict": w.Conflict,
    "bad_request": w.BadRequest,
    "actions": w.TickResponse,
    "empty": w.TickResponse,
    "customer_actions": w.TickResponse,
    "tick": w.TickRequest,
    "health": w.Health,
    "metadata": w.Metadata,
    "reply": w.ReplyRequest,
    "short_reply": w.ReplyRequest,
    "send": w.ReplyResponse,
    "wait": w.ReplyResponse,
    "end": w.ReplyResponse,
    "teardown": w.TeardownRequest,
    "cleared": w.TeardownResponse,
}


@pytest.mark.parametrize("key", list(EXAMPLES))
def test_examples_round_trip(key, samples):
    adapter = TypeAdapter(EXAMPLES[key])
    obj = adapter.validate_json(json.dumps(samples[key], ensure_ascii=False))
    encoded = adapter.dump_json(obj, exclude_unset=True)
    assert adapter.validate_json(encoded) == obj
    decoded = json.loads(encoded)
    expected = samples[key].copy()
    # .123Z and .123000Z describe the same instant and precision in this example.
    if key == "accepted":
        assert datetime.fromisoformat(decoded.pop("stored_at")) == datetime.fromisoformat(
            expected.pop("stored_at")
        )
    assert decoded == expected


def test_all_real_inputs_round_trip():
    # Rehearse from a clean checkout even if Git ignored expanded/.
    import subprocess
    import sys

    with TemporaryDirectory() as tmp:
        output = Path(tmp) / "expanded"
        subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "dataset/generate_dataset.py",
                "--seed-dir",
                "dataset",
                "--out",
                str(output),
            ],
            cwd=ROOT,
            check=True,
        )
        for folder, scope, count in (
            ("categories", "category", 5),
            ("merchants", "merchant", 50),
            ("customers", "customer", 200),
            ("triggers", "trigger", 100),
        ):
            files = sorted((output / folder).glob("*.json"))
            assert len(files) == count
            for file in files:
                payload = json.loads(file.read_text(encoding="utf-8"))
                envelope = {
                    "scope": scope,
                    "version": 1,
                    "context_id": file.stem,
                    "payload": payload,
                    "delivered_at": "2026-04-26T10:00:00Z",
                }
                obj = w.CONTEXT.validate_python(envelope)
                assert obj.model_dump(mode="json", exclude_unset=True) == envelope


def test_variants_and_extensions(samples):
    c = samples["category"]
    c["payload"]["voice"]["taboos"] = ["guaranteed", "100%"]
    c["payload"]["future"] = {"new": [1, True, None, {"label": "₹299"}]}
    obj = w.CONTEXT.validate_python(c)
    assert "100%" in obj.payload.voice.forbidden_words
    assert "100% safe" in obj.payload.voice.forbidden_words
    assert obj.model_dump(mode="json", exclude_unset=True) == c
    t = samples["trigger"]
    raw = t["payload"]
    raw["kind"] = "unfamiliar_event"
    raw["payload"]["merchant_id"] = raw.pop("merchant_id")
    raw["payload"]["unknown"] = [1, None, "हैलो"]
    obj = w.CONTEXT.validate_python(t)
    assert obj.payload.target_merchant == samples["merchant"]["context_id"]
    assert obj.model_dump(mode="json", exclude_unset=True) == t
    raw["scope"] = "customer"
    raw.pop("customer_id")
    raw["payload"]["customer_id"] = "cx1"
    assert w.CONTEXT.validate_python(t).payload.target_customer == "cx1"


@pytest.mark.parametrize("name", ["merchant", "category", "trigger", "customer"])
def test_identifier_conflict(samples, name):
    with pytest.raises(ValidationError):
        w.CONTEXT.validate_python(dict(samples[name], context_id="wrong"))


@pytest.mark.parametrize(
    "case", ["conflict", "scope", "customer", "merchant", "urgency", "clock", "version", "flag"]
)
def test_invalid_context(samples, case):
    t = samples["trigger"]
    raw = t["payload"]
    match case:
        case "conflict":
            raw["payload"]["merchant_id"] = "different"
        case "scope":
            t["scope"] = "unknown"
        case "customer":
            raw["scope"] = "customer"
        case "merchant":
            raw.pop("merchant_id")
        case "urgency":
            raw["urgency"] = 6
        case "clock":
            t["delivered_at"] = "2026-04-26T10:00:00"
        case "version":
            t["version"] = "3"
        case "flag":
            t["version"] = True
    with pytest.raises(ValidationError):
        w.CONTEXT.validate_python(t)


def test_version_sequence(samples):
    current = None
    status = []
    for n in (1, 1, 3, 2):
        push = w.CONTEXT.validate_python(dict(samples["merchant"], version=n))
        conflict = w.version_conflict(push, current)
        if conflict is None:
            status.append(200)
            current = n
        else:
            status.append(409)
            assert conflict.current_version == current
    assert status == [200, 409, 200, 409] and current == 3


def test_every_action_field_is_required(samples):
    action = samples["actions"]["actions"][0]
    for key in action:
        with pytest.raises(ValidationError):
            w.Action.model_validate({k: v for k, v in action.items() if k != key})


@pytest.mark.parametrize(
    "update",
    [
        {"body": "  "},
        {"cta": "missing"},
        {"merchant_id": ""},
        {"customer_id": "other"},
        {"send_as": "merchant_on_behalf"},
        {"internal_score": 8},
    ],
)
def test_reject_broken_action(samples, update):
    with pytest.raises(ValidationError):
        w.Action.model_validate(samples["actions"]["actions"][0] | update)


def test_trigger_target_and_tick_limits(samples):
    event = w.CONTEXT.validate_python(samples["trigger"]).payload
    raw = samples["actions"]["actions"][0]
    w.Action.model_validate(raw).verify_target(event)
    with pytest.raises(ValueError):
        w.Action.model_validate(raw | {"merchant_id": "another"}).verify_target(event)
    actions = [dict(raw, conversation_id=f"c{i}") for i in range(21)]
    assert len(w.TickResponse(actions=actions[:20]).actions) == 20
    for invalid in (actions, [raw, raw]):
        with pytest.raises(ValidationError):
            w.TickResponse(actions=invalid)


@pytest.mark.parametrize(
    ("name", "update"),
    [
        ("wait", {"wait_seconds": 0}),
        ("wait", {"wait_seconds": False}),
        ("end", {"body": "unexpected"}),
        ("end", {"action": "skip"}),
        ("send", {"body": "\n"}),
        ("send", {"cta": None}),
        ("send", {"rationale": ""}),
        ("send", {"wait_seconds": 20}),
    ],
)
def test_reply_variants(samples, name, update):
    with pytest.raises(ValidationError):
        w.REPLY.validate_python(samples[name] | update)


def test_openapi_snapshot():
    actual = openapi()
    expected = json.loads((ROOT / "docs/api/openapi.v1.json").read_text(encoding="utf-8"))
    assert actual == expected, (
        "Public schema drift. Review the contract before updating its snapshot."
    )
    assert len(ROUTES) == 6 and sum(not route.optional for route in ROUTES) == 5
    assert len(actual["paths"]) == 6
    assert all(
        "422" not in op["responses"] for path in actual["paths"].values() for op in path.values()
    )

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                assert node["$ref"].split("/")[-1] in actual["components"]["schemas"]
            for value in node.values():
                walk(value)
        if isinstance(node, list):
            for value in node:
                walk(value)

    walk(actual)


@pytest.fixture
def client():
    app = FastAPI()
    install_error_handlers(app)

    @app.post("/v1/context")
    async def ctx(data: w.ContextPush):
        return data.context_id

    @app.post("/v1/reply")
    async def reply(data: w.ReplyRequest):
        return data.conversation_id

    @app.post("/v1/tick")
    async def tick(data: w.TickRequest):
        return data.available_triggers

    @app.post("/v1/teardown")
    async def clear(data: w.TeardownRequest | None = None):
        return w.TeardownResponse(cleared=True)

    with asyncio.Runner() as runner:
        transport = ASGITransport(app=app)
        session = AsyncClient(transport=transport, base_url="http://test")

        class Client:
            def get(self, *args, **kwargs):
                return runner.run(session.get(*args, **kwargs))

            def post(self, *args, **kwargs):
                return runner.run(session.post(*args, **kwargs))

        try:
            yield Client()
        finally:
            runner.run(session.aclose())


def test_http_success(client, samples):
    for kind in ("trigger", "customer", "merchant", "category"):
        r = client.post("/v1/context", json=samples[kind])
        assert r.status_code == 200 and r.json() == samples[kind]["context_id"]
    assert client.post("/v1/reply", json=samples["short_reply"]).status_code == 200
    assert client.post("/v1/tick", json=samples["tick"]).status_code == 200
    assert client.post("/v1/teardown").json() == {"cleared": True}
    assert client.get("/v1/absent").status_code == 404


@pytest.mark.parametrize("path", ["context", "tick", "reply", "teardown"])
def test_malformed_json(client, path):
    for blob in (b'{"leak":"private",', b"\xff\xfe\xff"):
        r = client.post("/v1/" + path, content=blob, headers={"Content-Type": "application/json"})
        assert r.status_code == 400
        assert "private" not in r.text
        assert w.BadRequest.model_validate(r.json()).accepted is False


def test_wrong_shape(client, samples):
    r = client.post("/v1/context", json=samples["customer"] | {"scope": "private"})
    assert r.status_code == 400 and r.json() == samples["bad_request"]
    r = client.post("/v1/reply", json=samples["reply"] | {"customer_id": "secret_customer"})
    assert r.status_code == 400 and "secret_customer" not in r.text
    assert client.post("/v1/tick", json={"now": "not a date"}).status_code == 400


def test_digest_reference_conflict(samples):
    raw = samples["trigger"]
    raw["payload"]["payload"]["top_item"] = {"id": "other"}
    with pytest.raises(ValidationError):
        w.CONTEXT.validate_python(raw)


@pytest.mark.parametrize(
    "name,model,field,value",
    [
        ("accepted", w.Accepted, "accepted", 1),
        ("conflict", w.Conflict, "accepted", 0),
        ("cleared", w.TeardownResponse, "cleared", 1),
    ],
)
def test_boolean_flags_must_be_json_booleans(samples, name, model, field, value):
    with pytest.raises(ValidationError):
        model.model_validate(samples[name] | {field: value})


def test_complete_fixture_set(samples):
    assert samples.keys() == EXAMPLES.keys()
    assert {r.path: r.method for r in ROUTES} == {
        "/v1/healthz": "GET",
        "/v1/metadata": "GET",
        "/v1/tick": "POST",
        "/v1/reply": "POST",
        "/v1/context": "POST",
        "/v1/teardown": "POST",
    }
