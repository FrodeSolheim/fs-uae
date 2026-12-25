"""Version 1 of the picture API: how the emulated picture is shown, from a plugin's UI half, on the
UI thread.

Provisional: version 1 may still change until it is declared stable. FS-UAE implements the
interface (PictureAPI); Picture is a value. The module imports in plain Python, so a plugin's logic
can be tested outside FS-UAE with a fake of the interface.

A picture a plugin sets is its override: it lasts until the plugin gives it back (None), the
session ends, or the plugin's UI half is turned off. When several plugins set one, the latest wins,
and when it gives it back, the one before it is shown again.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, kw_only=True)
class Picture:
    """What to show of the emulated picture in one video standard, with the area fit: the area that
    must be visible, (x, y, width, height) in hires pixels and lines (512 in PAL, 400 in NTSC)
    from the standard screen area's top left corner (PAL 640x512, NTSC 640x400; so the standard
    screen area itself is (0, 0, 640, 512) in PAL), shown as large as the window allows, centred,
    with as much of the picture around it as there is room for; and the pixel aspect ratio aimed
    for, a pixel's width divided by its height (None: FS-UAE's own for the standard). Whether the
    area is shown in whole steps is the user's integer scaling setting, not the plugin's."""

    area: tuple[int, int, int, int]
    pixel_aspect_ratio: float | None = None


class PictureAPI(Protocol):
    """The picture API, version 1, bound to a plugin's UI half."""

    def set_picture(self, pal: Picture | None = None, ntsc: Picture | None = None) -> None:
        """Shows the picture with the area fit, at once, with a Picture for each video standard
        (the one the Amiga runs is used; a standard without one shows its standard screen area at
        FS-UAE's own pixel aspect ratio); or with neither (set_picture(None)), as FS-UAE would
        show it."""
        ...


__all__ = ["Picture", "PictureAPI"]
