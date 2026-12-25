"""The romsets MAME runs (fsemu.emulatorplugins): the ROMs of an arcade machine in a .zip or .7z
file with MAME's name for the machine (bublbobl.zip).

Nothing in an archive says that it is a romset, so it is known by its name: the plugin's Data
folder has the names of the machines its MAME has (Romsets.txt, one on each line). Without the
plugin, or its list, no file is a romset. Whether the ROMs in it are the right ones is for MAME to
say, which names the missing ones when it cannot start.
"""

import logging
import os
import zipfile
from collections.abc import Callable

logger = logging.getLogger(__name__)

ROMSET_EXTENSIONS = (".zip", ".7z")

# What an archive with a console's game has besides it.
_TEXT_EXTENSIONS = (".txt", ".nfo", ".diz", ".md", ".html", ".jpg", ".png")


def _no_module() -> str | None:
    return None


# Finds the plugin's module, or None: fsemu does not know where FS-UAE's plugins are.
_find_module: Callable[[], str | None] = _no_module
# The list read last, with its path and its time of change.
_romsets: tuple[str, float, frozenset[str]] | None = None


def set_module_finder(find_module: Callable[[], str | None]) -> None:
    """Sets the function that finds the MAME plugin's module (its path, or None), asked each time a
    file may be a romset, since the plugin can be put in place while FS-UAE runs."""
    global _find_module
    _find_module = find_module


def _list_path() -> str | None:
    """The plugin's list of romsets: in the Data folder of the plugin folder the module is in (up to
    three levels above it, as fsemu_emulatorplugin_find_data_dir has it)."""
    folder = _find_module()
    for _ in range(3):
        if not folder:
            return None
        folder = os.path.dirname(folder)
        if os.path.isfile(os.path.join(folder, "Plugin.ini")):
            return os.path.join(folder, "Data", "Romsets.txt")
    return None


def romsets() -> frozenset[str]:
    """The names of the romsets the plugin runs (none without the plugin)."""
    global _romsets
    path = _list_path()
    if path is None:
        return frozenset()
    try:
        changed = os.stat(path).st_mtime
        if _romsets is None or _romsets[:2] != (path, changed):
            with open(path, encoding="utf-8") as f:
                _romsets = (path, changed, frozenset(f.read().split()))
    except OSError as e:
        logger.warning("The MAME plugin's list of romsets cannot be read: %s", e)
        return frozenset()
    return _romsets[2]


def is_romset(path: str) -> bool:
    """Whether the file has the name of a romset that the MAME plugin runs. An archive with another
    program's game can have such a name too: see is_single_game."""
    name, extension = os.path.splitext(os.path.basename(path))
    return extension.lower() in ROMSET_EXTENSIONS and name.lower() in romsets()


def is_single_game(path: str) -> bool:
    """Whether a .zip file has one file only, besides texts and pictures, as an archive with a
    cartridge's game has, and hardly any romset."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = [
                info.filename
                for info in archive.infolist()
                if not info.is_dir() and not info.filename.lower().endswith(_TEXT_EXTENSIONS)
            ]
    except (OSError, zipfile.BadZipFile):
        return False
    return len(names) <= 1
