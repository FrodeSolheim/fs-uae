"""Pixels as MultiView's decoders make them: bitplanes combined into palette indices, and palette
indices and colour channels turned into premultiplied BGRA (bytes B, G, R, A, rows of width * 4
bytes from the top), the format of fsapp's images."""

from collections.abc import Sequence

Colour = tuple[int, int, int]

# What OS 3.5 and later's icon.library (and AmigaOS 4's) subtracts from each colour component for
# a selected image that the icon does not store.
SELECTED_DARKENING = 40


def _spread_table(bit: int) -> list[bytes]:
    """For each byte value, its 8 bits as 8 bytes (the first bit first), each 0 or 1 << bit."""
    table = []
    for value in range(256):
        table.append(bytes(((value >> (7 - i)) & 1) << bit for i in range(8)))
    return table


_SPREAD = [_spread_table(bit) for bit in range(8)]


def plane_row_value(plane: bytes, bit: int) -> int:
    """A row of a bitplane as an integer whose bytes (big-endian) are the pixels' bits, each 0 or
    1 << bit. Rows of different bits add up to the pixels' values without carries."""
    table = _SPREAD[bit]
    return int.from_bytes(b"".join([table[value] for value in plane]), "big")


def interleave(b: bytes, g: bytes, r: bytes, a: bytes) -> bytes:
    out = bytearray(len(b) * 4)
    out[0::4] = b
    out[1::4] = g
    out[2::4] = r
    out[3::4] = a
    return bytes(out)


def indexed_pixels(
    indices: bytes, colours: Sequence[Colour], transparent: int | None = None
) -> bytes:
    """Palette indices (a byte each) drawn with the colours: the transparent colour clear, indices
    past the colours opaque black."""
    table = [(*colour, 0xFF) for colour in colours[:256]]
    table += [(0, 0, 0, 0xFF)] * (256 - len(table))
    if transparent is not None and transparent < 256:
        table[transparent] = (0, 0, 0, 0)
    return interleave(
        indices.translate(bytes(c[2] for c in table)),
        indices.translate(bytes(c[1] for c in table)),
        indices.translate(bytes(c[0] for c in table)),
        indices.translate(bytes(c[3] for c in table)),
    )


def darkened(pixels: bytes) -> bytes:
    """Premultiplied BGRA pixels with each colour component darkened by SELECTED_DARKENING
    (clamped at 0) and the alpha kept, as icon.library draws the selected image of an icon that
    stores none."""
    result = bytearray(pixels)
    tables: dict[int, bytes] = {}
    for offset in range(0, len(pixels) - 3, 4):
        alpha = pixels[offset + 3]
        if alpha == 0:
            continue
        table = tables.get(alpha)
        if table is None:
            table = tables[alpha] = bytes(_darkened(value, alpha) for value in range(256))
        result[offset : offset + 3] = pixels[offset : offset + 3].translate(table)
    return bytes(result)


def _darkened(premultiplied: int, alpha: int) -> int:
    colour = min(255, (premultiplied * 255 + alpha // 2) // alpha)
    return (max(0, colour - SELECTED_DARKENING) * alpha + 127) // 255
