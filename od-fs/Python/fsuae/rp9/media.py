"""Unpacking the disks that package paths name, for the emulation core, which never sees a package
path: the media options (the floppy drives and the swap list) that are package paths are replaced
by copies of their entries, unpacked into the launch's run directory.

With a saves directory, a disk the title's save directory has a saved copy of is unpacked from
there instead, and `save_changed_disks` (a finishing step of the launch, before the run directory's
deletion) keeps the disks the session changed there (fsuae.rp9.saves).

Depends only on the standard library, uae.config's media options (MEDIA_KEYS: the floppy drives
and the swap list, which can hold package paths) and the rest of fsuae.rp9; the caller makes the
run directory (and registers its deletion with the launch).
"""

import logging
import os
from dataclasses import dataclass

from uae.config.liveoperations import MEDIA_KEYS

from fsuae.checkpoints import NO_CHECKPOINTS, Checkpoints
from fsuae.rp9.package import EntryNotFoundError, NotAnRP9PackageError, RP9Package, read_package
from fsuae.rp9.paths import PackagePath, may_be_package_path, split_package_path
from fsuae.rp9.saves import disk_path, save_dir, save_disks, saved_disk

logger = logging.getLogger(__name__)

# The folder in the run directory with a package's disks (Disks-2 for the second package, …).
DISKS_DIR_NAME = "Disks"


@dataclass(frozen=True)
class UnpackedDisk:
    """A disk unpacked for a launch: its package, its entry's name in the package, its copy, and
    the title's save directory (None when the launch keeps no saved disks)."""

    package: RP9Package
    entry: str
    copy: str
    save_dir: str | None


@dataclass(frozen=True)
class UnpackedMedia:
    """The options with copies in place of package paths, the copies by package path, and the
    disks unpacked (each once)."""

    options: list[tuple[str, str]]
    copies: dict[str, str]
    disks: tuple[UnpackedDisk, ...] = ()


def package_media(options: list[tuple[str, str]], base_dir: str | None) -> dict[str, PackagePath]:
    """The media options' values that are package paths (relative ones from base_dir), each with
    its package and entry name."""
    media: dict[str, PackagePath] = {}
    for key, value in options:
        if key in MEDIA_KEYS and value and value not in media:
            split = split_package_path(value, base_dir)
            if split is not None:
                media[value] = split
    return media


def may_name_packages(options: list[tuple[str, str]]) -> bool:
    """Whether a media option's value has the form of a package path (may_be_package_path), so
    that package_media has packages to look for on disk; it does not look on disk itself."""
    return any(key in MEDIA_KEYS and value and may_be_package_path(value) for key, value in options)


def unpack_media(
    options: list[tuple[str, str]],
    media: dict[str, PackagePath],
    run_dir: str,
    saves_dir: str | None = None,
    *,
    checkpoints: Checkpoints = NO_CHECKPOINTS,
) -> UnpackedMedia:
    """Unpacks the entries the media options' package paths name (media: their package_media) into
    run_dir, once each, and returns the options with the copies in their place. With saves_dir (the
    saves directory), an entry with a saved copy in its title's save directory is unpacked from
    there. Every package is read and every entry found before anything is written; a checkpoint is
    reached before each disk is written. Raises EntryNotFoundError, NotAnRP9PackageError,
    PlayerVersionError or OSError, and passes on a cancel."""
    packages: dict[str, RP9Package] = {}
    entries: dict[str, tuple[RP9Package, str]] = {}
    for value, (package_file, name) in media.items():
        package = packages.get(package_file)
        if package is None:
            package = packages[package_file] = read_package(package_file)
        entry = package.entry_name(name)
        if entry is None:
            raise EntryNotFoundError(package.path, name)
        entries[value] = (package, entry)
    # A folder for each package's disks, so that disks of the same name in two packages are kept
    # apart; the entries' names in a package are unique (fsuae.rp9.package).
    disks_dirs = {
        package_file: os.path.join(
            run_dir, DISKS_DIR_NAME if number == 1 else f"{DISKS_DIR_NAME}-{number}"
        )
        for number, package_file in enumerate(packages, 1)
    }
    save_dirs = {
        package_file: save_dir(saves_dir, package) if saves_dir is not None else None
        for package_file, package in packages.items()
    }
    copies: dict[str, str] = {}
    disks: dict[str, UnpackedDisk] = {}
    # Each disk is written once, also when two options name it.
    total = len({(package.path, entry) for package, entry in entries.values()})
    for value, (package, entry) in entries.items():
        try:
            copy = disk_path(disks_dirs[package.path], entry)
        except ValueError as e:
            raise NotAnRP9PackageError(package.path, f"it has an unsafe file name ({entry})") from e
        if copy not in disks:
            checkpoints.reach(len(disks), total)
            directory = save_dirs[package.path]
            saved = saved_disk(directory, entry) if directory is not None else None
            if saved is not None:
                with open(saved, "rb") as file:
                    data = file.read()
                logger.info("Saved disk restored: %s", saved)
            else:
                data = package.read(entry)
            os.makedirs(os.path.dirname(copy), exist_ok=True)
            with open(copy, "wb") as file:
                file.write(data)
            disks[copy] = UnpackedDisk(package, entry, copy, directory)
        copies[value] = copy
    checkpoints.finish()
    return UnpackedMedia(
        [(key, copies.get(value, value) if key in MEDIA_KEYS else value) for key, value in options],
        copies,
        tuple(disks.values()),
    )


def save_changed_disks(unpacked: UnpackedMedia) -> None:
    """A finishing step of the launch, once its session has stopped and before its run directory
    is deleted: keeps the disks the session changed in their titles' save directories, and removes
    the saved copies of disks back to their packages' (fsuae.rp9.saves.save_disks). Never
    raises."""
    by_dir: dict[str, tuple[RP9Package, dict[str, str]]] = {}
    for disk in unpacked.disks:
        if disk.save_dir is not None:
            by_dir.setdefault(disk.save_dir, (disk.package, {}))[1][disk.entry] = disk.copy
    for directory, (package, copies) in by_dir.items():
        save_disks(package, directory, copies)
