"""Local conversation demo. No running server, secrets, or external messages."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from tests.p06.cases import app, example, reply, tick
from tools.data.corpus import generate


async def main():
    with TemporaryDirectory() as folder:
        row = example(generate(Path(folder) / "data"), 4)
    async with app(row) as c:
        (a,) = await tick(c, row)
        print("Vera  ", a.body)
        for i, message in enumerate(
            (
                "Why did calls fall?",
                "Does it cost anything?",
                "OK let's do it. What's next?",
                "STOP",
            ),
            1,
        ):
            print("Owner ", message)
            result = await reply(c, row, a, message, i)
            print("Vera  ", getattr(result, "body", result.action))
    async with app(row) as c:
        outcomes = []
        for n in range(1, 5):
            stub = SimpleNamespace(customer_id=None, conversation_id=f"automatic-{n}")
            r = await reply(
                c,
                row,
                stub,
                "Thank you for contacting us! Our team will respond shortly.",
                n,
                merchant_id=row["merchant"]["merchant_id"],
            )
            outcomes.append(r.action)
        print("Repeated greeting across four IDs →", " → ".join(outcomes))


if __name__ == "__main__":
    asyncio.run(main())
