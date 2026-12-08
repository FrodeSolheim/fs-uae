"""A DiskObject's own images (planar: bitplanes without a palette), drawn with a Workbench palette,
and the selected image Workbench draws for an icon that stores none, by the gadget's highlight
flags."""

from dataclasses import dataclass
from enum import IntEnum

from .iconmodel import MAGIC_WB, WORKBENCH_2_0, IconImage, ImageSet, Palette, fits
from .pixels import indexed_pixels, plane_row_value

# The size of an Image structure before its bitplanes.
IMAGE_HEADER_SIZE = 20


class Highlight(IntEnum):
    """The gadget's highlight flags (Gadget.Flags & 3): how Workbench shows the icon selected."""

    COMPLEMENT = 0
    BACKFILL = 1
    IMAGE = 2
    NONE = 3


@dataclass(frozen=True)
class PlanarImage:
    """An Image of the DiskObject: its pixels as palette indices, a byte each."""

    width: int
    height: int
    depth: int
    indices: bytes

    def draw(self, palette: Palette) -> IconImage:
        """The image as a screen with the palette's colours shows it: planes past the screen's
        depth are not drawn."""
        mask = len(palette.colours) - 1
        colours = [palette.colours[i & mask] for i in range(256)]
        return IconImage(self.width, self.height, indexed_pixels(self.indices, colours))


class PlanarSet(ImageSet):
    """The DiskObject's own images, drawn for a hires Workbench screen. Without a stored selected
    image, Workbench draws one by the gadget's highlight flags: complemented over the gadget box,
    or complemented with the background on the image's border filled back (backfill). A stored
    selected image that could not be read leaves none."""

    format = "planar"
    label = "Planar"
    aspect = (1, 2)
    uses_palette = True

    def __init__(
        self,
        normal: PlanarImage,
        selected: PlanarImage | None,
        highlight: Highlight = Highlight.NONE,
        gadget_size: tuple[int, int] = (0, 0),
        stores_selected: bool = False,
    ) -> None:
        self.normal_image = normal
        self.selected_image = selected
        self.width = normal.width
        self.height = normal.height
        self.depth = normal.depth
        self.default_palette = MAGIC_WB if normal.depth >= 3 else WORKBENCH_2_0
        self.highlight = highlight
        self.gadget_size = gadget_size
        self.stores_selected = stores_selected or selected is not None
        self.selected_damaged = self.stores_selected and selected is None
        if not self.stores_selected and highlight in (Highlight.COMPLEMENT, Highlight.BACKFILL):
            self.drawn_selected = "as Workbench draws it"

    def normal(self, palette: Palette) -> IconImage:
        return self.normal_image.draw(palette)

    def selected(self, palette: Palette) -> IconImage | None:
        if self.selected_image is not None:
            return self.selected_image.draw(palette)
        if self.drawn_selected is None:
            return None
        if self.highlight == Highlight.BACKFILL:
            return _backfilled(self.normal_image, palette).draw(palette)
        return _complemented(self.normal_image, self.gadget_size, palette).draw(palette)

    def details(self) -> list[str]:
        return ["1 plane" if self.depth == 1 else f"{self.depth} planes"]


def read_set(disk_object: bytes, blob: bytes, count: int, problems: list[str]) -> PlanarSet | None:
    """The images in the blob (count of them, each an Image structure and its bitplanes), with the
    gadget's highlight flags and box size from the DiskObject."""
    images: list[PlanarImage | None] = []
    offset = 0
    for what in ("image", "selected image")[:count]:
        try:
            images.append(_read_image(blob, offset))
        except Exception as e:
            problems.append(f"Could not read the {what} ({e})")
            images.append(None)
        offset += _image_size(blob, offset)
    if not images or images[0] is None:
        return None
    highlight = Highlight(int.from_bytes(disk_object[16:18]) & 3)
    gadget_size = (int.from_bytes(disk_object[12:14]), int.from_bytes(disk_object[14:16]))
    stores_selected = any(disk_object[26:30])
    selected = images[1] if len(images) > 1 else None
    return PlanarSet(images[0], selected, highlight, gadget_size, stores_selected)


def _image_size(blob: bytes, offset: int) -> int:
    """The size of the Image structure at offset with its bitplanes (0 if it is cut short)."""
    if offset + IMAGE_HEADER_SIZE > len(blob):
        return 0
    width, height, depth = (int.from_bytes(blob[offset + i : offset + i + 2]) for i in (4, 6, 8))
    return IMAGE_HEADER_SIZE + ((width + 15) // 16) * 2 * height * depth


def _read_image(blob: bytes, offset: int) -> PlanarImage:
    """The image at offset: its pixels from its bitplanes (each plane whole, the first plane the
    lowest bit, rows padded to 16 bits).

    Raises:
        ValueError: If the image cannot be read.
    """
    if offset + IMAGE_HEADER_SIZE > len(blob):
        raise ValueError("its header is cut short")
    width, height, depth = (int.from_bytes(blob[offset + i : offset + i + 2]) for i in (4, 6, 8))
    if not fits(width, height):
        raise ValueError(f"too large to show: {width} × {height}")
    row_bytes = ((width + 15) // 16) * 2
    plane_size = row_bytes * height
    start = offset + IMAGE_HEADER_SIZE
    value = 0
    for plane in range(depth):
        planes = blob[start + plane * plane_size : start + (plane + 1) * plane_size]
        value += plane_row_value(planes.ljust(plane_size, b"\0"), plane)
    padded = value.to_bytes(plane_size * 8)
    row_pixels = row_bytes * 8
    indices = b"".join(padded[y * row_pixels : y * row_pixels + width] for y in range(height))
    return PlanarImage(width, height, depth, indices)


def _complemented(
    image: PlanarImage, gadget_size: tuple[int, int], palette: Palette
) -> PlanarImage:
    """The image as Workbench complements it on a screen of the palette's depth: every plane
    inverted over the gadget box (usually a row taller than the image, whose background becomes
    the highest colour)."""
    mask = len(palette.colours) - 1
    width = max(image.width, gadget_size[0])
    height = max(image.height, gadget_size[1])
    if not fits(width, height):
        width, height = image.width, image.height
    table = bytes((i & mask) ^ mask for i in range(256))
    rows = [
        image.indices[y * image.width : (y + 1) * image.width]
        .translate(table)
        .ljust(width, bytes([mask]))
        for y in range(image.height)
    ]
    rows.extend(bytes([mask]) * width for _ in range(height - image.height))
    return PlanarImage(width, height, image.depth, b"".join(rows))


def _backfilled(image: PlanarImage, palette: Palette) -> PlanarImage:
    """The image complemented, then the complemented background connected to its border (the
    highest colour) filled back with colour 0, so that no ring of it is left around the image."""
    mask = len(palette.colours) - 1
    width, height = image.width, image.height
    pixels = bytearray(image.indices.translate(bytes((i & mask) ^ mask for i in range(256))))
    stack = [
        (x, y)
        for x in range(width)
        for y in range(height)
        if (x in (0, width - 1) or y in (0, height - 1)) and pixels[y * width + x] == mask
    ]
    while stack:
        x, y = stack.pop()
        if not (0 <= x < width and 0 <= y < height) or pixels[y * width + x] != mask:
            continue
        pixels[y * width + x] = 0
        stack.extend(((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))
    return PlanarImage(width, height, image.depth, bytes(pixels))
