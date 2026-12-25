"""fsgui's part of the automation channel's UI tree (od-fs/Docs/Development/Automation
channel.md): widget paths, and the description of a window's widget tree, which each window gives
for its surface (Window.describe_surface, the describer it registers with
fsapp.api.surface.automation).

A widget's path is its window's class, then each widget's class and index among its siblings of
that class (counted from 0, named siblings too), down to it: SettingsWindow/Group[1]/Button[0]. A
named widget (Widget.name) is #<name> in place of its part: SettingsWindow/#ok.

Rectangles are in host window pixels: a widget's rectangle in design units relative to its window's
outer edge becomes pixels by edge rounding (scale.rect_to_pixels), as the drawing context draws it,
offset by where fsgui placed the window's surface. They are computed from the parent chain, not from
what was last painted, so that windows that were not painted again are right too.
"""

from typing import TYPE_CHECKING, Any

from fsapp.api.surface.automation import DescribeContext

from .scale import get_scale, rect_to_pixels
from .widget import Widget

if TYPE_CHECKING:
    from .types import TColour
    from .window import Window

# A rectangle in host window pixels: x, y, width, height.
Rect = tuple[int, int, int, int]


def _parent(widget: Widget) -> Widget | None:
    # A widget's parent is a widget (a widget made in a layout gets the layout's widget).
    parent = widget.parent
    return parent if isinstance(parent, Widget) else None


def _part(widget: Widget) -> str:
    if widget.name is not None:
        return f"#{widget.name}"
    cls = type(widget)
    parent = _parent(widget)
    if parent is None:
        return cls.__name__
    # REVIEW: Indexes count from 0 (XPath counts from 1).
    siblings = [child for child in parent._children if type(child) is cls]
    return f"{cls.__name__}[{siblings.index(widget)}]"


def widget_path(widget: Widget) -> str:
    """The widget's path in its window (see the top of the module)."""
    parts = []
    current: Widget | None = widget
    while current is not None:
        parts.append(_part(current))
        current = _parent(current)
    return "/".join(reversed(parts))


def _clip(rect: Rect, clip: Rect) -> Rect:
    """The part of the rectangle inside clip (empty, at the clamped corner, when none)."""
    left, top = max(rect[0], clip[0]), max(rect[1], clip[1])
    right = min(rect[0] + rect[2], clip[0] + clip[2])
    bottom = min(rect[1] + rect[3], clip[1] + clip[3])
    return left, top, max(right - left, 0), max(bottom - top, 0)


def _hex(colour: "TColour") -> str:
    r, g, b, a = colour
    return f"#{r:02x}{g:02x}{b:02x}" + ("" if a == 255 else f"{a:02x}")


def _colours(widget: Widget) -> dict[str, str]:
    """The resolved foreground (text) and background colours, each left out at its default: the
    theme's text colour, and no background of the widget's own."""
    colours = {}
    foreground = widget.get_text_colour()
    if tuple(foreground) != tuple(widget.theme.text):
        colours["foreground"] = _hex(foreground)
    background = widget.get_background_colour()
    if background is not None:
        colours["background"] = _hex(background)
    return colours


class _Describer:
    def __init__(self, context: DescribeContext, offset: tuple[int, int]) -> None:
        self.context = context
        self.offset = offset
        self.scale = get_scale()

    def widget(
        self,
        widget: Widget,
        position: tuple[float, float],
        size: tuple[float, float],
        children_origin: tuple[float, float],
        clip: Rect,
    ) -> dict[str, Any]:
        """The widget's description: at position (design units relative to its window's outer
        edge), its children placed relative to children_origin, clipped by clip (host window
        pixels: its parents' visible part)."""
        x, y, width, height = rect_to_pixels(position, size, self.scale)
        rect = (x + self.offset[0], y + self.offset[1], width, height)
        # REVIEW: Clipped by every parent, as the spec says, though fsgui clips the drawing of
        # children only in a scroll area (and a text field's inside): a child that reaches outside
        # a plain parent is drawn there, and the window manager's lookup finds it there too.
        visible_rect = _clip(rect, clip)
        result: dict[str, Any] = {"class": type(widget).__name__}
        if widget.name is not None:
            result["name"] = widget.name
        result["rect"] = list(rect)
        if visible_rect != rect:
            result["visible_rect"] = list(visible_rect)
        if widget.is_hidden():
            result["visible"] = False
            return result
        if not widget.enabled:
            result["enabled"] = False
        if widget.has_focus():
            result["focused"] = True
        if widget.is_mouse_hovering():
            result["hovered"] = True
        if widget.is_mouse_pressed():
            result["pressed"] = True
        text = widget.describe_text()
        if text:
            result["text"] = text
        value = widget.describe_value()
        if value is not None:
            result["value"] = value
        colours = _colours(widget)
        if colours:
            result["colors"] = colours
        if visible_rect[2] > 0 and visible_rect[3] > 0:
            covered = self.context.covered(visible_rect)
            if covered is not None:
                result["covered"] = covered
        children = []
        for child in widget._children:
            child_x, child_y = child.get_position()
            child_position = (children_origin[0] + child_x, children_origin[1] + child_y)
            children.append(
                self.widget(child, child_position, child.get_size(), child_position, visible_rect)
            )
        if children:
            result["children"] = children
        return result


def describe_window(window: "Window", context: DescribeContext) -> dict[str, Any]:
    """The window's surface's description: kind fsgui, the window's class and, while it is shown,
    its widget tree (the window itself, with its children), in host window pixels."""
    result: dict[str, Any] = {"kind": "fsgui", "class": type(window).__name__}
    if not context.shown:
        return result
    # REVIEW: Where fsgui placed the surface in this UI frame, which the surface's rectangle in the
    # UI tree (fsapp's, from the last record applied) can be a UI frame behind; they agree after a
    # ui.sync.
    offset = window._surface.get_position()
    describer = _Describer(context, offset)
    # The window is its surface: its whole size, with its title bar and borders; its children are
    # placed relative to its client area, inside the borders.
    surface_rect = (offset[0], offset[1], *window.get_surface_size())
    borders = (window._left_border, window._top_border)
    root = describer.widget(window, (0, 0), window.get_window_size(), borders, surface_rect)
    result["widgets"] = [root]
    return result
