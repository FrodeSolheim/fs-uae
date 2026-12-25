"""Imports a plugin's package from its folder and calls one of its entry points, the same way for
both halves (fsuae.api.plugin._host for the emulation half, fsuae.api.plugin._uihost for the UI
half). Only the standard library, so that it runs in every interpreter.

A plugin is one regular package, and only that package is imported from its folder, which never
goes on sys.path: whatever else is in the folder cannot be imported, and the package's own modules
are found through its __path__, also when imported later.
"""

import importlib
import importlib.util
import os
import sys
import traceback
from collections.abc import Callable

from fsuae.api.plugin import _discovery


def unload(package: str) -> None:
    """Removes a plugin from the import cache: its package and everything in it, by name, whatever
    Python has removed already."""
    for name in [name for name in sys.modules if name == package or name.startswith(package + ".")]:
        del sys.modules[name]


def _has_entry(folder: str, name: str) -> bool:
    """Whether the folder has an entry spelled exactly so. An error reading the folder is raised,
    and logged with the plugin by the host."""
    return name in os.listdir(folder)


def load(
    choice: _discovery.Choice,
    entry_point: _discovery.EntryPoint,
    call: Callable[[Callable[..., object]], object],
    log: Callable[[str], None],
) -> bool:
    """Imports the plugin's package and calls call with its entry point's function, which calls it
    with the plugin object. False, logged, when the plugin is skipped; an exception from importing
    or calling it is raised once the package is unloaded."""
    package = choice.package
    # Not FS-UAE's, the standard library's or a loaded plugin's.
    found = sys.modules.get(package) or importlib.util.find_spec(package)
    if found is not None:
        log(f"Skipped {choice.name}: there is already a package {package}")
        return False
    # The package is loaded from its __init__.py, not from whatever Python would find (a module,
    # a namespace package, bytecode only).
    # Names as spelled in the folder, also on file systems that ignore case, so that a plugin that
    # loads on one loads on all.
    directory = os.path.join(choice.folder, package)
    init = os.path.join(directory, "__init__.py")
    if not _has_entry(choice.folder, package) or not os.path.isdir(directory):
        log(f"Skipped {choice.name}: its package {package} is not in {choice.folder}")
        return False
    if not _has_entry(directory, "__init__.py") or not os.path.isfile(init):
        log(f"Skipped {choice.name}: {package} is not a package with an __init__.py")
        return False
    spec = importlib.util.spec_from_file_location(
        package, init, submodule_search_locations=[directory]
    )
    if spec is None or spec.loader is None:
        log(f"Skipped {choice.name}: {package} could not be loaded from {init}")
        return False
    try:
        module = importlib.util.module_from_spec(spec)
        sys.modules[package] = module
        spec.loader.exec_module(module)
        if entry_point.module != package:
            module = importlib.import_module(entry_point.module)
        call(getattr(module, entry_point.function))
    except BaseException:
        unload(package)
        raise
    return True


def format_exc() -> str:
    """The exception being handled, with its traceback, as traceback.format_exc gives it, else a
    line without it: a plugin's exception can make formatting raise (SystemExit too, from its
    __notes__ or its type), which must not leave the host. Call it once the plugin is cleaned up.
    """
    try:
        return traceback.format_exc()
    except BaseException:
        return "(the plugin's exception could not be formatted)\n"
