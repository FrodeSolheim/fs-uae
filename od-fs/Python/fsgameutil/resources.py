"""Resource roots: the folders a resource is looked for in, and finding a resource in them.

A resource is a file found by its path relative to a resource root, such as
`WHDLoad/skick346.lha`. The roots are, in order: the user resources folder (`Resources` in the data
folder), the `Resources` folder of each plugin that has one, and the resources folder bundled with
the program.
"""

from collections.abc import Sequence
from pathlib import Path

PLUGIN_RESOURCES_DIR = "Resources"


def resource_roots(
    *,
    user_resources: Path | None,
    plugin_folders: Sequence[Path],
    bundled_resources: Path | None,
) -> list[Path]:
    """The resource roots, in the order they are looked in: the user resources folder, then the
    `Resources` folder of each plugin that has one, then the bundled resources folder.

    `plugin_folders` are the plugins' own folders, in the order the program looks for plugins in
    (the user's before the bundled ones). Plugins without a `Resources` folder are left out; the
    user resources folder and the bundled resources folder are kept even when they do not exist
    (the user resources folder is created when something is first downloaded into it).
    """
    roots: list[Path] = []
    if user_resources is not None:
        roots.append(user_resources)
    for folder in plugin_folders:
        resources = folder / PLUGIN_RESOURCES_DIR
        if resources.is_dir():
            roots.append(resources)
    if bundled_resources is not None:
        roots.append(bundled_resources)
    return roots


def find_resource(roots: Sequence[Path], relative: str) -> Path | None:
    """The first `<root>/<relative>` that is a file, or None. `relative` uses `/` separators."""
    for root in roots:
        path = root.joinpath(*relative.split("/"))
        if path.is_file():
            return path
    return None
