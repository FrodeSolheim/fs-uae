# _fsapp_image.pyi
"""Typing stubs for the `_fsapp_image` C extension (fs/app/image.h): images, drawn in a
surface's buffer (pixels), within a clip rectangle (_fsapp_surface). Call them on the UI thread. An
image is freed with its capsule."""

from typing import Final

_Clip = tuple[int, int, int, int] | None

FILTER_NEAREST: Final[int]
FILTER_LINEAR: Final[int]

def load(path: str, /) -> object:
    """Loads the image file at the path.

    Raises:
        RuntimeError: If the image cannot be loaded.
    """

def load_data(data: bytes | bytearray | memoryview, /) -> object:
    """An image decoded from an image file's data in memory (PNG and the other formats SDL_image
    reads).

    Raises:
        RuntimeError: If the data cannot be decoded.
    """

def load_sized_svg(path: str, width: int, height: int, /) -> object:
    """Loads the SVG file at the path, rendered at the size (pixels).

    Raises:
        RuntimeError: If the image cannot be loaded.
    """

def get_size(image: object, /) -> tuple[int, int]:
    """The image's width and height in pixels."""

def tint(image: object, r: int, g: int, b: int, a: int, /) -> None:
    """Tints the image's own pixels: every pixel that is not transparent gets the colour (straight
    RGBA), its alpha multiplied by the colour's alpha."""

def create_tinted(image: object, colour: tuple[int, int, int, int], /) -> object:
    """A tinted copy of the image (as tint), a new image; the image is unchanged.

    Raises:
        RuntimeError: If the image cannot be copied.
    """

def create_faded(image: object, opacity: float, /) -> object:
    """A copy of the image with each pixel's alpha multiplied by the opacity (0 to 1, clamped), a
    new image; the image is unchanged.

    Raises:
        RuntimeError: If the image cannot be copied.
    """

def create(width: int, height: int, pixels: bytes | bytearray | memoryview, /) -> object:
    """An image of width by height pixels from premultiplied pixels, bytes B, G, R, A, rows of
    width * 4 bytes from the top (as get_pixels gives them).

    Raises:
        ValueError: If the size is not from 1 to 16384, or pixels is not width * height * 4 bytes.
        RuntimeError: If the image cannot be created.
    """

def get_pixels(image: object, /) -> bytes:
    """A copy of the image's pixels, premultiplied, bytes B, G, R, A, rows of width * 4 bytes.

    Raises:
        RuntimeError: If the image cannot be converted.
    """

def get_rgba_pixels(image: object, /) -> bytes:
    """A copy of the image's own pixels, bytes R, G, B, A with straight alpha, rows of width * 4
    bytes from the top: a loaded file's pixels as the file has them (an image made with create has
    premultiplied ones).

    Raises:
        RuntimeError: If the image cannot be converted.
    """

def draw(image: object, surface: object, position: tuple[int, int], clip: _Clip = None, /) -> None:
    """Draws the image at its own size at the position in the surface's buffer. It shows once
    committed."""

def draw_part(
    image: object,
    surface: object,
    source: tuple[int, int, int, int],
    destination: tuple[int, int, int, int],
    filter: int,
    clip: _Clip = None,
    /,
) -> None:
    """Draws the source rectangle of the image (x, y, width, height) into the destination
    rectangle in the surface's buffer, scaled with the filter (FILTER_NEAREST or FILTER_LINEAR)
    when the sizes differ. It shows once committed.

    Raises:
        ValueError: If the filter is not one of them.
    """
