"""NewIcons: colour images kept in an icon's tool types, after a line with a space and a marker
line, as IM1= lines (the normal image) and IM2= lines (the selected one).

Each image starts with a 5-character header: B when colour 0 is transparent (C when not), the
width and the height plus 0x21, and the number of colours in two 6-bit digits plus 0x21. Then come
7-bit characters (0x20-0x6F for 0x00-0x4F, 0xA1-0xD0 for 0x50-0x7F, and 0xD1-0xFF for 1 to 47 groups
of seven 0 bits), whose bits are a stream of their own on each line: what is left at the end of a
line is dropped. The palette comes first, 8 bits a component; the pixels start on the next line,
row by row, each with as many bits as the colours need.

Nothing here raises for damaged data: what could not be read is a problem, a sentence each.
NewIconsSet is the icon model's image set of them.
"""

from dataclasses import dataclass, field

from .iconmodel import IconImage, ImageSet, Palette
from .pixels import Colour, darkened, indexed_pixels

MARKER = "*** DON'T EDIT THE FOLLOWING LINES!! ***"

MAX_COLOURS = 256


class NewIconsError(ValueError):
    """An image's header cannot be read."""


@dataclass(frozen=True)
class NewIconsImage:
    width: int
    height: int
    # Whether colour 0 is transparent.
    transparent: bool
    colours: tuple[Colour, ...]
    # A byte per pixel, rows from the top.
    indices: bytes

    def draw(self) -> IconImage:
        """The image in its colours, colours past the palette black."""
        transparent = 0 if self.transparent else None
        pixels = indexed_pixels(self.indices, self.colours, transparent)
        return IconImage(self.width, self.height, pixels)


@dataclass
class NewIcons:
    """What an icon's tool types hold of NewIcons."""

    # The tool types without NewIcons' lines.
    tool_types: list[str]
    # Where NewIcons' lines were in the tool types, and how many there were.
    folded: tuple[int, int]
    normal: NewIconsImage | None = None
    selected: NewIconsImage | None = None
    # Whether the icon stores a selected image (IM2= lines).
    stores_selected: bool = False
    problems: list[str] = field(default_factory=list)


class NewIconsSet(ImageSet):
    """NewIcons' images, with their own colours, made for square pixels. Without a stored selected
    image, Workbench 3.9 draws the normal image darkened."""

    format = "NewIcons"
    label = "NewIcons"
    aspect = (1, 1)
    uses_palette = False

    def __init__(self, normal: NewIconsImage, found: NewIcons) -> None:
        self.normal_image = normal
        self.selected_image = found.selected
        self.width = normal.width
        self.height = normal.height
        self.stores_selected = found.stores_selected
        self.selected_damaged = found.stores_selected and found.selected is None
        if not found.stores_selected:
            self.drawn_selected = "as Workbench 3.9 draws it"

    def normal(self, palette: Palette) -> IconImage:
        return self.normal_image.draw()

    def selected(self, palette: Palette) -> IconImage | None:
        if self.selected_image is not None:
            return self.selected_image.draw()
        if self.drawn_selected is None:
            return None
        normal = self.normal_image.draw()
        return IconImage(normal.width, normal.height, darkened(normal.pixels))

    def details(self) -> list[str]:
        count = len(self.normal_image.colours)
        return ["1 colour" if count == 1 else f"{count} colours"]


def _is_newicons_line(text: str) -> bool:
    return text == MARKER or text.startswith(("IM1=", "IM2="))


def read(tool_types: list[str]) -> NewIcons | None:
    """NewIcons' images from the tool types, and the tool types without their lines; None when
    there are none."""
    start = next((i for i, text in enumerate(tool_types) if _is_newicons_line(text)), None)
    if start is None:
        return None
    end = start
    while end < len(tool_types) and _is_newicons_line(tool_types[end]):
        end += 1
    if start > 0 and not tool_types[start - 1].strip():
        start -= 1
    lines = tool_types[start:end]
    found = NewIcons(tool_types[:start] + tool_types[end:], (start, end - start))
    normal = [text[4:] for text in lines if text.startswith("IM1=")]
    selected = [text[4:] for text in lines if text.startswith("IM2=")]
    if not normal:
        found.problems.append("Could not read the NewIcons image (no IM1= lines)")
        return found
    found.normal = _decode(normal, "image", found.problems)
    if found.normal is None:
        return found
    if selected:
        found.stores_selected = True
        found.selected = _decode(selected, "selected image", found.problems)
    return found


def _decode(lines: list[str], what: str, problems: list[str]) -> NewIconsImage | None:
    try:
        image, damage = decode(lines)
    except NewIconsError as e:
        problems.append(f"Could not read the NewIcons {what} ({e})")
        return None
    if damage:
        problems.append(f"The NewIcons {what} is damaged ({', '.join(damage)})")
    return image


def _header(line: str) -> tuple[bool, int, int, int]:
    """Transparency, width, height and colours."""
    if len(line) < 5:
        raise NewIconsError("its header is cut short")
    if line[0] not in "BC":
        raise NewIconsError(f"its header starts with {line[0]!r}")
    values = [ord(c) - 0x21 for c in line[1:5]]
    width, height = values[0], values[1]
    colours = (values[2] << 6) + values[3]
    if width < 1 or height < 1 or not 1 <= colours <= MAX_COLOURS or min(values) < 0:
        raise NewIconsError(f"its header gives {width} × {height} in {colours} colours")
    return line[0] == "B", width, height, colours


def decode(lines: list[str]) -> tuple[NewIconsImage, list[str]]:
    """An image from its lines (without IM1= or IM2=), and what was wrong with them: missing
    colours are black and missing pixels colour 0.

    Raises:
        NewIconsError: If the header cannot be read.
    """
    transparent, width, height, count = _header(lines[0] if lines else "")
    bits = max(1, (count - 1).bit_length())
    palette = bytearray()
    indices = bytearray()
    outside = 0
    for number, line in enumerate(lines):
        if len(indices) == width * height:
            break
        if len(palette) < count * 3:
            out, target, size = palette, count * 3, 8
        else:
            out, target, size = indices, width * height, bits
        mask = (1 << size) - 1
        buffer = length = 0
        for character in map(ord, line[5:] if number == 0 else line):
            if 0x20 <= character <= 0x6F:
                buffer, length = (buffer << 7) | (character - 0x20), length + 7
            elif 0xA1 <= character <= 0xD0:
                buffer, length = (buffer << 7) | (character - 0x51), length + 7
            elif character >= 0xD1:
                zeros = 7 * (character - 0xD0)
                buffer, length = buffer << zeros, length + zeros
            else:
                outside += 1
                continue
            while length >= size and len(out) < target:
                length -= size
                out.append((buffer >> length) & mask)
            if len(out) == target:
                break
            buffer &= (1 << length) - 1
    damage = []
    if outside:
        damage.append(f"{outside} characters outside the encoding")
    if len(palette) < count * 3:
        damage.append(f"{len(palette) // 3} of {count} colours")
    if len(indices) < width * height:
        damage.append(f"{len(indices)} of {width * height} pixels")
    elif max(indices) >= count:
        damage.append("pixels with colours past the palette")
    colours = tuple(
        (palette[i], palette[i + 1], palette[i + 2]) for i in range(0, len(palette) - 2, 3)
    )
    pixels = bytes(indices.ljust(width * height, b"\0"))
    return NewIconsImage(width, height, transparent, colours, pixels), damage
