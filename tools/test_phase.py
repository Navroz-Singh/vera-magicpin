"""Run a phase's test suite or all implemented phases. No network or LLM key."""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("phase", help="1, 01, p01, ... 12, or all")
    p.add_argument("--through", action="store_true", help="Include earlier phases")
    args = p.parse_args()
    if args.phase.lower() == "all":
        paths = sorted((ROOT / "tests").glob("p[0-9][0-9]"))
    else:
        m = re.fullmatch(r"p?(0?[1-9]|1[0-2])", args.phase.lower())
        if not m:
            p.error("Use a phase from 01 to 12, or all")
        n = int(m.group(1))
        paths = [ROOT / "tests" / f"p{i:02d}" for i in range(1 if args.through else n, n + 1)]
    if not paths:
        p.error("No phases implemented")
    for path in paths:
        if not path.is_dir() or not any(path.rglob("test_*.py")):
            p.error(f"{path.name} has no implemented test suite yet")
    return subprocess.call(
        [sys.executable, "-X", "utf8", "-m", "pytest", "-q", *map(str, paths)], cwd=ROOT
    )


if __name__ == "__main__":
    raise SystemExit(main())
