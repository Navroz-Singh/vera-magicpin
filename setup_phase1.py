"""Bootstrap Phase 01 from Windows, Linux or macOS with Python 3.14."""

import argparse
import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PY = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true", help="Verify offline using existing .venv")
    args = p.parse_args()
    if sys.version_info[:2] != (3, 14):
        p.error("Python 3.14 is required. On Windows run py -3.14 setup_phase1.py")
    from tools.data.corpus import verify_sources

    verify_sources()
    if not ENV.exists() and not args.check:
        print("Creating .venv with Python 3.14", flush=True)
        venv.create(ENV, with_pip=True)
    if not PY.is_file() or not (ENV / "pyvenv.cfg").is_file():
        p.error(
            "No valid .venv. Move an incompatible .venv aside and run setup_phase1.py without --check."
        )
    env = dict(
        os.environ,
        PYTHONUTF8="1",
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
    )
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)

    def run(*cmd):
        subprocess.run([str(PY), "-X", "utf8", *cmd], cwd=ROOT, env=env, check=True)

    run(
        "-c",
        "import sys; sys.exit(0 if sys.version_info[:2]==(3,14) and sys.prefix!=sys.base_prefix else 'Move incompatible .venv aside first')",
    )
    if not args.check:
        run(
            "-m",
            "pip",
            "install",
            "--require-hashes",
            "--only-binary=:all:",
            "-r",
            "requirements.lock",
        )
    run("-m", "pip", "check")
    targets = ("setup_phase1.py", "tools", "tests/p01", "tests/fixtures")
    run("-m", "ruff", "check", *targets)
    run("-m", "ruff", "format", "--check", *targets)
    run("-m", "tools.data.prepare")
    run("-m", "tools.test_phase", "01")
    print("PHASE 01 PASSED", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Phase 01 stopped: {exc}") from exc
