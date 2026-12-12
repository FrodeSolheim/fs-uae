#!/usr/bin/env python3
"""Copy the fsgameutil package (od-fs/Python/fsgameutil) into another project.

FS-UAE owns fsgameutil; other projects (FS-UAE Launcher, openretro.org) use a copy of it, made by
this script, which is never edited where it is: a change is made here and copied out again. The
destination's Python files are replaced by the package's, those the package no longer has are
removed, and a SOURCE file names the commit they were copied from.

  od-fs/tools/sync_fsgameutil.py <destination>/fsgameutil
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[2]
PACKAGE_DIR = REPO_DIR / "od-fs" / "Python" / "fsgameutil"


def source_commit() -> str:
    """The commit the package is copied from, marked when the package has uncommitted changes."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(REPO_DIR), *args], check=True, capture_output=True, text=True
        ).stdout.strip()

    commit = git("rev-parse", "HEAD")
    if git("status", "--porcelain", "--", str(PACKAGE_DIR)):
        commit += " (with uncommitted changes)"
    return commit


def sync(destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    names = {path.name for path in PACKAGE_DIR.glob("*.py")}
    for path in destination.glob("*.py"):
        if path.name not in names:
            path.unlink()
    for name in sorted(names):
        shutil.copyfile(PACKAGE_DIR / name, destination / name)
    (destination / "SOURCE").write_text(
        "A copy of fsgameutil from FS-UAE (od-fs/Python/fsgameutil), commit\n"
        f"{source_commit()}.\n"
        "Do not edit it here: change it in FS-UAE, and copy it again with\n"
        "od-fs/tools/sync_fsgameutil.py.\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("destination", type=Path, help="the copy's directory, named fsgameutil")
    args = parser.parse_args()
    destination: Path = args.destination
    if destination.resolve() == PACKAGE_DIR:
        print("The destination is the package itself", file=sys.stderr)
        return 1
    if destination.name != "fsgameutil":
        print("The destination must be a directory named fsgameutil", file=sys.stderr)
        return 1
    sync(destination)
    print(f"Copied fsgameutil ({source_commit()}) to {destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
