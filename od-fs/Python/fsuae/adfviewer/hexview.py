"""The ADF Viewer's hex view: every byte of an image, 16 to a row, with the offset, the bytes in hex
and as ISO-8859-1 text. It scrolls itself and draws only the rows in view (an HD image has 112,640
rows), a text per row and column. A cursor marks one byte, and byte ranges can be coloured."""

from bisect import bisect_right
from collections.abc import Sequence
from enum import Enum
from typing import NamedTuple

from fsapp.api.surface.v1 import Keycode, KeyDown, Keymod
from fsgui.drawingcontext import DrawingContext
from fsgui.font import Font
from fsgui.scale import get_scale
from fsgui.signal import Signal
from fsgui.theme import faded
from fsgui.types import TColour
from fsgui.widget import Widget

from .filesystem import BLOCK_SIZE
from .scrolling import RowScroll

BYTES_PER_ROW = 16
ROW_HEIGHT = 20
FONT = Font("JetBrainsMono/JetBrainsMono", 13)
# Space left of the offsets and right of the text, in design units.
PADDING = 8
# Where the columns start, in characters: the offset (6 hex digits, or the block and the offset in
# it, 8 characters), the hex (16 bytes in two groups of 8) and the text.
HEX_COLUMN = 10
HEX_CHARS = BYTES_PER_ROW * 3
TEXT_COLUMN = HEX_COLUMN + HEX_CHARS + 2
ROW_CHARS = TEXT_COLUMN + BYTES_PER_ROW
SCROLL_BAR_WIDTH = 12
THUMB_MARGIN = 3
# A coloured range's colour is drawn at this opacity over the background, so the bytes stay legible.
HIGHLIGHT_OPACITY = 0.4


class Highlight(NamedTuple):
    """A coloured range of bytes."""

    start: int
    # The offset after its last byte.
    end: int
    colour: TColour


# ISO-8859-1, with a dot for the control characters, and for the soft hyphen, which the text
# renderer (HarfBuzz) would not show, leaving the column short.
_TEXT = "".join(
    "." if code < 0x20 or 0x7F <= code < 0xA0 or code == 0xAD else chr(code) for code in range(256)
)


class OffsetMode(Enum):
    """What the offset column shows: the file offset, or the block and the offset in it."""

    FILE = "File offset"
    BLOCK = "Block and offset"


def offset_text(offset: int, mode: OffsetMode) -> str:
    """A row's offset as the column shows it: 6 hex digits, or the block (decimal) and the offset
    in it (hex), as `1759:1F0`."""
    if mode == OffsetMode.BLOCK:
        block, in_block = divmod(offset, BLOCK_SIZE)
        return f"{block:4d}:{in_block:03X}"
    return f"{offset:06X}"


def hex_text(row: bytes) -> str:
    """The row's bytes in hex, a space between them and two between the groups of 8."""
    first, second = row[:8].hex(" ").upper(), row[8:].hex(" ").upper()
    return f"{first}  {second}" if second else first


def text(row: bytes) -> str:
    return "".join(_TEXT[byte] for byte in row)


def _hex_char(column: int) -> int:
    """Where the byte at the column starts in the hex column, in characters from the row's start."""
    return HEX_COLUMN + column * 3 + (1 if column >= 8 else 0)


def _byte_in_hex(char: float) -> int:
    """The byte at a position in the hex column, in characters from its start."""
    if char < HEX_CHARS / 2:
        return min(int(char // 3), 7)
    return min(8 + int(max(char - (HEX_CHARS / 2 + 1), 0) // 3), BYTES_PER_ROW - 1)


class HexView(Widget):
    """The bytes of an image, scrolled by the wheel, the scroll bar (its thumb dragged, or a page
    for a press beside it) and the keys that move the cursor: the arrows, Page Up and Down, Home and
    End (the row), and Ctrl+Home and Ctrl+End (the image). cursor_moved tells the cursor's new
    offset."""

    def __init__(self, data: bytes, *, parent: Widget | None = None) -> None:
        super().__init__(parent=parent)
        self.data = data
        self.cursor = 0
        self.cursor_moved: Signal[[int]] = Signal()
        self._scroll = RowScroll(self, ROW_HEIGHT, lambda: self.rows)
        # Where in the thumb it was pressed, while it is dragged.
        self._thumb_grab: float | None = None
        self._highlights: list[Highlight] = []
        self._highlight_ends: list[int] = []
        self.offset_mode = OffsetMode.FILE

    @property
    def rows(self) -> int:
        return -(-len(self.data) // BYTES_PER_ROW)

    @staticmethod
    def char_width() -> float:
        """A character's width in design units (the font is monospaced)."""
        sample = "0" * 64
        return FONT.font.measure(sample)[0] / len(sample) / get_scale()

    def accepts_focus(self) -> bool:
        return True

    def calculate_min_width(self) -> float:
        return 2 * PADDING + ROW_CHARS * self.char_width() + SCROLL_BAR_WIDTH

    def calculate_min_height(self, width: float) -> float:
        return 8 * ROW_HEIGHT

    def set_data(self, data: bytes) -> None:
        """Shows other bytes (the image read again), keeping the cursor and the scroll position
        where they are still on it, and the coloured ranges; emits nothing."""
        self.data = data
        if self.cursor >= len(data):
            self.cursor = 0
        self._scroll.keep_within()
        self.refresh()

    def set_offset_mode(self, mode: OffsetMode) -> None:
        if mode != self.offset_mode:
            self.offset_mode = mode
            self.refresh()

    def set_highlights(self, highlights: Sequence[Highlight]) -> None:
        """Colours the byte ranges (which do not overlap) behind their bytes, replacing those
        coloured before."""
        self._highlights = sorted(highlights, key=lambda highlight: highlight.start)
        self._highlight_ends = [highlight.end for highlight in self._highlights]
        self.refresh()

    def highlight_at(self, offset: int) -> TColour | None:
        """The colour of the range the byte at the offset is in, or None."""
        index = bisect_right(self._highlight_ends, offset)
        if index < len(self._highlights) and self._highlights[index].start <= offset:
            return self._highlights[index].colour
        return None

    # Scrolling

    def get_scroll(self) -> float:
        return self._scroll.position

    def get_max_scroll(self) -> float:
        return self._scroll.max

    def scroll_to(self, scroll: float) -> None:
        """Scrolls to scroll (design units from the first row's top), kept within the rows."""
        self._scroll.scroll_to(scroll)

    def on_resize(self) -> None:
        self._scroll.keep_within()

    def on_wheel(self, dx: float, dy: float) -> bool:
        self._scroll.wheel(dy)
        return True

    # The cursor

    def set_cursor(self, offset: int) -> None:
        """Moves the cursor to the offset (kept on the image), scrolled into view."""
        offset = min(max(offset, 0), len(self.data) - 1)
        self.show_offset(offset)
        if offset != self.cursor:
            self.cursor = offset
            self.refresh()
            self.cursor_moved.emit(offset)

    def show_offset(self, offset: int) -> None:
        """Scrolls as little as needed for the offset's row to show whole."""
        self._scroll.show_row(offset // BYTES_PER_ROW)

    def on_key_press(self, event: KeyDown) -> bool:
        ctrl = bool(event.modifiers & Keymod.CTRL)
        cursor = self.cursor
        row_start = cursor - cursor % BYTES_PER_ROW
        page_rows = self._scroll.page_rows()
        page = page_rows * BYTES_PER_ROW
        column = cursor % BYTES_PER_ROW
        match event.keycode:
            case Keycode.LEFT:
                self.set_cursor(cursor - 1)
            case Keycode.RIGHT:
                self.set_cursor(cursor + 1)
            case Keycode.UP:
                if cursor >= BYTES_PER_ROW:
                    self.set_cursor(cursor - BYTES_PER_ROW)
            case Keycode.DOWN:
                if cursor + BYTES_PER_ROW < len(self.data):
                    self.set_cursor(cursor + BYTES_PER_ROW)
            case Keycode.PAGEUP:
                # The rows move by a page, and the cursor with them.
                self.scroll_to(self._scroll.position - page_rows * ROW_HEIGHT)
                self.set_cursor(max(cursor - page, column))
            case Keycode.PAGEDOWN:
                self.scroll_to(self._scroll.position + page_rows * ROW_HEIGHT)
                last_row = len(self.data) - BYTES_PER_ROW
                self.set_cursor(min(cursor + page, last_row + column))
            case Keycode.HOME:
                self.set_cursor(0 if ctrl else row_start)
            case Keycode.END:
                self.set_cursor(len(self.data) - 1 if ctrl else row_start + BYTES_PER_ROW - 1)
            case _:
                return False
        return True

    # The pointer

    def on_left_press(self) -> None:
        x, y = self.get_mouse_position()
        if x >= self.width - SCROLL_BAR_WIDTH and self.get_max_scroll() > 0:
            top, height = self._scroll.thumb()
            if y < top:
                self.scroll_to(self._scroll.position - self.height)
            elif y >= top + height:
                self.scroll_to(self._scroll.position + self.height)
            else:
                self._thumb_grab = y - top
            return
        self.set_cursor(self._offset_at(x, y))

    def on_mouse_motion(self) -> None:
        if self._thumb_grab is None:
            return
        _, y = self.get_mouse_position()
        self._scroll.drag_thumb(y - self._thumb_grab)

    def on_left_release(self) -> None:
        self._thumb_grab = None

    def _offset_at(self, x: float, y: float) -> int:
        """The offset of the byte at x, y: in the hex or text column, or the row's first byte left
        of them."""
        row = min(max(self._scroll.row_at(y), 0), self.rows - 1)
        char = (x - PADDING) / self.char_width()
        if char < HEX_COLUMN:
            column = 0
        elif char < TEXT_COLUMN - 1:
            column = _byte_in_hex(char - HEX_COLUMN)
        else:
            column = min(max(int(char - TEXT_COLUMN), 0), BYTES_PER_ROW - 1)
        return row * BYTES_PER_ROW + column

    # Drawing

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = self.theme
        width, height = self.get_size()
        dc.set_fill_colour(theme.field_background)
        dc.draw_filled_rectangle((0, 0), (width, height))

        char_width = self.char_width()
        text_top = (ROW_HEIGHT - FONT.measure_text("0")[1]) / 2
        cursor_row, cursor_column = divmod(self.cursor, BYTES_PER_ROW)
        dc.set_font(FONT)
        for row in self._scroll.rows_in_view():
            y = self._scroll.row_y(row)
            offset = row * BYTES_PER_ROW
            self._paint_highlights(dc, y, offset, char_width)
            if row == cursor_row:
                self._paint_cursor(dc, y, cursor_column, char_width)
            if offset % BLOCK_SIZE == 0 and row > 0:
                dc.set_fill_colour(theme.field_outline)
                dc.draw_filled_rectangle((0, y), (width - SCROLL_BAR_WIDTH, 1))
            data = self.data[offset : offset + BYTES_PER_ROW]
            dc.set_text_colour(theme.disabled_text)
            dc.draw_text(offset_text(offset, self.offset_mode), (PADDING, y + text_top))
            dc.set_text_colour(theme.field_text)
            dc.draw_text(hex_text(data), (PADDING + HEX_COLUMN * char_width, y + text_top))
            dc.draw_text(text(data), (PADDING + TEXT_COLUMN * char_width, y + text_top))

        if self.get_max_scroll() > 0:
            top, thumb_height = self._scroll.thumb()
            dc.set_fill_colour(theme.scroll_thumb)
            dc.draw_filled_rectangle(
                (width - SCROLL_BAR_WIDTH + THUMB_MARGIN, top),
                (SCROLL_BAR_WIDTH - 2 * THUMB_MARGIN, thumb_height),
            )

    def _paint_highlights(
        self, dc: DrawingContext, y: float, offset: int, char_width: float
    ) -> None:
        """The coloured ranges' parts in the row starting at the offset."""
        index = bisect_right(self._highlight_ends, offset)
        background = self.theme.field_background
        while (
            index < len(self._highlights) and self._highlights[index].start < offset + BYTES_PER_ROW
        ):
            start, end, colour = self._highlights[index]
            first = max(start, offset) - offset
            last = min(end, offset + BYTES_PER_ROW) - offset - 1
            dc.set_fill_colour(faded(colour, HIGHLIGHT_OPACITY, background))
            hex_width = _hex_char(last) - _hex_char(first) + 3
            dc.draw_filled_rectangle(
                (PADDING + (_hex_char(first) - 0.5) * char_width, y),
                (hex_width * char_width, ROW_HEIGHT),
            )
            dc.draw_filled_rectangle(
                (PADDING + (TEXT_COLUMN + first) * char_width, y),
                ((last - first + 1) * char_width, ROW_HEIGHT),
            )
            index += 1

    def _paint_cursor(self, dc: DrawingContext, y: float, column: int, char_width: float) -> None:
        """The cursor's byte, filled in the hex and text columns (paler while the view does not have
        focus in a focused window)."""
        hex_char = _hex_char(column)
        focused = self.has_focus() and self.get_window().focused
        theme = self.theme
        dc.set_fill_colour(theme.text_selection if focused else theme.text_selection_inactive)
        dc.draw_filled_rectangle(
            (PADDING + (hex_char - 0.5) * char_width, y), (3 * char_width, ROW_HEIGHT)
        )
        dc.draw_filled_rectangle(
            (PADDING + (TEXT_COLUMN + column) * char_width, y), (char_width, ROW_HEIGHT)
        )
