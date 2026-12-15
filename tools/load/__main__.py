"""Exercise an isolated copy of the deployable source on Windows or Linux."""

import argparse
import asyncio
import subprocess
import sys
import tempfile
from pathlib import Path

from tools.data.corpus import check
from tools.replay.lab import dataset, fingerprint, save, server

from .probes import cold, measure
from .release import stage


def rss(pid):
    if sys.platform == "win32":
        result = subprocess.check_output(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                f"(Get-Process -Id {int(pid)}).WorkingSet64",
            ],
            timeout=12,
        )
        return int(result.strip()) // 1024
    file = Path(f"/proc/{pid}/status")
    if file.exists():
        return int(file.read_text().split("VmRSS:")[1].split()[0])
    return int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)], timeout=5).strip())


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "--soak",
        action="store_true",
        help="Include one minute to settle and 60 minutes of wall time",
    )
    args = p.parse_args()
    report = dict(
        runtime="native", python=sys.version.split()[0], candidate=fingerprint(), passed=False
    )
    values = {
        "VERA_PUBLIC": "1",
        "VERA_TEAM": "Release test",
        "VERA_MEMBER": "Test entrant",
        "VERA_EMAIL": "release@example.org",
    }
    try:
        with dataset() as (data, _), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage(root)
            with server(root, values) as (url, pid):
                asyncio.run(measure(url, data, lambda: rss(pid), args.soak, report))
            with server(root, values) as (url, _):
                asyncio.run(cold(url, data))
            check(report["candidate"] == fingerprint() == fingerprint(root), "Candidate changed")
        report.update(cold_restart=True, passed=True)
    finally:
        save("soak.json" if args.soak else "load.json", report)
    print(report["requests"], "requests. Passed.", flush=True)


if __name__ == "__main__":
    main()
