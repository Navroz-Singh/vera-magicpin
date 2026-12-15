"""Identity of the native release. Hashes use LF on Windows and Linux."""

import hashlib
import os
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.12.0"
KEYS = ("VERA_TEAM", "VERA_MEMBER", "VERA_EMAIL")


def paths(root=ROOT):
    return sorted(
        [
            root / "bot.py",
            root / "deploy/runtime.lock",
            root / ".python-version",
            *(root / "vera").rglob("*.py"),
        ]
    )


def fingerprint(root=ROOT):
    h = hashlib.sha256()
    for p in paths(root):
        h.update(
            p.relative_to(root).as_posix().encode()
            + b"\0"
            + p.read_bytes().replace(b"\r\n", b"\n")
            + b"\0"
        )
    return h.hexdigest()


def identity(env=None):
    env = os.environ if env is None else env
    values = {k: env.get(k, "").strip() for k in KEYS}
    for k, v in values.items():
        if not v or v in ("Vera Local", "Local developer") or any(c in v for c in "\r\n"):
            raise ValueError(f"Set {k} to a real public value")
    email = values["VERA_EMAIL"]
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or email.lower().endswith(".invalid"):
        raise ValueError("Check VERA_EMAIL")
    if (
        env.get("VERA_SUBMITTED_AT")
        and datetime.fromisoformat(env["VERA_SUBMITTED_AT"]).utcoffset() is None
    ):
        raise ValueError("Include UTC offset in VERA_SUBMITTED_AT")
    return values
