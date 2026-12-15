"""Single-worker entry point. The real engine supplies both handlers in Phase 05."""

from vera.contracts.ports import Settings
from vera.contracts.wire import Metadata
from vera.http import ReplyHandler, TickHandler, create_app
from vera.store import MemoryStore


def serve(
    *,
    metadata: Metadata,
    tick: TickHandler,
    reply: ReplyHandler,
    store: MemoryStore | None = None,
    settings: Settings | None = None,
    host: str = "127.0.0.1",
    port: int = 8080,
) -> None:
    app = create_app(metadata=metadata, tick=tick, reply=reply, store=store, settings=settings)
    import uvicorn

    uvicorn.run(
        app,
        host=host,
        port=port,
        workers=1,
        reset_contextvars=True,
        reload=False,
        access_log=False,
        lifespan="on",
    )


__all__ = ["create_app", "serve"]
