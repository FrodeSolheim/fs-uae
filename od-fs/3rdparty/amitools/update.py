#!/usr/bin/env python3
"""Takes in an amitools release: copies the subset FS-UAE uses from the release's source
distribution (sdist) into od-fs/Python/amitools, replacing what is there, and records the release.

Usage: python3 -I od-fs/3rdparty/amitools/update.py <amitools-X.Y.Z.tar.gz>

The sdist is the .tar.gz on PyPI (https://pypi.org/project/amitools/#files); compare its SHA-256
with PyPI's before running this. The script reads it without unpacking it, refuses a release whose
licence is not GPL-2.0-or-later, and:

- replaces od-fs/Python/amitools with the subset (PACKAGES and FILES below, without LEFT_OUT);
- writes the version and the sdist's SHA-256 to VERSION next to this script, and the version to
  amitools' row in od-fs/3rdparty/README.md;
- lists the subset's files in Makefile.am's EXTRA_DIST.

What to do before and after: README.md next to this script.
"""

import hashlib
import re
import shutil
import sys
import tarfile
from email.parser import HeaderParser
from pathlib import Path, PurePosixPath

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parents[2]
DESTINATION = PROJECT_DIR / "od-fs" / "Python" / "amitools"
VERSION_FILE = SCRIPT_DIR / "VERSION"
THIRD_PARTY_README = PROJECT_DIR / "od-fs" / "3rdparty" / "README.md"
MAKEFILE_AM = PROJECT_DIR / "Makefile.am"

LICENSE = "GPL-2.0-or-later"

# Packages copied whole (relative to the release's amitools/ directory), except LEFT_OUT.
PACKAGES = ["fs", "icon", "state"]
# Single files copied from the other packages.
FILES = [
    "__init__.py",
    "util/__init__.py",
    "util/slotarray.py",
    "util/ByteSize.py",
    "util/BlkDevTools.py",
    "util/Win32Disk.py",
    "util/HexDump.py",
    "util/KeyValue.py",
    "binfmt/__init__.py",
    "binfmt/BinImage.py",
    "binfmt/Relocate.py",
    "binfmt/hunk/__init__.py",
    "binfmt/hunk/BinFmtHunk.py",
    "binfmt/hunk/Hunk.py",
    "binfmt/hunk/HunkBlockFile.py",
    "binfmt/hunk/HunkDebug.py",
    "binfmt/hunk/HunkLoadSegFile.py",
    "binfmt/hunk/HunkReader.py",
    "binfmt/hunk/HunkRelocate.py",
]
# Left out of the packages copied whole: Commodore's standard boot code (boot1x.bin, boot2x3x.bin).
LEFT_OUT = ["fs/block/bootcode"]


def is_copied(path: PurePosixPath) -> bool:
    """Whether the file (relative to amitools/) is in the subset."""
    if path.suffix != ".py":
        return False  # Only Python code: no .DS_Store, no data
    if path.as_posix() in FILES:
        return True
    if not any(path.is_relative_to(package) for package in PACKAGES):
        return False
    return not any(path.is_relative_to(left_out) for left_out in LEFT_OUT)


def update_version_row(version: str) -> None:
    text = THIRD_PARTY_README.read_text(encoding="utf-8")
    pattern = re.compile(r"^(\| `amitools/` \|[^|]*\| )[^ |]+( \|)", re.MULTILINE)
    text, count = pattern.subn(lambda m: m.group(1) + version + m.group(2), text)
    if count != 1:
        raise SystemExit(f"Error: no amitools row in {THIRD_PARTY_README}")
    THIRD_PARTY_README.write_text(text, encoding="utf-8")


def update_makefile_am(names: list[str]) -> None:
    """Replaces the amitools lines in the EXTRA_DIST list of od-fs/Python's files, which is sorted:
    amitools' files come first."""
    lines = MAKEFILE_AM.read_text(encoding="utf-8").split("\n")
    lines = [line for line in lines if not line.startswith("\tod-fs/Python/amitools/")]
    first = next(i for i, line in enumerate(lines) if line.startswith("\tod-fs/Python/"))
    new = [f"\tod-fs/Python/amitools/{name} \\" for name in sorted(names)]
    MAKEFILE_AM.write_text("\n".join(lines[:first] + new + lines[first:]), encoding="utf-8")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sdist = Path(sys.argv[1])
    sha256 = hashlib.sha256(sdist.read_bytes()).hexdigest()

    with tarfile.open(sdist, "r:gz") as tar:
        members = [m for m in tar.getmembers() if m.isfile()]
        top = PurePosixPath(members[0].name).parts[0]
        pkg_info = tar.extractfile(f"{top}/PKG-INFO")
        assert pkg_info is not None
        metadata = HeaderParser().parsestr(pkg_info.read().decode("utf-8"))
        version = metadata["Version"]
        if metadata["License-Expression"] != LICENSE:
            raise SystemExit(f"Error: {sdist} is {metadata['License-Expression']}, not {LICENSE}")

        files: dict[str, bytes] = {}
        package_dir = PurePosixPath(top, "amitools")
        for member in members:
            path = PurePosixPath(member.name)
            if ".." in path.parts or path.is_absolute():
                raise SystemExit(f"Error: {sdist} has a file outside it: {member.name}")
            if not path.is_relative_to(package_dir):
                continue
            relative = path.relative_to(package_dir)
            if is_copied(relative):
                file = tar.extractfile(member)
                assert file is not None
                files[relative.as_posix()] = file.read()
    missing = [name for name in FILES if name not in files]
    if missing:
        raise SystemExit(f"Error: {sdist} has no {', '.join(missing)}")

    shutil.rmtree(DESTINATION, ignore_errors=True)
    for name, data in files.items():
        destination = DESTINATION / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
    VERSION_FILE.write_text(f"{version}\n{sdist.name} sha256:{sha256}\n", encoding="utf-8")
    update_version_row(version)
    update_makefile_am(list(files))

    lines = sum(len(data.splitlines()) for data in files.values())
    size = sum(len(data) for data in files.values())
    print(f"amitools {version}: {len(files)} files, {lines} lines, {size} bytes")


if __name__ == "__main__":
    main()
