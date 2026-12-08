"""The icon model's description of an icon (fsuae.multiview.icon reads one): its type, texts and
image sets, the Workbench palettes planar images are drawn with, and how large an image may be."""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import IntEnum

from .pixels import Colour

# Larger images are not drawn (an icon of a few hundred kilobytes could otherwise be millions of
# pixels to decode), nor images wider or taller than fsapp's images can be.
MAX_IMAGE_PIXELS = 1024 * 1024
MAX_IMAGE_SIDE = 16384


def fits(width: int, height: int) -> bool:
    """Whether an image of the size is small enough to draw."""
    return width * height <= MAX_IMAGE_PIXELS and max(width, height) <= MAX_IMAGE_SIDE


class IconError(ValueError):
    """The data is not an icon."""


class IconType(IntEnum):
    """The DiskObject's do_Type (a PNG icon's TYPE tag): what the icon stands for."""

    UNKNOWN = 0
    DISK = 1
    DRAWER = 2
    TOOL = 3
    PROJECT = 4
    GARBAGE = 5
    DEVICE = 6
    KICK = 7
    APP_ICON = 8

    @property
    def text(self) -> str:
        return self.name.lower().replace("_", " ")


def icon_type(value: int) -> "IconType | int":
    """The type with the value, or the value if it is not a known type (a damaged icon's)."""
    return IconType(value) if value in IconType._value2member_map_ else value


@dataclass(frozen=True)
class Palette:
    """A Workbench screen's colours, which planar images are drawn with; colour 0 is the
    background of Workbench's windows."""

    name: str
    colours: tuple[Colour, ...]

    @property
    def background(self) -> Colour:
        return self.colours[0]


# As devs/system-configuration on the Workbench disks stores them.
WORKBENCH_1_3 = Palette(
    "Workbench 1.3",
    ((0x00, 0x55, 0xAA), (0xFF, 0xFF, 0xFF), (0x00, 0x00, 0x22), (0xFF, 0x88, 0x00)),
)
WORKBENCH_2_0 = Palette(
    "Workbench 2.0",
    ((0xAA, 0xAA, 0xAA), (0x00, 0x00, 0x00), (0xFF, 0xFF, 0xFF), (0x66, 0x88, 0xBB)),
)
# As MUI's Palette.ilbm for the MagicWB look has them.
MAGIC_WB = Palette(
    "MagicWB",
    (
        (0x95, 0x95, 0x95),
        (0x00, 0x00, 0x00),
        (0xFF, 0xFF, 0xFF),
        (0x3B, 0x67, 0xA2),
        (0x7B, 0x7B, 0x7B),
        (0xAF, 0xAF, 0xAF),
        (0xAA, 0x90, 0x7C),
        (0xFF, 0xA9, 0x97),
    ),
)
PALETTES = (WORKBENCH_1_3, WORKBENCH_2_0, MAGIC_WB)


@dataclass(frozen=True)
class IconImage:
    """An image of an icon, drawn: premultiplied BGRA pixels (rows of width * 4 bytes from the
    top), as fsapp's images take them. Or, with encoded, a PNG icon's image as its PNG data (and no
    pixels), for the UI to decode, then to change its decoded pixels with effect, if given."""

    width: int
    height: int
    pixels: bytes
    encoded: bytes | None = None
    effect: Callable[[bytes], bytes] | None = None


class ImageSet(ABC):
    """One format's images of an icon: the normal image and the selected one. Images without a
    palette of their own (planar ones) are drawn with the palette given."""

    format: str
    # The format's name as a heading, as the grid of image sets labels its row.
    label: str
    width: int
    height: int
    # The pixel's shape the images were made for: (width, height).
    aspect: tuple[int, int]
    # Whether the images are drawn with the palette given (else they have their own colours),
    # and the palette to show them with first.
    uses_palette: bool
    default_palette: Palette | None = None
    # Whether the icon stores a selected image (selected_damaged: one that could not be read).
    stores_selected: bool = False
    selected_damaged: bool = False
    # How the selected image is made when the icon stores none ("as Workbench draws it"), or
    # None when it is stored or there is none.
    drawn_selected: str | None = None

    @abstractmethod
    def normal(self, palette: Palette) -> IconImage: ...

    @abstractmethod
    def selected(self, palette: Palette) -> IconImage | None:
        """The selected image, or None if the icon has none."""

    @abstractmethod
    def details(self) -> list[str]:
        """What to say about the images besides their format, size and selected image."""

    def selected_note(self, undrawable: bool = False) -> str | None:
        """What to say about the selected image, None for a stored one that could be read and
        drawn; undrawable when the UI could not draw (or decode) it."""
        if undrawable or self.selected_damaged:
            return "selected image damaged"
        if self.drawn_selected is not None:
            return f"selected image drawn {self.drawn_selected}"
        if self.stores_selected:
            return None
        return "no selected image"

    def describe(self, selected_undrawable: bool = False) -> str:
        """The format, size and details, and how the selected image comes about."""
        selected = self.selected_note(selected_undrawable) or "with a selected image"
        return ", ".join([self.format, f"{self.width} × {self.height}", *self.details(), selected])


@dataclass
class Icon:
    """What an icon holds, as far as it could be read."""

    type: IconType | int
    default_tool: str | None = None
    tool_types: list[str] = field(default_factory=list)
    # Where NewIcons' lines were in the tool types and how many there were; they are left out of
    # tool_types.
    folded_tool_types: tuple[int, int] | None = None
    # In the order Workbench prefers them.
    image_sets: list[ImageSet] = field(default_factory=list)
    # What could not be read, a sentence each.
    problems: list[str] = field(default_factory=list)
    # What else to say about the icon, a sentence each.
    notes: list[str] = field(default_factory=list)
    # Where the icon is in its drawer, and its tool's stack size (read from PNG icons).
    position: tuple[int, int] | None = None
    stack_size: int | None = None

    @property
    def type_name(self) -> str:
        if isinstance(self.type, IconType):
            return self.type.text
        return f"unknown ({self.type})"

    @property
    def default_palette(self) -> Palette:
        """The palette the images that take one are shown with first: their image set's choice, or
        Workbench 2.0's."""
        for image_set in self.image_sets:
            if image_set.default_palette is not None:
                return image_set.default_palette
        return WORKBENCH_2_0
