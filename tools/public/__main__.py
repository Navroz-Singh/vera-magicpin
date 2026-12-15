"""Run, test or monitor Vera without editing source files."""

import argparse
import asyncio
import os
import subprocess
import sys

import httpx

from tools.data.corpus import ROOT, check
from tools.load.release import stage
from tools.replay.lab import save
from vera.release import fingerprint, identity

from . import client, health, metadata, monitor, verify


def start():
    print("These details will appear in the public /v1/metadata response.")
    member = input("Solo entrant's full name > ").strip()
    values = identity(
        dict(VERA_MEMBER=member, VERA_EMAIL=input("Contact email > ").strip(), VERA_TEAM=member)
    )
    env = os.environ | values | dict(VERA_PUBLIC="1", VERA_BIND_ALL="0", PORT="8080")
    print(
        "Starting the bot at http://127.0.0.1:8080/v1/healthz. Keep this window open.", flush=True
    )
    return subprocess.call([sys.executable, "-X", "utf8", "bot.py"], env=env, cwd=ROOT)


async def remote(args):
    async with client(args.url) as c:
        if args.command == "monitor":
            await monitor(c)
        elif args.command == "verify":
            report = await verify(c)
            save("preflight.json", report)
            print("PREFLIGHT PASSED. All counts are zero. Submit the base URL only.")
        else:
            await metadata(c)
            print((await health(c)).model_dump())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="command", required=True)
    subs.add_parser("start", help="Launch one local worker for ngrok")
    subs.add_parser("stage", help="Make a clean runtime-only folder for a Python host")
    for name in ("status", "monitor", "verify"):
        s = subs.add_parser(name)
        s.add_argument("url")
        if name == "verify":
            s.add_argument(
                "--before-submission",
                action="store_true",
                required=True,
                help="Use only on your own empty unsubmitted bot. This writes and clears test data.",
            )
    args = p.parse_args()
    try:
        check(sys.version_info[:2] == (3, 14), "Use Python 3.14.")
        if args.command == "start":
            return start()
        if args.command == "stage":
            folder = ROOT / "build" / ("vera-" + fingerprint()[:12])
            stage(folder)
            print("Native release", folder, fingerprint())
        else:
            asyncio.run(remote(args))
    except KeyboardInterrupt:
        return 130
    except (httpx.HTTPError, ValueError, OSError) as e:
        if args.command == "verify":
            print("Preflight incomplete. Do not submit. Check status before retrying.")
        raise SystemExit(str(e)) from None


if __name__ == "__main__":
    raise SystemExit(main())
