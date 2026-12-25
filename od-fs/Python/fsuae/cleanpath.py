"""FS-UAE 5's clean-up of a path, as FS_CleanPath (od-fs/fs/path.h) does it to the folders the
resolver finds at startup, which keep the `..` of a relative base_dir in Paths.ini
(`<portable>/../../Amiga`): clean_path takes out each `..` that can go without changing which
folder the path names. For paths that do not come from the resolver, such as the data folder that
Paths.ini gives the next start, or a plugin folder in the application's folder."""

import os
import re
import sys

_WINDOWS = sys.platform == "win32"
_SEPARATORS = re.compile(r"[\\/]+" if _WINDOWS else r"/+")


def _can_remove_before_parent(path: str) -> bool:
    """Whether `..` after the path can go with the path's last element: on Windows always (the
    system removes `..` as text before it follows a link), elsewhere unless the path is a symbolic
    link."""
    return _WINDOWS or not os.path.islink(path)


def clean_path(path: str) -> str:
    """The absolute path with its `.` elements and repeated separators taken out, and each `..`
    together with the element before it, except, outside Windows, after a symbolic link on disk,
    where the system goes to the parent of the link's target. A `..` right after the root goes, as
    the root is its own parent. A relative path, and one that starts with two separators (a UNC
    path), are given as they are."""
    drive, rest = os.path.splitdrive(path)
    if not os.path.isabs(path) or (drive and not drive[1:2] == ":") or rest.startswith("//"):
        return path
    root = drive + os.sep
    parts: list[str] = []
    for part in _SEPARATORS.split(rest):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                continue
            if parts[-1] != ".." and _can_remove_before_parent(os.path.join(root, *parts)):
                parts.pop()
                continue
        parts.append(part)
    return os.path.join(root, *parts)
