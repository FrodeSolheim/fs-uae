"""Where the file requesters start: by kind of file, the folder of the file last chosen for that
kind in this run, else the base directory. Save starts in the configuration file's folder, else
the configurations directory."""

import os
from enum import StrEnum

from fsuae.services.pathservice import PathService


class FileKind(StrEnum):
    # Configurations and playable files, for Open.
    OPEN = "open"
    FLOPPY = "floppy"
    HARD_DRIVE = "hard_drive"
    CD = "cd"
    ROM = "rom"


_last_folders: dict[FileKind, str] = {}


def start_folder(kind: FileKind, near: str | None = None) -> str:
    """The folder a requester for kind starts in: the last one used for kind, else near (the folder
    of a file the requester is for, when it has one), else the base directory."""
    return _last_folders.get(kind) or near or PathService.instance().base_dir


def remember(kind: FileKind, path: str) -> None:
    """Records the folder of a file (or folder) chosen or dropped for kind."""
    _last_folders[kind] = os.path.dirname(path)


def save_folder(path: str | None) -> str:
    """The folder Save starts in: the configuration file's (path), else the configurations
    directory."""
    if path:
        return os.path.dirname(path)
    return PathService.instance().configurations_dir


def forget() -> None:
    """Forgets the folders used, as at the start of a run."""
    _last_folders.clear()
