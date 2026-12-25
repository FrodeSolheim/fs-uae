"""The ADF Viewer's file list: a disk's files and directories, every directory open and its entries
indented under it, a row each with the name, size, protection bits and date. It scrolls itself and
draws only the rows in view. An entry is selected with a click or the keys, and activated with a
double click or Return. A name too long for the room the columns leave (a long filename, deep in
the tree) is shown in full, with the columns after it, and the list scrolls sideways to them."""

from fsapp.api.surface.v1 import Keycode, KeyDown
from fsgui.drawingcontext import pop_clip
from fsgui.signal import Signal
from fsgui.widget import Widget

from .filesystem import Entry, EntryKind
from .scrolling import RowScroll, thumb

ROW_HEIGHT = 20
PADDING = 8
INDENT = 16
GAP = 12
# The columns' widths, after the name's.
SIZE_WIDTH = 64
PROTECTION_WIDTH = 70
DATE_WIDTH = 140
MIN_NAME_WIDTH = 160
# The columns after the name's, with the gaps before them.
COLUMNS_WIDTH = SIZE_WIDTH + PROTECTION_WIDTH + DATE_WIDTH + 3 * GAP
VISIBLE_ROWS = 8
THUMB_WIDTH = 4
THUMB_MARGIN = 2
# Sideways, for a turn of the wheel and a press of Left or Right.
WHEEL_STEP = 60
KEY_STEP = 20


def columns(entry: Entry) -> tuple[str, str, str]:
    """The entry's size (Dir for a directory), protection bits and date, as shown."""
    size = "Dir" if entry.kind == EntryKind.DIRECTORY else f"{entry.size or 0:,}"
    return size, entry.protection_text, str(entry.date)


def _rows(root: Entry | None) -> list[tuple[int, Entry]]:
    """The entries under the root, depth first in the tree's order, with their depths."""
    rows: list[tuple[int, Entry]] = []
    stack = [(0, entry) for entry in reversed(root.entries)] if root else []
    while stack:
        depth, entry = stack.pop()
        rows.append((depth, entry))
        stack.extend((depth + 1, child) for child in reversed(entry.entries))
    return rows


class FileList(Widget):
    """The entries under the root directory (or, for None, the empty text). entry_selected tells
    the entry selected (or None), entry_activated the entry double-clicked or Return was pressed
    on."""

    def __init__(
        self, root: Entry | None, *, empty_text: str = "", parent: Widget | None = None
    ) -> None:
        super().__init__(parent=parent)
        self.rows = _rows(root)
        self.empty_text = empty_text
        self.selected: Entry | None = None
        self.entry_selected: Signal[[Entry | None]] = Signal()
        self.entry_activated: Signal[[Entry]] = Signal()
        self._index: int | None = None
        self._scroll = RowScroll(self, ROW_HEIGHT, lambda: len(self.rows))
        self._horizontal_scroll = 0.0
        # The widest indented name, measured for these rows.
        self._widest_name = 0.0
        self._measured_rows: list[tuple[int, Entry]] | None = None

    def lines(self) -> list[tuple[str, str, str, str]]:
        """The rows' texts: the name, indented two spaces per level, the size, protection bits and
        date."""
        return [("  " * depth + entry.name, *columns(entry)) for depth, entry in self.rows]

    def accepts_focus(self) -> bool:
        return True

    def calculate_min_width(self) -> float:
        return 2 * PADDING + MIN_NAME_WIDTH + COLUMNS_WIDTH

    def calculate_min_height(self, width: float) -> float:
        return VISIBLE_ROWS * ROW_HEIGHT

    def set_root(self, root: Entry | None) -> None:
        """Lists the entries under another root (the disk read again), with none selected (emitting
        entry_selected with None if one was)."""
        self.rows = _rows(root)
        self._scroll.keep_within()
        self.refresh()
        self._select_index(None)

    # Scrolling

    def get_scroll(self) -> float:
        return self._scroll.position

    def get_max_scroll(self) -> float:
        return self._scroll.max

    def scroll_to(self, scroll: float) -> None:
        self._scroll.scroll_to(scroll)

    def on_resize(self) -> None:
        self._scroll.keep_within()
        self.scroll_horizontally_to(self._horizontal_scroll)

    def on_wheel(self, dx: float, dy: float) -> bool:
        self._scroll.wheel(dy)
        self.scroll_horizontally_to(self._horizontal_scroll + dx * WHEEL_STEP)
        return True

    def _name_room(self) -> float:
        """The width the columns leave for the names."""
        return self.width - 2 * PADDING - COLUMNS_WIDTH

    def _content_width(self) -> float:
        """The width of the rows: the list's, or more for a name that does not fit."""
        if self._measured_rows is not self.rows:
            self._measured_rows = self.rows
            self._widest_name = max(
                (
                    depth * INDENT + self.font.measure_text(entry.name)[0]
                    for depth, entry in self.rows
                ),
                default=0,
            )
        return self.width + max(self._widest_name + GAP - self._name_room(), 0)

    def get_horizontal_scroll(self) -> float:
        return self._horizontal_scroll

    def get_max_horizontal_scroll(self) -> float:
        return self._content_width() - self.width

    def scroll_horizontally_to(self, scroll: float) -> None:
        scroll = min(max(scroll, 0), self.get_max_horizontal_scroll())
        if scroll != self._horizontal_scroll:
            self._horizontal_scroll = scroll
            self.refresh()

    # Selecting

    def select(self, entry: Entry | None) -> None:
        """Selects the entry (one of the rows', or None for none), scrolled into view."""
        index = next((i for i, (_, row) in enumerate(self.rows) if row is entry), None)
        self._select_index(index)

    def _select_index(self, index: int | None) -> None:
        if index is not None:
            index = min(max(index, 0), len(self.rows) - 1)
            self._scroll.show_row(index)
        if index == self._index:
            return
        self._index = index
        self.selected = None if index is None else self.rows[index][1]
        self.refresh()
        self.entry_selected.emit(self.selected)

    def on_key_press(self, event: KeyDown) -> bool:
        if not self.rows:
            return False
        index = self._index
        page = self._scroll.page_rows()
        match event.keycode:
            case Keycode.UP:
                self._select_index(0 if index is None else index - 1)
            case Keycode.DOWN:
                self._select_index(0 if index is None else index + 1)
            case Keycode.PAGEUP:
                self._select_index(0 if index is None else index - page)
            case Keycode.PAGEDOWN:
                self._select_index(0 if index is None else index + page)
            case Keycode.HOME:
                self._select_index(0)
            case Keycode.END:
                self._select_index(len(self.rows) - 1)
            case Keycode.RETURN | Keycode.KP_ENTER:
                if self.selected is not None:
                    self.entry_activated.emit(self.selected)
            case Keycode.LEFT:
                self.scroll_horizontally_to(self._horizontal_scroll - KEY_STEP)
            case Keycode.RIGHT:
                self.scroll_horizontally_to(self._horizontal_scroll + KEY_STEP)
            case _:
                return False
        return True

    def on_left_press(self) -> None:
        _, y = self.get_mouse_position()
        index = self._scroll.row_at(y)
        if not 0 <= index < len(self.rows):
            return
        self._select_index(index)
        if self.get_click_count() == 2 and self.selected is not None:
            self.entry_activated.emit(self.selected)

    # Drawing

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = self.theme
        width, height = self.get_size()
        dc.set_fill_colour(theme.field_background)
        dc.draw_filled_rectangle((0, 0), (width, height))
        text_top = (ROW_HEIGHT - dc.measure_text("X")[1]) / 2
        if not self.rows:
            dc.set_text_colour(theme.disabled_text)
            dc.draw_text(self.empty_text, (PADDING, text_top))
        left = -self._horizontal_scroll
        date_x = left + self._content_width() - PADDING - DATE_WIDTH
        protection_x = date_x - GAP - PROTECTION_WIDTH
        size_right = protection_x - GAP
        focused = self.has_focus() and self.get_window().focused
        # The rows' texts, scrolled sideways, clipped to the list.
        dc.push_clip()
        try:
            rows_dc = self.create_dc()
            for index in self._scroll.rows_in_view():
                depth, entry = self.rows[index]
                y = self._scroll.row_y(index)
                if index == self._index:
                    rows_dc.set_fill_colour(
                        theme.selection if focused else theme.text_selection_inactive
                    )
                    rows_dc.draw_filled_rectangle((0, y), (width, ROW_HEIGHT))
                    rows_dc.set_text_colour(theme.selection_text if focused else theme.field_text)
                else:
                    rows_dc.set_text_colour(theme.field_text)
                size, protection, date = columns(entry)
                rows_dc.draw_text(entry.name, (left + PADDING + depth * INDENT, y + text_top))
                rows_dc.draw_text(size, (size_right - rows_dc.measure_text(size)[0], y + text_top))
                rows_dc.draw_text(protection, (protection_x, y + text_top))
                rows_dc.draw_text(date, (date_x, y + text_top))
        finally:
            pop_clip()
        if self.get_max_horizontal_scroll() > 0:
            x, length = thumb(width, self._content_width(), self._horizontal_scroll)
            dc.set_fill_colour(theme.scroll_thumb)
            dc.draw_filled_rectangle(
                (x, height - THUMB_WIDTH - THUMB_MARGIN), (length, THUMB_WIDTH)
            )
        if self._scroll.max > 0:
            top, length = self._scroll.thumb()
            dc.set_fill_colour(theme.scroll_thumb)
            dc.draw_filled_rectangle(
                (width - THUMB_WIDTH - THUMB_MARGIN, top), (THUMB_WIDTH, length)
            )
        dc.set_pen_colour(theme.field_outline)
        dc.draw_outline((0, 0), (width, height))
