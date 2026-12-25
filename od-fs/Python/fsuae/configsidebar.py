"""The configuration window's sidebar, also the settings window's and the ROM manager's: the list of
categories along the window's left side, each showing its page in the content area beside it, with a
status line under its label where the window gives one (set_statuses). Only fsgui is used here.

fsgui has no widget focus, so the window passes its navigation on (move_focus, accept_focus): the
focus ring shows from the first arrow key until a press, while the window has the keyboard focus,
as the dock's (app/dock.py)."""

import os
from dataclasses import dataclass
from typing import Protocol

from fsgui.button import BaseButton
from fsgui.font import UI_FONT_SIZE, Font
from fsgui.image import Image
from fsgui.layout import VerticalLayout
from fsgui.path import Path
from fsgui.resources import get_images_dirs
from fsgui.scale import get_scale
from fsgui.signal import Signal
from fsgui.theme import CONTROL_RADIUS
from fsgui.types import TColour
from fsgui.widget import Widget

from fsuae.gui.theme import FSUAETheme, fsuae_theme, window_background

WIDTH = 208
PADDING = 12
GAP = 4

ITEM_HEIGHT = 40
ITEM_PADDING = 12
# An item with a status line: its label and the status under it.
STATUS_ITEM_HEIGHT = 48
STATUS_ITEM_PADDING = 8
ITEM_RADIUS = CONTROL_RADIUS
ICON_SIZE = 18
ICON_GAP = 8
FOCUS_RING_WIDTH = 2
# The explicit mark: a dot at the item's right (a page with explicit settings).
MARK_RADIUS = 3

# The label at the widgets' text size (fsgui/font.py), the status line smaller.
LABEL_FONT = Font("UI", UI_FONT_SIZE, Font.SEMI_BOLD)
STATUS_FONT = Font("UI", 12)


@dataclass(frozen=True)
class Category:
    # Also the icon's name, Config/<id>.svg in the images directories, unless icon names another.
    id: str
    label: str
    icon: str = ""


CATEGORIES = [
    Category("summary", "Summary"),
    Category("floppies", "Floppy drives"),
    Category("hd", "Hard drives"),
    Category("cpu", "CPU & RAM"),
    Category("chipset", "ROM & chipset"),
    Category("audio", "Audio"),
    Category("expansions", "Expansions"),
    Category("other", "Other"),
]


class SidebarOwner(Protocol):
    """What an item's sidebar does for it (Sidebar, or a sidebar of the same kind)."""

    def select(self, index: int) -> None: ...

    def hide_focus_ring(self) -> None: ...


class SidebarItem(BaseButton):
    """A category: its icon and label, filled while hovered or selected."""

    def __init__(self, sidebar: SidebarOwner, index: int, category: Category) -> None:
        super().__init__()
        self.font = LABEL_FONT
        self._sidebar = sidebar
        self.index = index
        self.category = category
        self.selected = False
        self.focus_ring = False
        self.marked = False
        self.status = ""
        # Whether the item is the one selected, for assistive technology.
        self.accessible_current = False
        # Whether the status calls for attention (drawn in the attention colour).
        self.attention = False
        self._icon_path = find_image(category.icon or f"Config/{category.id}.svg")
        # The rendered icon, per pixel size and colour.
        self._icons: dict[tuple[int, TColour], Image] = {}

    def calculate_min_width(self) -> float:
        return 0

    def calculate_min_height(self, width: float) -> float:
        if not self.status:
            return ITEM_HEIGHT
        lines = LABEL_FONT.measure_text("Åg")[1] + STATUS_FONT.measure_text("Åg")[1]
        return max(STATUS_ITEM_HEIGHT, lines + 2 * STATUS_ITEM_PADDING)

    def set_status(self, status: str, attention: bool = False) -> None:
        if (status, attention) != (self.status, self.attention):
            self.status = status
            self.attention = attention
            self.refresh()

    def on_left_press(self) -> None:
        super().on_left_press()
        self._sidebar.hide_focus_ring()

    def _on_activate(self) -> None:
        super()._on_activate()
        self._sidebar.select(self.index)

    def set_state(self, *, selected: bool, focus_ring: bool, marked: bool) -> None:
        if (selected, focus_ring, marked) != (self.selected, self.focus_ring, self.marked):
            self.selected = selected
            self.focus_ring = focus_ring
            self.marked = marked
            self.accessible_current = selected
            self.refresh()

    def icon_colour(self, theme: FSUAETheme, colour: TColour) -> TColour:
        """The icon's colour when the item is not selected (colour is the label's)."""
        return theme.category_colours.get(self.category.id, colour)

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        if self.selected:
            fill: TColour | None = theme.accent
            colour = theme.accent_text
            status_colour = theme.accent_quiet_text
        else:
            fill = theme.sidebar_hover if self.is_mouse_hovering() else None
            colour = theme.primary_text
            status_colour = theme.attention_text if self.attention else theme.secondary_text
        width, height = self.size
        if fill is not None:
            dc.set_fill_colour(fill)
            dc.fill_path(Path().rounded_rectangle(0, 0, width, height, (ITEM_RADIUS,) * 4))
        if self.focus_ring:
            # Inside the item; on the selected item (filled with the ring's colour) a white ring
            # inside its edge.
            inset = FOCUS_RING_WIDTH if self.selected else 0
            ring_colour = theme.accent_text if self.selected else theme.accent_foreground
            half = FOCUS_RING_WIDTH / 2
            radius = max(ITEM_RADIUS - inset - half, 0)
            ring = Path().rounded_rectangle(
                inset + half,
                inset + half,
                width - 2 * (inset + half),
                height - 2 * (inset + half),
                (radius,) * 4,
            )
            dc.stroke_path(ring, FOCUS_RING_WIDTH, colour=ring_colour)

        scale = get_scale()
        if self.selected:
            icon_colour = colour
        else:
            icon_colour = self.icon_colour(theme, colour)
        icon = self._icon(round(ICON_SIZE * scale), icon_colour)
        dc.draw_image(icon, (ITEM_PADDING, (height - icon.height / scale) / 2))
        text_x = ITEM_PADDING + ICON_SIZE + ICON_GAP
        text_right = ITEM_PADDING
        if self.marked:
            text_right += 2 * MARK_RADIUS + ICON_GAP
            dc.set_fill_colour(colour)
            dc.draw_filled_circle((width - ITEM_PADDING - MARK_RADIUS, height / 2), MARK_RADIUS)
        dc.set_text_colour(colour)
        text_width = width - text_x - text_right
        if not self.status:
            dc.draw_text_centred(self.category.label, (text_x, 0), (text_width, height), elide=True)
            return
        label_height = LABEL_FONT.measure_text("Åg")[1]
        status_height = STATUS_FONT.measure_text("Åg")[1]
        top = (height - label_height - status_height) / 2
        dc.draw_text_centred(
            self.category.label, (text_x, top), (text_width, label_height), elide=True
        )
        dc.set_font(STATUS_FONT)
        dc.set_text_colour(status_colour)
        dc.draw_text_centred(
            self.status, (text_x, top + label_height), (text_width, status_height), elide=True
        )

    def _icon(self, pixels: int, colour: TColour) -> Image:
        key = (pixels, colour)
        icon = self._icons.get(key)
        if icon is None:
            icon = Image.from_svg(self._icon_path, (pixels, pixels)).tint(*colour)
            self._icons[key] = icon
        return icon


class Sidebar(Widget):
    """The categories, one selected (the first at first); selected emits a category's index when the
    user selects it (a press, or the focus ring and Return or Space)."""

    def __init__(self, categories: list[Category], *, width: float = WIDTH) -> None:
        super().__init__(padding=PADDING)
        self._width = width
        self.style.background_color = window_background
        self.selected = Signal[int]()
        self.index = 0
        # The item with the focus ring, while it shows (focus_ring_shown), and whether the
        # window has the keyboard focus, which it needs.
        self.focus_index = 0
        self.focus_ring_shown = False
        self.window_focused = False
        self._marks = [False] * len(categories)
        with VerticalLayout(gap=GAP):
            self.items = [
                SidebarItem(self, index, category).fill()
                for index, category in enumerate(categories)
            ]
        self._update_items()

    def calculate_min_width(self) -> float:
        return self._width

    def calculate_min_height(self, width: float) -> float:
        assert self.layout is not None
        return 2 * PADDING + self.layout.calculate_min_height(width - 2 * PADDING)

    def on_paint(self) -> None:
        super().on_paint()
        dc = self.create_dc()
        dc.set_pen_colour(fsuae_theme(self.theme).divider)
        dc.draw_outline((0, 0), self.size, top=False, bottom=False, left=False)

    def set_index(self, index: int) -> None:
        """Shows the category as selected; emits nothing."""
        if index != self.index:
            self.index = index
            self._update_items()

    def select(self, index: int) -> None:
        """The user has selected the category."""
        self.focus_index = index
        self.set_index(index)
        self.selected.emit(index)

    def set_marks(self, marks: list[bool]) -> None:
        """Which categories are marked (have explicit settings)."""
        if marks != self._marks:
            self._marks = list(marks)
            self._update_items()

    def set_statuses(self, statuses: list[str], attention: list[bool] | None = None) -> None:
        """The categories' status lines, shown under their labels ("" for none), those that call for
        attention (attention) in the attention colour."""
        for index, (item, status) in enumerate(zip(self.items, statuses, strict=True)):
            item.set_status(status, attention is not None and attention[index])

    def is_marked(self, index: int) -> bool:
        return self._marks[index]

    def set_window_focused(self, focused: bool) -> None:
        self.window_focused = focused
        self._update_items()

    def has_focus_ring(self) -> bool:
        return self.focus_ring_shown and self.window_focused

    def hide_focus_ring(self) -> None:
        self.focus_ring_shown = False
        self._update_items()

    def move_focus(self, step: int) -> None:
        """Moves the focus ring to the next item up (step -1) or down (1), showing it where it is if
        it was hidden; it stops at the ends."""
        if self.focus_ring_shown:
            self.focus_index = min(max(self.focus_index + step, 0), len(self.items) - 1)
        else:
            self.focus_index = self.index
            self.focus_ring_shown = True
        self._update_items()

    def focus_first_or_last(self, last: bool) -> None:
        self.focus_index = len(self.items) - 1 if last else 0
        self.focus_ring_shown = True
        self._update_items()

    def accept_focus(self) -> None:
        """Selects the item with the focus ring."""
        self.select(self.focus_index)

    def _update_items(self) -> None:
        ring = self.has_focus_ring()
        for item in self.items:
            item.set_state(
                selected=item.index == self.index,
                focus_ring=ring and item.index == self.focus_index,
                marked=self._marks[item.index],
            )


def find_image(name: str) -> str:
    for images_dir in get_images_dirs():
        path = os.path.join(images_dir, name)
        if os.path.exists(path):
            return path
    raise FileNotFoundError(name)
