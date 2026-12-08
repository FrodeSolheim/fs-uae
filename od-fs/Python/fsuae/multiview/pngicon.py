"""PNG icons (AmigaOS 4, AROS and MorphOS): one PNG image, or two one after the other (the normal
and the selected image), with the icon's fields as tags in the first image's icOn chunk. The images
are left encoded, for the UI to decode."""

import zlib
from dataclasses import dataclass, field

from .iconmodel import Icon, IconImage, IconType, ImageSet, Palette, fits, icon_type
from .pixels import darkened

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# The icOn chunk's tags that are read, as AROS's icon.library names them (ICONX and so on).
_ICONX = 0x80001001
_ICONY = 0x80001002
_STACKSIZE = 0x80001009
_DEFAULTTOOL = 0x8000100A
_TOOLTYPE = 0x8000100B
_TYPE = 0x8000100F
# The tags whose value is a NUL-terminated string (the tool window, the default tool and a tool
# type); the other known tags' is a ULONG.
_STRING_TAGS = {0x80001008, _DEFAULTTOOL, _TOOLTYPE}
_TAGS = {*range(0x80001001, 0x80001013), 0x80001107}


class PngSet(ImageSet):
    """A PNG icon's images, encoded: the normal image's PNG data and the selected image's, if the
    icon has one. AmigaOS 4 draws a selected image for an icon with one image (darkened)."""

    format = "PNG"
    label = "PNG"
    aspect = (1, 1)
    uses_palette = False

    def __init__(self, size: tuple[int, int], normal: bytes, selected: bytes | None) -> None:
        self.width, self.height = size
        self.normal_data = normal
        self.selected_data = selected
        self.stores_selected = selected is not None
        if selected is None:
            self.drawn_selected = "as AmigaOS 4 draws it"

    def normal(self, palette: Palette) -> IconImage:
        return IconImage(self.width, self.height, b"", self.normal_data)

    def selected(self, palette: Palette) -> IconImage:
        if self.selected_data is None:
            return IconImage(self.width, self.height, b"", self.normal_data, darkened)
        return IconImage(self.width, self.height, b"", self.selected_data)

    def details(self) -> list[str]:
        return []


def is_png_icon(data: bytes, name: str) -> bool:
    """Whether the data (a file's contents, or enough of its start) is a PNG icon: a PNG image with
    an icOn chunk, or a PNG image in a file named .info."""
    if not data.startswith(PNG_SIGNATURE):
        return False
    return name.lower().endswith(".info") or _chunks(data, 0).icon_chunk is not None


def read(data: bytes) -> Icon:
    """A PNG icon: the icon's fields from the first PNG image's icOn chunk, and its PNG images,
    the second one (after the first's IEND chunk) the selected image."""
    first = _chunks(data, 0)
    icon = Icon(IconType.UNKNOWN)
    problems = icon.problems
    problems.extend(_problems(first, "The PNG image"))
    if first.icon_chunk is not None:
        problem = _read_tags(first.icon_chunk, icon)
        if problem:
            problems.append(f"Stopped reading the icon fields: {problem}")
    elif "icOn" not in first.bad_crcs:
        icon.notes.append("No icon fields (the PNG image has no icOn chunk)")
    selected = None
    rest = len(data) - first.end
    # As AROS, a few bytes after the image are not taken for a second one.
    if rest > len(PNG_SIGNATURE):
        if data.startswith(PNG_SIGNATURE, first.end):
            second = _chunks(data, first.end)
            problems.extend(_problems(second, "The selected PNG image"))
            selected = data[first.end : second.end]
        else:
            problems.append(f"{rest} bytes after the image are not a PNG image")
    if first.size is None:
        problems.append("Could not read the PNG image (no IHDR chunk)")
    elif not fits(*first.size):
        problems.append(
            f"Could not read the PNG image (too large to show: {first.size[0]} × {first.size[1]})"
        )
    else:
        icon.image_sets.append(PngSet(first.size, data[: first.end], selected))
    return icon


@dataclass
class _Chunks:
    """What a walk over a PNG image's chunks found."""

    # Where the image ends in the data: after its IEND chunk, or at the end of the data when the
    # image is cut short.
    end: int = 0
    cut: bool = False
    size: tuple[int, int] | None = None
    icon_chunk: bytes | None = None
    bad_crcs: list[str] = field(default_factory=list)


def _chunks(data: bytes, start: int) -> _Chunks:
    """The chunks of the PNG image at start (its signature), up to its IEND chunk."""
    found = _Chunks()
    offset = start + len(PNG_SIGNATURE)
    while True:
        length = int.from_bytes(data[offset : offset + 4])
        end = offset + 12 + length
        if end > len(data):
            found.end, found.cut = len(data), True
            return found
        kind = data[offset + 4 : offset + 8]
        body = data[offset + 8 : end - 4]
        good = zlib.crc32(kind + body) == int.from_bytes(data[end - 4 : end])
        if not good:
            found.bad_crcs.append(kind.decode("latin-1"))
        if kind == b"IHDR" and length >= 8 and found.size is None:
            found.size = (int.from_bytes(body[:4]), int.from_bytes(body[4:8]))
        elif kind == b"icOn" and good and found.icon_chunk is None:
            found.icon_chunk = body
        elif kind == b"IEND":
            found.end = end
            return found
        offset = end


def _problems(found: _Chunks, what: str) -> list[str]:
    problems = [f"{what}'s {kind} chunk has a bad CRC" for kind in found.bad_crcs]
    if found.cut:
        problems.append(f"{what} is cut short")
    return problems


def _read_tags(body: bytes, icon: Icon) -> str | None:
    """Reads the icOn chunk's tags into the icon; what stopped the reading, if anything."""
    x = y = None
    offset = 0
    while offset < len(body):
        if offset + 4 > len(body):
            return "a tag is cut short"
        tag = int.from_bytes(body[offset : offset + 4])
        offset += 4
        if tag in _STRING_TAGS:
            end = body.find(b"\0", offset)
            if end < 0:
                return f"the string of tag 0x{tag:08X} has no end"
            text = body[offset:end].decode("iso-8859-1")
            offset = end + 1
            if tag == _DEFAULTTOOL:
                icon.default_tool = text
            elif tag == _TOOLTYPE:
                icon.tool_types.append(text)
        elif tag in _TAGS:
            if offset + 4 > len(body):
                return f"the value of tag 0x{tag:08X} is cut short"
            value = int.from_bytes(body[offset : offset + 4])
            offset += 4
            if tag == _TYPE:
                icon.type = icon_type(value)
            elif tag == _ICONX:
                x = value
            elif tag == _ICONY:
                y = value
            elif tag == _STACKSIZE:
                icon.stack_size = value
            if x is not None and y is not None:
                icon.position = (x, y)
        else:
            return f"unknown tag 0x{tag:08X}"
    return None
