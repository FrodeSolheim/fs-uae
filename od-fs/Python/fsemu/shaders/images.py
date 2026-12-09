"""Lookup textures' images, decoded to RGBA8 pixels with fsapp's image loader (_fsapp_image,
SDL3_image: PNG, JPEG and the other formats it reads). Call it on the UI thread, where
_fsapp_image's images live."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RGBA8Image:
    """Pixels as bytes R, G, B, A, straight alpha, rows of width * 4 bytes from the top."""

    width: int
    height: int
    pixels: bytes


def decode_rgba8(path: Path) -> RGBA8Image:
    """The image file at the path, decoded with _fsapp_image.

    Raises:
        RuntimeError: If it cannot be decoded.
    """
    # Imported here, so that the loader can be used (and tested) without FS-UAE's C extensions.
    import _fsapp_image

    # REVIEW: Decoded on the UI thread, which a large image (a bezel) holds up while a session
    # starts; move it to a worker if that shows.

    image = _fsapp_image.load(str(path))
    width, height = _fsapp_image.get_size(image)
    return RGBA8Image(width, height, _fsapp_image.get_rgba_pixels(image))
