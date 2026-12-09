"""The surface API's part of the automation channel (od-fs/Docs/Development/Automation channel.md):
how fsapp asks a surface's client to describe what it shows, for the UI tree (ui.tree), and
which of its widgets is at a point (ui.hittest).

Unstable: public so that fsgui (which imports only the surface API's public modules) can use it,
but not part of version 1, and free to change with the channel's commands.

A client registers a describer for each of its surfaces (set_describer). fsapp lists every surface
from its own state (the stacking order, the rectangles, focus) and asks each surface's describer,
if it has one, for the rest (the client's class and widget tree), in host window pixels. Surfaces
without one (the emulation surface) are described from fsapp's data alone, and have no widgets for
the hit test.

Like version 1, it imports in plain Python, and takes any v1.Surface: only FS-UAE's own surfaces
are described, and a describer for another (a test's fake, or a client's wrapper of FS-UAE's
surface) is ignored, so that a client such as fsgui works with any implementation of the API it
is given.
"""

import sys
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from .v1 import Surface

__all__ = ["DescribeContext", "SurfaceDescriber", "get_describer", "set_describer"]

# A rectangle in host window pixels: x, y, width, height.
Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class DescribeContext:
    """What fsapp knows of a surface being described: its rectangle (host window pixels, as fsapp
    has applied it, which can be a UI frame behind its client's own state), whether it is shown, and
    covered, which says how much of a rectangle (host window pixels) lies under the surfaces in
    front of this one that take pointer input: None, "partial" or "full"."""

    rect: Rect
    shown: bool
    covered: Callable[[Rect], str | None]


class SurfaceDescriber(Protocol):
    """Describes a surface for the UI tree, on the UI thread, after the UI frame's layout."""

    def describe_surface(self, context: DescribeContext) -> dict[str, Any]:
        """The surface's fields beyond fsapp's own, as JSON values: kind (such as "fsgui"), class,
        and, while it is shown (context.shown), widgets (see the developer page)."""
        ...

    def widget_at(self, x: float, y: float) -> str | None:
        """The path of the widget that a press at the position (pixels relative to the surface's
        buffer, as its pointer events have them) would go to, for ui.hittest, or None where none
        would take it."""
        ...


# The describers by surface id (_fsapp_surface.get_id), with the surface they were set for, both
# weak: a describer does not keep its surface or itself alive.
_describers: dict[int, tuple[weakref.ref[Surface], weakref.ref[SurfaceDescriber]]] = {}


def _live_id(surface: Surface | None) -> int | None:
    """The id of a live surface of FS-UAE's own (_fsapp_surface.get_id), else None."""
    # Not imported: the implementation needs FS-UAE's native modules, and none of its surfaces
    # exists before it is imported.
    implementation = sys.modules.get(f"{__package__}._impl_v1")
    if implementation is None or not isinstance(surface, implementation.Surface):
        return None
    if surface._capsule is None:
        return None
    native: Any = sys.modules["_fsapp_surface"]
    return int(native.get_id(surface._capsule))


def set_describer(surface: Surface, describer: SurfaceDescriber | None) -> None:
    """Sets the surface's describer (held weakly), or removes it (None; also for a destroyed
    surface). Ignored for a surface that is not FS-UAE's own."""
    for surface_id, (surface_ref, _) in list(_describers.items()):
        if surface_ref() is surface or surface_ref() is None:
            del _describers[surface_id]
    live_id = _live_id(surface)
    if describer is not None and live_id is not None:
        _describers[live_id] = (weakref.ref(surface), weakref.ref(describer))


def get_describer(surface_id: int) -> SurfaceDescriber | None:
    """The describer of the live surface with the id (_fsapp_surface.get_id), or None."""
    entry = _describers.get(surface_id)
    if entry is None:
        return None
    surface, describer = entry[0](), entry[1]()
    # A destroyed surface's id can be another surface's later.
    if _live_id(surface) != surface_id or describer is None:
        del _describers[surface_id]
        return None
    return describer
