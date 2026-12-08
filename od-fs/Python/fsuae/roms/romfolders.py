"""The folders the ROM scan reads (romservice.py), with their subfolders: the ROMs directory first,
where ROMs are imported; then the folders found automatically (FS-UAE 3's and FS-UAE Launcher's
Kickstarts folder in the base directory, Amiga Forever's ROM folder), unless the user has removed
them; then the folders the user has added, which are scanned where they are.

The setting rom_folders keeps only what the user changed, in the format of FS-UAE Launcher's
search_path: absolute paths separated by ";", each a folder added, or a folder found automatically
that was removed, with "-" before it, so that it does not come back. A path in the base directory
is kept as $BASE/<path> (with "/"), FS-UAE 3's and FS-UAE Launcher's prefix, so that it follows the
base directory when that moves; $BASE/ is read in any case and with either slash."""

import os
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

SETTING = "rom_folders"
# The name Amiga Forever's ROM folder is shown by.
AMIGA_FOREVER_NAME = "Amiga Forever"
SEPARATOR = ";"
REMOVED = "-"
BASE_PREFIX = "$BASE/"


class FolderKind(Enum):
    # The ROMs directory: always scanned.
    DEFAULT = "default"
    # Found automatically; removing it is remembered.
    FOUND = "found"
    # Added by the user.
    ADDED = "added"


@dataclass(frozen=True)
class RomFolder:
    path: str
    kind: FolderKind
    # The short name the ROM manager shows.
    name: str

    @property
    def removable(self) -> bool:
        return self.kind != FolderKind.DEFAULT

    @property
    def amiga_forever(self) -> bool:
        """Whether it is Amiga Forever's ROM folder, found automatically."""
        return self.kind == FolderKind.FOUND and self.name == AMIGA_FOREVER_NAME


def same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def folder_name(path: str) -> str:
    """A folder's last path component (the path itself for a root)."""
    return os.path.basename(os.path.normpath(path)) or path


def display_path(path: str, home: str | None = None) -> str:
    """The path with the home directory shortened to ~."""
    home = os.path.expanduser("~") if home is None else home
    if home and home not in ("/", "~"):
        if same_path(path, home):
            return "~"
        prefix = os.path.join(home, "")
        if os.path.normcase(path).startswith(os.path.normcase(prefix)):
            return os.path.join("~", path[len(prefix) :])
    return path


def expand(path: str, base: str) -> str:
    """The path with $BASE/ replaced by the base directory (none: kept as it is)."""
    if base and path[: len(BASE_PREFIX)].upper().replace("\\", "/") == BASE_PREFIX:
        return os.path.normpath(os.path.join(base, path[len(BASE_PREFIX) :]))
    return path


def contract(path: str, base: str) -> str:
    """The path as $BASE/<path> when it is in the base directory (none: kept as it is)."""
    if not base:
        return path
    if same_path(path, base):
        return BASE_PREFIX
    prefix = os.path.join(os.path.normpath(base), "")
    normalised = os.path.normpath(path)
    if os.path.normcase(normalised).startswith(os.path.normcase(prefix)):
        return BASE_PREFIX + normalised[len(prefix) :].replace(os.sep, "/")
    return path


def parse(value: str, base: str = "") -> tuple[list[str], list[str]]:
    """The folders added, and the folders found automatically that were removed, in the setting,
    with $BASE/ expanded to the base directory."""
    added: list[str] = []
    removed: list[str] = []
    for item in value.split(SEPARATOR):
        item = item.strip()
        if item.startswith(REMOVED):
            if item[1:]:
                removed.append(expand(item[1:], base))
        elif item:
            added.append(expand(item, base))
    return added, removed


def _format(added: Sequence[str], removed: Sequence[str], base: str) -> str:
    return SEPARATOR.join(
        [*(contract(p, base) for p in added), *(REMOVED + contract(p, base) for p in removed)]
    )


def _contains(paths: Sequence[str], path: str) -> bool:
    return any(same_path(p, path) for p in paths)


def rom_folders(
    default: str, found: Sequence[tuple[str, str]], value: str, base: str = ""
) -> list[RomFolder]:
    """The folders scanned: the ROMs directory (default), the folders found automatically (path and
    name) that the setting's value has not removed, and the folders it has added, once each; base is
    the base directory, for $BASE/."""
    added, removed = parse(value, base)
    folders = [RomFolder(default, FolderKind.DEFAULT, folder_name(default))]
    for path, name in found:
        if not _contains(removed, path):
            folders.append(RomFolder(path, FolderKind.FOUND, name))
    for path in added:
        if not _contains([f.path for f in folders], path):
            folders.append(RomFolder(path, FolderKind.ADDED, folder_name(path)))
    return folders


def with_folder(value: str, path: str, default: str, found: Sequence[str], base: str = "") -> str:
    """The setting's value with the folder scanned: a folder found automatically that was removed
    comes back, and another folder is added (unless it is the ROMs directory, or added already)."""
    added, removed = parse(value, base)
    if _contains(found, path):
        removed = [p for p in removed if not same_path(p, path)]
    elif not same_path(path, default) and not _contains(added, path):
        added.append(path)
    return _format(added, removed, base)


def without_folder(value: str, path: str, found: Sequence[str], base: str = "") -> str:
    """The setting's value with the folder no longer scanned: an added folder is taken out, and a
    folder found automatically is marked removed."""
    added, removed = parse(value, base)
    added = [p for p in added if not same_path(p, path)]
    if _contains(found, path) and not _contains(removed, path):
        removed.append(path)
    return _format(added, removed, base)
