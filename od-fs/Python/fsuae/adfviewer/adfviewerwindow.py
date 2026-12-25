"""The ADF Viewer's window: a floppy image, read-only, in a workspace window titled with its file
name: the hex view, and beside it the volume line, the file list and the boot block summary; the
block map and the problems list below them, and a status line saying where the cursor is and which
block the pointer is over. Selecting an entry in the file list colours its blocks in the block map
and the hex view. A bar has Go to (a block, a byte offset or a cylinder, head and sector), the
offset column's mode and Reload. Tab moves focus between the hex view, the file list and Go to.

Open, under the file list, opens the selected file in MultiView, from the image's bytes, when
MultiView can show it; Ctrl+O (Cmd+O on macOS) does the same from the keyboard."""

import logging
import os
from collections.abc import Callable, Sequence

from app.filedialog import FileDialog
from fsapp.api.surface.v1 import Keycode, KeyDown
from fsgui.button import Button
from fsgui.heading import Heading
from fsgui.keys import is_command
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.segmentedchoice import SegmentedChoice
from fsgui.spacer import Spacer
from fsgui.textfield import TextField
from fsgui.types import TColour

from fsuae.alertservice import Alert, Scope, Severity
from fsuae.gui.errorrequester import ErrorReports
from fsuae.gui.workspacewindow import WorkspaceWindow
from fsuae.multiview import START_SIZE, can_show
from fsuae.multiview.multiviewwindow import open_data as open_in_multiview

from .blockmap import DATA_SELECTION_COLOUR, METADATA_SELECTION_COLOUR, BlockMap
from .bootblock import BootBlock, BootKind
from .disk import Disk, DiskError, Geometry
from .filelist import FileList
from .filesystem import BLOCK_SIZE, BlockRecord, BlockType, Entry, EntryKind, Problem
from .hexview import HexView, Highlight, OffsetMode
from .problemlist import ProblemList

logger = logging.getLogger(__name__)

# The folder the file requester opened an image from last, where it starts next time.
_last_directory: str | None = None

SPACE = 12
GO_TO_WIDTH = 160


def boot_block_summary(boot: BootBlock) -> list[str]:
    """The boot block's type, root block pointer, checksum (and whether the disk boots) and boot
    code, a line each."""
    match boot.kind:
        case BootKind.DOS:
            kind = f"DOS\\{boot.dos_type} ({boot.filesystem})"
            root = str(boot.root_block)
        case BootKind.KICK:
            kind, root = "KICK (a Kickstart disk)", "none (not a DOS disk)"
        case BootKind.NOT_DOS:
            kind, root = "not DOS", "none (not a DOS disk)"
    if boot.checksum_valid:
        checksum = f"${boot.stored_checksum:08X}, valid"
    else:
        checksum = f"${boot.stored_checksum:08X}, should be ${boot.computed_checksum:08X}"
    boots = "the disk boots" if boot.bootable else "the disk does not boot"
    code = boot.code.value
    if boot.data_after_code:
        code += ", with other data after it"
    return [
        f"Type: {kind}",
        f"Root block: {root}",
        f"Checksum: {checksum}: {boots}",
        f"Boot code: {code}",
    ]


def volume_line(disk: Disk) -> str:
    """The volume's name, filesystem and dates, or why the disk has no files."""
    volume = disk.volume
    if volume is not None:
        return (
            f"{volume.name} – {volume.filesystem} – created {volume.created} – "
            f"changed {volume.changed}"
        )
    if disk.boot_block.kind != BootKind.DOS:
        return "Not a DOS disk: no files."
    return "The root block cannot be read: no files."


def describe_block(record: BlockRecord) -> str:
    """What the block is (and which entry's, and which of its blocks), and its problems, in a few
    words."""
    what = record.type.value
    owner = record.owner
    if owner is not None and owner.path:
        if record.type == BlockType.DATA and record.index is not None:
            what += f" {record.index + 1}"
        elif (
            record.type in (BlockType.FILE_EXTENSION, BlockType.DIRECTORY_CACHE)
            and record.index is not None
        ):
            # Its index among the metadata blocks, after the header.
            what += f" {record.index}"
        what += f" of {owner.path}"
    words = [what] + [problem.kind.value for problem in record.problems]
    return " – ".join(dict.fromkeys(words))


GO_TO_HELP = (
    "Type a block number, a byte offset ($ or 0x and hex) or a cylinder, head and sector (40/0/3)."
)


def parse_location(text: str, geometry: Geometry) -> int:
    """The offset that Go to's text names: a block number (decimal; its first byte), a byte offset
    ($ or 0x and hex) or a cylinder, head and sector (40/0/3; its first byte). Raises ValueError,
    with a message to show, for other text or a place not on the disk."""
    text = text.strip()
    if text.startswith("$") or text[:2].lower() == "0x":
        digits = text[1:] if text.startswith("$") else text[2:]
        if not _is_hex(digits):
            raise ValueError(GO_TO_HELP)
        offset = int(digits, 16)
        if offset >= geometry.size:
            raise ValueError(f"Offset {text} is not on the disk ($0 to ${geometry.size - 1:X}).")
        return offset
    if "/" in text:
        parts = [part.strip() for part in text.split("/")]
        if len(parts) != 3 or not all(_is_decimal(part) for part in parts):
            raise ValueError(GO_TO_HELP)
        cylinder, head, sector = (int(part) for part in parts)
        try:
            return geometry.block_at(cylinder, head, sector) * BLOCK_SIZE
        except ValueError as e:
            raise ValueError(f"{str(e)[0].upper()}{str(e)[1:]}.") from None
    if not _is_decimal(text):
        raise ValueError(GO_TO_HELP)
    block = int(text)
    if block >= geometry.blocks:
        raise ValueError(f"Block {block} is not on the disk (0 to {geometry.blocks - 1}).")
    return block * BLOCK_SIZE


def _is_decimal(text: str) -> bool:
    return text.isascii() and text.isdigit()


def _is_hex(text: str) -> bool:
    return bool(text) and all(c in "0123456789abcdefABCDEF" for c in text)


def _block_ranges(blocks: Sequence[int], colour: TColour) -> list[Highlight]:
    """The blocks' bytes as ranges in the colour, a range for each run of consecutive blocks."""
    ranges: list[Highlight] = []
    for block in sorted(set(blocks)):
        start = block * BLOCK_SIZE
        if ranges and ranges[-1].end == start:
            ranges[-1] = ranges[-1]._replace(end=start + BLOCK_SIZE)
        else:
            ranges.append(Highlight(start, start + BLOCK_SIZE, colour))
    return ranges


class ADFViewerWindow(WorkspaceWindow):
    def __init__(self, path: str, disk: Disk) -> None:
        super().__init__(os.path.basename(path))
        self.path = path
        self.disk = disk
        VerticalLayout()
        with HorizontalLayout(gap=SPACE):
            self.hex_view = HexView(disk.data)
            self.hex_view.fill().expand()
            with VerticalLayout(gap=4):
                self.volume_label = Label("")
                root = disk.volume.root if disk.volume else None
                self.file_list = FileList(root, empty_text="No files.")
                self.file_list.fill().expand()
                with HorizontalLayout():
                    self.open_button = Button("Open", on_activate=self.open_selected)
                    self.open_button.set_enabled(False)
                Spacer(height=SPACE - 4)
                Heading("Boot block")
                self.boot_block_labels = [Label("") for _ in boot_block_summary(disk.boot_block)]
        Spacer(height=SPACE)
        self.block_map = BlockMap(disk.geometry, disk.blocks)
        self.block_map.fill()
        Spacer(height=SPACE)
        self.problems_heading = Heading("")
        Spacer(height=4)
        self.problem_list = ProblemList(disk.problems)
        self.problem_list.fill()
        Spacer(height=8)
        with HorizontalLayout(gap=SPACE):
            Label("Go to:")
            self.go_to_field = TextField("", editable=True, placeholder="880, $6E000 or 40/0/0")
            self.go_to_field.set_min_width(GO_TO_WIDTH)
            self.message = Label("", elide=True)
            self.message.expand()
            self.offset_mode_choice = SegmentedChoice([mode.value for mode in OffsetMode])
            self.reload_button = Button("Reload", on_activate=self.reload)
        Spacer(height=8)
        with HorizontalLayout(gap=SPACE):
            self.status = Label(self._status_text(0))
            self.status.expand()
            self.pointer_status = Label("")
        self.hex_view.cursor_moved.connect(self._on_cursor_moved)
        self.block_map.block_clicked.connect(self.go_to_block)
        self.block_map.block_hovered.connect(self._on_block_hovered)
        self.problem_list.problem_clicked.connect(self._on_problem_clicked)
        self.file_list.entry_selected.connect(self._on_entry_selected)
        self.file_list.entry_activated.connect(self._on_entry_activated)
        self.go_to_field.submitted.connect(self._on_go_to)
        self.offset_mode_choice.selected.connect(self._on_offset_mode_selected)
        self._show_texts()
        self.resize_to_fit_content()
        self.set_focus_widget(self.hex_view)

    def _show_texts(self) -> None:
        """The volume line, boot block summary and problems heading for the disk."""
        disk = self.disk
        self.volume_label.set_text(volume_line(disk))
        summary = boot_block_summary(disk.boot_block)
        for label, line in zip(self.boot_block_labels, summary, strict=True):
            label.set_text(line)
        self.problems_heading.set_text(f"Problems ({len(disk.problems)})")

    def reload(self) -> None:
        """Reads the image again and shows it, keeping the cursor's offset and the selected entry's
        path where they are still on the disk; or, for a file that cannot be read or is no longer
        an ADF, says so and keeps showing what was read before."""
        try:
            disk = Disk.from_file(self.path)
        except DiskError as e:
            logger.warning("ADF Viewer cannot reload %s: %s", self.path, e)
            self.message.set_text(f"Cannot reload the image. {e}")
            return
        self.message.set_text("")
        old_geometry = self.disk.geometry
        selected = self.file_list.selected
        self.disk = disk
        self._show_texts()
        self.hex_view.set_data(disk.data)
        self.block_map.set_blocks(disk.geometry, disk.blocks)
        self.problem_list.set_problems(disk.problems)
        self.pointer_status.set_text("")
        self.file_list.set_root(disk.volume.root if disk.volume else None)
        if selected is not None:
            self.file_list.select(
                next((e for _, e in self.file_list.rows if e.path == selected.path), None)
            )
        self._on_cursor_moved(self.hex_view.cursor)
        if disk.geometry != old_geometry:
            self.resize_to_fit_content()

    def go_to_block(self, block: int) -> None:
        """Moves the cursor to the block's first byte."""
        self.hex_view.set_cursor(block * BLOCK_SIZE)

    def _on_go_to(self, text: str) -> None:
        """Moves the cursor to the place the text names, and gives the hex view focus; or, for text
        that names none on the disk, says why and leaves the cursor."""
        try:
            offset = parse_location(text, self.disk.geometry)
        except ValueError as e:
            self.message.set_text(str(e))
            return
        self.message.set_text("")
        self.hex_view.set_cursor(offset)
        self.hex_view.grab_focus()

    def _on_offset_mode_selected(self, index: int) -> None:
        self.hex_view.set_offset_mode(list(OffsetMode)[index])

    def _on_entry_selected(self, entry: Entry | None) -> None:
        """Colours a file's header and file extension blocks and its data blocks, or a directory's
        header, directory cache blocks and comment block and its entries' headers."""
        metadata: Sequence[int]
        data: Sequence[int]
        if entry is None:
            metadata, data = [], []
        elif entry.kind == EntryKind.FILE:
            metadata, data = entry.metadata_blocks, entry.data_blocks
        else:
            metadata, data = entry.metadata_blocks, [child.header for child in entry.entries]
        # A block in both (a damaged disk's) is coloured as metadata.
        coloured = set(metadata)
        data = [block for block in data if block not in coloured]
        self.block_map.set_selection(metadata, data)
        self.hex_view.set_highlights(
            _block_ranges(metadata, METADATA_SELECTION_COLOUR)
            + _block_ranges(data, DATA_SELECTION_COLOUR)
        )
        self.open_button.set_enabled(self._openable(entry))

    def _openable(self, entry: Entry | None) -> bool:
        """Whether the entry is a file MultiView can show."""
        if entry is None or entry.kind != EntryKind.FILE:
            return False
        return can_show(self.disk.read_file(entry, START_SIZE), entry.name)

    def open_selected(self) -> None:
        """Opens the selected file in MultiView, if it can show it."""
        entry = self.file_list.selected
        if entry is None or not self._openable(entry):
            return
        source = f"{os.path.basename(self.path)}: {entry.path}"
        logger.info("ADF Viewer: opening %s in MultiView", source)
        open_in_multiview(self.disk.read_file(entry), entry.name, source=source)

    def on_key_down(self, event: KeyDown) -> None:
        if is_command(event, Keycode.O):
            self.open_selected()

    def _on_entry_activated(self, entry: Entry) -> None:
        self.go_to_block(entry.header)

    def _on_problem_clicked(self, problem: Problem) -> None:
        if problem.block is not None:
            self.go_to_block(problem.block)

    def _on_cursor_moved(self, offset: int) -> None:
        self.status.set_text(self._status_text(offset))
        self.block_map.set_cursor_block(self.disk.geometry.block_of_offset(offset))

    def _on_block_hovered(self, block: int | None) -> None:
        if block is None:
            self.pointer_status.set_text("")
            return
        self.pointer_status.set_text(f"Pointer: {self._block_text(block)}")

    def _status_text(self, offset: int) -> str:
        block = self.disk.geometry.block_of_offset(offset)
        return f"Offset ${offset:06X} ({offset:,}) – {self._block_text(block)}"

    def _block_text(self, block: int) -> str:
        """The block, where it is on the disk, and what it is."""
        cylinder, head, sector = self.disk.geometry.location(block)
        return (
            f"block {block} – cylinder {cylinder}, head {head}, sector {sector} – "
            f"{describe_block(self.disk.blocks[block])}"
        )


def open_disk(path: str) -> ADFViewerWindow:
    """Opens the image in a new ADF Viewer window, centred and shown; raises DiskError for a file
    that is not a DD or HD ADF or cannot be read."""
    try:
        disk = Disk.from_file(path)
    except DiskError as e:
        logger.warning("ADF Viewer cannot open %s: %s", path, e)
        raise
    logger.info("ADF Viewer: %s, %s", path, disk.geometry.name)
    window = ADFViewerWindow(path, disk)
    window.center_window()
    window.show()
    return window


def open_file(path: str, report_error: Callable[[Alert], None]) -> ADFViewerWindow | None:
    """Opens the image as open_disk does; or, for a file that is not a DD or HD ADF or cannot be
    read, reports the error (ErrorReports.report: a requester in the workspace, else an alert) and
    returns None."""
    try:
        return open_disk(path)
    except DiskError as e:
        name = os.path.basename(path)
        report_error(
            Alert(
                f"adf-viewer:{path}",
                Severity.ERROR,
                f"Cannot open {name} in the ADF Viewer",
                str(e),
                Scope.GENERAL,
                path=path,
            )
        )
        return None


def open_file_requester() -> None:
    """Asks for a floppy image with the host's file dialog and opens it in a new window."""

    def on_accept(dialog: FileDialog) -> None:
        global _last_directory
        path = dialog.get_file()
        _last_directory = os.path.dirname(path)
        open_file(path, ErrorReports.instance().report)

    FileDialog(None, on_accept=on_accept, directory=_last_directory).show()
