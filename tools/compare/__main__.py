"""Run from the project root with python -m tools.compare."""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from .experiment import trial
from .stream import baseline, capture, compare


def fresh(path):
    subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "tools.compare", "--capture", str(path)],
        check=True,
        stdout=subprocess.DEVNULL,
        timeout=90,
    )
    return path.read_bytes()


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--capture":
        with Path(sys.argv[2]).open("x", encoding="utf-8", newline="\n") as dest:
            json.dump(capture(), dest, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return
    with tempfile.TemporaryDirectory() as temp:
        run1 = fresh(Path(temp) / "one.json")
        run2 = fresh(Path(temp) / "two.json")
    report = compare(baseline(), json.loads(run1))
    report.update(
        fresh_processes_identical=run1 == run2,
        sha256=hashlib.sha256(run1).hexdigest(),
        offline_trial=trial(),
    )
    print(json.dumps(report, indent=2))
    if report["changed_decisions"] or run1 != run2:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
