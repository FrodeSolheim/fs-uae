"""The automation channel's UI tree (ui.tree, od-fs/Docs/Development/Automation channel.md):
built on the UI thread from the surface list that the main thread captured when it dispatched the
command (fs/app/automation-ui.cpp: every surface in the stacking order, back to front, with what
fsapp has applied) and from what each surface's describer adds (fsapp.api.surface.automation:
fsgui's windows give their class and widget tree). covered is computed from rectangles, as hit
testing is: the surfaces in front that take pointer input count; overlays and hidden surfaces do
not.

Also ui.hittest's widget (hit_test): the main thread runs fsapp's routing hit test, and the
surface's describer gives its widget at the position in it.
"""

from collections.abc import Sequence
from functools import partial
from typing import Any

from .api.surface import automation

# A rectangle in host window pixels: x, y, width, height.
Rect = tuple[int, int, int, int]


def _intersection(a: Rect, b: Rect) -> Rect | None:
    left, top = max(a[0], b[0]), max(a[1], b[1])
    right, bottom = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    if right <= left or bottom <= top:
        return None
    return left, top, right - left, bottom - top


def covered(rect: Rect, covering: Sequence[Rect]) -> str | None:
    """How much of the rectangle lies under the covering rectangles: None (nothing of it, or it is
    empty), "partial" or "full"."""
    if rect[2] <= 0 or rect[3] <= 0:
        return None
    parts = [part for part in (_intersection(rect, other) for other in covering) if part]
    if not parts:
        return None
    # The cells between every edge inside the rectangle: it is fully covered when each cell is
    # inside a part.
    xs = sorted({rect[0], rect[0] + rect[2], *(p[0] for p in parts), *(p[0] + p[2] for p in parts)})
    ys = sorted({rect[1], rect[1] + rect[3], *(p[1] for p in parts), *(p[1] + p[3] for p in parts)})
    for x in xs[:-1]:
        for y in ys[:-1]:
            if not any(p[0] <= x < p[0] + p[2] and p[1] <= y < p[1] + p[3] for p in parts):
                return "partial"
    return "full"


def _rect(value: Sequence[int]) -> Rect:
    return value[0], value[1], value[2], value[3]


def build_tree(
    captured: dict[str, Any], ui_frame: int, surface: int | None = None, frame: int | None = None
) -> dict[str, Any]:
    """The tree, from what the main thread captured (scale, window, surfaces), with the UI
    frame's number and the frame number (while a session runs, else None); only the surface with
    the id when surface is given (LookupError when there is none)."""
    entries: list[dict[str, Any]] = captured["surfaces"]
    if surface is not None and not any(entry["id"] == surface for entry in entries):
        raise LookupError(f"no surface with id {surface}")
    surfaces = []
    for index, entry in enumerate(entries):
        if surface is not None and entry["id"] != surface:
            continue
        shown = entry.get("visible", True)
        rect = _rect(entry["rect"])
        # The surfaces in front of it that take pointer input.
        # REVIEW: Its own children and popups count too (the emulator window is covered in full by
        # the emulation surface), since they take the presses there.
        covering = [_rect(e["rect"]) for e in entries[index + 1 :] if e.get("input", True)]
        described = dict(entry)
        if shown:
            how = covered(rect, covering)
            if how is not None:
                described["covered"] = how
        describer = automation.get_describer(entry["id"])
        if describer is not None:
            context = automation.DescribeContext(rect, shown, partial(covered, covering=covering))
            fields = describer.describe_surface(context)
            if not shown:
                fields.pop("widgets", None)
            described.update(fields)
        surfaces.append(described)
    tree: dict[str, Any] = {
        "scale": captured["scale"],
        "window": captured["window"],
        "ui_frame": ui_frame,
    }
    if frame is not None:
        tree["frame"] = frame
    tree["surfaces"] = surfaces
    return tree


def hit_test(captured: dict[str, Any]) -> dict[str, Any]:
    """ui.hittest's fields, from what the main thread captured: the surface fsapp's routing hit
    test found (surface, its id or None) and the position in it (x, y, in pixels of its buffer, as
    its pointer events have them); the widget there is its describer's answer (its path), None for
    a surface without a describer or where the describer has none."""
    surface: int | None = captured["surface"]
    widget = None
    if surface is not None:
        describer = automation.get_describer(surface)
        if describer is not None:
            widget = describer.widget_at(captured["x"], captured["y"])
    return {"surface": surface, "widget": widget}
