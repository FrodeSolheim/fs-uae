"""Chooses the Python plugins to load from the plugin folders, the same way for both halves.

A plugin is known by its name (Plugin.ini's [plugin] name, else its folder's name, compared without
case). When several folders have a plugin of the same name, the first one wins, in the order of the
folders given (the user's plugins folder, the bundled one, the application's folder), so a user's
copy replaces a bundled one. A plugin is one package: its entry points must be in one top-level
package, and a plugin whose package another plugin already claims is left out. Only the standard
library, so that it runs in every interpreter.

The choice is made once a run, at the UI's start-up (fsuae.api.plugin._uihost), and handed to each
session's emulation interpreter as JSON (dumps, loads), so that both halves of a plugin come from
the same copy, also when the plugin folders change while FS-UAE runs.
"""

import configparser
import json
import keyword
import os
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

# Plugin.ini's [python] keys, one for each half.
EMULATION = "emulation"
UI = "ui"
HALVES = (EMULATION, UI)


@dataclass(frozen=True)
class EntryPoint:
    module: str
    function: str


@dataclass(frozen=True)
class Choice:
    """A plugin chosen to run: its package, and its entry points by half."""

    name: str
    folder: str
    # Plugin.ini's [plugin] version, or "".
    version: str
    package: str
    entry_points: dict[str, EntryPoint]


class _Refused(Exception):
    pass


def _is_name(name: str) -> bool:
    return name.isidentifier() and not keyword.iskeyword(name)


def _read(folder: str) -> Choice | None:
    ini = configparser.ConfigParser(interpolation=None)
    # read_file, not read, which ignores a file it cannot open.
    with open(os.path.join(folder, "Plugin.ini"), encoding="utf-8") as file:
        ini.read_file(file)
    if not ini.has_section("python"):
        return None
    name = ini.get("plugin", "name", fallback="").strip() or os.path.basename(folder)
    entry_points = {}
    for half in HALVES:
        value = ini.get("python", half, fallback="").strip()
        if value:
            module, _, function = value.partition(":")
            module, function = module.strip(), function.strip() or "setup"
            # Python names only: the package is a folder beside Plugin.ini, never a path.
            if not all(_is_name(part) for part in [*module.split("."), function]):
                raise _Refused(f"its {half} entry point is not a module and a function: {value}")
            # Python normalises the names in source code to NFKC, and getattr and import_module do
            # not. A module is also a file, so its name must be in that form already, as the
            # plugin's own imports will spell it; the function's is normalised for getattr.
            if module != unicodedata.normalize("NFKC", module):
                raise _Refused(f"its {half} entry point's module is not in Unicode NFKC: {value}")
            entry_points[half] = EntryPoint(module, unicodedata.normalize("NFKC", function))
    if not entry_points:
        return None
    packages = sorted({entry.module.split(".")[0] for entry in entry_points.values()})
    if len(packages) > 1:
        raise _Refused(f"its entry points are in two packages, {packages[0]} and {packages[1]}")
    version = ini.get("plugin", "version", fallback="").strip()
    return Choice(name, folder, version, packages[0], entry_points)


def choose(folders: list[str], log: Callable[[str], None]) -> list[Choice]:
    """The plugins to run, in the order of their folders. Logs each folder left out, and why."""
    chosen: dict[str, Choice] = {}
    packages: dict[str, Choice] = {}
    for folder in folders:
        try:
            choice = _read(folder)
        except (OSError, UnicodeError, configparser.Error) as error:
            log(f"Could not read the Plugin.ini in {folder}: {error}")
            continue
        except _Refused as reason:
            log(f"Skipped the plugin in {folder}: {reason}")
            continue
        if choice is None:
            continue
        first = chosen.get(choice.name.casefold())
        if first is not None:
            log(f"Skipped {choice.name} in {folder}: the one in {first.folder} is used")
            continue
        other = packages.get(choice.package)
        if other is not None:
            log(
                f"Skipped {choice.name} in {folder}: its package {choice.package} is {other.name}'s"
            )
            continue
        chosen[choice.name.casefold()] = choice
        packages[choice.package] = choice
    return list(chosen.values())


def dumps(choices: list[Choice]) -> str:
    """The choices as JSON, in ASCII (a file name that is not UTF-8 keeps its escapes)."""
    return json.dumps(
        [
            {
                "name": choice.name,
                "folder": choice.folder,
                "version": choice.version,
                "package": choice.package,
                "entry_points": {
                    half: [entry.module, entry.function]
                    for half, entry in choice.entry_points.items()
                },
            }
            for choice in choices
        ]
    )


def loads(text: str) -> list[Choice]:
    """The choices from dumps."""
    return [
        Choice(
            item["name"],
            item["folder"],
            item["version"],
            item["package"],
            {half: EntryPoint(*entry) for half, entry in item["entry_points"].items()},
        )
        for item in json.loads(text)
    ]
