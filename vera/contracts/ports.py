"""Async store boundary. Planning is pure, rendering and dialogue may await I/O."""

from collections.abc import Iterable
from dataclasses import dataclass, fields
from datetime import datetime
from types import MappingProxyType
from typing import Protocol, runtime_checkable

from pydantic import Field

from .domain import (
    Candidate,
    Commit,
    Conversation,
    Draft,
    Eligible,
    Key,
    Plan,
    Recipient,
    Resolved,
    Skip,
    Snapshot,
    TurnResult,
    Value,
)
from .wire import Accepted, Audience, Conflict, ContextPush, Counts, ReplyRequest


class Settings(Value):
    max_actions: int = Field(default=20, strict=True, ge=1, le=20)
    budget_seconds: float = Field(default=9.0, gt=0, lt=30)
    max_context_bytes: int = Field(default=500_000, strict=True, gt=0, le=500_000)


@runtime_checkable
class Clock(Protocol):
    def utcnow(self) -> datetime: ...
    def monotonic(self) -> float: ...


@runtime_checkable
class Store(Protocol):
    async def upsert(self, push: ContextPush) -> Accepted | Conflict: ...
    async def read(
        self,
        keys: tuple[Key, ...],
        *,
        recipients: tuple[Recipient, ...] = (),
        conversation_id: str | None = None,
    ) -> Snapshot: ...
    async def counts(self) -> Counts: ...
    async def commit(self, change: Commit) -> bool: ...
    async def clear(self) -> None: ...


@runtime_checkable
class Resolver(Protocol):
    def resolve(
        self, snapshot: Snapshot, trigger_id: str, event_time: datetime
    ) -> Resolved | Skip: ...


@runtime_checkable
class Policy(Protocol):
    def authorize(self, context: Resolved, snapshot: Snapshot, purpose: str) -> Eligible | Skip: ...
    def allow_reply(
        self, reply: ReplyRequest, conversation: Conversation, snapshot: Snapshot
    ) -> Skip | None: ...


@runtime_checkable
class Strategy(Protocol):
    @property
    def scope(self) -> Audience: ...
    @property
    def kind(self) -> str: ...
    @property
    def purpose(self) -> str: ...
    def propose(self, context: Eligible) -> Candidate | Skip: ...
    def plan(self, candidate: Candidate, context: Eligible) -> Plan | Skip: ...


@runtime_checkable
class Registry(Protocol):
    def lookup(self, scope: Audience, kind: str) -> Strategy | None: ...


class StrategyRegistry:
    def __init__(self, items: Iterable[Strategy]):
        registered = {}
        for item in items:
            if not isinstance(item, Strategy) or item.scope not in ("merchant", "customer"):
                raise TypeError("Expected a strategy with a valid scope")
            if any(
                not isinstance(v, str) or not v.strip() or v != v.strip()
                for v in (item.kind, item.purpose)
            ):
                raise ValueError("Invalid strategy key or purpose")
            key = (item.scope, item.kind)
            if key in registered:
                raise ValueError(f"Duplicate strategy {key}")
            registered[key] = item
        self._items = MappingProxyType(registered)

    def lookup(self, scope: Audience, kind: str) -> Strategy | None:
        return self._items.get((scope, kind))


@runtime_checkable
class Ranker(Protocol):
    def rank(
        self, candidates: tuple[Candidate, ...], snapshot: Snapshot, event_time: datetime
    ) -> tuple[Candidate, ...]: ...


@runtime_checkable
class Renderer(Protocol):
    async def render(self, plan: Plan, *, fallback: bool = False) -> Draft: ...


@runtime_checkable
class Validator(Protocol):
    def validate(self, plan: Plan, draft: Draft, snapshot: Snapshot) -> Draft | Skip: ...


@runtime_checkable
class ReplyRouter(Protocol):
    async def route(
        self, reply: ReplyRequest, conversation: Conversation | None, snapshot: Snapshot
    ) -> TurnResult: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class Bindings:
    """Construct once at application startup. Exactly one instance for every required role."""

    clock: Clock
    settings: Settings
    store: Store
    resolver: Resolver
    policy: Policy
    registry: Registry
    ranker: Ranker
    renderer: Renderer
    validator: Validator
    reply_router: ReplyRouter

    def __post_init__(self):
        for f in fields(self):
            if not isinstance(getattr(self, f.name), f.type):
                raise TypeError(f"Invalid binding for {f.name}")
