"""Amiga LZX archives (`.lzx`): listing their files and reading them.

An LZX decoder written from a description of the format, `od-fs/Docs/Development/LZX format.md`
in FS-UAE, and tested on real archives.
"""

import os
import struct
import zlib
from dataclasses import dataclass
from typing import NamedTuple

_ARCHIVE_HEADER_SIZE = 10
_ENTRY_HEADER_SIZE = 31
_STORED = 0
_COMPRESSED = 2

# Offsets and match lengths: the base and the number of extra bits of each slot.
_SLOT_BASES = [slot if slot < 4 else (2 + slot % 2) << (slot // 2 - 1) for slot in range(32)]
_SLOT_EXTRA_BITS = [max(0, slot // 2 - 1) for slot in range(32)]

# Enough bits in the buffer for a match: a literal code (16), the offset's extra bits (14, or 11
# and an aligned offset code of 7) and the length's (6).
_MAX_SYMBOL_BITS = 40


class LzxError(ValueError):
    """The archive is corrupt, or uses a part of the format that is not supported."""


class LzxDate(NamedTuple):
    # The 6-bit year field as it is: the packers did not agree on the year it means.
    year_field: int
    month: int  # 1 to 12
    day: int
    hour: int
    minute: int
    second: int


@dataclass(frozen=True)
class LzxInfo:
    filename: str
    file_size: int
    comment: str
    # A set bit allows (unlike AmigaOS's own field for the lowest four): 1 read, 2 write,
    # 4 delete, 8 execute, 16 archived, 32 hidden, 64 script, 128 pure.
    protection: int
    date: LzxDate
    # CRC-32 of the file's data.
    crc: int


@dataclass
class _Group:
    # Offset and size of the packed data in the archive.
    offset: int
    packed_size: int
    pack_mode: int
    unpacked_size: int


@dataclass
class _Member:
    info: LzxInfo
    group: int
    # The file's offset in its group's unpacked data.
    offset: int


class LzxFile:
    """An LZX archive, read into memory. A file is unpacked when read: its group up to the end of
    the file, and each group's unpacked data is kept, so reading every file unpacks the archive
    once."""

    def __init__(self, file: str | os.PathLike[str] | bytes) -> None:
        if isinstance(file, bytes):
            self._data = file
        else:
            with open(file, "rb") as f:
                self._data = f.read()
        self._groups: list[_Group] = []
        self._members: list[_Member] = []
        self._by_name: dict[str, _Member] = {}
        self._decoders: dict[int, _GroupDecoder] = {}
        self._parse()

    def infolist(self) -> list[LzxInfo]:
        return [member.info for member in self._members]

    def namelist(self) -> list[str]:
        return [member.info.filename for member in self._members]

    def getinfo(self, name: str) -> LzxInfo:
        """The file's info; of several files with the same name, the last one. Raises KeyError."""
        return self._by_name[name].info

    def read(self, name: str | LzxInfo) -> bytes:
        """The file's data, checked against its CRC-32. Raises KeyError and LzxError."""
        if isinstance(name, LzxInfo):
            member = next((m for m in self._members if m.info is name), None)
            if member is None:
                raise KeyError(name.filename)
        else:
            member = self._by_name[name]
        info = member.info
        group = self._groups[member.group]
        end = member.offset + info.file_size
        packed = self._data[group.offset : group.offset + group.packed_size]
        if group.pack_mode == _STORED:
            if len(packed) != group.unpacked_size:
                raise LzxError(f"{info.filename}: stored data of the wrong size")
            data = packed[member.offset : end]
        elif group.pack_mode == _COMPRESSED:
            decoder = self._decoders.get(member.group)
            if decoder is None:
                decoder = _GroupDecoder(packed, group.unpacked_size)
                self._decoders[member.group] = decoder
            data = decoder.unpack(member.offset, end)
        else:
            raise LzxError(f"{info.filename}: unknown pack mode {group.pack_mode}")
        if zlib.crc32(data) != info.crc:
            raise LzxError(f"{info.filename}: CRC error")
        return data

    def _parse(self) -> None:
        data = self._data
        if data[:3] != b"LZX" or len(data) < _ARCHIVE_HEADER_SIZE:
            raise LzxError("not an LZX archive")
        pos = _ARCHIVE_HEADER_SIZE
        # The members of the group whose packed data has not come yet, with their offsets in it.
        pending: list[_Member] = []
        group_size = 0
        while pos < len(data):
            header = data[pos : pos + _ENTRY_HEADER_SIZE]
            if len(header) < _ENTRY_HEADER_SIZE:
                raise LzxError("truncated entry header")
            size, packed_size = struct.unpack_from("<II", header, 2)
            pack_mode = header[11]
            comment_size = header[14]
            (date,) = struct.unpack_from(">I", header, 18)
            crc, header_crc = struct.unpack_from("<II", header, 22)
            name_size = header[30]
            pos += _ENTRY_HEADER_SIZE
            name = data[pos : pos + name_size]
            comment = data[pos + name_size : pos + name_size + comment_size]
            pos += name_size + comment_size
            if pos > len(data):
                raise LzxError("truncated entry header")
            check = zlib.crc32(header[:26] + b"\0\0\0\0" + header[30:] + name + comment)
            if check != header_crc:
                raise LzxError("header CRC error")
            info = LzxInfo(
                filename=name.decode("ISO-8859-1"),
                file_size=size,
                comment=comment.decode("ISO-8859-1"),
                protection=header[0],
                date=_date(date),
                crc=crc,
            )
            member = _Member(info, len(self._groups), group_size)
            self._members.append(member)
            self._by_name[info.filename] = member
            pending.append(member)
            group_size += size
            if packed_size:
                if pos + packed_size > len(data):
                    raise LzxError("truncated packed data")
                self._groups.append(_Group(pos, packed_size, pack_mode, group_size))
                pos += packed_size
                pending = []
                group_size = 0
        if group_size:
            raise LzxError("files without data at the end of the archive")
        if pending:
            # Empty files after the last packed data: a group of their own, with nothing in it.
            self._groups.append(_Group(pos, 0, _STORED, 0))


def _date(value: int) -> LzxDate:
    return LzxDate(
        year_field=(value >> 17) & 0x3F,
        month=((value >> 23) & 0x0F) + 1,
        day=value >> 27,
        hour=(value >> 12) & 0x1F,
        minute=(value >> 6) & 0x3F,
        second=value & 0x3F,
    )


class _GroupDecoder:
    """The compressed stream of a group, unpacked as far as needed so far, and the state to go
    on."""

    def __init__(self, packed: bytes, size: int) -> None:
        self._size = size
        self._bit_size = len(packed) * 8
        # The stream's 16-bit big-endian words, each read from its lowest bit, are a little-endian
        # bit stream once each word's bytes are swapped. Zeros at the end for looking ahead.
        padded = packed + bytes(len(packed) % 2)
        swapped = bytearray(len(padded) + 8)
        swapped[0 : len(padded) : 2] = padded[1::2]
        swapped[1 : len(padded) : 2] = padded[0::2]
        self._stream = bytes(swapped)
        self._pos = 0
        self._bits = 0
        self._bit_count = 0
        self._out = bytearray()
        self._block_end = 0
        self._block_type = 0
        self._last_offset = 1
        self._lengths = [0] * 768
        self._literal_table: list[int] = []
        self._literal_bits = 0
        self._aligned_lengths = [0] * 8
        self._aligned_table: list[int] = []
        self._aligned_bits = 0

    def unpack(self, start: int, end: int) -> bytes:
        while len(self._out) < end:
            if len(self._out) >= self._block_end:
                self._read_block_header()
            self._decode(min(end, self._block_end))
            if self._pos * 8 - self._bit_count > self._bit_size:
                raise LzxError("compressed data ends too soon")
            if len(self._out) > self._size:
                raise LzxError("compressed data unpacks to too much")
        if len(self._out) == self._size:
            self._stream = b""
        return bytes(self._out[start:end])

    def _need(self, count: int) -> None:
        while self._bit_count < count:
            if self._pos >= len(self._stream):
                raise LzxError("compressed data ends too soon")
            self._bits |= self._stream[self._pos] << self._bit_count
            self._pos += 1
            self._bit_count += 8

    def _read(self, count: int) -> int:
        self._need(count)
        value = self._bits & ((1 << count) - 1)
        self._bits >>= count
        self._bit_count -= count
        return value

    def _read_symbol(self, table: list[int], bits: int) -> int:
        if not table:
            raise LzxError("symbol from an empty Huffman code")
        self._need(bits)
        entry = table[self._bits & ((1 << bits) - 1)]
        length = entry & 0x1F
        self._bits >>= length
        self._bit_count -= length
        return entry >> 5

    def _read_block_header(self) -> None:
        block_type = self._read(3)
        if block_type == 3:
            self._aligned_lengths = [self._read(3) for _ in range(8)]
            self._aligned_table, self._aligned_bits = _huffman_table(self._aligned_lengths)
        elif block_type not in (1, 2):
            raise LzxError(f"unknown block type {block_type}")
        length = self._read(8) << 16
        length |= self._read(8) << 8
        length |= self._read(8)
        if block_type != 1:
            self._read_lengths(0, 256, 4, 20, 5, 4)
            self._read_lengths(256, 768, 3, 19, 6, 3)
            self._literal_table, self._literal_bits = _huffman_table(self._lengths)
        if not self._literal_table:
            raise LzxError("no literal code")
        if block_type == 3 and not self._aligned_table:
            raise LzxError("no aligned offset code")
        self._block_type = block_type
        self._block_end = len(self._out) + length
        if self._block_end > self._size:
            raise LzxError("compressed data unpacks to too much")

    def _read_lengths(
        self, start: int, end: int, short_zeros: int, long_zeros: int, long_bits: int, same: int
    ) -> None:
        """Reads new literal code lengths for the symbols start to end, sent as differences from the
        old ones. The runs differ between the parts: of zeros, short_zeros + 4 bits or long_zeros +
        long_bits bits; of the same length, same + 1 bit."""
        table, bits = _huffman_table([self._read(4) for _ in range(20)])
        lengths = self._lengths
        pos = start
        while pos < end:
            symbol = self._read_symbol(table, bits)
            if symbol < 17:
                lengths[pos] = (lengths[pos] - symbol) % 17
                pos += 1
                continue
            if symbol == 17:
                count = short_zeros + self._read(4)
                value = 0
            elif symbol == 18:
                count = long_zeros + self._read(long_bits)
                value = 0
            else:
                count = same + self._read(1)
                delta = self._read_symbol(table, bits)
                if delta > 16:
                    raise LzxError("bad code length")
                value = (lengths[pos] - delta) % 17
            count = min(count, end - pos)
            lengths[pos : pos + count] = [value] * count
            pos += count

    def _decode(self, end: int) -> None:
        """Decodes symbols of the current block until the unpacked data reaches end."""
        stream = self._stream
        stream_size = len(stream)
        pos = self._pos
        bits = self._bits
        bit_count = self._bit_count
        out = self._out
        last_offset = self._last_offset
        table = self._literal_table
        mask = (1 << self._literal_bits) - 1
        aligned = self._block_type == 3
        aligned_table = self._aligned_table
        aligned_mask = (1 << self._aligned_bits) - 1
        bases = _SLOT_BASES
        extra_bits = _SLOT_EXTRA_BITS
        from_bytes = int.from_bytes
        size = len(out)
        while size < end:
            if bit_count < _MAX_SYMBOL_BITS:
                if pos >= stream_size:
                    raise LzxError("compressed data ends too soon")
                bits |= from_bytes(stream[pos : pos + 6], "little") << bit_count
                pos += 6
                bit_count += 48
            entry = table[bits & mask]
            length = entry & 0x1F
            bits >>= length
            bit_count -= length
            symbol = entry >> 5
            if symbol < 256:
                out.append(symbol)
                size += 1
                continue
            slot = symbol & 0x1F
            count = extra_bits[slot]
            if aligned and count >= 3:
                count -= 3
                offset = bases[slot] + ((bits & ((1 << count) - 1)) << 3)
                bits >>= count
                entry = aligned_table[bits & aligned_mask]
                length = entry & 0x1F
                bits >>= length
                bit_count -= count + length
                offset += entry >> 5
            else:
                offset = bases[slot] + (bits & ((1 << count) - 1))
                bits >>= count
                bit_count -= count
                if offset == 0:
                    offset = last_offset
            last_offset = offset
            slot = (symbol >> 5) - 8
            count = extra_bits[slot]
            length = bases[slot] + 3 + (bits & ((1 << count) - 1))
            bits >>= count
            bit_count -= count
            start = size - offset
            if start < 0:
                raise LzxError("match before the start of the data")
            if offset >= length:
                out += out[start : start + length]
            else:
                out += (out[start:size] * (length // offset + 1))[:length]
            size += length
        self._pos = pos
        self._bits = bits
        self._bit_count = bit_count
        self._last_offset = last_offset


def _huffman_table(lengths: list[int]) -> tuple[list[int], int]:
    """A lookup table for a canonical Huffman code: indexed by the next `bits` bits of the stream
    (the code's first bit lowest), giving the symbol << 5 | its length. Empty for a code with no
    symbols."""
    bits = max(lengths)
    if bits == 0:
        return [], 0
    size = 1 << bits
    if sum(size >> length for length in lengths if length) != size:
        raise LzxError("bad Huffman code")
    table = [0] * size
    code = 0
    for length in range(1, bits + 1):
        for symbol, symbol_length in enumerate(lengths):
            if symbol_length == length:
                reversed_code = int(f"{code:0{length}b}"[::-1], 2)
                table[reversed_code :: 1 << length] = [symbol << 5 | length] * (size >> length)
                code += 1
        code <<= 1
    return table, bits
