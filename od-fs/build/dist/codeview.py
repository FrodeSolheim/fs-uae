"""Reads what ties a Windows executable to its PDB, without Windows tools: the CodeView entry of the
executable's debug directory (the PDB's GUID, age and file name, which LLD writes when it links with
--pdb), and the GUID and age in the PDB's own info stream. A debugger uses the PDB only when they
match. Used by the dist check (check.py).
"""

import struct
from dataclasses import dataclass

IMAGE_DEBUG_TYPE_CODEVIEW = 2
IMAGE_DIRECTORY_ENTRY_DEBUG = 6
DEBUG_DIRECTORY_ENTRY_SIZE = 28

MSF_MAGIC = b"Microsoft C/C++ MSF 7.00\r\n\x1aDS\0\0\0"
PDB_INFO_STREAM = 1


class CodeViewError(Exception):
    pass


@dataclass(frozen=True)
class PdbId:
    """What identifies a PDB: its GUID and age (and in an executable, the name it gives the PDB)."""

    guid: bytes
    age: int
    name: str = ""

    def __str__(self) -> str:
        return f"{self.guid.hex()}/{self.age}"


def read_pe_codeview(data: bytes) -> PdbId | None:
    """The CodeView (RSDS) entry of a PE file's debug directory, or None if it has none. Raises
    CodeViewError if data is not a PE file or its headers are malformed."""
    try:
        if data[:2] != b"MZ":
            raise CodeViewError("not a PE file")
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe : pe + 4] != b"PE\0\0":
            raise CodeViewError("not a PE file")
        sections_count, _, _, _, optional_size = struct.unpack_from("<HIIIH", data, pe + 6)
        optional = pe + 24
        magic = struct.unpack_from("<H", data, optional)[0]
        directories = optional + {0x10B: 96, 0x20B: 112}.get(magic, -1)
        if directories < optional:
            raise CodeViewError(f"unknown optional header magic 0x{magic:x}")
        directories_count = struct.unpack_from("<I", data, directories - 4)[0]
        if directories_count <= IMAGE_DIRECTORY_ENTRY_DEBUG:
            return None
        debug_rva, debug_size = struct.unpack_from(
            "<II", data, directories + 8 * IMAGE_DIRECTORY_ENTRY_DEBUG
        )
        if debug_rva == 0:
            return None
        sections = []
        for i in range(sections_count):
            header = optional + optional_size + 40 * i
            sections.append(struct.unpack_from("<IIII", data, header + 8))

        def file_offset(rva: int) -> int:
            for virtual_size, address, raw_size, raw_offset in sections:
                if address <= rva < address + max(virtual_size, raw_size):
                    return raw_offset + rva - address
            raise CodeViewError(f"the address 0x{rva:x} is in no section")

        debug = file_offset(debug_rva)
        for i in range(debug_size // DEBUG_DIRECTORY_ENTRY_SIZE):
            entry = struct.unpack_from("<IIHHIIII", data, debug + DEBUG_DIRECTORY_ENTRY_SIZE * i)
            debug_type, size, _, offset = entry[4:8]
            if debug_type != IMAGE_DEBUG_TYPE_CODEVIEW:
                continue
            record = data[offset : offset + size]
            if record[:4] != b"RSDS" or len(record) < 24:
                raise CodeViewError("the CodeView entry is not an RSDS record")
            name = record[24:].split(b"\0", 1)[0].decode("utf-8", "replace")
            return PdbId(record[4:20], struct.unpack_from("<I", record, 20)[0], name)
    except struct.error as e:
        raise CodeViewError(f"truncated PE file ({e})") from e
    return None


def read_pdb_id(data: bytes) -> PdbId:
    """The GUID and age in a PDB's info stream (stream 1 of the MSF 7.0 file). Raises CodeViewError
    if data is not a PDB or is malformed."""
    if not data.startswith(MSF_MAGIC):
        raise CodeViewError("not a PDB (MSF 7.00) file")
    try:
        block_size, _, _, directory_size, _, block_map = struct.unpack_from(
            "<IIIIII", data, len(MSF_MAGIC)
        )
        if block_size not in (512, 1024, 2048, 4096):
            raise CodeViewError(f"unknown block size {block_size}")

        def blocks(source: bytes, count: int, offset: int) -> list[int]:
            return list(struct.unpack_from(f"<{count}I", source, offset))

        def read(block_list: list[int], size: int) -> bytes:
            chunks = [data[b * block_size : (b + 1) * block_size] for b in block_list]
            content = b"".join(chunks)[:size]
            if len(content) < size:
                raise CodeViewError("a stream is outside the file")
            return content

        directory_blocks = -(-directory_size // block_size)
        directory = read(blocks(data, directory_blocks, block_map * block_size), directory_size)
        streams_count = struct.unpack_from("<I", directory, 0)[0]
        if streams_count <= PDB_INFO_STREAM:
            raise CodeViewError("the PDB has no info stream")
        sizes = blocks(directory, streams_count, 4)
        offset = 4 + 4 * streams_count
        for stream, size in enumerate(sizes):
            count = 0 if size == 0xFFFFFFFF else -(-size // block_size)
            if stream == PDB_INFO_STREAM:
                info = read(blocks(directory, count, offset), size)
                _, _, age = struct.unpack_from("<III", info, 0)
                return PdbId(info[12:28], age)
            offset += 4 * count
    except struct.error as e:
        raise CodeViewError(f"truncated PDB file ({e})") from e
    raise CodeViewError("the PDB has no info stream")
