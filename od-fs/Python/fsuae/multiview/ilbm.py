"""Decoding IFF ILBM pictures (InterLeaved BitMap, the Amiga's picture format) to pixels.

Decoded: 1 to 8 bitplanes with a palette (CMAP), Extra Half-Brite (EHB), Hold-And-Modify (HAM6 and
HAM8), 24-bit and 32-bit pictures (8 planes per component), a mask plane or a transparent colour,
and the ByteRun1 compression. The display mode (CAMG) gives the pixel aspect. The colour cycling
ranges of Deluxe Paint (CRNG) and Graphicraft (CCRT) are read, and a palette picture gives its
pixels at any time of its cycling (Picture.pixels_at).

The result is premultiplied BGRA (bytes B, G, R, A, rows of width * 4 bytes from the top), the
format of fsapp's images. Pure Python: bitplanes are combined a whole row at a time with integer
arithmetic, and colours looked up with bytes.translate, so a 320 by 256 picture with 8 planes
decodes in a few tens of milliseconds. Only HAM pictures are decoded a pixel at a time.
"""

import math
import struct
from dataclasses import dataclass, field
from math import gcd

from .iff import Form, IFFError, read_form

# CAMG (the Amiga display mode ID) bits that matter for decoding and the aspect.
CAMG_LACE = 0x0004
CAMG_SUPERHIRES = 0x0020
CAMG_EXTRA_HALFBRITE = 0x0080
CAMG_HAM = 0x0800
CAMG_HIRES = 0x8000
# The monitor ID part of a mode ID; with no MONITOR_ID_MASK bit 0x1000 set it is not a real one.
_CAMG_MONITOR_MASK = 0xFFFF0000
_CAMG_EXTENDED_MODE = 0x1000

MASKING_NONE = 0
MASKING_HAS_MASK = 1
MASKING_TRANSPARENT_COLOUR = 2
MASKING_LASSO = 3

COMPRESSION_NONE = 0
COMPRESSION_BYTERUN1 = 1

# Texts that a picture can carry, by chunk ID, with what to call them.
TEXT_CHUNKS = {"NAME": "Name", "AUTH": "Author", "(c) ": "Copyright", "ANNO": "Annotation"}


class ILBMError(IFFError):
    """The data is not an ILBM picture that can be decoded."""


@dataclass(frozen=True)
class BitmapHeader:
    """The BMHD chunk."""

    width: int
    height: int
    x: int
    y: int
    planes: int
    masking: int
    compression: int
    transparent_colour: int
    x_aspect: int
    y_aspect: int
    page_width: int
    page_height: int

    @classmethod
    def read(cls, data: bytes) -> "BitmapHeader":
        if len(data) < 20:
            raise ILBMError("The BMHD chunk is too short")
        fields = struct.unpack(">HHhhBBBxHBBhh", data[:20])
        return cls(*fields)


# A CRNG rate of 16384 is 60 steps a second (Deluxe Paint's fastest).
CRNG_RATE_PER_STEP_PER_SECOND = 16384 / 60
CRNG_ACTIVE = 1
CRNG_REVERSE = 2

# Cycling faster than this is shown at this speed.
MAX_STEPS_PER_SECOND = 60.0

Colour = tuple[int, int, int]


@dataclass(frozen=True)
class CycleRange:
    """A colour cycling range: the palette entries from low to high (inclusive) rotate by one
    entry every 1 / steps_per_second seconds. Forward (as Deluxe Paint cycles by default), each
    colour moves to the next entry and the last one wraps around to low; reversed, the other way."""

    low: int
    high: int
    steps_per_second: float
    reverse: bool = False

    def steps(self, seconds: float) -> int:
        """How many steps the range has taken after seconds of cycling."""
        return int(seconds * self.steps_per_second)

    def rotate(self, colours: list[Colour], steps: int) -> None:
        """Rotates the range's colours in place by steps."""
        segment = colours[self.low : self.high + 1]
        n = steps % len(segment)
        if n == 0:
            return
        if self.reverse:
            colours[self.low : self.high + 1] = segment[n:] + segment[:n]
        else:
            colours[self.low : self.high + 1] = segment[-n:] + segment[:-n]


def read_cycle_ranges(form: Form) -> list[CycleRange]:
    """The active colour cycling ranges of the FORM's CRNG and CCRT chunks. Ranges that are off,
    have no speed or no colours to rotate are left out, and so are CRNG chunks with flag bits
    Deluxe Paint never sets (garbage, as some programs wrote)."""
    ranges = []
    for chunk in form.chunks:
        if chunk.id == "CRNG" and len(chunk.data) >= 8:
            rate, flags, low, high = struct.unpack(">xxhHBB", chunk.data[:8])
            if flags & ~(CRNG_ACTIVE | CRNG_REVERSE) or not flags & CRNG_ACTIVE:
                continue
            if rate <= 0 or low >= high:
                continue
            speed = min(rate / CRNG_RATE_PER_STEP_PER_SECOND, MAX_STEPS_PER_SECOND)
            ranges.append(CycleRange(low, high, speed, bool(flags & CRNG_REVERSE)))
        elif chunk.id == "CCRT" and len(chunk.data) >= 12:
            direction, low, high, seconds, microseconds = struct.unpack(">hBBII", chunk.data[:12])
            step_time = seconds + microseconds / 1_000_000
            if direction == 0 or low >= high or step_time <= 0:
                continue
            speed = min(1 / step_time, MAX_STEPS_PER_SECOND)
            ranges.append(CycleRange(low, high, speed, direction < 0))
    return ranges


@dataclass
class Picture:
    """A decoded ILBM picture."""

    width: int
    height: int
    # Premultiplied BGRA, rows of width * 4 bytes.
    pixels: bytes
    header: BitmapHeader
    # The CMAP's colours (r, g, b), as in the file (after scaling 4-bit OCS colours to 8 bits).
    palette: list[tuple[int, int, int]]
    # The CAMG display mode, or None if the file has none.
    mode: int | None
    ham: bool
    extra_halfbrite: bool
    # How many times each pixel is drawn across and down to show the picture with the Amiga's
    # pixel shape: (1, 2) for a hires picture that is not interlaced, (1, 1) for most.
    pixel_aspect: tuple[int, int]
    # The IDs of the FORM's chunks, in order.
    chunk_ids: list[str] = field(default_factory=list)
    # The texts the picture carries (NAME, AUTH, (c) , ANNO), as (what, text).
    texts: list[tuple[str, str]] = field(default_factory=list)
    # The active colour cycling ranges (only a palette picture cycles: see can_cycle).
    cycle_ranges: list[CycleRange] = field(default_factory=list)
    # A palette picture's palette indices and mask plane bits, for drawing it with other colours.
    indices: bytes | None = field(default=None, repr=False)
    mask: bytes | None = field(default=None, repr=False)

    @property
    def can_cycle(self) -> bool:
        """Whether the picture has colour cycling that pixels_at shows: a palette picture (not HAM
        or 24-bit) with an active range."""
        return self.indices is not None and not self.ham and bool(self.cycle_ranges)

    def cycle_steps(self, seconds: float) -> tuple[int, ...]:
        """Each range's steps after seconds of cycling: the picture changes when these do."""
        return tuple(cycle_range.steps(seconds) for cycle_range in self.cycle_ranges)

    def next_cycle_change(self, seconds: float) -> float:
        """The time (in seconds of cycling) of the next step after seconds, of any range (infinity
        with no ranges)."""
        return min(
            (
                (cycle_range.steps(seconds) + 1) / cycle_range.steps_per_second
                for cycle_range in self.cycle_ranges
            ),
            default=math.inf,
        )

    def cycled_palette(self, seconds: float) -> list[Colour]:
        """The palette after seconds of colour cycling (as long as the longest range needs)."""
        colours = _base_colours(self.palette, self.header.planes)
        needed = max((cycle_range.high + 1 for cycle_range in self.cycle_ranges), default=0)
        colours += [(0, 0, 0)] * (needed - len(colours))
        for cycle_range in self.cycle_ranges:
            cycle_range.rotate(colours, cycle_range.steps(seconds))
        return colours

    def pixels_at(self, seconds: float) -> bytes:
        """The pixels (premultiplied BGRA) after seconds of colour cycling; the pixels themselves
        when the picture does not cycle."""
        if not self.can_cycle or self.indices is None:
            return self.pixels
        colours, alphas = _colour_table(
            self.cycled_palette(seconds), self.header, self.extra_halfbrite
        )
        return _render_palette(self.indices, self.mask, colours, alphas)

    def resolution_name(self) -> str:
        """The display mode's name, as a person would say it ("lores", "hires interlaced")."""
        mode = self.mode or 0
        if mode & CAMG_SUPERHIRES:
            name = "superhires"
        elif mode & CAMG_HIRES:
            name = "hires"
        else:
            name = "lores"
        if mode & CAMG_LACE:
            name += " interlaced"
        return name

    def colours_description(self) -> str:
        """The kind and number of colours ("32 colours", "HAM8", "24-bit")."""
        planes = self.header.planes
        if planes >= 24:
            return f"{planes}-bit"
        if self.ham:
            return f"HAM{planes}"
        if self.extra_halfbrite:
            return "Extra Half-Brite (64 colours)"
        count = 1 << planes
        return f"{count} colour" if count == 1 else f"{count} colours"

    def describe(self) -> str:
        """A one-line description: size, colours and display mode."""
        return (
            f"{self.width} × {self.height}, {self.colours_description()}, {self.resolution_name()}"
        )


def is_ilbm(data: bytes) -> bool:
    """Whether the data starts as an ILBM picture (the first 12 bytes are enough)."""
    return len(data) >= 12 and data[:4] == b"FORM" and data[8:12] == b"ILBM"


def decode(data: bytes) -> Picture:
    """Decodes an ILBM picture.

    Raises:
        IFFError: If the data is not an IFF file.
        ILBMError: If it is not an ILBM picture, or one this decoder cannot decode.
    """
    form = read_form(data)
    if form.type != "ILBM":
        raise ILBMError(f"Not an ILBM picture (an IFF {form.type.strip()} file)")
    return _decode_form(form)


def _decode_form(form: Form) -> Picture:
    bmhd = form.find("BMHD")
    if bmhd is None:
        raise ILBMError("The picture has no BMHD chunk")
    header = BitmapHeader.read(bmhd.data)
    if header.width == 0 or header.height == 0:
        raise ILBMError("The picture has no size")
    planes = header.planes
    if not (1 <= planes <= 8 or planes in (24, 32)):
        raise ILBMError(f"{planes} bitplanes are not supported")
    if header.compression not in (COMPRESSION_NONE, COMPRESSION_BYTERUN1):
        raise ILBMError(f"Compression {header.compression} is not supported")

    cmap = form.find("CMAP")
    palette = _read_palette(cmap.data) if cmap is not None else []
    camg = form.find("CAMG")
    mode = _read_mode(camg.data) if camg is not None and len(camg.data) >= 4 else None

    ham = False
    extra_halfbrite = False
    if planes <= 8:
        if mode is not None:
            ham = bool(mode & CAMG_HAM) and planes in (5, 6, 7, 8)
            extra_halfbrite = bool(mode & CAMG_EXTRA_HALFBRITE) and planes == 6 and not ham
        elif planes == 6:
            # Without a CAMG, a 6-plane picture is HAM6 if it has a 16-colour palette, as the
            # programs that left the CAMG out wrote them, and Extra Half-Brite otherwise.
            ham = len(palette) <= 16
            extra_halfbrite = not ham

    body = form.find("BODY")
    if body is None:
        raise ILBMError("The picture has no BODY chunk")

    row_bytes = ((header.width + 15) // 16) * 2
    body_planes = planes + (1 if header.masking == MASKING_HAS_MASK else 0)
    size = row_bytes * body_planes * header.height
    if header.compression == COMPRESSION_BYTERUN1:
        bitmap = _unpack_byterun1(body.data, size)
    else:
        bitmap = bytes(body.data[:size]).ljust(size, b"\0")

    width, height = header.width, header.height
    indices: bytes | None = None
    mask: bytes | None = None
    if planes <= 8:
        indices, mask = _read_indices(bitmap, width, height, row_bytes, planes, body_planes)
        if ham:
            pixels = _ham_pixels(indices, mask, width, height, planes, palette)
        else:
            colours, alphas = _colour_table(_base_colours(palette, planes), header, extra_halfbrite)
            pixels = _render_palette(indices, mask, colours, alphas)
    else:
        pixels = _direct_pixels(bitmap, width, height, row_bytes, planes, body_planes)

    texts = []
    for chunk in form.chunks:
        if chunk.id in TEXT_CHUNKS:
            text = chunk.data.split(b"\0", 1)[0].decode("ISO-8859-1").strip()
            if text:
                texts.append((TEXT_CHUNKS[chunk.id], text))

    return Picture(
        width=width,
        height=height,
        pixels=pixels,
        header=header,
        palette=palette,
        mode=mode,
        ham=ham,
        extra_halfbrite=extra_halfbrite,
        pixel_aspect=_pixel_aspect(header, mode),
        chunk_ids=[chunk.id for chunk in form.chunks],
        texts=texts,
        cycle_ranges=read_cycle_ranges(form),
        indices=indices if planes <= 8 and not ham else None,
        mask=mask if planes <= 8 and not ham else None,
    )


def _read_palette(data: bytes) -> list[tuple[int, int, int]]:
    count = min(len(data) // 3, 256)
    values = data[: count * 3]
    # Programs for the original chipset wrote 4-bit colours shifted up (0xF0 for 15); scaled to
    # the full range as the Amiga shows them (0xFF), when no colour uses the low bits.
    if any(values) and not any(value & 0x0F for value in values):
        values = bytes(value | (value >> 4) for value in values)
    return [(values[i], values[i + 1], values[i + 2]) for i in range(0, count * 3, 3)]


def _read_mode(data: bytes) -> int:
    (mode,) = struct.unpack(">I", data[:4])
    # Some programs wrote garbage in the monitor part; only a real mode ID has the extended mode
    # bit (as WinUAE's clipboard code reads it).
    if mode & _CAMG_MONITOR_MASK and not mode & _CAMG_EXTENDED_MODE:
        mode &= 0xFFFF
    return mode


def _unpack_byterun1(data: bytes, size: int) -> bytes:
    """Unpacks ByteRun1 (PackBits) data to size bytes; missing data is zeros, extra ignored."""
    out = bytearray()
    position = 0
    length = len(data)
    while len(out) < size and position < length:
        n = data[position]
        position += 1
        if n < 128:
            out += data[position : position + n + 1]
            position += n + 1
        elif n > 128:
            if position < length:
                out += bytes((data[position],)) * (257 - n)
            position += 1
        # 128 is a no-op.
    if len(out) < size:
        out += bytes(size - len(out))
    return bytes(out[:size])


def _spread_table(bit: int) -> list[bytes]:
    """For each byte value, its 8 bits as 8 bytes (the first bit first), each 0 or 1 << bit."""
    table = []
    for value in range(256):
        table.append(bytes(((value >> (7 - i)) & 1) << bit for i in range(8)))
    return table


_SPREAD = [_spread_table(bit) for bit in range(8)]


def _plane_row_value(plane: bytes, bit: int) -> int:
    """A row of a bitplane as an integer whose bytes (big-endian) are the pixels' bits, each 0 or
    1 << bit. Rows of different bits add up to the pixels' values without carries."""
    table = _SPREAD[bit]
    return int.from_bytes(b"".join([table[value] for value in plane]), "big")


def _combine_planes(
    bitmap: bytes, row_offset: int, row_bytes: int, first_plane: int, count: int
) -> int:
    value = 0
    for bit in range(count):
        start = row_offset + (first_plane + bit) * row_bytes
        value += _plane_row_value(bitmap[start : start + row_bytes], bit)
    return value


def _read_indices(
    bitmap: bytes, width: int, height: int, row_bytes: int, planes: int, body_planes: int
) -> tuple[bytes, bytes | None]:
    """The pixels' palette indices (a byte each), and the mask plane's bits (0 or 1) if the body
    has one."""
    indices = bytearray()
    mask = bytearray() if body_planes > planes else None
    row_pixels = row_bytes * 8
    for y in range(height):
        row_offset = y * row_bytes * body_planes
        value = _combine_planes(bitmap, row_offset, row_bytes, 0, planes)
        indices += value.to_bytes(row_pixels, "big")[:width]
        if mask is not None:
            value = _combine_planes(bitmap, row_offset, row_bytes, planes, 1)
            mask += value.to_bytes(row_pixels, "big")[:width]
    return bytes(indices), bytes(mask) if mask is not None else None


def _interleave(b: bytes, g: bytes, r: bytes, a: bytes) -> bytes:
    out = bytearray(len(b) * 4)
    out[0::4] = b
    out[1::4] = g
    out[2::4] = r
    out[3::4] = a
    return bytes(out)


def _apply_mask(pixels: bytearray | bytes, mask: bytes) -> bytes:
    """Clears the pixels whose mask bit is 0 (transparent, premultiplied: all zero)."""
    alpha = mask.translate(bytes([0] + [255] * 255))
    keep = _interleave(alpha, alpha, alpha, alpha)
    return (int.from_bytes(pixels, "big") & int.from_bytes(keep, "big")).to_bytes(
        len(pixels), "big"
    )


def _base_colours(palette: list[Colour], planes: int) -> list[Colour]:
    """The palette, or with none, shades of grey from black to white for the number of planes."""
    if palette:
        return list(palette[:256])
    count = 1 << min(planes, 8)
    return [(v, v, v) for v in (i * 255 // max(count - 1, 1) for i in range(count))]


def _colour_table(
    palette: list[Colour], header: BitmapHeader, extra_halfbrite: bool
) -> tuple[list[Colour], list[int]]:
    """The 256 colours and alphas that the palette indices are drawn with: the palette (with
    Extra Half-Brite's darker half added), black for missing entries, and the transparent colour
    transparent."""
    colours = list(palette[:256])
    if extra_halfbrite:
        base = (colours + [(0, 0, 0)] * 32)[:32]
        colours = base + [(r >> 1, g >> 1, b >> 1) for r, g, b in base]
    colours += [(0, 0, 0)] * (256 - len(colours))
    alphas = [255] * 256
    if header.masking == MASKING_TRANSPARENT_COLOUR and header.transparent_colour < 256:
        colours[header.transparent_colour] = (0, 0, 0)
        alphas[header.transparent_colour] = 0
    return colours, alphas


def _render_palette(
    indices: bytes, mask: bytes | None, colours: list[Colour], alphas: list[int]
) -> bytes:
    """The pixels of the palette indices in the colours (256 of each), premultiplied BGRA."""
    pixels = _interleave(
        indices.translate(bytes(c[2] for c in colours)),
        indices.translate(bytes(c[1] for c in colours)),
        indices.translate(bytes(c[0] for c in colours)),
        indices.translate(bytes(alphas)),
    )
    if mask is not None:
        pixels = _apply_mask(pixels, mask)
    return pixels


def _ham_pixels(
    indices: bytes,
    mask: bytes | None,
    width: int,
    height: int,
    planes: int,
    palette: list[tuple[int, int, int]],
) -> bytes:
    """Hold-And-Modify: the top two bits of each pixel say whether it is a palette colour (0) or
    the pixel to its left with its blue (1), red (2) or green (3) changed to the low bits."""
    data_bits = planes - 2
    data_mask = (1 << data_bits) - 1
    colours = (list(palette) + [(0, 0, 0)] * 64)[: 1 << data_bits]
    out = bytearray(width * height * 4)
    position = 0
    for y in range(height):
        # Each row starts from the background colour (colour 0).
        r, g, b = colours[0]
        for index in indices[y * width : (y + 1) * width]:
            control = index >> data_bits
            value = index & data_mask
            if control == 0:
                r, g, b = colours[value]
            elif data_bits == 4:
                # HAM6: a 4-bit component, scaled to 8 bits.
                value |= value << 4
                if control == 1:
                    b = value
                elif control == 2:
                    r = value
                else:
                    g = value
            else:
                # HAM8 (and HAM5, HAM7): the top bits of the component, the low ones kept.
                shift = 8 - data_bits
                low = (1 << shift) - 1
                if control == 1:
                    b = (value << shift) | (b & low)
                elif control == 2:
                    r = (value << shift) | (r & low)
                else:
                    g = (value << shift) | (g & low)
            out[position] = b
            out[position + 1] = g
            out[position + 2] = r
            out[position + 3] = 255
            position += 4
    if mask is not None:
        return _apply_mask(out, mask)
    return bytes(out)


def _direct_pixels(
    bitmap: bytes, width: int, height: int, row_bytes: int, planes: int, body_planes: int
) -> bytes:
    """24-bit (and 32-bit) pictures: 8 planes each of red, green, blue (and alpha), lowest bit
    first."""
    components: list[bytearray] = [bytearray() for _ in range(planes // 8)]
    row_pixels = row_bytes * 8
    for y in range(height):
        row_offset = y * row_bytes * body_planes
        for i, component in enumerate(components):
            value = _combine_planes(bitmap, row_offset, row_bytes, i * 8, 8)
            component += value.to_bytes(row_pixels, "big")[:width]
    r, g, b = (bytes(component) for component in components[:3])
    if len(components) == 4:
        # The alpha planes give straight alpha; premultiplied here, as fsapp's images take it.
        a = bytes(components[3])
        r, g, b = (_premultiply(channel, a) for channel in (r, g, b))
    else:
        a = b"\xff" * (width * height)
    return _interleave(b, g, r, a)


def _premultiply(channel: bytes, alpha: bytes) -> bytes:
    return bytes((c * a + 127) // 255 for c, a in zip(channel, alpha, strict=True))


def _pixel_aspect(header: BitmapHeader, mode: int | None) -> tuple[int, int]:
    """How many times each pixel is drawn across and down to give it the Amiga's shape, from the
    display mode, or from the header's aspect when there is no mode."""
    if mode is not None:
        # Widths in superhires pixels and heights in interlaced lines: lores 4, hires 2,
        # superhires 1 wide; 2 lines high, 1 interlaced. A lores pixel is close to square.
        across = 1 if mode & CAMG_SUPERHIRES else 2 if mode & CAMG_HIRES else 4
        down = 2 if mode & CAMG_LACE else 4
        divisor = gcd(across, down)
        return across // divisor, down // divisor
    if header.x_aspect and header.y_aspect:
        ratio = header.x_aspect / header.y_aspect
        if ratio < 0.7:
            return (1, 2)
        if ratio > 1.4:
            return (2, 1)
        return (1, 1)
    # No mode and no aspect: guess from the size (a wide, low picture is hires).
    if header.width >= 640 and header.height <= 300:
        return (1, 2)
    return (1, 1)
