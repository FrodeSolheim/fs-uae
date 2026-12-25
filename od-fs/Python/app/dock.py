"""The dock: a bar of tiles along the bottom of the main window's client area, as wide as it and
moved along its bottom edge when it changes, shown while the UI is (app/maindock.py). A top-level in
the normal band, like the UI's windows, which can be moved over it, but not one of them
(uiwindows.is_ui_window). The client area keeps its size: the emulator window is behind the dock,
and the start zoom's emulator window (in the panel band during the zoom) zooms over it. Its tiles
have rounded corners, as buttons have, and its shadow is cast by a window of its own in the
background band (EdgeShadow), so that it never falls on a UI window.

Its tiles are in groups: one at the left, one centred on the window, one at the right and, last,
one at the right end after a divider (the Alerts tile, a status rather than a place to go to). A
click on a tile leaves the dock where it is in the stacking order (a window over it stays over it)
and the keyboard focus where it is: the dock takes it only from enter_keyboard
(Mod+D), and gives it up when it loses it. While it has it, Tab, Shift+Tab, left and right, Home and
End move the focus ring between the tiles, Return or Space activates the tile with the ring, and
Escape (navigation's back or menu) gives the focus back to the window that had it.

A tile without an action is disabled: drawn faded, flat on the dock's background, and skipped by the
focus ring, as desktop toolkits skip disabled widgets when tabbing. A tile can be held (drawn
pressed, while what it opened is open) and show a dot in its top right corner (something to look
at), or be in the warning state: on the notice colours, with a warning sign in its top right
corner, and what is wrong in its tooltip and accessible name (a ROM missing, app/kickstarthint.py;
warnings among the alerts, app/maindock.py). The warning state hides the dot. A focus stop of
another window (a close button of a notice that points at a tile) can follow a tile in the focus
ring's order (attach_stop).

Its shadow above it falls on the client area: the dock's own shadow, of its top edge only, drawn
by fsapp behind the dock (get_shadow), so that a window over the dock covers it too, and a press on
it goes to what is under it."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from fsapp.api.surface.v1 import Band, Edge, Keycode, KeyDown, Keymod, Navigation, NavigationEvent
from fsgui.borderlesswindow import BorderlessWindow
from fsgui.button import CustomButton
from fsgui.drawingcontext import DrawingContext
from fsgui.font import Font
from fsgui.image import Image
from fsgui.path import Path
from fsgui.resources import get_images_dirs
from fsgui.scale import get_scale
from fsgui.signal import Signal
from fsgui.theme import CONTROL_RADIUS, BoxShadow
from fsgui.types import Position, Size, TColour
from fsgui.window import Window
from fsgui.windowmanager import WindowManager, get_client_size
from fsuae.gui.theme import dock_background, fsuae_theme

# In design units.
DOCK_HEIGHT = 84
PADDING = 8
GAP = 8
TILE_SIZE = 68
# The icon: its SVG file's whole canvas (48 by 48, with room for its floor shadow), at this size.
ICON_SIZE = (36, 36)
ICON_LABEL_GAP = 4
FOCUS_RING_WIDTH = 2

LABEL_FONT = Font("Inter/Inter", 12, Font.SEMI_BOLD)
# A disabled tile: on the dock's background (the theme's surface background), its icon and label at
# this opacity.
DISABLED_OPACITY = 0.33

# The shadow above the dock, as CSS's box-shadow: 0 -2px 8px at alpha 0.06 in the theme's shadow
# colour, of the top edge only.
SHADOW_ALPHA = 0.06
SHADOW_OFFSET = 2
SHADOW_BLUR = 8

# The dot: its size, its distance from the tile's top and right edges, and its outline's width.
DOT_SIZE = 12
DOT_TOP = 6
DOT_RIGHT = 8
DOT_OUTLINE = 1.5

# The warning state's sign (Dock/Tile-warning.svg, a filled triangle with the "!" cut out): its size
# and its distance from the tile's top and right edges.
SIGN_SIZE = 16
SIGN_TOP = 3
SIGN_RIGHT = 3

# The divider before the end group, a groove (the theme's dock_groove: a shadow line, then a
# highlight line, each DIVIDER_LINE wide): the space on each side of it and its height, centred on
# the tiles.
DIVIDER_SPACE = 12
DIVIDER_HEIGHT = 44
DIVIDER_LINE = 1
DIVIDER_WIDTH = 2 * DIVIDER_LINE

# The warning state's sign by its size in pixels and its colour.
_signs: dict[tuple[int, TColour], Image] = {}


class FocusStop(Protocol):
    """What the focus ring stops at: a tile, or an attached stop of another window."""

    @property
    def enabled(self) -> bool: ...

    def set_focus_ring(self, focus_ring: bool) -> None: ...

    def on_left_click(self) -> None: ...


@dataclass(frozen=True)
class DockItem:
    """A tile: its icon (Dock/<icon>.svg in the images directories), its label, the tooltip (the
    label unless given) and what it does (None for a disabled tile)."""

    icon: str
    label: str
    action: Callable[[], None] | None
    tooltip: str = ""


class DockTile(CustomButton):
    def __init__(self, parent: "Dock", item: DockItem) -> None:
        # Named by its icon in lower case (dock-settings, dock-roms), for tests (the automation
        # channel's widget paths).
        super().__init__(
            parent=parent, size=(TILE_SIZE, TILE_SIZE), name=f"dock-{item.icon.lower()}"
        )
        self.item = item
        # For a tooltip to show (fsgui has no tooltips yet).
        self.tooltip = item.tooltip or item.label
        self.focus_ring = False
        self._icon_path = find_image(f"Dock/{item.icon}.svg")
        # The rendered icon, per size in pixels and faded or not.
        self._icons: dict[tuple[int, bool], Image] = {}
        self.set_enabled(item.action is not None)
        self.held = False
        self.dot = False
        # What the tile adds to its label for assistive technology while the dot shows (fsgui has
        # no accessibility yet).
        self.dot_description = ""
        # What is wrong while the tile is in the warning state ("" for none), added to the tooltip
        # and the accessible name.
        self.warning = ""

    @property
    def accessible_name(self) -> str:
        if self.warning:
            return f"{self.item.label} \u2013 {self.warning}"
        if self.dot and self.dot_description:
            return f"{self.item.label} \u2013 {self.dot_description}"
        return self.item.label

    def describe_text(self) -> str:
        return self.accessible_name

    def set_held(self, held: bool) -> None:
        """Draws the tile pressed while held."""
        if held != self.held:
            self.held = held
            self.refresh()

    def set_dot(self, dot: bool) -> None:
        if dot != self.dot:
            self.dot = dot
            self.refresh()

    def set_warning(self, warning: str) -> None:
        """Puts the tile in the warning state, with warning (what is wrong) in the tooltip and the
        accessible name; "" ends it."""
        if warning != self.warning:
            self.warning = warning
            tooltip = self.item.tooltip or self.item.label
            self.tooltip = f"{tooltip} \u2013 {warning}" if warning else tooltip
            self.refresh()

    def set_focus_ring(self, focus_ring: bool) -> None:
        if focus_ring != self.focus_ring:
            self.focus_ring = focus_ring
            self.refresh()

    def _on_activate(self) -> None:
        super()._on_activate()
        if self.item.action is not None:
            self.item.action()

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        outline = theme.dock_tile_outline
        if not self.enabled:
            background = theme.dock_background
            outline = theme.divider
        elif self.warning:
            outline = theme.notice_outline
            if self.held or self.is_mouse_pressed():
                background = theme.notice_close_pressed
            elif self.is_mouse_hovering():
                background = theme.notice_close_hover
            else:
                background = theme.notice_background
        elif self.held:
            background = theme.dock_tile_pressed
            outline = theme.workspace_outline
        elif self.is_mouse_hovering():
            if self.is_mouse_pressed():
                background = theme.dock_tile_pressed
                outline = theme.dock_tile_pressed_outline
            else:
                background = theme.dock_tile_hover
        else:
            background = theme.dock_tile
        self._paint_box(dc, background, outline, 1)

        dc.set_font(LABEL_FONT)
        if self.warning:
            dc.set_text_colour(theme.notice_text)
        elif self.enabled:
            dc.set_text_colour(theme.primary_text)
        else:
            dc.set_text_colour(blend(theme.primary_text, background, DISABLED_OPACITY))
        _, label_height = LABEL_FONT.measure_text(self.item.label)
        top = (self.height - (ICON_SIZE[1] + ICON_LABEL_GAP + label_height)) / 2

        scale = get_scale()
        icon = self._icon(round(ICON_SIZE[0] * scale), faded=not self.enabled)
        dc.draw_image(icon, ((self.width - icon.width / scale) / 2, top))
        dc.draw_text_centred(
            self.item.label,
            (0, top + ICON_SIZE[1] + ICON_LABEL_GAP),
            (self.width, label_height),
            horizontally=True,
        )

        if self.warning:
            self._paint_sign(dc)
        elif self.dot:
            self._paint_dot(dc)

        if self.focus_ring:
            self._paint_box(dc, None, theme.accent_foreground, FOCUS_RING_WIDTH)

    def _paint_box(
        self, dc: DrawingContext, fill: TColour | None, outline: TColour, line: float
    ) -> None:
        """The tile's box with rounded corners (CONTROL_RADIUS): its inside filled and its outline
        (line design units, inside the size) stroked, so that neither covers the other where they
        are translucent."""
        x, y, width, height = dc.rect_to_view_pixels((0, 0), self.size)
        pixels = dc.pixel_view
        unit = dc.design_line_to_pixels(line)
        radius = CONTROL_RADIUS * dc.scale
        if fill is not None:
            pixels.set_fill_colour(fill)
            inner = max(radius - unit, 0)
            pixels.fill_path(
                Path().rounded_rectangle(
                    x + unit, y + unit, width - 2 * unit, height - 2 * unit, (inner,) * 4
                )
            )
        half = unit / 2
        middle = max(radius - half, 0)
        path = Path().rounded_rectangle(
            x + half, y + half, width - unit, height - unit, (middle,) * 4
        )
        pixels.stroke_path(path, unit, colour=outline)

    def _paint_dot(self, dc: DrawingContext) -> None:
        """The dot, its outline inside its size, in whole pixels so that it is round at any
        scale."""
        theme = fsuae_theme(self.theme)
        x, y, _, _ = dc.rect_to_view_pixels(
            (self.width - DOT_RIGHT - DOT_SIZE, DOT_TOP), (DOT_SIZE, DOT_SIZE)
        )
        scale = get_scale()
        size = round(DOT_SIZE * scale)
        outline = DOT_OUTLINE * scale
        radius = size / 2
        pixels = dc.pixel_view
        pixels.set_fill_colour(theme.alerts_dot_outline)
        pixels.fill_path(Path().circle(x + radius, y + radius, radius))
        pixels.set_fill_colour(theme.alerts_dot)
        pixels.fill_path(Path().circle(x + radius, y + radius, radius - outline))

    def _paint_sign(self, dc: DrawingContext) -> None:
        """The warning state's sign, at whole pixels."""
        colour = fsuae_theme(self.theme).notice_icon
        pixels = round(SIGN_SIZE * get_scale())
        sign = _signs.get((pixels, colour))
        if sign is None:
            sign = Image.from_svg(find_image("Dock/Tile-warning.svg"), (pixels, pixels)).tint(
                *colour
            )
            _signs[(pixels, colour)] = sign
        x, y, _, _ = dc.rect_to_view_pixels(
            (self.width - SIGN_RIGHT - SIGN_SIZE, SIGN_TOP), (SIGN_SIZE, SIGN_SIZE)
        )
        dc.pixel_view.draw_image(sign, (x, y))

    def _icon(self, width: int, faded: bool) -> Image:
        icon = self._icons.get((width, faded))
        if icon is None:
            if faded:
                icon = self._icon(width, False).faded(DISABLED_OPACITY)
            else:
                icon = Image.from_svg(self._icon_path, (width, width))
            self._icons[(width, faded)] = icon
        return icon


class EdgeShadow(BorderlessWindow):
    """A shadow along one edge of the workspace, cast by a window of its own that draws nothing, at
    the front of the background band: over the backdrop and the emulator window and behind every UI
    window, so that the shadow never falls on a window. The dock's shadow above it (the dock itself
    casts none, also while it is in front of the windows after Mod+D), and the title bar's below it
    (setup_title_bar_shadow). edge is the edge of the window's box that the shadow falls from,
    offset its distance away from that edge."""

    raise_on_press = False

    def __init__(self, name: str, edge: Edge, offset: float) -> None:
        super().__init__(name, size=(1, 1), band=Band.BACKGROUND)
        self._edge = edge
        self._offset = offset
        self.set_focusable(False)
        self.style.background_color = lambda theme: (0, 0, 0, 0)
        self.get_surface().set_translucent(True)

    def place(self, position: Position, size: Size) -> None:
        if self.get_position() != position:
            self.move(position)
        if self.get_size() != size:
            self.set_size(size)

    def get_shadow(self) -> BoxShadow:
        return BoxShadow(
            offset=(0, self._offset),
            blur=SHADOW_BLUR,
            colour=fsuae_theme(self.theme).shadow,
            alpha=SHADOW_ALPHA,
            edges=self._edge,
        )

    def follow(self, visible: bool) -> None:
        """Shown while visible, then in front of the emulator window, which leaving the panel band
        after a start zoom can put in front of it in the background band."""
        self.set_visible(visible)
        if visible:
            self.raise_()


def setup_title_bar_shadow(shown: Callable[[], bool], shown_changed: Signal[[]]) -> EdgeShadow:
    """A shadow below the main window's title bar, falling on the workspace (not on its windows)
    while shown() is true. Its window is a line along the client area's top, just above it, under
    the title bar."""
    shadow = EdgeShadow("Title bar shadow", Edge.BOTTOM, SHADOW_OFFSET)

    def place() -> None:
        shadow.place((0, -1), (get_client_size()[0], 1))

    place()
    WindowManager.get().client_size_changed.connect(place)
    shadow.follow(shown())
    shown_changed.connect(lambda: shadow.follow(shown()))
    return shadow


class Dock(BorderlessWindow):
    raise_on_press = False

    def __init__(
        self,
        left: list[DockItem],
        centre: list[DockItem],
        right: list[DockItem],
        end: list[DockItem] | None = None,
    ) -> None:
        super().__init__("Dock", size=(1, DOCK_HEIGHT))
        # Focusable only from enter_keyboard until it loses the focus: a click on a tile leaves the
        # focus where it is.
        self.set_focusable(False)
        self.style.background_color = dock_background
        self.shadow_window = EdgeShadow("Dock shadow", Edge.TOP, -SHADOW_OFFSET)
        self._groups = [
            [DockTile(self, item) for item in group] for group in (left, centre, right, end or [])
        ]
        # The divider's x (in design units), while there is an end group.
        self._divider: float | None = None
        self.tiles = [tile for group in self._groups for tile in group]
        # The stops of other windows that follow tiles in the focus ring's order (attach_stop).
        self._attached: dict[DockTile, FocusStop] = {}
        # Emitted when the tiles have been placed (the dock's width changed).
        self.tiles_placed: Signal[[]] = Signal()
        # The index of the tile with the focus ring (shown only while the dock has the focus).
        self._current = 0
        # The window that had the focus when the dock took it, which gets it back on Escape.
        self._previous_focus: Window | None = None
        self._follow_client_area()
        self.on(WindowManager.get().client_size_changed, self._follow_client_area)

    def _follow_client_area(self) -> None:
        width, height = get_client_size()
        self.place((0, height - DOCK_HEIGHT), width)

    def place(self, position: Position, width: float) -> None:
        """Places the dock at position (its top left corner, in the client area's design units),
        width wide."""
        if self.get_position() != position:
            self.move(position)
        if self.get_width() != width:
            self.set_size((width, DOCK_HEIGHT))
        self.shadow_window.place(position, (width, DOCK_HEIGHT))

    def get_shadow(self) -> None:
        # Cast by the dock's shadow window instead (EdgeShadow).
        return None

    def set_visible(self, visible: bool) -> None:
        super().set_visible(visible)
        shadow: EdgeShadow | None = getattr(self, "shadow_window", None)
        if shadow is not None:
            shadow.follow(visible)

    def on_resize(self) -> None:
        super().on_resize()
        width = self.width
        left, centre, right, end = self._groups
        self._place_group(left, PADDING)
        self._place_group(centre, (width - group_width(len(centre))) / 2)
        right_end = width - PADDING
        if end:
            right_end -= group_width(len(end))
            self._place_group(end, right_end)
            self._divider = right_end - DIVIDER_SPACE - DIVIDER_WIDTH
            right_end = self._divider - DIVIDER_SPACE
        self._place_group(right, right_end - group_width(len(right)))
        self.tiles_placed.emit()

    def _place_group(self, tiles: list[DockTile], x: float) -> None:
        for index, tile in enumerate(tiles):
            tile.set_position((x + index * (TILE_SIZE + GAP), PADDING))

    def on_paint(self) -> None:
        super().on_paint()
        dc = self.create_window_dc()
        dc.set_pen_colour(fsuae_theme(self.theme).strong_divider)
        dc.draw_outline((0, 0), self.get_window_size(), right=False, bottom=False, left=False)
        if self._divider is not None:
            top = PADDING + (TILE_SIZE - DIVIDER_HEIGHT) / 2
            for index, colour in enumerate(fsuae_theme(self.theme).dock_groove):
                dc.set_fill_colour(colour)
                dc.draw_filled_rectangle(
                    (self._divider + index * DIVIDER_LINE, top), (DIVIDER_LINE, DIVIDER_HEIGHT)
                )

    def tile(self, label: str) -> DockTile:
        """The tile with this label (for the test aids)."""
        return next(tile for tile in self.tiles if tile.item.label == label)

    def attach_stop(self, tile: DockTile, stop: FocusStop | None) -> None:
        """Puts the stop after the tile in the focus ring's order (None takes it away); the ring
        stays on the stop it is on, or on the next one when its own is taken away."""
        current = self._stops()[self._current] if self._stops() else None
        if stop is None:
            removed = self._attached.pop(tile, None)
            if removed is not None:
                removed.set_focus_ring(False)
        else:
            self._attached[tile] = stop
        stops = self._stops()
        if current in stops:
            self._current = stops.index(current)
        else:
            self._current = self._enabled_from(min(self._current, len(stops) - 1), 1)
        self._show_focus_ring()

    def _stops(self) -> list[FocusStop]:
        stops: list[FocusStop] = []
        for tile in self.tiles:
            stops.append(tile)
            attached = self._attached.get(tile)
            if attached is not None:
                stops.append(attached)
        return stops

    def enter_keyboard(self) -> None:
        """Gives the dock the keyboard focus, with the focus ring on its first enabled tile."""
        focused = WindowManager.get().focused_window
        if focused is not self:
            self._previous_focus = focused
        self._current = self._enabled_from(0, 1)
        self.set_focusable(True)
        self.raise_()
        self.focus()
        self._show_focus_ring()

    def leave_keyboard(self) -> None:
        """Gives the focus back to the window that had it, if it is still shown."""
        previous = self._previous_focus
        self._previous_focus = None
        if previous is not None and not previous.is_destroyed() and previous.visible:
            previous.focus()
        else:
            # fsapp gives the focus to the topmost focusable top-level.
            self.set_focusable(False)

    def on_focus(self) -> None:
        super().on_focus()
        self._show_focus_ring()

    def on_blur(self) -> None:
        super().on_blur()
        self.set_focusable(False)
        self._show_focus_ring()

    def _show_focus_ring(self) -> None:
        for index, stop in enumerate(self._stops()):
            stop.set_focus_ring(self.focused and index == self._current)

    def _enabled_from(self, index: int, step: int) -> int:
        """The first enabled stop from index on (wrapping around) in the direction of step, or the
        stop with the ring if none is enabled."""
        stops = self._stops()
        count = len(stops)
        for offset in range(count):
            candidate = (index + offset * step) % count
            if stops[candidate].enabled:
                return candidate
        return self._current

    def _move_focus(self, index: int, step: int) -> None:
        self._current = self._enabled_from(index, step)
        self._show_focus_ring()

    def on_key_down(self, event: KeyDown) -> None:
        match event.keycode:
            case Keycode.TAB:
                step = -1 if event.modifiers & Keymod.SHIFT else 1
                self._move_focus(self._current + step, step)
            case Keycode.SPACE if not event.repeat:
                self._stops()[self._current].on_left_click()
            case _:
                pass

    def on_navigation(self, event: NavigationEvent) -> None:
        match event.value:
            case Navigation.LEFT:
                self._move_focus(self._current - 1, -1)
            case Navigation.RIGHT:
                self._move_focus(self._current + 1, 1)
            case Navigation.FIRST:
                self._move_focus(0, 1)
            case Navigation.LAST:
                self._move_focus(len(self._stops()) - 1, -1)
            case Navigation.ACCEPT:
                self._stops()[self._current].on_left_click()
            case Navigation.BACK | Navigation.MENU:
                self.leave_keyboard()
            case _:
                pass


def blend(colour: TColour, background: TColour, opacity: float) -> TColour:
    """The opaque colour of colour drawn at the opacity over background."""
    r, g, b = (round(colour[i] * opacity + background[i] * (1 - opacity)) for i in range(3))
    return (r, g, b, 0xFF)


def group_width(count: int) -> float:
    return count * TILE_SIZE + max(count - 1, 0) * GAP


def find_image(name: str) -> str:
    for images_dir in get_images_dirs():
        path = os.path.join(images_dir, name)
        if os.path.exists(path):
            return path
    raise FileNotFoundError(name)
