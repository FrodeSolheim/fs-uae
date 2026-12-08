"""Saved disks: the disks a title changed (a saved game, a high score), kept in the title's save
directory and used the next time it starts; the package itself is never written.

A title's save directory is `rp9-<oid>` in the saves directory, named by the application's OID (a
package without one, or with one that is not dotted numbers, uses `rp9-` and the SHA-1 of its
manifest). It holds the changed disks under their entry names (an entry's folders kept) and a text
file, INFO_FILE_NAME, naming the title and the package. It is made only when a disk is saved, and
removed when it has no disk left. Deleting it resets the title.

`save_disks` is a launch's finishing step's work for one package: plain file work with logging,
which never raises (it runs at exit too, on the main thread).

Depends only on the standard library, fsuae.files and the rest of fsuae.rp9.
"""

import hashlib
import logging
import os
import re
from collections.abc import Mapping
from types import ModuleType

from fsuae.files import write_file_atomically
from fsuae.rp9.package import MANIFEST_NAME, RP9Package

logger = logging.getLogger(__name__)

SAVE_DIR_PREFIX = "rp9-"
# The text file in a save directory naming the title and the package, for people.
INFO_FILE_NAME = "Title.txt"

# Amiga Forever's OIDs, such as 1.3.6.1.4.1.23153.1000.7.15.1. Anything else (a crafted manifest's
# `..` or `/`) is not used as a folder name.
_OID_PATTERN = re.compile(r"[0-9]+(\.[0-9]+)*")


def save_dir_name(package: RP9Package) -> str:
    """The name of the package's save directory: rp9-<oid>, else rp9-<SHA-1 of the manifest>.
    Raises NotAnRP9PackageError or OSError when the manifest must be read and cannot be."""
    oid = package.manifest.oid
    if _OID_PATTERN.fullmatch(oid):
        return SAVE_DIR_PREFIX + oid
    return SAVE_DIR_PREFIX + hashlib.sha1(package.read(MANIFEST_NAME)).hexdigest()


def save_dir(saves_dir: str, package: RP9Package) -> str:
    """The package's save directory in the saves directory (which need not exist)."""
    return os.path.join(saves_dir, save_dir_name(package))


def disk_path(directory: str, entry: str, paths: ModuleType = os.path) -> str:
    """Where the entry (a name in the package, safe as fsuae.rp9.package checks) goes in
    directory, its folders kept. Raises ValueError for an entry that would not be in directory
    (fsuae.rp9.package refuses such names; this is the check where files are written). paths is
    the path module (os.path; ntpath or posixpath in the tests)."""
    parts = [part for part in entry.replace("\\", "/").split("/") if part not in ("", ".")]
    path: str = paths.normpath(paths.join(directory, *parts))
    base: str = paths.normpath(directory)
    try:
        # A different drive, or a path that is no longer absolute (a part with a drive), raises.
        inside = path != base and paths.commonpath([base, path]) == base
    except ValueError:
        inside = False
    if not inside:
        raise ValueError(f"{entry} would not be in {directory}")
    return path


def saved_disk(directory: str, entry: str) -> str | None:
    """The entry's saved copy in the save directory, None when there is none."""
    path = disk_path(directory, entry)
    return path if os.path.isfile(path) else None


def info_text(package: RP9Package) -> str:
    """The text file's contents."""
    return (
        "FS-UAE keeps the disks this title has changed in this folder, and starts the title with\n"
        "them. Delete the folder to start the title from its package again.\n"
        "\n"
        f"Title: {package.title}\n"
        f"Package: {package.path}\n"
    )


def save_disks(package: RP9Package, directory: str, copies: Mapping[str, str]) -> None:
    """After a launch: compares each copy (entry → its unpacked copy) with its entry in the
    package; a changed one is written to the save directory (atomically, unless the saved copy is
    the same already), and one that is the same as the package's has any saved copy removed. The
    directory is made when a disk is saved (with the text file), and removed when no disk is left
    in it. Failures are logged, never raised: a disk that cannot be compared (the package or the
    copy cannot be read) keeps its saved copy."""
    for entry, copy in copies.items():
        try:
            _save_disk(package, directory, entry, copy)
        except Exception:
            logger.warning("Cannot save %s of %s", entry, package.path, exc_info=True)
    try:
        _remove_if_empty(directory)
    except OSError:
        logger.warning("Cannot tidy the save directory %s", directory, exc_info=True)


def _save_disk(package: RP9Package, directory: str, entry: str, copy: str) -> None:
    with open(copy, "rb") as file:
        data = file.read()
    path = disk_path(directory, entry)
    if data == package.read(entry):
        if os.path.lexists(path):
            os.remove(path)
            logger.info("Saved disk removed (same as the package's): %s", path)
        return
    try:
        with open(path, "rb") as file:
            if file.read() == data:
                return
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    info = os.path.join(directory, INFO_FILE_NAME)
    text = info_text(package).encode("utf-8")
    try:
        with open(info, "rb") as file:
            info_written = file.read() == text
    except OSError:
        info_written = False
    if not info_written:
        write_file_atomically(info, text)
    write_file_atomically(path, data)
    logger.info("Saved disk: %s", path)


def _remove_if_empty(directory: str) -> None:
    """Removes the save directory's empty folders, and the directory itself (with its text file)
    when no disk is left in it."""
    if not os.path.isdir(directory):
        return
    for root, folders, _ in os.walk(directory, topdown=False):
        for folder in folders:
            path = os.path.join(root, folder)
            if not os.listdir(path):
                os.rmdir(path)
    if set(os.listdir(directory)) <= {INFO_FILE_NAME}:
        info = os.path.join(directory, INFO_FILE_NAME)
        if os.path.lexists(info):
            os.remove(info)
        os.rmdir(directory)
        logger.info("Save directory removed (no disk left): %s", directory)
