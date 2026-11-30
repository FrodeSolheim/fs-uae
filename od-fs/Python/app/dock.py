"""The dock: a bar of tiles along the bottom of the main window's client area, as wide as it and
moved along its bottom edge when it changes, shown while the UI is (app/maindock.py). A top-level in
the normal band, like the UI's windows, which can be moved over it, but not one of them
(uiwindows.is_ui_window). The client area keeps its size: the emulator window is behind the dock,
and the start zoom's emulator window (in the panel band during the zoom) zooms over it.

Its tiles are in three groups: one at the left, one centred on the window and one at the right. A
click on a tile leaves the dock where it is in the stacking order (a window over it stays over it)
and the keyboard focus where it is: the dock takes it only from enter_keyboard
(Mod+D), and gives it up when it loses it. While it has it, Tab, Shift+Tab, left and right, Home and
End move the focus ring between the tiles, Return or Space activates the tile with the ring, and
Escape (navigation's back or menu) gives the focus back to the window that had it.

A tile without an action is disabled: drawn faded, flat on the dock's background, and skipped by
the focus ring, as desktop toolkits skip disabled widgets when tabbing.

Its shadow above it falls on the client area: a translucent child window of the dock, so that a
window over the dock covers it too."""

import math
import os
from collections.abc import Callable
from dataclasses import dataclass

from fsapp.surfaceapi.v1 import Keycode, KeyDown, Keymod, Navigation, NavigationEvent, Role
from fsgui.borderlesswindow import BorderlessWindow
from fsgui.button import CustomButton
from fsgui.font import Font
from fsgui.image import Image
from fsgui.resources import get_images_dirs
from fsgui.scale import get_scale
from fsgui.types import Position, TColour
from fsgui.window import Window
from fsgui.windowmanager import WindowManager, get_client_size
from fsuae.gui.theme import fsuae_theme, surface_background

# In design units.
DOCK_HEIGHT = 84
PADDING = 8
GAP = 8
TILE_SIZE = 68
ICON_SIZE = (36, 32)
ICON_LABEL_GAP = 4
FOCUS_RING_WIDTH = 2

LABEL_FONT = Font("Inter/Inter", 12, Font.SEMI_BOLD)
# A disabled tile: on the dock's background (the theme's surface background), its icon and label at
# this opacity.
DISABLED_OPACITY = 0.33

# The shadow above the dock, as CSS's box-shadow: 0 -4px 16px rgba(20, 28, 45, 0.12) (the theme's
# shadow colour). A blur of 16 is a Gaussian with a standard deviation of 8; the shadow reaches
# 4 + 16 units above the dock.
SHADOW_ALPHA = 0.12
SHADOW_OFFSET = 4
SHADOW_BLUR = 16
SHADOW_HEIGHT = SHADOW_OFFSET + SHADOW_BLUR

# The icons' SVG files' view box (the icons are drawn at its aspect, as wide as ICON_SIZE).
ICON_VIEW_BOX = (44, 40)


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
        # Named by its icon (settings, roms), for tests (the automation channel's widget paths).
        super().__init__(parent=parent, size=(TILE_SIZE, TILE_SIZE), name=f"dock-{item.icon}")
        self.item = item
        # For a tooltip to show (fsgui has no tooltips yet).
        self.tooltip = item.tooltip or item.label
        self.focus_ring = False
        self._icon_path = find_image(f"Dock/{item.icon}.svg")
        # The rendered icon, per width in pixels and faded or not.
        self._icons: dict[tuple[int, bool], Image] = {}
        self.set_enabled(item.action is not None)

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
        if not self.enabled:
            background = theme.surface_background
        elif self.is_mouse_hovering():
            background = theme.pressed if self.is_mouse_pressed() else theme.hover
        else:
            background = theme.card_background
        dc.set_fill_colour(background)
        dc.set_pen_colour(theme.divider)
        dc.draw_filled_rectangle_with_outline((0, 0), self.size)

        dc.set_font(LABEL_FONT)
        if self.enabled:
            dc.set_text_colour(theme.primary_text)
        else:
            dc.set_text_colour(blend(theme.primary_text, background, DISABLED_OPACITY))
        _, label_height = LABEL_FONT.measure_text(self.item.label)
        top = (self.height - (ICON_SIZE[1] + ICON_LABEL_GAP + label_height)) / 2

        scale = get_scale()
        icon = self._icon(round(ICON_SIZE[0] * scale), faded=not self.enabled)
        # Centred on the icon's box: at the view box's aspect, it is a little higher than the box.
        dc.draw_image(
            icon,
            (
                (self.width - icon.width / scale) / 2,
                top + (ICON_SIZE[1] - icon.height / scale) / 2,
            ),
        )
        dc.draw_text_centred(
            self.item.label,
            (0, top + ICON_SIZE[1] + ICON_LABEL_GAP),
            (self.width, label_height),
            horizontally=True,
        )

        if self.focus_ring:
            dc.set_pen_colour(theme.accent_foreground)
            dc.draw_outline((0, 0), self.size, width=FOCUS_RING_WIDTH)

    def _icon(self, width: int, faded: bool) -> Image:
        icon = self._icons.get((width, faded))
        if icon is None:
            if faded:
                icon = self._icon(width, False).faded(DISABLED_OPACITY)
            else:
                height = round(width * ICON_VIEW_BOX[1] / ICON_VIEW_BOX[0])
                icon = Image.from_svg(self._icon_path, (width, height))
            self._icons[(width, faded)] = icon
        return icon


class DockShadow(BorderlessWindow):
    """The dock's shadow, SHADOW_HEIGHT above it: a translucent child window of the dock."""

    def __init__(self, dock: "Dock") -> None:
        super().__init__(role=Role.CHILD, parent=dock)
        self.set_focusable(False)
        self.get_surface().set_translucent(True)
        self.set_visible(True)

    def on_paint(self) -> None:
        dc = self.create_window_dc().pixel_view
        shadow = fsuae_theme(self.theme).shadow
        width, height = dc.size
        scale = get_scale()
        sigma = SHADOW_BLUR / 2
        for row in range(int(height)):
            # The distance from the row's middle to the dock's top edge, in design units.
            distance = (height - row - 0.5) / scale
            alpha = (
                SHADOW_ALPHA * 0.5 * math.erfc((distance - SHADOW_OFFSET) / (sigma * math.sqrt(2)))
            )
            dc.set_fill_colour((*shadow, round(alpha * 255)))
            dc.draw_filled_rectangle((0, row), (width, 1))


class Dock(BorderlessWindow):
    raise_on_press = False

    def __init__(self, left: list[DockItem], centre: list[DockItem], right: list[DockItem]) -> None:
        super().__init__("Dock", size=(1, DOCK_HEIGHT))
        # Focusable only from enter_keyboard until it loses the focus: a click on a tile leaves the
        # focus where it is.
        self.set_focusable(False)
        self.style.background_color = surface_background
        self._groups = [[DockTile(self, item) for item in group] for group in (left, centre, right)]
        self.tiles = [tile for group in self._groups for tile in group]
        # The index of the tile with the focus ring (shown only while the dock has the focus).
        self._current = 0
        # The window that had the focus when the dock took it, which gets it back on Escape.
        self._previous_focus: Window | None = None
        self.shadow = DockShadow(self)
        self._follow_client_area()
        self.on(WindowManager.get().client_size_changed, self._follow_client_area)

    def _follow_client_area(self) -> None:
        width, height = get_client_size()
        self.place((0, height - DOCK_HEIGHT), width)

    def place(self, position: Position, width: float) -> None:
        """Places the dock at position (its top left corner, in the client area's design units),
        width wide, and its shadow above it."""
        if self.get_position() != position:
            self.move(position)
        if self.get_width() != width:
            self.set_size((width, DOCK_HEIGHT))
        shadow_position = (position[0], position[1] - SHADOW_HEIGHT)
        if self.shadow.get_position() != shadow_position:
            self.shadow.move(shadow_position)
        if self.shadow.get_size() != (width, SHADOW_HEIGHT):
            self.shadow.set_size((width, SHADOW_HEIGHT))

    def on_resize(self) -> None:
        super().on_resize()
        width = self.width
        left, centre, right = self._groups
        self._place_group(left, PADDING)
        self._place_group(centre, (width - group_width(len(centre))) / 2)
        self._place_group(right, width - PADDING - group_width(len(right)))

    def _place_group(self, tiles: list[DockTile], x: float) -> None:
        for index, tile in enumerate(tiles):
            tile.set_position((x + index * (TILE_SIZE + GAP), PADDING))

    def on_paint(self) -> None:
        super().on_paint()
        dc = self.create_window_dc()
        dc.set_pen_colour(fsuae_theme(self.theme).strong_divider)
        dc.draw_outline((0, 0), self.get_window_size(), right=False, bottom=False, left=False)

    def tile(self, label: str) -> DockTile:
        """The tile with this label (for the test aids)."""
        return next(tile for tile in self.tiles if tile.item.label == label)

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
        for index, tile in enumerate(self.tiles):
            tile.set_focus_ring(self.focused and index == self._current)

    def _enabled_from(self, index: int, step: int) -> int:
        """The first enabled tile from index on (wrapping around) in the direction of step, or the
        tile with the ring if none is enabled."""
        count = len(self.tiles)
        for offset in range(count):
            candidate = (index + offset * step) % count
            if self.tiles[candidate].enabled:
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
                self.tiles[self._current].on_left_click()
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
                self._move_focus(len(self.tiles) - 1, -1)
            case Navigation.ACCEPT:
                self.tiles[self._current].on_left_click()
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
