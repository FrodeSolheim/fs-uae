"""The ADF Viewer's reading of a DOS disk's filesystem: the volume and its tree of files and
directories, one record per block (what it is, the entry it belongs to, whether its checksum is
valid, whether the bitmap says it is free, its problems) and the problems found.

The blocks are parsed with the vendored amitools' block classes, under a walk of the model's own
that never raises on the image's contents and never follows a block twice, so that a damaged disk
shows what can be read. amitools' volume, validator and fsck are not used: they raise, hang or stop
on damaged disks."""

import io
import logging
import struct
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import NamedTuple, Protocol

from amitools.fs.blkdev.ADFBlockDevice import ADFBlockDevice
from amitools.fs.block.CommentBlock import CommentBlock
from amitools.fs.block.DirCacheBlock import DirCacheBlock, DirCacheRecord
from amitools.fs.block.FileHeaderBlock import FileHeaderBlock
from amitools.fs.block.FileListBlock import FileListBlock
from amitools.fs.block.RootBlock import RootBlock
from amitools.fs.block.UserDirBlock import UserDirBlock

from .bootblock import FILESYSTEMS, BootBlock, BootKind

logger = logging.getLogger(__name__)


class _BlockClass(Protocol):
    """An amitools block class's instance, which parses a block's bytes with set()."""

    def set(self, data: bytearray) -> object: ...


class _BlockDevice(Protocol):
    def open(self) -> None: ...


# amitools is untyped: its ADF block device, given a type here.
_adf_block_device: Callable[..., _BlockDevice] = ADFBlockDevice


# Also the disk model's (disk.py imports this module, so it takes it from here).
BLOCK_SIZE = 512
# The bytes of a file an OFS data block holds, after its 24-byte header.
OFS_DATA_SIZE = BLOCK_SIZE - 24
_LONGS = struct.Struct(">128I")
# The data block pointers a file header or file extension block has room for.
_TABLE_SIZE = BLOCK_SIZE // 4 - 56

# Block types (the first long) and secondary types (the last).
T_HEADER = 2
T_DATA = 8
T_LIST = 16
T_DIRCACHE = 33
T_COMMENT = 64
ST_ROOT = 1
ST_USERDIR = 2
ST_FILE = -3 & 0xFFFFFFFF


class BlockType(Enum):
    BOOT = "boot"
    ROOT = "root"
    BITMAP = "bitmap"
    DIRECTORY = "directory header"
    FILE_HEADER = "file header"
    FILE_EXTENSION = "file extension"
    DATA = "data"
    DIRECTORY_CACHE = "directory cache"
    COMMENT = "comment"
    FREE = "free"
    # Not reached from the root, and not free in the bitmap (or the bitmap cannot be read).
    UNUSED = "used by nothing"
    NOT_DOS = "not DOS"


# The types of block with a block checksum (and OFS data blocks).
_CHECKSUMMED = {
    BlockType.ROOT,
    BlockType.BITMAP,
    BlockType.DIRECTORY,
    BlockType.FILE_HEADER,
    BlockType.FILE_EXTENSION,
    BlockType.DIRECTORY_CACHE,
    BlockType.COMMENT,
}


class ProblemKind(Enum):
    """What is wrong, as a few words (the problem's message says it in full)."""

    BAD_CHECKSUM = "bad checksum"
    WRONG_TYPE = "wrong block type"
    USED_TWICE = "used twice"
    USED_BUT_FREE = "used, but free in the bitmap"
    MARKED_BUT_UNUSED = "marked used in the bitmap, but used by nothing"
    UNREADABLE = "cannot be read"
    ROOT_POINTER = "wrong root block pointer"
    BITMAP = "bitmap not valid"
    WRONG_KEY = "wrong header key"
    WRONG_PARENT = "wrong parent"
    OFF_DISK = "pointer outside the disk"
    LOOP = "loop"
    WRONG_SEQUENCE = "wrong sequence number"
    WRONG_DATA_SIZE = "wrong data size"
    WRONG_SIZE = "size does not match the blocks"
    BLOCK_COUNT = "wrong block count"
    DOS_TYPE = "unknown DOS type"
    DIRECTORY_CACHE = "directory cache does not match"


@dataclass(frozen=True)
class Problem:
    kind: ProblemKind
    # The block it is on, or None for the disk as a whole.
    block: int | None
    message: str


_EPOCH = datetime(1978, 1, 1)


@dataclass(frozen=True)
class DateStamp:
    """An AmigaDOS date stamp, as stored: days since 1978-01-01, minutes, ticks (50 a second)."""

    days: int
    minutes: int
    ticks: int

    def __str__(self) -> str:
        """As 2026-12-02 14:05:09, with no time zone conversion."""
        try:
            moment = _EPOCH + timedelta(
                days=self.days, minutes=self.minutes, seconds=self.ticks // 50
            )
        except OverflowError:
            return f"day {self.days}, minute {self.minutes}, tick {self.ticks}"
        return moment.strftime("%Y-%m-%d %H:%M:%S")


class EntryKind(Enum):
    DIRECTORY = "directory"
    FILE = "file"


@dataclass(eq=False)
class Entry:
    """A file or directory (or the root directory, whose path is empty)."""

    name: str
    # The names from the root, joined by slashes.
    path: str
    kind: EntryKind
    header: int
    # A file's size in bytes, as its header gives it; None for a directory.
    size: int | None = None
    # As stored: the hsparwed bits, rwed inverted.
    protection: int = 0
    date: DateStamp = DateStamp(0, 0, 0)
    comment: str = ""
    # The header block, then a file's file extension blocks or a directory's directory cache
    # blocks, then its comment block (a long comment beside a long name).
    metadata_blocks: list[int] = field(default_factory=list, repr=False)
    # A file's data blocks, in order.
    data_blocks: list[int] = field(default_factory=list, repr=False)
    # Where a file's data block pointers are broken by one off the disk (left out of data_blocks):
    # the number of data blocks before it, or None.
    data_break: int | None = None
    # A directory's entries, sorted by name as AmigaDOS compares names (ignoring case).
    entries: list["Entry"] = field(default_factory=list, repr=False)

    @property
    def protection_text(self) -> str:
        """As AmigaDOS list shows them: hsparwed, a dash for a bit that is not set."""
        bits = self.protection ^ 0x0F
        return "".join(
            letter if bits >> (7 - i) & 1 else "-" for i, letter in enumerate("hsparwed")
        )


@dataclass
class Volume:
    name: str
    # The boot block's DOS type, as OFS or FFS with its flags.
    filesystem: str
    created: DateStamp
    changed: DateStamp
    root: Entry


@dataclass
class BlockRecord:
    number: int
    type: BlockType
    # Whether its block checksum is valid; None for a block with none (boot, FFS data, free).
    checksum_valid: bool | None = None
    # Whether the bitmap says it is free; None for the boot blocks, or where it cannot be read.
    free: bool | None = None
    problems: list[Problem] = field(default_factory=list)
    # The entry it belongs to (the first, for a block used twice), and its index in the entry's
    # metadata blocks (header, file extension blocks) or data blocks, as its type says.
    owner: Entry | None = None
    index: int | None = None


@dataclass
class Filesystem:
    blocks: list[BlockRecord]
    problems: list[Problem]
    # None for a disk that is not DOS, or whose root block cannot be read.
    volume: Volume | None = None


def read_filesystem(data: bytes, boot: BootBlock) -> Filesystem:
    """The block records and problems of the image (a DD or HD ADF's bytes)."""
    count = len(data) // BLOCK_SIZE
    if boot.kind != BootKind.DOS:
        return Filesystem([BlockRecord(n, BlockType.NOT_DOS) for n in range(count)], [])
    # A boot block that does not boot holds leftover bytes, not a root pointer.
    root_pointer = boot.root_block if boot.bootable else 0
    try:
        return _Reader(data, boot.dos_type or 0).read(root_pointer, boot.filesystem or "")
    except Exception as e:
        # Not expected (each block's parsing is guarded); the disk still opens, with the hex view.
        logger.exception("ADF Viewer: the filesystem cannot be read")
        problem = Problem(ProblemKind.UNREADABLE, None, f"The filesystem cannot be read: {e}.")
        return Filesystem([BlockRecord(n, BlockType.UNUSED) for n in range(count)], [problem])


class _Reader:
    def __init__(self, data: bytes, dos_type: int) -> None:
        self.data = data
        self.dos_type = dos_type
        # An unknown DOS type (past DOS\7) is read as OFS or FFS, by its lowest bit.
        self.ffs = bool(dos_type & 1)
        self.longnames = dos_type in (6, 7)
        self.dircache = dos_type in (4, 5)
        self.international = 2 <= dos_type <= 7
        self.count = len(data) // BLOCK_SIZE
        self.longs = [_LONGS.unpack_from(data, n * BLOCK_SIZE) for n in range(self.count)]
        self.types: list[BlockType | None] = [None] * self.count
        self.free: list[bool | None] = [None] * self.count
        self.owners: list[tuple[Entry, int] | None] = [None] * self.count
        self.volume: Volume | None = None
        self.problems: list[Problem] = []
        # Whether the bitmap is compared with the blocks in use (not when it is marked not valid).
        self.compare_bitmap = True
        self.device = _adf_block_device(
            "memory", read_only=True, fobj=io.BytesIO(data), hd=self.count > 1760
        )
        self.device.open()

    def read(self, root_pointer: int, filesystem: str) -> Filesystem:
        self.types[0] = self.types[1] = BlockType.BOOT
        if self.dos_type >= len(FILESYSTEMS):
            self._problem(
                ProblemKind.DOS_TYPE,
                0,
                f"The boot block's DOS type, DOS\\{self.dos_type}, is not one AmigaDOS knows "
                f"(DOS\\0 to DOS\\7): the filesystem is read as {'FFS' if self.ffs else 'OFS'}.",
            )
        root_number = self.count // 2
        if root_pointer not in (0, root_number):
            self._problem(
                ProblemKind.ROOT_POINTER,
                0,
                f"The boot block's root block pointer is {root_pointer}, but the root block of a "
                f"floppy is block {root_number} (AmigaDOS uses that).",
            )
        self.types[root_number] = BlockType.ROOT
        longs = self.longs[root_number]
        if (longs[0], longs[-1]) != (T_HEADER, ST_ROOT):
            self._problem(
                ProblemKind.WRONG_TYPE,
                root_number,
                f"Block {root_number}, where the root block is, is not a root block "
                f"(type {longs[0]}, secondary type {_signed(longs[-1])}).",
            )
            self._type_by_look()
        else:
            root = self._parse(RootBlock, root_number)
            if root is not None:
                entry = Entry(
                    _string_or_field(root.name, self._block(root_number), _NAME_FIELD),
                    "",
                    EntryKind.DIRECTORY,
                    root_number,
                    metadata_blocks=[root_number],
                )
                self.owners[root_number] = (entry, 0)
                self.volume = Volume(
                    entry.name,
                    filesystem,
                    _date_stamp(root.create_ts),
                    _date_stamp(root.disk_ts),
                    entry,
                )
                self._read_bitmap(root)
                self._walk(entry, root.hash_table, root.extension)
        return self._records()

    def _claim(
        self,
        number: int,
        type: BlockType,
        referrer: int,
        owner: Entry | None = None,
        index: int = 0,
    ) -> bool:
        """Gives the block its type, if it is on the disk (past the boot blocks) and has none yet.
        One that has one is used twice, and is not followed again, which stops every loop."""
        if not 2 <= number < self.count:
            return False
        first = self.types[number]
        if first is not None:
            self._problem(
                ProblemKind.USED_TWICE,
                number,
                f"Block {number} is used twice: as a {first.value} block, and as a {type.value} "
                f"block by block {referrer}.",
            )
            return False
        self.types[number] = type
        if owner is not None:
            self.owners[number] = (owner, index)
        return True

    def _wrong_type(self, number: int, what: str, referrer: str) -> None:
        longs = self.longs[number]
        self._problem(
            ProblemKind.WRONG_TYPE,
            number,
            f"Block {number}, {referrer}, is not {what}: its type is {longs[0]} and its secondary "
            f"type {_signed(longs[-1])}.",
        )

    def _walk(self, root: Entry, hash_table: list[int], cache: int) -> None:
        """Every directory and file reached from the root's hash table, and (DOS\\4, DOS\\5) each
        directory's directory cache from its first block, without recursion."""
        directories = [(root, hash_table, cache)]
        while directories:
            directory, table, cache = directories.pop()
            # The headers in the hash chains, read or not.
            listed: set[int] = set()
            for number in table:
                holder, what = directory.header, "hash table entry"
                chain: set[int] = set()
                while number != 0:
                    if not self._pointer(number, holder, what):
                        break
                    listed.add(number)
                    looping = f"A hash chain of directory block {directory.header} loops"
                    if self._loops(chain, number, holder, looping):
                        break
                    longs = self.longs[number]
                    parsed: UserDirBlock | FileHeaderBlock | None
                    if longs[0] == T_HEADER and longs[-1] == ST_USERDIR:
                        if not self._claim(number, BlockType.DIRECTORY, directory.header):
                            break
                        parsed = self._parse(UserDirBlock, number, self.longnames)
                        if parsed is not None:
                            entry = self._entry(directory, parsed, EntryKind.DIRECTORY)
                            self._read_comment(entry, parsed)
                            directories.append((entry, parsed.hash_table, parsed.extension))
                    elif longs[0] == T_HEADER and longs[-1] == ST_FILE:
                        if not self._claim(number, BlockType.FILE_HEADER, directory.header):
                            break
                        parsed = self._parse(FileHeaderBlock, number, self.longnames)
                        if parsed is not None:
                            entry = self._entry(directory, parsed, EntryKind.FILE)
                            entry.size = parsed.byte_size
                            self._walk_file(entry, parsed)
                            self._read_comment(entry, parsed)
                    else:
                        self._wrong_type(
                            number,
                            "a file or directory header",
                            f"in the hash table of directory block {directory.header}",
                        )
                        break
                    # A header amitools cannot read (a problem on it) still gives its hash chain.
                    holder, what = number, "hash chain pointer"
                    number = longs[-4]
            directory.entries.sort(key=lambda entry: (self._upper(entry.name), entry.name))
            if self.dircache:
                records = self._walk_cache(directory, cache)
                if records is not None:
                    self._check_cache(directory, records, listed)

    def _walk_cache(self, directory: Entry, number: int) -> list[tuple[int, DirCacheRecord]] | None:
        """The directory's chain of directory cache blocks, and their records with the block each
        is in, or None where the chain is broken."""
        header = directory.header
        holder, what = header, "directory cache pointer"
        chain: set[int] = set()
        records: list[tuple[int, DirCacheRecord]] = []
        while number != 0:
            if not self._pointer(number, holder, what):
                return None
            looping = f"The directory cache blocks of directory block {header} loop"
            if self._loops(chain, number, holder, looping):
                return None
            if self.longs[number][0] != T_DIRCACHE:
                self._problem(
                    ProblemKind.WRONG_TYPE,
                    number,
                    f"Block {number}, a directory cache block of directory block {header}, is "
                    f"not a directory cache block: its type is {self.longs[number][0]}.",
                )
                return None
            index = len(directory.metadata_blocks)
            if not self._claim(number, BlockType.DIRECTORY_CACHE, holder, directory, index):
                return None
            directory.metadata_blocks.append(number)
            block = self._parse(DirCacheBlock, number)
            if block is None:
                return None
            self._check_own_key(number, block.own_key)
            if block.parent != header:
                self._problem(
                    ProblemKind.WRONG_PARENT,
                    number,
                    f"Block {number}, a directory cache block of directory block {header}, "
                    f"belongs to directory block {block.parent}.",
                )
            if not block.valid:
                self._problem(
                    ProblemKind.UNREADABLE,
                    number,
                    f"Block {number} gives {block.num_records:,} directory cache records, more "
                    "than it holds.",
                )
                return None
            records.extend((number, record) for record in block.records)
            holder, what = number, "next directory cache block pointer"
            number = block.next_cache
        return records

    def _check_cache(
        self, directory: Entry, records: list[tuple[int, DirCacheRecord]], listed: set[int]
    ) -> None:
        """The records against the directory's entries: one for each, with its header's values."""
        entries = {entry.header: entry for entry in directory.entries}
        seen: set[int] = set()
        where = f"directory block {directory.header}"
        for number, record in records:
            if record.entry not in listed:
                self._problem(
                    ProblemKind.DIRECTORY_CACHE,
                    number,
                    f"Block {number} has a directory cache record for block {record.entry}, "
                    f"which is no entry of {where}.",
                )
                continue
            if record.entry in seen:
                self._problem(
                    ProblemKind.DIRECTORY_CACHE,
                    number,
                    f"Block {number} has a second directory cache record for block {record.entry}.",
                )
                continue
            seen.add(record.entry)
            entry = entries.get(record.entry)
            if entry is None:
                continue
            directory_entry = entry.kind == EntryKind.DIRECTORY
            date = entry.date
            comment = str(record.comment)
            differences = [
                what
                for what, same in (
                    ("name", str(record.name) == entry.name),
                    (
                        "type",
                        record.sub_type == (ST_USERDIR if directory_entry else _signed(ST_FILE)),
                    ),
                    ("size", record.size == (entry.size or 0)),
                    ("protection bits", record.protect == entry.protection),
                    (
                        "date",
                        (record.mod_ts.days, record.mod_ts.mins, record.mod_ts.ticks)
                        == (date.days & 0xFFFF, date.minutes & 0xFFFF, date.ticks & 0xFFFF),
                    ),
                    # A record may hold only the start of a long comment.
                    (
                        "comment",
                        comment == entry.comment
                        or len(comment) >= _RECORD_COMMENT
                        and entry.comment.startswith(comment),
                    ),
                )
                if not same
            ]
            if differences:
                self._problem(
                    ProblemKind.DIRECTORY_CACHE,
                    number,
                    f"Block {number}'s directory cache record of {entry.path} has another "
                    f"{', '.join(differences)} than its header (block {entry.header}).",
                )
        missing = [entry.path for entry in directory.entries if entry.header not in seen]
        if missing:
            named = ", ".join(missing[:5])
            if len(missing) > 5:
                named += f" and {len(missing) - 5:,} more"
            blocks = directory.metadata_blocks
            self._problem(
                ProblemKind.DIRECTORY_CACHE,
                blocks[1] if len(blocks) > 1 else directory.header,
                f"The directory cache of {where} has no record of {named}.",
            )

    def _read_comment(self, entry: Entry, parsed: UserDirBlock | FileHeaderBlock) -> None:
        """The entry's comment block, where its header has one (DOS\\6, DOS\\7)."""
        number = parsed.comment_block_id
        if number == 0 or not self._pointer(number, entry.header, "comment block pointer"):
            return
        if self.longs[number][0] != T_COMMENT:
            self._problem(
                ProblemKind.WRONG_TYPE,
                number,
                f"Block {number}, the comment block of header {entry.header}, is not a comment "
                f"block: its type is {self.longs[number][0]}.",
            )
            return
        index = len(entry.metadata_blocks)
        if not self._claim(number, BlockType.COMMENT, entry.header, entry, index):
            return
        entry.metadata_blocks.append(number)
        block = self._parse(CommentBlock, number)
        if block is None:
            return
        self._check_own_key(number, block.own_key)
        if block.header_key != entry.header:
            self._problem(
                ProblemKind.WRONG_PARENT,
                number,
                f"Block {number}, the comment block of header {entry.header}, belongs to header "
                f"{block.header_key}.",
            )
        entry.comment = _string_or_field(block.comment, self._block(number), _COMMENT_BLOCK_FIELD)

    def _check_own_key(self, number: int, own_key: int) -> None:
        if own_key != number:
            self._problem(
                ProblemKind.WRONG_KEY,
                number,
                f"Block {number}'s header key is {own_key}, not its own block number.",
            )

    def _loops(self, chain: set[int], number: int, holder: int, looping: str) -> bool:
        """Whether the chain (its blocks so far) loops back to the block that holder points to (a
        problem on holder, starting with the looping text), or else adds the block to it."""
        if number not in chain:
            chain.add(number)
            return False
        self._problem(
            ProblemKind.LOOP,
            holder,
            f"{looping}: block {holder} leads back to block {number}.",
        )
        return True

    def _pointer(self, number: int, holder: int, what: str) -> bool:
        """Whether the pointer is to a block on the disk past the boot blocks (a problem on the
        block holding it if not)."""
        if 2 <= number < self.count:
            return True
        if number == 0:
            where = "0 (missing)"
        elif number == 1:
            where = "1, a boot block"
        else:
            where = f"{number}, which is not a block on the disk (0 to {self.count - 1})"
        self._problem(ProblemKind.OFF_DISK, holder, f"Block {holder}'s {what} is {where}.")
        return False

    def _entry(
        self, directory: Entry, parsed: UserDirBlock | FileHeaderBlock, kind: EntryKind
    ) -> Entry:
        """The entry of a header block, added to its directory and made its header's owner."""
        number = parsed.blk_num
        block = self._block(number)
        # amitools reads a long name always, and gives none for a short one past 30 bytes.
        name = _string_or_field(parsed.name, block, _NAME_FIELD)
        entry = Entry(
            name,
            f"{directory.path}/{name}" if directory.path else name,
            kind,
            number,
            protection=parsed.protect,
            date=_date_stamp(parsed.mod_ts),
            comment=_string_or_field(parsed.comment, block, _COMMENT_FIELD),
            metadata_blocks=[number],
        )
        directory.entries.append(entry)
        self.owners[number] = (entry, 0)
        self._check_own_key(number, parsed.own_key)
        if parsed.parent != directory.header:
            self._problem(
                ProblemKind.WRONG_PARENT,
                number,
                f"Block {number}'s parent is block {parsed.parent}, but it is in the hash table "
                f"of directory block {directory.header}.",
            )
        return entry

    def _upper(self, name: str) -> str:
        """The name in upper case as AmigaDOS compares names: a to z, and on an international disk
        also the ISO-8859-1 letters."""
        return name.translate(_UPPER_INTERNATIONAL if self.international else _UPPER_ASCII)

    def _walk_file(self, entry: Entry, header: FileHeaderBlock) -> None:
        """The file's extension blocks and data blocks, from its header."""
        number = header.blk_num
        tables = [(number, header.block_count, list(header.data_blocks))]
        holder, extension = number, header.extension
        chain = {number}
        while extension != 0:
            if not self._pointer(extension, holder, "file extension block pointer"):
                break
            looping = f"The file extension blocks of file header {number} loop"
            if self._loops(chain, extension, holder, looping):
                break
            longs = self.longs[extension]
            if (longs[0], longs[-1]) != (T_LIST, ST_FILE):
                self._wrong_type(
                    extension, "a file extension block", f"a file extension block of {number}"
                )
                break
            index = len(entry.metadata_blocks)
            if not self._claim(extension, BlockType.FILE_EXTENSION, holder, entry, index):
                break
            entry.metadata_blocks.append(extension)
            block = self._parse(FileListBlock, extension)
            if block is None:
                break
            self._check_own_key(extension, block.own_key)
            if block.parent != number:
                self._problem(
                    ProblemKind.WRONG_PARENT,
                    extension,
                    f"Block {extension}, a file extension block of file header {number}, "
                    f"belongs to file header {block.parent}.",
                )
            tables.append((extension, block.block_count, block.data_blocks))
            holder, extension = extension, block.extension
        claimed = []
        for holder, count, numbers in tables:
            # A count past the table is one problem: then the table is read up to its first 0,
            # and its pointers outside the disk are left out without a problem each.
            count_valid = count <= _TABLE_SIZE
            if not count_valid:
                self._problem(
                    ProblemKind.BLOCK_COUNT,
                    holder,
                    f"Block {holder} gives a block count of {count:,}, more than the "
                    f"{_TABLE_SIZE} data block pointers it holds.",
                )
                if 0 in numbers:
                    numbers = numbers[: numbers.index(0)]
            for data in numbers:
                if count_valid:
                    on_disk = self._pointer(data, holder, "data block pointer")
                else:
                    on_disk = 2 <= data < self.count
                if not on_disk:
                    if entry.data_break is None:
                        entry.data_break = len(entry.data_blocks)
                    continue
                index = len(entry.data_blocks)
                entry.data_blocks.append(data)
                if self._claim(data, BlockType.DATA, holder, entry, index):
                    claimed.append((index, data))
        self._check_size(entry, claimed)

    def _check_size(self, entry: Entry, claimed: list[tuple[int, int]]) -> None:
        """The file's size against its data blocks, and (OFS) each data block's header, for the
        data blocks it was the first to claim (index and number)."""
        size = entry.size or 0
        count = len(entry.data_blocks)
        sizes_right = len(claimed) == count
        for index, number in [] if self.ffs else claimed:
            longs = self.longs[number]
            which = f"Block {number}, data block {index + 1} of file header {entry.header},"
            if longs[0] != T_DATA:
                self._problem(
                    ProblemKind.WRONG_TYPE,
                    number,
                    f"{which} is not an OFS data block: its type is {longs[0]}.",
                )
                sizes_right = False
                continue
            if longs[1] != entry.header:
                self._problem(
                    ProblemKind.WRONG_PARENT,
                    number,
                    f"{which} belongs to file header {longs[1]}.",
                )
            if longs[2] != index + 1:
                self._problem(
                    ProblemKind.WRONG_SEQUENCE,
                    number,
                    f"{which} has sequence number {longs[2]}.",
                )
            last = index == count - 1
            if not 1 <= longs[3] <= OFS_DATA_SIZE or not last and longs[3] != OFS_DATA_SIZE:
                should = f"1 to {OFS_DATA_SIZE}" if last else str(OFS_DATA_SIZE)
                self._problem(
                    ProblemKind.WRONG_DATA_SIZE,
                    number,
                    f"{which} holds {longs[3]} bytes, where it should hold {should}.",
                )
                sizes_right = False
        needed = -(-size // (BLOCK_SIZE if self.ffs else OFS_DATA_SIZE))
        if count != needed:
            self._problem(
                ProblemKind.WRONG_SIZE,
                entry.header,
                f"File header {entry.header} gives a size of {size:,} bytes, which takes "
                f"{needed:,} data blocks, but it has {count:,}.",
            )
        elif not self.ffs and sizes_right:
            held = sum(self.longs[number][3] for _, number in claimed)
            if held != size:
                self._problem(
                    ProblemKind.WRONG_SIZE,
                    entry.header,
                    f"File header {entry.header} gives a size of {size:,} bytes, but its data "
                    f"blocks hold {held:,}.",
                )

    def _type_by_look(self) -> None:
        """Types the blocks that have none from their type longs, where their checksum is valid:
        for a disk with no root to walk from."""
        looks = {
            (T_HEADER, ST_USERDIR): BlockType.DIRECTORY,
            (T_HEADER, ST_FILE): BlockType.FILE_HEADER,
            (T_LIST, ST_FILE): BlockType.FILE_EXTENSION,
        }
        for number in range(2, self.count):
            longs = self.longs[number]
            if self.types[number] is not None or not _sums_to_zero(longs):
                continue
            if longs[0] == T_DATA and not self.ffs:
                self.types[number] = BlockType.DATA
            elif longs[0] == T_DIRCACHE and self.dircache:
                self.types[number] = BlockType.DIRECTORY_CACHE
            elif longs[0] == T_COMMENT and self.longnames:
                self.types[number] = BlockType.COMMENT
            else:
                self.types[number] = looks.get((longs[0], longs[-1]))

    def _problem(self, kind: ProblemKind, block: int | None, message: str) -> None:
        self.problems.append(Problem(kind, block, message))

    def _parse[T: _BlockClass](self, cls: Callable[..., T], number: int, *args: object) -> T | None:
        """The block parsed by the amitools class, from a copy with its checksum made good (amitools
        parses nothing in a block with a bad one; the model reports that itself), or None (and a
        problem) where amitools fails on it."""
        data = bytearray(self._block(number))
        longs = self.longs[number]
        struct.pack_into(">I", data, 20, -(sum(longs) - longs[5]) & 0xFFFFFFFF)
        try:
            block = cls(self.device, number, *args)
            block.set(data)
        except Exception as e:
            self._problem(ProblemKind.UNREADABLE, number, f"Block {number} cannot be read: {e}.")
            return None
        return block

    def _block(self, number: int) -> bytes:
        return self.data[number * BLOCK_SIZE : (number + 1) * BLOCK_SIZE]

    def _read_bitmap(self, root: RootBlock) -> None:
        """Which blocks are free, from the bitmap blocks the root points to (a floppy needs one;
        the bitmap extension blocks of larger disks are not read)."""
        if root.bitmap_flag != 0xFFFFFFFF:
            self._problem(
                ProblemKind.BITMAP,
                root.blk_num,
                "The root block marks the bitmap as not valid: AmigaDOS validates the disk and "
                "makes a new bitmap when the disk is inserted.",
            )
            self.compare_bitmap = False
        bits_per_block = (BLOCK_SIZE // 4 - 1) * 32
        needed = -(-(self.count - 2) // bits_per_block)
        for index, number in enumerate(root.bitmap_ptrs[:needed]):
            if not 2 <= number < self.count:
                where = "missing" if number == 0 else f"{number}, which is not a block on the disk"
                self._problem(
                    ProblemKind.BITMAP,
                    root.blk_num,
                    f"The root block's bitmap block pointer is {where}: the bitmap cannot be read.",
                )
                continue
            if not self._claim(number, BlockType.BITMAP, root.blk_num):
                continue
            longs = self.longs[number]
            for bit in range(min(bits_per_block, self.count - 2 - index * bits_per_block)):
                block = 2 + index * bits_per_block + bit
                self.free[block] = bool(longs[1 + bit // 32] >> bit % 32 & 1)

    def _checksum_valid(self, number: int, type: BlockType) -> bool | None:
        if type in _CHECKSUMMED or type == BlockType.DATA and not self.ffs:
            return _sums_to_zero(self.longs[number])
        return None

    def _records(self) -> Filesystem:
        records = []
        for number in range(self.count):
            type = self.types[number]
            if type is None:
                type = BlockType.FREE if self.free[number] else BlockType.UNUSED
            checksum_valid = self._checksum_valid(number, type)
            if checksum_valid is False:
                longs = self.longs[number]
                at = 0 if type == BlockType.BITMAP else 5
                self._problem(
                    ProblemKind.BAD_CHECKSUM,
                    number,
                    f"Block {number} ({type.value}) has a bad checksum: ${longs[at]:08X}, where "
                    f"it should be ${-(sum(longs) - longs[at]) & 0xFFFFFFFF:08X}.",
                )
            free = self.free[number]
            if self.compare_bitmap and free and type != BlockType.FREE:
                self._problem(
                    ProblemKind.USED_BUT_FREE,
                    number,
                    f"Block {number} is used (a {type.value} block), but free in the bitmap.",
                )
            elif self.compare_bitmap and free is False and type == BlockType.UNUSED:
                self._problem(
                    ProblemKind.MARKED_BUT_UNUSED,
                    number,
                    f"Block {number} is marked used in the bitmap, but nothing refers to it.",
                )
            owner, index = self.owners[number] or (None, None)
            records.append(
                BlockRecord(
                    number,
                    type,
                    checksum_valid=checksum_valid,
                    free=free,
                    owner=owner,
                    index=index,
                )
            )
        problems = sorted(self.problems, key=lambda p: -1 if p.block is None else p.block)
        for problem in problems:
            if problem.block is not None:
                records[problem.block].problems.append(problem)
        return Filesystem(records, problems, self.volume)


def read_file(
    data: bytes, blocks: Sequence[BlockRecord], entry: Entry, ffs: bool, limit: int | None = None
) -> bytes:
    """The file's contents as AmigaDOS reads them, from the image's bytes: its data blocks in order
    (OFS: as many bytes as each block's header says, after it; FFS: whole blocks), cut to the size
    in its header (and to limit). A data block pointer off the disk, or a block that is not a data
    block, ends them."""
    size = entry.size or 0
    if limit is not None:
        size = min(size, limit)
    parts = []
    held = 0
    for number in entry.data_blocks[: entry.data_break]:
        if held >= size:
            break
        start = number * BLOCK_SIZE
        if ffs:
            if blocks[number].type != BlockType.DATA:
                break
            parts.append(data[start : start + BLOCK_SIZE])
        else:
            longs = _LONGS.unpack_from(data, start)
            if longs[0] != T_DATA:
                break
            parts.append(data[start + 24 : start + 24 + min(longs[3], OFS_DATA_SIZE)])
        held += len(parts[-1])
    return b"".join(parts)[:size]


def _sums_to_zero(longs: Sequence[int]) -> bool:
    """Whether the block's longs add up to 0, as a block with a checksum's do (wherever it is)."""
    return sum(longs) & 0xFFFFFFFF == 0


# The comment length the ADF FAQ gives as a directory cache record's longest.
_RECORD_COMMENT = 22

_UPPER_ASCII = {code: code - 0x20 for code in range(0x61, 0x7B)}
_UPPER_INTERNATIONAL = _UPPER_ASCII | {
    code: code - 0x20 for code in range(0xE0, 0xFF) if code != 0xF7
}


class _StringField(NamedTuple):
    """Where a BCPL string (a length byte, then the characters) is in a block, and its longest."""

    offset: int
    longest: int


# A header's name and comment (in the short layout), and a comment block's comment.
_NAME_FIELD = _StringField(432, 30)
_COMMENT_FIELD = _StringField(328, 79)
_COMMENT_BLOCK_FIELD = _StringField(24, 79)


def _string_or_field(text: object, block: bytes, where: _StringField) -> str:
    """A string amitools read, or (where it gave none, for a length past the longest) the field's
    bytes in the block, cut at the longest."""
    if text is not None:
        return str(text)
    length = min(block[where.offset], where.longest)
    return block[where.offset + 1 : where.offset + 1 + length].decode("iso-8859-1")


def _date_stamp(stamp: object) -> DateStamp:
    """An amitools TimeStamp as a DateStamp."""
    return DateStamp(
        getattr(stamp, "days", 0), getattr(stamp, "mins", 0), getattr(stamp, "ticks", 0)
    )


def _signed(value: int) -> int:
    return value - (1 << 32) if value & 0x80000000 else value
