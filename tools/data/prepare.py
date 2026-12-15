"""Publish a verified dataset once. Never delete or overwrite an existing folder."""

from pathlib import Path
from tempfile import TemporaryDirectory

from .corpus import ROOT, baseline, check, digest, generate, load, verify_sources


def prepare(root=ROOT):
    verify_sources()
    target = root / "expanded"
    check(not target.is_symlink(), "Refusing a symlink at expanded/")
    if target.exists():
        data = load(target)
        baseline(data)
        print("Existing expanded/ matches the reference. Kept unchanged.")
    else:
        with TemporaryDirectory(dir=root, prefix=".phase1-") as temp:
            stage = Path(temp) / "expanded"
            data = generate(stage)
            baseline(data)
            check(not target.exists(), "expanded/ appeared during generation. Please rerun.")
            stage.rename(target)
    print("Source checksums: 17/17. Corpus SHA-256:", digest(data))
    print("5 categories | 50 merchants | 200 customers | 100 triggers | 30 canonical pairs")
    print("26 kinds | 18 canonical kinds | 75 placeholder triggers | 13 placeholder pairs")
    print("70 merchant triggers | 30 customer triggers | 0 broken references")


if __name__ == "__main__":
    try:
        prepare()
    except (KeyError, ValueError, OSError, TypeError) as exc:
        raise SystemExit(
            f"Data check failed: {exc}. Preserve any old expanded/ separately and retry."
        ) from exc
