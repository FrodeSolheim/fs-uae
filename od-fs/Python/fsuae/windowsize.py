"""The main window's client size at start (inside the title bar and the borders), in design units
(the display's units: pixels at a display scale of 100%): the global settings window_width and
window_height, named as FS-UAE 3's options, each with its default when it is not set. The test aid
FSUAE_WINDOW_SIZE comes before them."""

import logging
import os

from fsuae.services.settingsservice import SettingsService

logger = logging.getLogger(__name__)

WINDOW_WIDTH_SETTING = "window_width"
WINDOW_HEIGHT_SETTING = "window_height"
# The fixed PAL crop (540 lines) at 1.5x, at 4:3.
DEFAULT_WINDOW_WIDTH = 1080
DEFAULT_WINDOW_HEIGHT = 810
# The sizes the settings can have: a window large enough to change them back in, and not too large
# for a texture.
MIN_WINDOW_WIDTH = 320
MIN_WINDOW_HEIGHT = 240
MAX_WINDOW_SIZE = 16384


def parse_window_length(text: str, minimum: int) -> int | None:
    """The width or height, or None when the text is not a whole number from minimum to
    MAX_WINDOW_SIZE."""
    try:
        length = int(text)
    except ValueError:
        return None
    return length if minimum <= length <= MAX_WINDOW_SIZE else None


def _length_from_setting(settings: SettingsService, key: str, minimum: int, default: int) -> int:
    value = settings.get(key)
    if not value:
        return default
    length = parse_window_length(value, minimum)
    if length is None:
        logger.warning(
            "%s = %s is not a number from %d to %d, ignored", key, value, minimum, MAX_WINDOW_SIZE
        )
        return default
    return length


def startup_window_size(settings: SettingsService) -> tuple[int, int]:
    """The client size to create the main window with."""
    width = _length_from_setting(
        settings, WINDOW_WIDTH_SETTING, MIN_WINDOW_WIDTH, DEFAULT_WINDOW_WIDTH
    )
    height = _length_from_setting(
        settings, WINDOW_HEIGHT_SETTING, MIN_WINDOW_HEIGHT, DEFAULT_WINDOW_HEIGHT
    )
    return _size_from_environment(width, height)


def _size_from_environment(width: int, height: int) -> tuple[int, int]:
    """The client size from FSUAE_WINDOW_SIZE (<width>x<height>), or width and height when it is
    not set or not a size."""
    value = os.environ.get("FSUAE_WINDOW_SIZE", "")
    if not value:
        return width, height
    try:
        w, h = (int(part) for part in value.lower().split("x"))
    except ValueError:
        w = h = 0
    if w < 1 or h < 1:
        logger.warning("FSUAE_WINDOW_SIZE=%s is not a size (<width>x<height>), ignored", value)
        return width, height
    logger.info("FS-UAE window client size %dx%d (FSUAE_WINDOW_SIZE)", w, h)
    return w, h
