"""Local launcher and public four-input composer. No seed data is read at startup."""

import os
from datetime import UTC, datetime

from vera.bootstrap import create_app
from vera.contracts.wire import Metadata
from vera.engine import Engine, bindings
from vera.engine.compose import compose
from vera.release import VERSION, fingerprint
from vera.release import identity as release_identity
from vera.store import MemoryStore

__all__ = ["app", "build_app", "compose"]


def build_app(*, metadata=None, settings=None):
    store = MemoryStore()
    components = bindings(store, settings)
    engine = Engine(components)
    if not metadata and os.getenv("VERA_PUBLIC") == "1":
        release_identity()
    identity = metadata or Metadata(
        team_name=os.getenv("VERA_TEAM", "Vera Local"),
        team_members=[os.getenv("VERA_MEMBER", "Local developer")],
        model="Deterministic multilingual templates, offline rules v0.9",
        approach="Versioned facts, recipient policy, deterministic ranking and conversational state. No live model calls.",
        contact_email=os.getenv("VERA_EMAIL", "local@example.invalid"),
        version=VERSION,
        submitted_at=os.getenv("VERA_SUBMITTED_AT") or datetime.now(UTC),
    )
    return create_app(
        metadata=identity,
        store=store,
        settings=components.settings,
        tick=engine.tick,
        reply=engine.reply,
    )


app = build_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host="0.0.0.0" if os.getenv("VERA_BIND_ALL") == "1" else "127.0.0.1",
        port=int(os.getenv("PORT", "8080")),
        headers=[("X-Vera-Release", fingerprint()), ("Cache-Control", "no-store")],
        workers=1,
        # Isolate request context even when large bodies resume the socket reader.
        reset_contextvars=True,
        reload=False,
        access_log=False,
        lifespan="on",
    )
