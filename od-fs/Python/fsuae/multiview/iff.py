"""Reading IFF files (EA IFF 85, the Amiga's interchange format): a FORM's type and its chunks.

Only plain FORMs are read (not LIST, CAT or PROP), which is what pictures, sounds and texts are.
Reading is lenient where Amiga programs were sloppy: a chunk that runs past the end of the file is
cut at the end, and the FORM's own size is not checked against the file's.
"""

import struct
from dataclasses import dataclass


class IFFError(ValueError):
    """The data is not an IFF FORM that can be read."""


@dataclass(frozen=True)
class Chunk:
    id: str
    # The chunk's data, without its header and pad byte.
    data: bytes
    # The offset of the chunk's header in the file.
    offset: int


@dataclass(frozen=True)
class Form:
    type: str
    chunks: list[Chunk]

    def find(self, chunk_id: str) -> Chunk | None:
        """The first chunk with the ID, or None."""
        for chunk in self.chunks:
            if chunk.id == chunk_id:
                return chunk
        return None


def _id(data: bytes) -> str:
    return data.decode("ISO-8859-1")


def form_type(data: bytes) -> str | None:
    """The FORM's type ("ILBM", "8SVX", ...) if the data starts as an IFF FORM, else None. Reads
    only the first 12 bytes, so it can be given the start of a file."""
    if len(data) < 12 or data[:4] != b"FORM":
        return None
    return _id(data[8:12])


def read_form(data: bytes) -> Form:
    """The FORM in the data, with its chunks in order.

    Raises:
        IFFError: If the data does not start with a FORM.
    """
    type = form_type(data)
    if type is None:
        raise IFFError("Not an IFF file (no FORM header)")
    (form_size,) = struct.unpack(">I", data[4:8])
    end = min(len(data), 8 + form_size)
    chunks: list[Chunk] = []
    offset = 12
    while offset + 8 <= end:
        chunk_id = _id(data[offset : offset + 4])
        (size,) = struct.unpack(">I", data[offset + 4 : offset + 8])
        start = offset + 8
        chunks.append(Chunk(chunk_id, bytes(data[start : min(start + size, len(data))]), offset))
        # Chunks are padded to an even length.
        offset = start + size + (size & 1)
    return Form(type, chunks)
