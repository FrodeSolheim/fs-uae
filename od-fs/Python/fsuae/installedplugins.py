"""The installed plugins, as the Settings window's Plugins page lists them: each plugin folder (one
with a Plugin.ini, or the Version.txt of older plugin packages), with its name and version.

A plugin's name is Plugin.ini's [plugin] name, else its folder's name; its version is Plugin.ini's
[plugin] version, or Version.txt's first line, or "" when it has none. The folders come in the
order plugins are looked for in (PathService.plugin_folders), so when several have a plugin of the
same name (compared without case), the first is the one used and the others are replaced by it.
The list is sorted by name, a name's plugins in that order (the user's before the bundled one)."""

import configparser
import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InstalledPlugin:
    name: str
    version: str
    folder: str
    # Whether a plugin of the same name in a folder before it is used instead.
    replaced: bool = False


def read_plugin(folder: str) -> InstalledPlugin:
    """The plugin in the folder. A Plugin.ini or Version.txt that cannot be read gives the folder's
    name and no version, and is logged."""
    name = os.path.basename(os.path.normpath(folder))
    version = ""
    ini_file = os.path.join(folder, "Plugin.ini")
    version_file = os.path.join(folder, "Version.txt")
    try:
        if os.path.isfile(ini_file):
            ini = configparser.ConfigParser(interpolation=None)
            with open(ini_file, encoding="utf-8", errors="replace") as file:
                ini.read_file(file)
            name = ini.get("plugin", "name", fallback="").strip() or name
            version = ini.get("plugin", "version", fallback="").strip()
        elif os.path.isfile(version_file):
            with open(version_file, encoding="utf-8", errors="replace") as file:
                version = file.readline().strip()
    except (OSError, configparser.Error) as e:
        logger.warning("Could not read the plugin in %s: %s", folder, e)
    return InstalledPlugin(name, version, folder)


def installed_plugins(folders: Sequence[str]) -> list[InstalledPlugin]:
    """The plugins in the folders, each after the first of its name replaced, sorted by name
    (without case), those of one name in the folders' order."""
    seen: set[str] = set()
    plugins = []
    for folder in folders:
        plugin = read_plugin(folder)
        key = plugin.name.casefold()
        if key in seen:
            plugin = InstalledPlugin(plugin.name, plugin.version, plugin.folder, replaced=True)
        seen.add(key)
        plugins.append(plugin)
    # Stable: those of one name stay in the folders' order.
    return sorted(plugins, key=lambda plugin: plugin.name.casefold())
