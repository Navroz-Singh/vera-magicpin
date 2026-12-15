"""One merchant and one customer replay using isolated, dated test contexts."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.p06.cases import app, example, push, reply, tick
from tools.data.corpus import generate


async def run():
    with TemporaryDirectory() as folder:
        corpus = generate(Path(folder) / "expanded")
    match = example(corpus, 10)
    async with app(match) as client:
        (a,) = await tick(client, match)
        print("\nMerchant example\n", a.body)
        print("YES →", (await reply(client, match, a)).body)
    recall = example(corpus, 3)
    async with app(recall) as client:
        (a,) = await tick(client, recall)
        print("\nCustomer example\n", a.body)
        t = recall["trigger"]
        t["payload"]["available_slots"].pop(0)
        await push(client, "trigger", t, version=2)
        print("The first slot is removed.")
        print("1 →", (await reply(client, recall, a, "1")).body)
        print("2 →", (await reply(client, recall, a, "2", 2)).body)
        print("STOP →", (await reply(client, recall, a, "STOP", 3)).action)


if __name__ == "__main__":
    asyncio.run(run())
