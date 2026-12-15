"""Build a clean native Python tree from the explicit release file list."""

from tools.data.corpus import ROOT, check
from vera.release import fingerprint, paths


def stage(folder):
    folder.mkdir(exist_ok=True, parents=True)
    check(not any(folder.iterdir()), "Choose an empty staging directory")
    for src in paths():
        target = folder / src.relative_to(ROOT)
        check(
            not src.is_symlink() and src.resolve().is_relative_to(ROOT.resolve()), "Unexpected link"
        )
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(src.read_bytes().replace(b"\r\n", b"\n"))
    check(fingerprint(folder) == fingerprint(), "Staged file mismatch")
