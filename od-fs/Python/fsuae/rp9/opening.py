"""Opening an RP9 package as a new configuration for its title, and what the user is told when it
is refused or cannot be started. Shared by the command line's start and Start's unpacking
(app.launch) and by a drop and the dock's Open (fsuae.configwindow), so that all of them log the
same lines and show the same titles and reasons.
"""

import logging
import os

from uae.config.configuration import Configuration

from fsuae.rp9.configuration import (
    FindROM,
    KickstartMissingError,
    NothingToRunError,
    UnsupportedError,
    package_configuration,
)
from fsuae.rp9.package import (
    SUPPORTED_PLAYER_VERSION,
    EntryNotFoundError,
    NotAnRP9PackageError,
    PlayerVersionError,
    RP9Error,
    read_package,
)


def title_configuration(path: str, find_rom: FindROM) -> tuple[Configuration, str]:
    """A new configuration for the package's title (package_configuration), and the title's name.
    Raises RP9Error or OSError when the package is refused or cannot be read."""
    package = read_package(path)
    return package_configuration(package, find_rom), package.title


def log_error(log: logging.Logger, action: str, path: str, error: Exception) -> None:
    """Logs to the caller's logger why the package at path cannot be opened or started
    ("<action> <path>: <error>"); an error that is not an RP9Error or OSError is unexpected, and
    logged with its traceback."""
    if isinstance(error, (RP9Error, OSError)):
        log.error("%s %s: %s", action, path, error)
    else:
        log.exception("%s %s: unexpected error", action, path)


def error_message(path: str, error: Exception, kickstart_dir: str | None) -> tuple[str, str]:
    """The title and description of the error for an RP9 package (path) that is refused or cannot
    be started. A Kickstart not found says to add the ROM to kickstart_dir, or with None to "this
    folder" (an alert, which has no paths in its text: its path is the folder)."""
    name = os.path.basename(path)
    if isinstance(error, NotAnRP9PackageError):
        return "Not an RP9 package", f"{name} cannot be opened because {error.reason}."
    if isinstance(error, PlayerVersionError):
        if not error.version:
            return (
                "Not an RP9 package",
                f"{name} cannot be opened because its manifest does not say which RetroPlatform "
                "Player version it needs.",
            )
        return (
            "Newer RetroPlatform Player needed",
            f"{name} needs RetroPlatform Player {error.version}. FS-UAE runs packages for "
            f"version {SUPPORTED_PLAYER_VERSION} and older.",
        )
    if isinstance(error, UnsupportedError):
        return (
            "RP9 package not supported",
            f"{name} needs {error.what}, which FS-UAE cannot run yet.",
        )
    if isinstance(error, KickstartMissingError):
        folder = kickstart_dir if kickstart_dir is not None else "this folder"
        return "Kickstart ROM missing", f"{name} needs {error.kickstart}. Add the ROM to {folder}."
    if isinstance(error, NothingToRunError):
        return "Nothing to run", f"{name} has no disks to run."
    if isinstance(error, EntryNotFoundError):
        return "Disk not in RP9 package", f"{name} has no {error.name}."
    if isinstance(error, FileNotFoundError) and error.filename == path:
        return "RP9 package not found", f"{path} does not exist."
    if isinstance(error, OSError) and error.filename == path:
        return "Cannot read RP9 package", f"{name} cannot be read ({error.strerror or error})."
    if isinstance(error, (RP9Error, OSError)):
        return "Cannot start RP9 package", f"{name}: {error}"
    return (
        "Cannot start RP9 package",
        f"{name}: unexpected error ({type(error).__name__}: {error}). See the log file.",
    )
