"""The ADF Viewer's block map: a cell per block of the disk, the 80 cylinders across and the sectors
down, head 0's above head 1's, coloured by what the block is and marked where it has a problem. A
selection's blocks (an entry's) are coloured in two colours, and the others faded. The cursor's
block is outlined."""

from collections.abc import Collection, Sequence

from fsgui.signal import Signal
from fsgui.theme import Theme, faded
from fsgui.types import TColour
from fsgui.widget import Widget

from .disk import CYLINDERS, HEADS, Geometry
from .filesystem import BlockRecord, BlockType

# A sector's row: 8 units high on a DD disk, 4 on an HD disk (twice the sectors), so that both maps
# are as high. A unit between cells, and 4 between the heads.
ROW_HEIGHTS = {11: 8, 22: 4}
HEAD_GAP = 4
MIN_CELL_WIDTH = 8

_TYPE_COLOURS: dict[BlockType, TColour] = {
    BlockType.BOOT: (0x9B, 0x59, 0xB6, 0xFF),
    BlockType.ROOT: (0xE6, 0x7E, 0x22, 0xFF),
    BlockType.BITMAP: (0xD4, 0xAC, 0x0D, 0xFF),
    BlockType.DIRECTORY: (0x27, 0xAE, 0x60, 0xFF),
    BlockType.FILE_HEADER: (0x29, 0x80, 0xB9, 0xFF),
    BlockType.FILE_EXTENSION: (0x16, 0xA0, 0x85, 0xFF),
    BlockType.DATA: (0x85, 0xC1, 0xE9, 0xFF),
    BlockType.DIRECTORY_CACHE: (0x7D, 0xCE, 0xA0, 0xFF),
    BlockType.COMMENT: (0xA3, 0x8B, 0x6D, 0xFF),
    BlockType.UNUSED: (0x95, 0xA5, 0xA6, 0xFF),
    BlockType.NOT_DOS: (0x7F, 0x8C, 0x8D, 0xFF),
}
PROBLEM_COLOUR: TColour = (0xE0, 0x24, 0x24, 0xFF)
# A selection's header and file extension blocks (or a directory's header), and its data blocks
# (or a directory's entries' headers).
METADATA_SELECTION_COLOUR: TColour = (0xC2, 0x18, 0x5B, 0xFF)
DATA_SELECTION_COLOUR: TColour = (0xF0, 0x62, 0x92, 0xFF)
UNSELECTED_OPACITY = 0.35


def type_colour(type: BlockType, theme: Theme) -> TColour:
    """The colour of a block of the type: free blocks a shade of the field's background, the rest
    colours that read on light and dark backgrounds."""
    if type == BlockType.FREE:
        return faded(theme.field_text, 0.1, theme.field_background)
    return _TYPE_COLOURS[type]


class BlockMap(Widget):
    """The disk's blocks. block_clicked tells the block a click was on, block_hovered the block the
    pointer is over (None when it leaves the cells)."""

    def __init__(
        self, geometry: Geometry, blocks: Sequence[BlockRecord], *, parent: Widget | None = None
    ) -> None:
        super().__init__(parent=parent)
        self.geometry = geometry
        self.blocks = blocks
        self.cursor_block = 0
        self.metadata_selection: frozenset[int] = frozenset()
        self.data_selection: frozenset[int] = frozenset()
        self.block_clicked: Signal[[int]] = Signal()
        self.block_hovered: Signal[[int | None]] = Signal()
        self._hovered: int | None = None
        self.enable_mouse_motion_events()

    @property
    def _row_height(self) -> int:
        return ROW_HEIGHTS[self.geometry.sectors_per_track]

    def _head_height(self) -> int:
        return self.geometry.sectors_per_track * self._row_height

    def calculate_min_width(self) -> float:
        return CYLINDERS * MIN_CELL_WIDTH

    def calculate_min_height(self, width: float) -> float:
        return HEADS * self._head_height() + HEAD_GAP

    def set_blocks(self, geometry: Geometry, blocks: Sequence[BlockRecord]) -> None:
        """Shows another disk's blocks (the image read again)."""
        self.geometry = geometry
        self.blocks = blocks
        self.refresh()

    def set_cursor_block(self, block: int) -> None:
        if block != self.cursor_block:
            self.cursor_block = block
            self.refresh()

    def set_selection(self, metadata: Collection[int], data: Collection[int]) -> None:
        """Colours the blocks in the selection's two colours, and fades the others (none, for empty
        collections)."""
        self.metadata_selection = frozenset(metadata)
        self.data_selection = frozenset(data)
        self.refresh()

    def _cell(self, block: int) -> tuple[float, float, float, float]:
        """The block's cell: its left, top, width and height, the unit between cells included."""
        cylinder, head, sector = self.geometry.location(block)
        width = self.width / CYLINDERS
        top = head * (self._head_height() + HEAD_GAP) + sector * self._row_height
        return cylinder * width, top, width, self._row_height

    def block_at(self, x: float, y: float) -> int | None:
        """The block whose cell is at x, y, or None (outside the cells, or between the heads)."""
        cylinder = int(x // (self.width / CYLINDERS))
        head, y_in_head = divmod(y, self._head_height() + HEAD_GAP)
        sector = int(y_in_head // self._row_height)
        if not (0 <= cylinder < CYLINDERS and 0 <= head < HEADS and x >= 0 and y >= 0):
            return None
        if sector >= self.geometry.sectors_per_track:
            return None
        return self.geometry.block_at(cylinder, int(head), sector)

    def on_left_press(self) -> None:
        block = self.block_at(*self.get_mouse_position())
        if block is not None:
            self.block_clicked.emit(block)

    def on_mouse_motion(self) -> None:
        self._hover(self.block_at(*self.get_mouse_position()))

    def on_mouse_leave(self) -> None:
        super().on_mouse_leave()
        self._hover(None)

    def _hover(self, block: int | None) -> None:
        if block != self._hovered:
            self._hovered = block
            self.block_hovered.emit(block)

    def on_paint(self) -> None:
        dc = self.create_dc()
        dc.set_fill_colour(self.theme.field_background)
        dc.draw_filled_rectangle((0, 0), self.get_size())
        theme = self.theme
        selection = self.metadata_selection or self.data_selection
        for record in self.blocks:
            x, y, width, height = self._cell(record.number)
            if record.number in self.metadata_selection:
                colour = METADATA_SELECTION_COLOUR
            elif record.number in self.data_selection:
                colour = DATA_SELECTION_COLOUR
            elif selection:
                colour = faded(
                    type_colour(record.type, theme), UNSELECTED_OPACITY, theme.field_background
                )
            else:
                colour = type_colour(record.type, theme)
            dc.set_fill_colour(colour)
            dc.draw_filled_rectangle((x, y), (width - 1, height - 1))
            if record.problems:
                # The right third of the cell.
                mark = max(round((width - 1) / 3), 2)
                dc.set_fill_colour(PROBLEM_COLOUR)
                dc.draw_filled_rectangle((x + width - 1 - mark, y), (mark, height - 1))
        x, y, width, height = self._cell(self.cursor_block)
        dc.set_pen_colour(theme.text)
        dc.draw_outline((x - 1, y - 1), (width + 1, height + 1))
