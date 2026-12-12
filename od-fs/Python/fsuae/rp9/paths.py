"""Package paths: paths to files inside RP9 packages, such as a floppy drive's value
`/Games/Title.rp9/disk1.adf` (the package's path, `/`, and the entry's name in it).

One rule recognises them everywhere: a value is a package path when a prefix of it that ends in
`.rp9` (any case), followed by `/` or `\\`, is an existing file; the rest is the entry's name.
The emulation core never sees one: Start unpacks the disks package paths name (fsuae.rp9.media).
The floppy rows show one by its entry's name (media_name).

Depends only on the standard library.
"""

import os
import re
from typing import NamedTuple

_PACKAGE_END = re.compile(r"\.rp9[/\\]", re.IGNORECASE)


class PackagePath(NamedTuple):
    """A package path split: the package's path and the entry's name in it."""

    package: str
    entry: str


def is_rp9_file(path: str) -> bool:
    """Whether the file's name says it is an RP9 package (.rp9, any case)."""
    return path.lower().endswith(".rp9")


def package_path(package: str, entry: str) -> str:
    """The package path of the entry in the package."""
    return f"{package}/{entry}"


def split_package_path(value: str, base_dir: str | None = None) -> PackagePath | None:
    """The package (its path; relative to base_dir when relative and base_dir is given) and the
    entry's name, if value is a package path, else None."""
    for match in _PACKAGE_END.finditer(value):
        package = value[: match.end() - 1]
        entry = value[match.end() :]
        if not entry:
            continue
        if base_dir is not None:
            # An absolute path stays as it is.
            package = os.path.join(base_dir, package)
        if os.path.isfile(package):
            return PackagePath(package, entry)
    return None


def may_be_package_path(value: str) -> bool:
    """Whether value has the form of a package path (a `.rp9` path with an entry's name after it),
    without looking on disk: split_package_path also checks that the package is a file."""
    return any(value[match.end() :] for match in _PACKAGE_END.finditer(value))


def media_name(value: str, base_dir: str | None = None) -> str:
    """The name a media value (a floppy drive's) is shown by: for a package path, the entry's
    name without its folders in the package (`disk1.adf`), as a file is shown by its name."""
    split = split_package_path(value, base_dir)
    if split is not None:
        return re.split(r"[/\\]", split.entry)[-1]
    return os.path.basename(value)
