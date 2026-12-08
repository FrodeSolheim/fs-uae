import os
from collections.abc import Sequence
from typing import Any

from .drawingcontext import DrawingContext
from .font import Font
from .image import Image
from .item import Item
from .path import Path
from .resources import get_images_dirs
from .scale import get_scale
from .signal import Signal
from .theme import FlatStyle, resolve_colour
from .types import Size, TColour
from .widget import Widget

# The space beside a segment's text.
SEGMENT_PADDING = 12

# An item's icon (Item.icon), in design units.
ICON_SIZE = 20

# No item chosen (index).
NO_INDEX = -1


class SegmentedChoice(Widget):
    """A choice of a few items shown side by side as segments of one button, sharing the outlines
    where they meet, the chosen one filled as a list's chosen item (pressed in while disabled). It
    is used as a Choice is: the same items, signal and index; a click on a segment chooses it, and
    index NO_INDEX shows none chosen. With a style, it has the flat look (FlatStyle): one box, with
    the style's separator lines between the segments (or none), and an item's icon (Item.icon) in
    place of its text, in the text's colour."""

    def __init__(
        self,
        items: Sequence[Item | str],
        *,
        font: Font | None = None,
        parent: Widget | None = None,
        size: Size | None = None,
        controlled: bool = False,
        style: FlatStyle | None = None,
    ) -> None:
        super().__init__(font=font, parent=parent, size=size)
        self._flat = style
        # A controlled choice shows only what the program sets; an uncontrolled one shows the user's
        # choice before emitting it.
        self._controlled = controlled
        # Every segment the user clicks, the chosen one's included; not the program's choices.
        self.selected = Signal[int]()
        self.index = 0
        self.items = [item if isinstance(item, Item) else Item(item) for item in items]
        for i, item in enumerate(self.items):
            item.index = i
        self.enable_hover_state()
        self.enable_pressed_state()
        self.enable_mouse_motion_events()
        # The segment under the pointer when last painted (the flat look's hover).
        self._hover_segment: int | None = None
        # The rendered icons, per image, pixel size and colour.
        self._icons: dict[tuple[str, int, TColour], Image] = {}

    def item_data(self, index: int) -> Any:
        return self.items[index].data

    def find_index_by_data(self, data: Any) -> int | None:
        for item in self.items:
            if item.data == data:
                return item.index
        return None

    def set_index(self, index: int) -> None:
        """Shows the item chosen; emits nothing."""
        if index == self.index:
            return
        self.index = index
        self.refresh()

    def calculate_min_height(self, width: float) -> float:
        return self._flat.height if self._flat is not None else self.theme.control_height

    def calculate_min_width(self) -> float:
        if self._min_width is not None:
            return self._min_width
        widest = max((self.font.measure_text(item.text)[0] for item in self.items), default=0)
        return len(self.items) * (widest + 2 * SEGMENT_PADDING)

    def _segment_x(self, index: int) -> float:
        """Where the segment starts: the segments share the width equally, in whole units."""
        return round(index * self.width / len(self.items))

    def _segment_at(self, x: float) -> int | None:
        for i in range(len(self.items)):
            if self._segment_x(i) <= x < self._segment_x(i + 1):
                return i
        return None

    def on_left_click(self) -> None:
        if not self.enabled:
            return
        index = self._segment_at(self.get_mouse_position()[0])
        if index is None or not self.items[index].enabled:
            return
        if not self._controlled:
            self.set_index(index)
        self.selected.emit(index)

    def _hovered_segment(self) -> int | None:
        if self.enabled and self.is_mouse_hovering():
            return self._segment_at(self.get_mouse_position()[0])
        return None

    def on_mouse_motion(self) -> None:
        if self._flat is not None and self._hovered_segment() != self._hover_segment:
            self.refresh()

    def _pressed_segment(self) -> int | None:
        if self.enabled and self.is_mouse_pressed() and self.is_mouse_hovering():
            return self._segment_at(self.get_mouse_position()[0])
        return None

    def on_paint(self) -> None:
        if not self.items:
            return
        if self._flat is not None:
            self._paint_flat(self._flat)
            return
        dc = self.create_dc()
        theme = self.theme
        last = len(self.items) - 1
        pressed = self._pressed_segment()
        # Laid out in pixels: each segment but the last reaches one outline width over the next
        # one's left outline, so that neighbours share one line at any scale.
        unit = dc.design_line_to_pixels(1)
        pixels = dc.pixel_view
        _, _, total_width, height = dc.rect_to_view_pixels((0, 0), self.size)
        starts = [
            dc.rect_to_view_pixels((self._segment_x(i), 0), (0, 0))[0] for i in range(last + 1)
        ]
        ends = [x + unit for x in starts[1:]] + [total_width]
        # The chosen and pressed segments are drawn last, so that the outline they share with a
        # neighbour is theirs.
        order = sorted(range(last + 1), key=lambda i: i in (self.index, pressed))
        for i in order:
            pressed_in = i in (self.index, pressed)
            square = (i > 0, i < last)
            theme.paint_segment(
                pixels,
                (starts[i], 0),
                (ends[i] - starts[i], height),
                pressed_in,
                square,
                enabled=self.enabled,
            )

        # The outline where segments meet, which their square corners leave out.
        dc.set_fill_colour(theme.field_outline_colour(self.enabled))
        for x in starts[1:]:
            pixels.draw_filled_rectangle((x, 0), (unit, height))

        chosen = self.enabled and 0 <= self.index <= last
        if chosen:
            # The chosen segment inside its outline, in the colour of a list's chosen item.
            x = starts[self.index] + unit
            width = ends[self.index] - unit - x
            dc.set_fill_colour(theme.selection)
            pixels.draw_filled_rectangle((x, unit), (width, height - 2 * unit))

        for i, item in enumerate(self.items):
            if chosen and i == self.index:
                dc.set_text_colour(theme.selection_text)
            else:
                dc.set_text_colour(theme.field_text_colour(self.enabled and item.enabled))
            end = starts[i + 1] if i < last else total_width
            pixels.draw_text_centred(
                item.text, (starts[i], 0), (end - starts[i], height), horizontally=True
            )

    def _paint_flat(self, style: FlatStyle) -> None:
        dc = self.create_dc()
        theme = self.theme
        theme.paint_flat_box(dc, self.size, style, enabled=self.enabled)
        pixels = dc.pixel_view
        unit = dc.design_line_to_pixels(1)
        _, _, total_width, height = dc.rect_to_view_pixels((0, 0), self.size)
        last = len(self.items) - 1
        starts = [
            dc.rect_to_view_pixels((self._segment_x(i), 0), (0, 0))[0] for i in range(last + 1)
        ]
        ends = [*starts[1:], total_width]
        # Inside the outline, with the box's inner corners where a segment is at its end.
        radius = max(style.radius * dc.scale - unit, 0)

        def segment_path(i: int) -> Path:
            x = starts[i] + (unit if i == 0 else 0)
            width = ends[i] - (unit if i == last else 0) - x
            left = radius if i == 0 else 0
            right = radius if i == last else 0
            return Path().rounded_rectangle(
                x, unit, width, height - 2 * unit, (left, right, right, left)
            )

        pressed = self._pressed_segment()
        if pressed is not None and pressed != self.index:
            dc.set_fill_colour(theme.flat_pressed)
            pixels.fill_path(segment_path(pressed))
        self._hover_segment = self._hovered_segment()
        hover = self._hover_segment
        if style.gradient and hover is not None and hover not in (pressed, self.index):
            stops = theme.flat_gradient_stops(
                style, enabled=True, hover=True, highlight=unit / (height - 2 * unit)
            )
            pixels.fill_path_with_vertical_gradient(
                segment_path(hover), unit, height - 2 * unit, stops
            )
        chosen = 0 <= self.index <= last
        if chosen:
            if self.enabled:
                fill = theme.selection
            elif style.disabled_opacity is not None:
                fill = theme.flat_text_colour(style, False)
            else:
                fill = theme.flat_outline_colour(style, True)
            dc.set_fill_colour(fill)
            pixels.fill_path(segment_path(self.index))
        if style.separator is not None:
            dc.set_fill_colour(resolve_colour(style.separator, theme))
            for x in starts[1:]:
                pixels.draw_filled_rectangle((x, unit), (unit, height - 2 * unit))

        for i, item in enumerate(self.items):
            if chosen and i == self.index:
                colour: TColour = theme.selection_text
            else:
                colour = theme.flat_text_colour(style, self.enabled and item.enabled)
            if item.icon is not None:
                self._draw_icon(dc, item.icon, colour, (starts[i], ends[i]), height)
                continue
            dc.set_text_colour(colour)
            pixels.draw_text_centred(
                item.text, (starts[i], 0), (ends[i] - starts[i], height), horizontally=True
            )

    def _draw_icon(
        self, dc: DrawingContext, icon: str, colour: TColour, span: tuple[int, int], height: int
    ) -> None:
        """The icon centred in the segment spanning these pixels, in a box height pixels high."""
        scale = get_scale()
        pixels = round(ICON_SIZE * scale)
        key = (icon, pixels, colour)
        image = self._icons.get(key)
        if image is None:
            image = Image.from_svg(_find_image(icon), (pixels, pixels)).tint(*colour)
            self._icons[key] = image
        x = (span[0] + span[1] - image.width) // 2
        y = (height - image.height) // 2
        dc.pixel_view.draw_image(image, (x, y))


def _find_image(name: str) -> str:
    for images_dir in get_images_dirs():
        path = os.path.join(images_dir, name)
        if os.path.exists(path):
            return path
    raise FileNotFoundError(name)
