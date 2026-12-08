"""GlowIcons: OS 3.5's FORM ICON after an icon's classic data, with a FACE chunk (the size and the
pixel shape), palette-mapped IMAG chunks and AmigaOS 4's true-colour ARGB chunks, the normal image
and the selected one of each. Read here, not with amitools' GlowIcons code."""

import functools
import math
import zlib
from dataclasses import dataclass

from .iconmodel import IconImage, ImageSet, Palette
from .pixels import Colour, darkened, indexed_pixels, interleave


class GlowIconsSet(ImageSet):
    """A GlowIcon's palette-mapped images (OS 3.5's IMAG chunks), with their own palettes and
    transparency, and the pixel shape the icon stores."""

    format = "GlowIcons"
    label = "GlowIcons"
    uses_palette = False

    def __init__(
        self,
        normal: IconImage,
        selected: IconImage | None,
        colours: str,
        stored_aspect: tuple[int, int],
        stores_selected: bool,
        drawn_selected: str | None = None,
    ) -> None:
        self.normal_image = normal
        self.selected_image = selected
        self.width = normal.width
        self.height = normal.height
        self.colours = colours
        self.stored_aspect = stored_aspect
        self.aspect = _drawn_aspect(stored_aspect)
        self.stores_selected = stores_selected
        self.selected_damaged = stores_selected and selected is None
        self.drawn_selected = drawn_selected

    def normal(self, palette: Palette) -> IconImage:
        return self.normal_image

    def selected(self, palette: Palette) -> IconImage | None:
        return self.selected_image

    def details(self) -> list[str]:
        if not all(self.stored_aspect):
            return [self.colours]
        return [self.colours, f"aspect {self.stored_aspect[0]}:{self.stored_aspect[1]}"]


class ArgbSet(GlowIconsSet):
    """A GlowIcon's true-colour images (AmigaOS 4's ARGB chunks), which Workbench 3.x does not
    draw."""

    format = "GlowIcons ARGB"
    label = "GlowIcons ARGB"


def read_sets(tail: bytes | None, problems: list[str]) -> list[ImageSet]:
    """The image sets of the FORM ICON after the classic data, if there is one: the palette-mapped
    images, then the true-colour ones. Other bytes after the classic data are not GlowIcons."""
    if tail is None or tail[:4] != b"FORM":
        return []
    if len(tail) < 12:
        problems.append("Could not read the GlowIcons (cut short)")
        return []
    if tail[8:12] != b"ICON":
        return []
    form_end = 8 + int.from_bytes(tail[4:8])
    cut = form_end > len(tail)
    end = min(form_end, len(tail))
    problems_before = len(problems)
    face: tuple[int, int, tuple[int, int]] | None = None
    imags: list[_Imag] = []
    argbs: list[bytes] = []
    # The IMAG and ARGB chunks read, whole or not.
    imag_chunks = argb_chunks = 0
    pos = 12
    while pos + 8 <= end:
        chunk_id = tail[pos : pos + 4]
        size = int.from_bytes(tail[pos + 4 : pos + 8])
        body = tail[pos + 8 : min(pos + 8 + size, end)]
        name = chunk_id.decode("latin-1")
        if pos + 8 + size > end and not cut:
            problems.append(f"Could not read the GlowIcons' {name} chunk (larger than the FORM)")
        elif chunk_id == b"FACE":
            if len(body) < 4:
                problems.append("Could not read the GlowIcons' FACE chunk (too short)")
            else:
                face = (body[0] + 1, body[1] + 1, (body[3] >> 4, body[3] & 15))
        elif chunk_id in (b"IMAG", b"ARGB") and face is None:
            problems.append("Could not read the GlowIcons (no FACE chunk before the images)")
            break
        elif chunk_id == b"IMAG" and face is not None and imag_chunks < 2:
            imag_chunks += 1
            first = imags[0].palette if imags else None
            what = "selected image" if imag_chunks == 2 else "image"
            try:
                imags.append(_imag(body, face[0] * face[1], first))
            except Exception as e:
                problems.append(f"Could not read the GlowIcons' {what} ({e})")
                if not imags:
                    break
        elif chunk_id == b"ARGB" and face is not None and argb_chunks < 2:
            argb_chunks += 1
            what = "ARGB selected image" if argb_chunks == 2 else "ARGB image"
            try:
                argbs.append(_argb(body, face[0] * face[1]))
            except Exception as e:
                problems.append(f"Could not read the GlowIcons' {what} ({e})")
        pos += 8 + size + (size & 1)
    if cut and len(problems) == problems_before:
        problems.append(f"The GlowIcons are cut short ({len(tail)} of {form_end} bytes)")
    if face is None:
        return []
    width, height, stored_aspect = face
    sets: list[ImageSet] = []
    if imags:
        sets.append(_imag_set(width, height, imags, imag_chunks > 1, stored_aspect))
    if argbs:
        sets.append(_argb_set(width, height, argbs, argb_chunks > 1, stored_aspect))
    return sets


def _imag_set(
    width: int,
    height: int,
    imags: list["_Imag"],
    stores_selected: bool,
    stored_aspect: tuple[int, int],
) -> GlowIconsSet:
    """The normal image and the selected one: stored (none if it could not be read), or drawn as
    icon.library draws it, the normal image darkened."""
    normal = _draw_imag(width, height, imags[0])
    colours = f"{imags[0].colours} colours"
    if stores_selected:
        selected = _draw_imag(width, height, imags[1]) if len(imags) > 1 else None
        return GlowIconsSet(normal, selected, colours, stored_aspect, True)
    selected = IconImage(width, height, darkened(normal.pixels))
    return GlowIconsSet(
        normal, selected, colours, stored_aspect, False, "as Workbench 3.9 draws it"
    )


def _argb_set(
    width: int,
    height: int,
    argbs: list[bytes],
    stores_selected: bool,
    stored_aspect: tuple[int, int],
) -> ArgbSet:
    """The normal image and the selected one: stored (none if it could not be read), or drawn as
    AmigaOS 4 draws it, the normal image darkened."""
    normal = _draw_argb(width, height, argbs[0])
    if stores_selected:
        selected = _draw_argb(width, height, argbs[1]) if len(argbs) > 1 else None
        return ArgbSet(normal, selected, "true colour", stored_aspect, True)
    selected = IconImage(width, height, darkened(normal.pixels))
    return ArgbSet(normal, selected, "true colour", stored_aspect, False, "as AmigaOS 4 draws it")


def _argb(body: bytes, pixels: int) -> bytes:
    """An ARGB chunk's pixels: after a 10-byte header (with the compressed size), a zlib stream of
    ARGB longs.

    Raises:
        ValueError: If they cannot be read whole.
    """
    if len(body) < 10:
        raise ValueError("its chunk is too short")
    size = int.from_bytes(body[4:8])
    data = zlib.decompressobj().decompress(body[10 : 10 + size], pixels * 4)
    if len(data) < pixels * 4:
        raise ValueError(f"{len(data) // 4} of {pixels} pixels")
    return data


def _draw_argb(width: int, height: int, argb: bytes) -> IconImage:
    """ARGB pixels as premultiplied BGRA."""
    alpha = argb[0::4]
    pixels = bytearray(interleave(argb[3::4], argb[2::4], argb[1::4], alpha))
    for i, a in enumerate(alpha):
        if a != 0xFF:
            table = _premultiply_table(a)
            offset = i * 4
            pixels[offset : offset + 3] = pixels[offset : offset + 3].translate(table)
    return IconImage(width, height, bytes(pixels))


@functools.cache
def _premultiply_table(alpha: int) -> bytes:
    return bytes((c * alpha + 127) // 255 for c in range(256))


@dataclass
class _Imag:
    """An IMAG chunk: the image's colour indices, its palette and its transparent colour (None:
    opaque)."""

    indices: bytes
    palette: list[Colour]
    transparent: int | None
    colours: int


def _draw_imag(width: int, height: int, imag: _Imag) -> IconImage:
    return IconImage(width, height, indexed_pixels(imag.indices, imag.palette, imag.transparent))


def _imag(body: bytes, pixels: int, first_palette: list[Colour] | None) -> _Imag:
    """An IMAG chunk's image and palette, raw or run-length encoded; an image without a palette
    takes the first image's.

    Raises:
        ValueError: If the image or its palette cannot be read whole.
    """
    if len(body) < 10:
        raise ValueError("its chunk is too short")
    transparent = body[0] if body[2] & 1 else None
    colours = body[1] + 1
    flags, image_format, palette_format, depth = body[2], body[3], body[4], body[5]
    image_size = int.from_bytes(body[6:8]) + 1
    palette_size = int.from_bytes(body[8:10]) + 1
    if not 1 <= depth <= 8:
        raise ValueError(f"a depth of {depth}")
    if image_format not in (0, 1) or palette_format not in (0, 1):
        raise ValueError(f"an unknown format, {image_format} and {palette_format}")
    data = body[10 : 10 + image_size]
    indices = _unpack(data, depth, pixels) if image_format == 1 else data[:pixels]
    if len(indices) < pixels:
        raise ValueError(f"{len(indices)} of {pixels} pixels")
    palette = first_palette
    if flags & 2:
        data = body[10 + image_size : 10 + image_size + palette_size]
        values = _unpack(data, 8, 3 * colours) if palette_format == 1 else data[: 3 * colours]
        if len(values) < 3 * colours:
            raise ValueError(f"its palette has {len(values) // 3} of {colours} colours")
        palette = [(values[i], values[i + 1], values[i + 2]) for i in range(0, len(values), 3)]
    if palette is None:
        raise ValueError("no palette")
    return _Imag(indices, palette, transparent, colours)


def _unpack(data: bytes, bits: int, count: int) -> bytes:
    """Up to count values of the run-length encoding: in one bit stream, 8-bit control bytes
    (0–127: n + 1 values follow, 129–255: the next value 257 − n times, 128: nothing) and values
    of `bits` bits."""
    values = bytearray()
    buffer = 0
    buffered = 0
    pos = 0

    def take(n: int) -> int | None:
        nonlocal buffer, buffered, pos
        while buffered < n:
            if pos >= len(data):
                return None
            buffer = (buffer << 8 | data[pos]) & 0xFFFF
            pos += 1
            buffered += 8
        buffered -= n
        return buffer >> buffered & ((1 << n) - 1)

    while len(values) < count:
        control = take(8)
        if control is None:
            break
        if control < 128:
            for _ in range(min(control + 1, count - len(values))):
                value = take(bits)
                if value is None:
                    break
                values.append(value)
        elif control > 128:
            value = take(bits)
            if value is None:
                break
            values.extend(bytes([value]) * min(257 - control, count - len(values)))
    return bytes(values)


def _drawn_aspect(stored: tuple[int, int]) -> tuple[int, int]:
    """The pixel shape a stored aspect (width, height; 0 for unknown) is drawn with: the nearest
    of whole numbers up to 4 (so that a damaged one cannot make the view huge), square when
    unknown."""
    if not all(stored):
        return (1, 1)
    ratio = math.log(stored[0] / stored[1])
    shapes = ((w, h) for w in range(1, 5) for h in range(1, 5))
    return min(shapes, key=lambda shape: (abs(math.log(shape[0] / shape[1]) - ratio), sum(shape)))
