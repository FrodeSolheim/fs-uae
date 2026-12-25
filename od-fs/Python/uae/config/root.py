"""A .uae file's configuration root: the nearest folder above it that WinUAE, Amiberry or FS-UAE
resolves its relative paths against, which is then the configuration's base directory."""

import ntpath
import os
import posixpath
from collections.abc import Mapping
from typing import NamedTuple

_AMIBERRY_5_FOLDERS = frozenset(("kickstarts", "whdboot"))


class ConfigurationRoot(NamedTuple):
    """A configuration root (absolute) and why it was chosen, as logged."""

    path: str
    reason: str


def configuration_root(path: str, known_locations: Mapping[str, str]) -> ConfigurationRoot | None:
    """The configuration root of the .uae file at path, or None when it is in no such tree.
    known_locations are the folders that are roots whatever is in them (FS-UAE's own data
    directory and other_programs_locations), each with the reason logged for it.

    The walk goes up from the file's folder to the filesystem root, on the path as given (made
    absolute against the working directory, symlinks not resolved), and the first folder that is a
    root wins."""
    known = {comparable_path(location): reason for location, reason in known_locations.items()}
    folder = os.path.dirname(os.path.abspath(path))
    # The subfolder of folder that the file's path continues into.
    child: str | None = None
    while True:
        reason = known.get(comparable_path(folder)) or _root_reason(folder, child)
        if reason is not None:
            return ConfigurationRoot(folder, reason)
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        child = os.path.basename(folder)
        folder = parent


def is_uae_file(path: str) -> bool:
    """Whether the file at path is a .uae file (by its name), else an .fs-uae file."""
    return path.lower().endswith(".uae")


def comparable_path(path: str) -> str:
    """The path made absolute, as compared with others (on Windows without regard to case),
    symlinks not resolved."""
    return os.path.normcase(os.path.abspath(path))


def configuration_base_directory(
    path: str, known_locations: Mapping[str, str]
) -> tuple[str, ConfigurationRoot | None]:
    """The base directory of a configuration loaded from path (absolute), and the configuration
    root it is: for a .uae file its configuration root when it is in one, else the file's folder
    (with None); for an .fs-uae file the file's folder (with None)."""
    if is_uae_file(path):
        root = configuration_root(path, known_locations)
        if root is not None:
            return root.path, root
    return os.path.dirname(os.path.abspath(path)), None


def other_programs_locations(
    platform: str, environ: Mapping[str, str], public_documents: str | None
) -> dict[str, str]:
    """WinUAE's and Amiberry's known locations on platform (a sys.platform value), with the reasons
    logged for them: Amiberry's home folder for the platform and $AMIBERRY_HOME_DIR when it is set
    and not empty (as Amiberry's get_home_directory finds them), and on Windows WinUAE's data
    directory when it is installed in Program Files, in public_documents (the public Documents
    folder). A location that cannot be determined is left out."""
    path = ntpath if platform == "win32" else posixpath
    locations = {}
    if platform == "win32":
        home = environ.get("USERPROFILE")
        if home:
            locations[path.join(home, "Amiberry")] = "Amiberry home folder"
        if public_documents:
            locations[path.join(public_documents, "Amiga Files", "WinUAE")] = (
                "WinUAE data directory"
            )
    else:
        home = environ.get("HOME")
        if home:
            documents = ("Documents",) if platform == "darwin" else ()
            locations[path.join(home, *documents, "Amiberry")] = "Amiberry home folder"
    amiberry_home_dir = environ.get("AMIBERRY_HOME_DIR")
    if amiberry_home_dir:
        locations[amiberry_home_dir] = "Amiberry home folder"
    return locations


def _root_reason(folder: str, child: str | None) -> str | None:
    """Why folder is a root by what is in it (a marker file) or by the subfolder the file is in, or
    None."""
    # An FS-UAE portable directory, the root also when its Paths.ini names another data folder.
    if os.path.isfile(os.path.join(folder, "Portable.ini")):
        return "Portable.ini"
    # WinUAE's portable data directory; -portable creates it empty.
    if os.path.isfile(os.path.join(folder, "winuae.ini")):
        return "winuae.ini"
    winuae_ini = _winuae_ini(folder)
    if winuae_ini is not None:
        return f"WinUAE ini ({winuae_ini})"
    if os.path.isfile(os.path.join(folder, "amiberry.portable")):
        return "amiberry.portable"
    if child is not None and child.lower() == "configurations":
        return "inside Configurations"
    # Amiberry 5.x's layout; conf alone is too common a name.
    if (
        child is not None
        and child.lower() == "conf"
        and _has_subfolder(folder, _AMIBERRY_5_FOLDERS)
    ):
        return "inside conf (Amiberry 5)"
    return None


def _has_subfolder(folder: str, names: frozenset[str]) -> bool:
    """Whether folder has a subfolder with one of names (lowercase), compared without regard to
    case."""
    try:
        with os.scandir(folder) as entries:
            return any(e.name.lower() in names and e.is_dir() for e in entries)
    except OSError:
        return False


def _winuae_ini(folder: str) -> str | None:
    """The name of a <name>.ini beside a <name>.exe in folder with a [WinUAE] section (WinUAE's
    portable ini for an executable of that name), or None. The only file content the walk reads."""
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    lower_names = {name.lower() for name in names}
    for name in sorted(names):
        stem, extension = os.path.splitext(name)
        if extension.lower() != ".ini" or f"{stem}.exe".lower() not in lower_names:
            continue
        if _has_winuae_section(os.path.join(folder, name)):
            return name
    return None


def _has_winuae_section(path: str) -> bool:
    """Whether the ini file at path (UTF-8, with or without a BOM, as WinUAE writes it) has a
    [WinUAE] section."""
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            return any(line.strip().lower() == "[winuae]" for line in f)
    except OSError:
        return False
