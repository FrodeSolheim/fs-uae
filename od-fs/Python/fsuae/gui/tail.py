"""The tail of a box that points down at a dock tile (the hint pills, the Alerts panel), or up (the
alpha pill at the title bar's ALPHA pill): a square turned 45 degrees, its centre on the box's
bottom (or top) edge, in the box's background, which covers the box's outline between its
corners, with its two outer edges outlined. Sizes are design units.

The tail is an adornment in front of the box's window (Tail), so that it takes no clicks: a press
on it goes to what is under it."""

import math
from enum import Enum
from typing import NamedTuple

from fsapp.surfaceapi.v1 import Adornment
from fsgui.path import Path
from fsgui.scale import get_scale
from fsgui.types import TColour
from fsgui.window import Window

# The square's side.
TAIL_SIZE = 14
# The space between the box's edge and what the tail points at (a tile's top edge).
TILE_GAP = 14
# How far the tail reaches beyond the box's edge, and on either side of its centre.
TAIL_HALF = TAIL_SIZE * math.sqrt(2) / 2


class TailDirection(Enum):
    DOWN = 1
    UP = -1


def _paths(direction: TailDirection) -> tuple[Path, Path]:
    """The tail's outline and background, its centre at 0, 0 on the box's bottom (or top) edge."""
    half = TAIL_HALF
    # Down is positive y; up mirrors it.
    d = direction.value
    outline = Path().move_to(-half, 0).line_to(0, d * half).line_to(half, 0).close()
    # Inside the outline, from the inner edge of the box's outline (1 unit inside its edge): an
    # edge 1 unit inside a 45 degree one is sqrt(2) further along a row.
    inset = math.sqrt(2)
    background = (
        Path()
        .move_to(-half + inset - 1, -d)
        .line_to(0, d * (half - inset))
        .line_to(half - inset + 1, -d)
        .close()
    )
    return outline, background


class _Look(NamedTuple):
    """What the painted tail looks like: the scale (which gives its size) and its colours."""

    scale: float
    outline: TColour
    background: TColour


class Tail:
    """A box's tail as a translucent adornment in front of the box's window, which is the box (a
    1 unit outline inside its edge), so that it shows below (or above) the window and takes no
    input. The window calls update when it paints; the tail is painted again only when it would
    look different (a new scale or theme), and otherwise only moved. Its centre is on whole pixels:
    on the window's bottom (or top) edge, which the box's outline is drawn along, and at the pixel
    edge nearest to where it points, so that its look does not depend on where it is."""

    def __init__(self, window: Window, direction: TailDirection = TailDirection.DOWN) -> None:
        self._window = window
        self._direction = direction
        self._adornment: Adornment | None = None
        self._look: _Look | None = None

    def update(self, cx: float, outline: TColour, background: TColour) -> None:
        """Puts the tail's centre at cx (design units from the window's left edge, rounded to
        pixels) on the window's bottom (or top) edge."""
        look = _Look(get_scale(), outline, background)
        # The adornment's content, the tail's centre in it (whole pixels) and where it is in the
        # window: across, centred on the nearest pixel edge; down, from 1 unit inside the window's
        # bottom edge (the outline it covers) to the tip, or up, from the tip to 1 unit inside its
        # top edge.
        half = math.ceil(TAIL_HALF * look.scale)
        inside = math.ceil(look.scale)
        size = (2 * half, inside + half)
        x = round(cx * look.scale)
        if self._direction == TailDirection.DOWN:
            y = self._window.get_surface_size()[1]
            rectangle = (x - half, y - inside, *size)
            centre_y = inside
        else:
            rectangle = (x - half, -half, *size)
            centre_y = half
        if self._adornment is not None and look == self._look:
            if self._adornment.rectangle != rectangle:
                self._adornment.set_rectangle(*rectangle)
            return
        if self._adornment is not None:
            self._adornment.destroy()
        # REVIEW: adornments have no resize, so a new look takes a new adornment, which replaces
        # the old one in the same swap (both go with the UI frame).
        self._adornment = self._window.get_surface().create_adornment(
            size, rectangle, translucent=True
        )
        canvas = self._adornment.canvas()
        outline_path, background_path = _paths(self._direction)
        canvas.fill_path(outline_path.to_canvas(look.scale, half, centre_y), outline)
        canvas.fill_path(background_path.to_canvas(look.scale, half, centre_y), background)
        self._adornment.commit()
        self._look = look
