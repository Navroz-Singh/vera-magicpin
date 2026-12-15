"""Run a dated example against an isolated app, leaving any running bot untouched."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from httpx import ASGITransport, AsyncClient

from bot import build_app
from tools.data.corpus import generate


async def run():
    with TemporaryDirectory() as temp:
        dataset = generate(Path(temp) / "expanded")
    events = [
        next(v for k, v in dataset["triggers"].items() if k.startswith(code))
        for code in ("trg_004_", "trg_005_")
    ]
    merchant = dataset["merchants"][events[0]["merchant_id"]]
    cat = dataset["categories"][merchant["category_slug"]]
    now = "2026-04-26T10:00:00Z"
    async with AsyncClient(transport=ASGITransport(app=build_app()), base_url="http://demo") as c:

        async def post(route, data):
            r = await c.post("/v1/" + route, json=data)
            return r.raise_for_status().json()

        for scope, key, row in (
            ("category", "slug", cat),
            ("merchant", "merchant_id", merchant),
            *(("trigger", "id", e) for e in events),
        ):
            await post(
                "context",
                dict(scope=scope, context_id=row[key], payload=row, version=1, delivered_at=now),
            )
        tick = dict(now=now, available_triggers=[e["id"] for e in events])
        (a,) = (await post("tick", tick))["actions"]
        print("Vera —", a["body"])
        for i, message in enumerate(("YES", "STOP"), 1):
            print("Merchant —", message)
            answer = await post(
                "reply",
                dict(
                    conversation_id=a["conversation_id"],
                    from_role="merchant",
                    received_at=f"2026-04-26T10:0{i}:00Z",
                    turn_number=i,
                    message=message,
                ),
            )
            print("Vera —", answer.get("body", answer["action"]))
        tick["now"] = "2026-04-28T10:00:00Z"
        print("Actions after STOP", len((await post("tick", tick))["actions"]))
        await post("teardown", {})


if __name__ == "__main__":
    asyncio.run(run())
