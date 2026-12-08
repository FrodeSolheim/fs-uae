"""Scrolling shared by the ADF Viewer's hex view, file list and problems list: rows of one height
that the widget scrolls itself (drawing only those in view), the wheel, and a thumb that shows
where the view is."""

from collections.abc import Callable

from fsgui.widget import Widget

WHEEL_ROWS = 3
THUMB_MIN_LENGTH = 24


def thumb(view: float, content: float, position: float) -> tuple[float, float]:
    """A thumb's start and length along a track as long as the view, for content scrolled to the
    position (all in design units)."""
    length = max(view * view / content, THUMB_MIN_LENGTH) if content > 0 else view
    max_position = content - view
    start = (view - length) * position / max_position if max_position > 0 else 0
    return start, length


class RowScroll:
    """The widget's vertical scroll position over its rows (row_count gives how many), in design
    units from the first row's top, kept within them. Changing it refreshes the widget."""

    def __init__(self, widget: Widget, row_height: float, row_count: Callable[[], int]) -> None:
        self._widget = widget
        self.row_height = row_height
        self._row_count = row_count
        self.position = 0.0

    @property
    def max(self) -> float:
        return max(self._row_count() * self.row_height - self._widget.height, 0)

    def scroll_to(self, position: float) -> None:
        position = min(max(position, 0), self.max)
        if position != self.position:
            self.position = position
            self._widget.refresh()

    def keep_within(self) -> None:
        """Keeps the position within the rows after the widget's height or rows changed."""
        self.scroll_to(self.position)

    def wheel(self, dy: float) -> None:
        self.scroll_to(self.position - dy * WHEEL_ROWS * self.row_height)

    def page_rows(self) -> int:
        """The rows the widget shows whole (at least 1)."""
        return max(int(self._widget.height // self.row_height), 1)

    def rows_in_view(self) -> range:
        first = int(self.position // self.row_height)
        last = int((self.position + self._widget.height - 1) // self.row_height)
        return range(first, min(last, self._row_count() - 1) + 1)

    def row_y(self, row: int) -> float:
        """The row's top in the widget."""
        return row * self.row_height - self.position

    def row_at(self, y: float) -> int:
        """The row at y in the widget (which may be past the rows)."""
        return int((y + self.position) // self.row_height)

    def show_row(self, row: int) -> None:
        """Scrolls as little as needed for the row to show whole."""
        top = row * self.row_height
        if top < self.position:
            self.scroll_to(top)
        elif top + self.row_height > self.position + self._widget.height:
            self.scroll_to(top + self.row_height - self._widget.height)

    def thumb(self) -> tuple[float, float]:
        """The thumb's top and height, along the widget's height."""
        content = self._row_count() * self.row_height
        return thumb(self._widget.height, content, self.position)

    def drag_thumb(self, top: float) -> None:
        """Scrolls to where the thumb's top at top shows."""
        _, length = self.thumb()
        track = self._widget.height - length
        if track > 0:
            self.scroll_to(top / track * self.max)
