from .drawingcontext import pop_clip
from .types import PaddingParam, PointerPosition
from .widget import Widget

# How far a notch of the wheel scrolls, in design units.
WHEEL_STEP = 48
# The scroll bar's thumb, drawn while the content is higher than the area: its width and its
# distance from the area's right edge.
THUMB_WIDTH = 4
THUMB_MARGIN = 3
THUMB_MIN_HEIGHT = 24
# The scroll bar's part of the area at its right edge, wider than the thumb, where a press drags
# the thumb or pages (while the content is higher than the area).
SCROLL_BAR_WIDTH = 12


class ScrollArea(Widget):
    """Shows its one child (the content, made inside it with `with`) inside its padding, as wide as
    that and at least as high, at its minimum height when that is higher, scrolled vertically by
    the wheel; nothing it draws reaches outside the area. Its own minimum height is its padding's,
    so that it takes the space it is given. A thumb at the right edge shows where it is scrolled;
    the pointer drags it, and a press on the track above or below it scrolls a page (the visible
    height) towards the press."""

    def __init__(self, *, padding: PaddingParam = None) -> None:
        super().__init__(padding=padding)
        self._scroll = 0.0
        self._max_scroll = 0.0
        # Where the thumb was pressed, from its top, while it is dragged.
        self._thumb_grab: float | None = None

    def _content(self) -> Widget | None:
        shown = [child for child in self._children if not child.is_hidden()]
        return shown[0] if shown else None

    def calculate_min_width(self) -> float:
        top, right, bottom, left = self.padding
        content = self._content()
        return left + (content.calculate_min_width() if content is not None else 0) + right

    def calculate_min_height(self, width: float) -> float:
        top, right, bottom, left = self.padding
        return top + bottom

    def get_scroll(self) -> float:
        return self._scroll

    def get_max_scroll(self) -> float:
        return self._max_scroll

    def scroll_to(self, scroll: float) -> None:
        """Scrolls the content to scroll (design units from its top), kept within the content."""
        scroll = min(max(scroll, 0), self._max_scroll)
        if scroll != self._scroll:
            self._scroll = scroll
            self.layout_children()
            self.refresh()

    def scroll_to_show(self, y: float, height: float) -> None:
        """Scrolls as little as needed for the content from y to y + height (design units from the
        area's top, as the content is now placed) to show inside the padding, its top if it does
        not fit."""
        top, _, bottom, _ = self.padding
        scroll = self._scroll + max(y + height - (self.height - bottom), 0)
        # Where y is then; its top wins over its bottom.
        scrolled_y = y - (scroll - self._scroll)
        if scrolled_y < top:
            scroll -= top - scrolled_y
        self.scroll_to(scroll)

    def layout_children(self) -> None:
        content = self._content()
        if content is None:
            return
        top, right, bottom, left = self.padding
        width = max(self.width - left - right, 0)
        visible = max(self.height - top - bottom, 0)
        height = max(visible, content.calculate_min_height(width))
        self._max_scroll = height - visible
        self._scroll = min(max(self._scroll, 0), self._max_scroll)
        content.move((left, top - self._scroll))
        content.set_size_internal((width, height))
        content.layout_children()

    def find_widget_at_position(self, position: PointerPosition):
        x, y = position
        if self._in_scroll_bar(x) and 0 <= y < self.height:
            return self
        return super().find_widget_at_position(position)

    def _in_scroll_bar(self, x: float) -> bool:
        return self._max_scroll > 0 and self.width - SCROLL_BAR_WIDTH <= x < self.width

    def _thumb(self) -> tuple[float, float]:
        """The thumb's top and height."""
        track = self.height - 2 * THUMB_MARGIN
        total = self.height + self._max_scroll
        height = max(track * self.height / total, THUMB_MIN_HEIGHT)
        fraction = self._scroll / self._max_scroll if self._max_scroll > 0 else 0
        return THUMB_MARGIN + (track - height) * fraction, height

    def on_left_press(self) -> None:
        x, y = self.get_mouse_position()
        if not self._in_scroll_bar(x):
            return
        top, height = self._thumb()
        if top <= y < top + height:
            self._thumb_grab = y - top
            return
        padding_top, _, padding_bottom, _ = self.padding
        page = max(self.height - padding_top - padding_bottom, 0)
        self.scroll_to(self._scroll + (page if y >= top else -page))

    def on_mouse_motion(self) -> None:
        if self._thumb_grab is None:
            return
        _, height = self._thumb()
        room = self.height - 2 * THUMB_MARGIN - height
        y = self.get_mouse_position()[1]
        fraction = (y - self._thumb_grab - THUMB_MARGIN) / room if room > 0 else 0
        self.scroll_to(min(max(fraction, 0), 1) * self._max_scroll)

    def on_left_release(self) -> None:
        self._thumb_grab = None

    def on_wheel(self, dx: float, dy: float) -> bool:
        if self._max_scroll <= 0:
            return False
        self.scroll_to(self._scroll - dy * WHEEL_STEP)
        return True

    def draw(self) -> None:
        self.on_paint()
        dc = self.create_dc()
        dc.push_clip()
        try:
            self.draw_children()
        finally:
            pop_clip()
        if self._max_scroll > 0:
            self._draw_thumb()

    def _draw_thumb(self) -> None:
        dc = self.create_dc()
        y, height = self._thumb()
        x = self.width - THUMB_MARGIN - THUMB_WIDTH
        dc.set_fill_colour(self.theme.scroll_thumb)
        dc.draw_filled_rectangle((x, y), (THUMB_WIDTH, height))
