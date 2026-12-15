from dataclasses import FrozenInstanceError
from datetime import datetime
from unittest.mock import create_autospec

import pytest
from pydantic import ValidationError

from vera.contracts import domain as d
from vera.contracts import ports as p
from vera.contracts import wire as w


def recipient():
    return d.Recipient(merchant_id="m1")


@pytest.fixture
def snapshot():
    key = d.Key(scope="merchant", context_id="m1")
    missing = d.Key(scope="category", context_id="dentists")
    return d.Snapshot(
        generation=7,
        records=[
            d.Record(
                stamp=d.Version(key=key, version=3),
                payload=d.FrozenJSON.pack({"merchant_id": "m1"}),
            ),
            d.Record(stamp=d.Version(key=missing, version=None), payload=None),
        ],
        revisions=[d.Revision(recipient=recipient(), recipient_revision=4)],
    )


@pytest.fixture
def evidence(snapshot):
    return d.Evidence(
        source=snapshot.records[0].stamp,
        path="merchant_id",
        value=d.FrozenJSON.pack("m1"),
        allowed_use="merchant",
    )


@pytest.fixture
def plan(evidence):
    c = d.Candidate(
        recipient=recipient(),
        trigger_id="t1",
        purpose="review",
        action="draft",
        evidence=[evidence],
        expires_at=datetime.fromisoformat("2026-12-10T14:00:00Z"),
        urgency=3,
        follow_up="deliver_draft",
        suppression_key="listing:m1:01",
    )
    return d.Plan(
        candidate=c,
        send_as="vera",
        intent="offer_draft",
        claims=[evidence],
        language="en",
        template_name="listing_v1",
        cta="binary_yes_no",
        promised_action="draft",
    )


def test_frozen_data(snapshot):
    source = {"nested": [1, 2, 3]}
    value = d.FrozenJSON.pack(source)
    source["nested"].clear()
    value.unpack()["nested"].append(4)
    assert value.unpack() == {"nested": [1, 2, 3]}
    with pytest.raises(ValidationError):
        snapshot.records[0].stamp.version = 5
    with pytest.raises(ValidationError):
        snapshot.revisions[0].recipient.customer_id = "other"
    assert isinstance(snapshot.records, tuple)
    with pytest.raises(ValueError):
        d.FrozenJSON.pack(float("nan"))


def test_invalid_snapshot(snapshot):
    with pytest.raises(ValidationError):
        d.Snapshot(generation=0, records=snapshot.records * 2)
    with pytest.raises(ValidationError):
        d.Record(stamp=snapshot.records[1].stamp, payload=d.FrozenJSON.pack({}))
    with pytest.raises(ValidationError):
        d.Revision(recipient=recipient(), recipient_revision=1, conversation_id="orphan")


def test_public_conversion(plan):
    draft = d.Draft(
        body="Want a listing draft?", template_params=["Clinic"], rationale="Offer a review"
    )
    action = draft.as_action(plan, "conversation")
    assert action.customer_id is None and action.send_as == "vera"
    assert not (
        {"evidence", "intent", "claims", "language", "recipient", "generation"}
        & action.model_dump().keys()
    )
    action.template_params.append("changed")
    assert draft.template_params == ("Clinic",)


def test_policy_boundary(plan):
    for change in ({"promised_action": "publish"}, {"send_as": "merchant_on_behalf"}):
        with pytest.raises(ValidationError):
            d.Plan.model_validate(plan.model_dump() | change)
    obj = plan.model_dump()
    obj["claims"][0]["allowed_use"] = "internal"
    obj["candidate"]["evidence"][0]["allowed_use"] = "internal"
    with pytest.raises(ValidationError):
        d.Plan.model_validate(obj)


def test_identity_recovery(samples):
    raw = samples["short_reply"]
    convo = d.Conversation(
        conversation_id=raw["conversation_id"], recipient=recipient(), revision=1
    )
    assert convo.verify_reply(w.ReplyRequest.model_validate(raw)) == recipient()
    for item in ({"from_role": "customer"}, {"merchant_id": "other"}, {"conversation_id": "other"}):
        with pytest.raises(ValueError):
            convo.verify_reply(w.ReplyRequest.model_validate(raw | item))
    customer = d.Recipient(merchant_id="m1", customer_id="c1")
    conv = d.Conversation(conversation_id=raw["conversation_id"], recipient=customer, revision=1)
    reply = w.ReplyRequest.model_validate(raw | {"from_role": "customer"})
    assert conv.verify_reply(reply) == customer
    with pytest.raises(ValueError):
        conv.verify_reply(
            w.ReplyRequest.model_validate(raw | {"from_role": "customer", "customer_id": "c2"})
        )


@pytest.mark.parametrize("kind", ["send", "wait", "end"])
def test_turn_commit(samples, snapshot, kind):
    result = d.TurnResult.model_validate(samples[kind])
    response = result.to_wire()
    assert response.model_dump() == samples[kind]
    change = d.Commit.capture(
        snapshot, receipt_key="conv:2", changes={"turn": 2}, response=response
    )
    assert change.response.unpack() == samples[kind] and change.operation == "reply"
    assert change.expected_versions[1].version is None
    assert change.expected_revisions[0].recipient_revision == 4
    assert change.generation == 7


def test_skip_not_send(snapshot):
    with pytest.raises(ValidationError):
        d.TurnResult(action="skip", rationale="internal")
    with pytest.raises(ValidationError):
        d.TurnResult(action="end", body="bad", rationale="internal")
    with pytest.raises(ValidationError):
        d.TurnResult(action="wait", rationale="pause")
    c = d.Commit.capture(
        snapshot, receipt_key="tick:1", changes={}, response=w.TickResponse(actions=[])
    )
    assert c.operation == "tick" and c.response.unpack() == {"actions": []}


class ExampleStrategy:
    kind = "test"
    purpose = "discovery"

    def __init__(self, scope="merchant"):
        self.scope = scope

    def propose(self, context):
        return d.Skip(reason="Fixture")

    def plan(self, candidate, context):
        return d.Skip(reason="Fixture")


def test_duplicate_registration():
    with pytest.raises(ValueError, match="Duplicate"):
        p.StrategyRegistry([ExampleStrategy(), ExampleStrategy()])
    a, b = ExampleStrategy(), ExampleStrategy("customer")
    registry = p.StrategyRegistry([a, b])
    assert registry.lookup("merchant", "test") is a
    assert registry.lookup("customer", "test") is b
    assert registry.lookup("customer", "unknown") is None


def test_startup_bindings():
    args = dict(
        clock=create_autospec(p.Clock, instance=True),
        settings=p.Settings(),
        store=create_autospec(p.Store, instance=True),
        resolver=create_autospec(p.Resolver, instance=True),
        policy=create_autospec(p.Policy, instance=True),
        registry=p.StrategyRegistry([]),
        ranker=create_autospec(p.Ranker, instance=True),
        renderer=create_autospec(p.Renderer, instance=True),
        validator=create_autospec(p.Validator, instance=True),
        reply_router=create_autospec(p.ReplyRouter, instance=True),
    )
    bindings = p.Bindings(**args)
    with pytest.raises(FrozenInstanceError):
        bindings.registry = p.StrategyRegistry([])
    with pytest.raises(TypeError):
        p.Bindings(**(args | {"store": None}))
    with pytest.raises(TypeError):
        p.Bindings(**(args | {"clock": [args["clock"], args["clock"]]}))
    with pytest.raises(ValidationError):
        p.Settings(max_actions=21)
