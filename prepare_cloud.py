"""Run from the Vera 0.12 project root. Only prepares files. No network or Git actions."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent


def main():
    if sys.version_info[:2] != (3, 14):
        raise SystemExit("Run this with your existing Python 3.14 environment.")
    if not (ROOT / "vera/release.py").is_file() or not (ROOT / "tools/load/release.py").is_file():
        raise SystemExit("Merge the Phase 10-12 patch first. Place this script beside bot.py.")
    from tools.load.release import stage
    from vera.release import fingerprint, paths

    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    if build.is_symlink() or build.resolve().parent != ROOT:
        raise SystemExit("Use an ordinary local build directory.")
    with TemporaryDirectory(dir=build) as tmp:
        src = Path(tmp) / "clean"
        stage(src)
        stamp = fingerprint(src)
        (src / "requirements.txt").write_bytes((src / "deploy/runtime.lock").read_bytes())
        (src / "Procfile").write_bytes(b"web: python bot.py\n")
        (src / ".gitattributes").write_bytes(b"* text=auto eol=lf\n")
        (src / ".gitignore").write_bytes(b".env*\n.venv/\n__pycache__/\n*.pyc\n*.key\n*.pem\n")
        if fingerprint(src) != stamp or stamp != fingerprint():
            raise SystemExit("Files changed during staging. Try again.")
        out = build / ("vera-cloud-" + stamp[:12])
        idx = 1
        while out.exists() or out.is_symlink():
            idx += 1
            out = build / f"vera-cloud-{stamp[:12]}-{idx}"
        src.rename(out)
    print(f"Ready. {len(paths())} runtime files plus 4 deployment files.")
    print("Use only the contents of this folder in your private GitHub repository:")
    print(out)
    print("Vera release SHA-256", stamp)
    print("Start command: python bot.py")
    print("Set runtime variables VERA_BIND_ALL=1, VERA_PUBLIC=1, VERA_TEAM, VERA_MEMBER, VERA_EMAIL.")
    print("Northflank: set PORT=8080 and expose HTTP port 8080 publicly.")
    print("Railway: use the provider's PORT and generate a public domain.")
    print("Keep exactly one replica. No credentials were added or uploaded.")


if __name__ == "__main__":
    main()
