"""The monitor scaling mode's knobs (fs/emu/layout.h): the picture's horizontal and vertical
position on the 4:3 glass, shared by PAL and NTSC, and each standard's horizontal and vertical size,
in hires pixels and lines counted from the standard screen area (PAL 640x512, NTSC 640x400). A size
step takes a pixel or line off each side of the part of the frame shown, so a positive size makes
the picture larger; a positive position moves it right or down.

Each knob is a configuration's fs.<key> when set, else the global setting <key>, else its default.
The defaults show PAL as 692x540 and NTSC as 672x432, each at close to or exactly its real pixel
aspect ratio at 4:3. Mod+arrows and Mod+Shift+arrows turn the knobs for the running session only.

The glue (uae_fs_get_monitor_crop in od-fs/video_fs.cpp) repeats the crop's arithmetic, and keeps
the crop inside the emulated frame, which this does not."""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from fsuae.services.settingsservice import SettingsService

logger = logging.getLogger(__name__)

H_POSITION = "monitor_h_position"
V_POSITION = "monitor_v_position"
H_SIZE = "monitor_h_size"
V_SIZE = "monitor_v_size"
NTSC_H_SIZE = "monitor_ntsc_h_size"
NTSC_V_SIZE = "monitor_ntsc_v_size"
KEYS = (H_POSITION, V_POSITION, H_SIZE, V_SIZE, NTSC_H_SIZE, NTSC_V_SIZE)
# A configuration's keys (FS-UAE's own, not the core's).
CONFIG_KEYS = tuple(f"fs.{key}" for key in KEYS)

DEFAULTS = {
    H_POSITION: 0,
    V_POSITION: 0,
    # 692x540.
    H_SIZE: -26,
    V_SIZE: -14,
    # 672x432.
    NTSC_H_SIZE: -16,
    NTSC_V_SIZE: -16,
}

# The knobs' range in fsemu (FSEMU_LAYOUT_MONITOR_KNOB_MIN and _MAX).
MIN_VALUE = -128
MAX_VALUE = 128

# The standard screen area's size, (width, height), for PAL and NTSC.
PAL_STANDARD = (640, 512)
NTSC_STANDARD = (640, 400)

# The glass's shape.
GLASS_ASPECT = 4 / 3


@dataclass(frozen=True)
class MonitorKnobs:
    h_position: int = DEFAULTS[H_POSITION]
    v_position: int = DEFAULTS[V_POSITION]
    pal_size: tuple[int, int] = (DEFAULTS[H_SIZE], DEFAULTS[V_SIZE])
    ntsc_size: tuple[int, int] = (DEFAULTS[NTSC_H_SIZE], DEFAULTS[NTSC_V_SIZE])

    def size(self, ntsc: bool) -> tuple[int, int]:
        return self.ntsc_size if ntsc else self.pal_size


def crop_size(size: tuple[int, int], ntsc: bool) -> tuple[int, int]:
    """The part of the frame shown at a standard's (h_size, v_size): (width, height)."""
    standard_w, standard_h = NTSC_STANDARD if ntsc else PAL_STANDARD
    h_size, v_size = size
    return standard_w - 2 * h_size, standard_h - 2 * v_size


def pixel_aspect_ratio(crop: tuple[int, int]) -> float:
    """The pixel aspect ratio (a pixel's width divided by its height) that shows a crop at the
    glass's 4:3."""
    width, height = crop
    return GLASS_ASPECT * height / width


def parse_value(text: str) -> int | None:
    """A knob's value, or None when the text is not a whole number in the knobs' range."""
    try:
        value = int(text.strip())
    except ValueError:
        return None
    return value if MIN_VALUE <= value <= MAX_VALUE else None


def resolve(config: Mapping[str, str], setting: Callable[[str], str]) -> MonitorKnobs:
    """The knobs from a configuration's options (fs.<key>), the global settings (setting(key), ""
    when not set) and the defaults, in that order. A value that is not a whole number in the
    knobs' range is logged and skipped."""
    values: dict[str, int] = {}
    for key in KEYS:
        values[key] = DEFAULTS[key]
        for name, text in ((f"fs.{key}", config.get(f"fs.{key}", "")), (key, setting(key))):
            if not text:
                continue
            value = parse_value(text)
            if value is None:
                logger.warning(
                    "%s = %s is not a number from %d to %d, ignored",
                    name,
                    text,
                    MIN_VALUE,
                    MAX_VALUE,
                )
                continue
            values[key] = value
            break
    return MonitorKnobs(
        values[H_POSITION],
        values[V_POSITION],
        (values[H_SIZE], values[V_SIZE]),
        (values[NTSC_H_SIZE], values[NTSC_V_SIZE]),
    )


def global_setting(key: str) -> str:
    """A global setting's value, or "" when there are no settings (some tests)."""
    try:
        return SettingsService.instance().get(key)
    except AttributeError:
        return ""
