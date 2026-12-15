"""HTTP adapters for the frozen Phase 02 wire contract."""

import json
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from inspect import iscoroutinefunction, signature

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import TypeAdapter, ValidationError

from vera.contracts import wire as w
from vera.contracts.errors import bad_request, install_error_handlers
from vera.contracts.ports import Settings
from vera.contracts.schema import openapi
from vera.store import MemoryStore, RunEnded

type TickHandler = Callable[[w.TickRequest, MemoryStore], Awaitable[w.TickResponse]]
type ReplyHandler = Callable[[w.ReplyRequest, MemoryStore], Awaitable[w.ReplyResponse]]
_TICK = TypeAdapter(w.TickRequest)
_REPLY = TypeAdapter(w.ReplyRequest)
_TEARDOWN = TypeAdapter(w.TeardownRequest)


def _object(fields):
    obj = dict(fields)
    if len(fields) != len(obj):
        raise ValueError("Duplicate JSON key")
    return obj


def _invalid(_):
    raise ValueError("Invalid JSON number")


async def _body(request, adapter, limit=None):
    raw = bytearray()
    async for chunk in request.stream():
        if limit is not None and len(raw) + len(chunk) > limit:
            raise RequestValidationError([{"type": "too_large"}])
        raw.extend(chunk)
    if not raw and adapter is _TEARDOWN:
        return w.TeardownRequest()
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_invalid)
        # json.loads accepts isolated UTF-16 surrogates in escaped extension fields.
        # Check escaped text before it can enter a snapshot or a response.
        if b"\\u" in raw:
            json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError):
        raise RequestValidationError([{"type": "json_invalid"}]) from None
    try:
        return adapter.validate_python(data)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_input=False), body=data) from None


def _check_handler(name, handler):
    if not (
        iscoroutinefunction(handler)
        or (callable(handler) and iscoroutinefunction(handler.__call__))
    ):
        raise TypeError(f"{name} must be an async handler")
    signature(handler).bind(None, None)


def create_app(
    *,
    metadata: w.Metadata,
    tick: TickHandler,
    reply: ReplyHandler,
    store: MemoryStore | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    """Hand each handler the validated request and this application's only store."""
    _check_handler("tick", tick)
    _check_handler("reply", reply)
    identity = w.Metadata.model_validate(metadata).model_copy(deep=True)
    config = settings if settings is not None else Settings()
    db = store if store is not None else MemoryStore()
    if not isinstance(db, MemoryStore) or not isinstance(config, Settings):
        raise TypeError("Invalid store or settings")
    started = db.clock.monotonic()

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            await db.clear()

    app = FastAPI(
        lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False
    )
    app.openapi = openapi
    app.state.store = db
    install_error_handlers(app)

    @app.get("/v1/healthz", response_model=w.Health)
    async def health():
        counts = await db.counts()
        return w.Health(
            status="ok",
            uptime_seconds=max(0, int(db.clock.monotonic() - started)),
            contexts_loaded=counts,
        )

    @app.get("/v1/metadata", response_model=w.Metadata)
    async def details():
        return identity

    @app.post("/v1/context", response_model=w.Accepted)
    async def context(request: Request):
        try:
            with db.request_scope():
                push = await _body(request, w.CONTEXT, config.max_context_bytes)
                result = await db.upsert(push)
        except RunEnded:
            return bad_request("run_ended", "The run ended during this request.")
        if isinstance(result, w.Conflict):
            return JSONResponse(status_code=409, content=result.model_dump(mode="json"))
        return result

    @app.post("/v1/tick", response_model=w.TickResponse)
    async def on_tick(request: Request):
        try:
            with db.request_scope() as generation:
                body = await _body(request, _TICK)
                if generation == db.generation:
                    result = await tick(body, db)
                    if generation == db.generation:
                        result = w.TickResponse.model_validate(result)
                        if len(result.actions) > config.max_actions:
                            raise ValueError("Handler exceeded the configured action limit")
                        return result
        except RunEnded:
            pass
        return w.TickResponse(actions=[])

    @app.post("/v1/reply", response_model=w.ReplyResponse)
    async def on_reply(request: Request):
        try:
            with db.request_scope() as generation:
                body = await _body(request, _REPLY)
                if generation == db.generation:
                    result = await reply(body, db)
                    if generation == db.generation:
                        return w.REPLY.validate_python(result)
        except RunEnded:
            pass
        return w.End(action="end", rationale="The run has ended.")

    @app.post("/v1/teardown", response_model=w.TeardownResponse)
    async def teardown(request: Request):
        try:
            with db.request_scope():
                await _body(request, _TEARDOWN)
                await db.clear()
        except RunEnded:
            # A concurrent teardown already cleared the original generation.
            pass
        return w.TeardownResponse(cleared=True)

    return app
