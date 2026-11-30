"""The start zoom's plan: where the decorated emulator window's client area starts and ends, and
where it is at a progress. Pure: rectangles are (x, y, width, height) in the host window's pixels,
whole for the host window and the target, with sub-pixel edges (Area) for the client rectangle
during the zoom and the drawn rectangles made from it, and a frame is the decorations' (left, top,
right, bottom) in pixels at the start size."""

import math
from collections.abc import Callable
from dataclasses import dataclass

from fsgui.types import PixelRect

Frame = tuple[int, int, int, int]
Area = tuple[float, float, float, float]

# The zoom's duration in seconds, unless FSUAE_START_ZOOM_DURATION sets another.
DEFAULT_DURATION = 1.0

# How long the decorated window stays still at its start before it zooms, in seconds, unless
# FSUAE_START_ZOOM_HOLD sets another.
DEFAULT_HOLD = 1.0

# How long the decorations take to fade out after the motion, in seconds.
DECORATIONS_FADE = 0.5

# The fixed crop's size (video_fs.cpp), and its pixel aspect ratio there (a pixel's width divided
# by its height), which shows it at exactly 4:3.
PAL_CROP = (692, 540)
NTSC_CROP = (672, 432)
PAL_PIXEL_ASPECT_RATIO = 720 / 692
NTSC_PIXEL_ASPECT_RATIO = 6 / 7


def crop_size(ntsc: bool) -> tuple[int, int]:
    return NTSC_CROP if ntsc else PAL_CROP


def pixel_aspect_ratio(ntsc: bool) -> float:
    return NTSC_PIXEL_ASPECT_RATIO if ntsc else PAL_PIXEL_ASPECT_RATIO


def duration_from_environment(value: str | None, default: float = DEFAULT_DURATION) -> float:
    """An environment variable's seconds, or default when it is not set or not a duration."""
    if not value:
        return default
    try:
        seconds = float(value)
    except ValueError:
        return default
    if not math.isfinite(seconds) or seconds < 0:
        return default
    return seconds


@dataclass(frozen=True)
class StartZoomPlan:
    """The target, the client rectangle at the end, and where the client area's centre is and how
    large it is relative to the target at the start."""

    target: PixelRect
    start_scale: float
    start_centre: tuple[float, float]

    def client_rect(self, progress: float) -> Area:
        """The client rectangle at an (eased) progress from 0 to 1: one scale factor and the centre
        interpolated from the start to the target, not rounded. At 1, exactly the target."""
        if progress >= 1.0:
            return _area(self.target)
        progress = max(progress, 0.0)
        x, y, w, h = self.target
        scale = self.start_scale + (1.0 - self.start_scale) * progress
        sx, sy = self.start_centre
        cx = sx + (x + w / 2 - sx) * progress
        cy = sy + (y + h / 2 - sy) * progress
        return cx - w * scale / 2, cy - h * scale / 2, w * scale, h * scale


def plan(
    host: PixelRect,
    target: PixelRect,
    height_1x: float,
    frame: Frame,
    bottom: int = 0,
    top: int = 0,
) -> StartZoomPlan:
    """The plan for a zoom to the target (fsemu's fit for the host rectangle). The client area
    starts at the target's aspect with a height of height_1x (the fixed crop's height times the
    display scale), or at the largest size at which the decorated window fits in the host
    rectangle below its top pixels (the title bar's, in fullscreen) and above its bottom pixels
    (the dock's), with the decorated window centred there."""
    hx, hy, hw, hh = host
    hy += top
    hh = max(hh - top - bottom, 0)
    _, _, tw, th = target
    left, top, right, bottom = frame
    scale = min(height_1x / th, (hw - left - right) / tw, (hh - top - bottom) / th)
    w = tw * scale
    h = th * scale
    x = hx + (hw - (w + left + right)) / 2 + left
    y = hy + (hh - (h + top + bottom)) / 2 + top
    return StartZoomPlan(target, scale, (x + w / 2, y + h / 2))


class Course:
    """A zoom's course: its plan, made again from a new host rectangle and target when the host
    window is resized, and its progress over the duration on a clock (seconds), started at the
    first step after a hold at the start and kept across plans; after the end, a new plan's client
    rectangle is its target. With no duration there is no hold either."""

    def __init__(
        self,
        host: PixelRect,
        target: PixelRect,
        height_1x: float,
        frame: Frame,
        duration: float,
        ease: Callable[[float], float],
        hold: float = 0.0,
        bottom: int = 0,
        top: int = 0,
    ) -> None:
        self._height_1x = height_1x
        self._bottom = bottom
        self._hold = hold
        self._frame = frame
        self._duration = duration
        self._ease = ease
        self._started_at: float | None = None
        self._last_step: float | None = None
        # The linear progress at the last step.
        self._progress = 0.0
        self.plan = plan(host, target, height_1x, frame, bottom, top)

    @property
    def done(self) -> bool:
        return self._progress >= 1.0

    def replan(self, host: PixelRect, target: PixelRect, top: int = 0) -> None:
        self.plan = plan(host, target, self._height_1x, self._frame, self._bottom, top)

    def step(self, now: float) -> None:
        """Advances the progress to the clock's now (the first step starts the clock)."""
        if self._started_at is None:
            self._started_at = now
        self._last_step = now
        self._progress = self._progress_at(now)

    def _progress_at(self, now: float) -> float:
        if self._duration <= 0:
            return 1.0
        moving = self.elapsed(now) - self._hold
        return min(1.0, max(self._progress, moving / self._duration))

    def _motion_end(self) -> float | None:
        """When the motion ends on the clock, once the clock has started."""
        if self._started_at is None:
            return None
        if self._duration <= 0:
            return self._started_at
        return self._started_at + self._hold + self._duration

    def elapsed(self, now: float) -> float:
        return 0.0 if self._started_at is None else now - self._started_at

    def motion(self, ahead: float = 0.0) -> float:
        """The eased progress, from 0 (at the start, also during the hold) to 1, at the last step or
        seconds ahead of it."""
        if ahead <= 0 or self._last_step is None:
            return self._ease(self._progress)
        return self._ease(self._progress_at(self._last_step + ahead))

    def client_rect(self) -> Area:
        return self.plan.client_rect(self.motion())

    def fade(self) -> float:
        """The sidebars' fade (their opacity) at the last step: the linear progress, from 0 (also
        during the hold) to 1 at the motion's end."""
        return self._progress

    def decorations_opacity(self) -> float:
        """The decorations' opacity at the last step: 1 until the motion's end, then linear in time
        down to 0 over DECORATIONS_FADE from when the motion ends."""
        end = self._motion_end()
        if not self.done or end is None or self._last_step is None:
            return 1.0
        return min(1.0, max(0.0, 1.0 - (self._last_step - end) / DECORATIONS_FADE))


def _area(rectangle: PixelRect) -> Area:
    x, y, w, h = rectangle
    return float(x), float(y), float(w), float(h)


def _mapped(client: Area, outer: tuple[float, float, float, float], inner: PixelRect) -> Area:
    """Where outer is drawn so that inner (a rectangle in the same space) covers client."""
    cx, cy, cw, ch = client
    ox, oy, ow, oh = outer
    ix, iy, iw, ih = inner
    sx = cw / iw
    sy = ch / ih
    return cx - (ix - ox) * sx, cy - (iy - oy) * sy, ow * sx, oh * sy


def drawn_rectangle(client: Area, buffer_size: tuple[int, int], hole: PixelRect) -> Area:
    """Where the decorated window's buffer (of buffer_size, with its client area at hole) is drawn
    so that its client area covers the client rectangle."""
    return _mapped(client, (0, 0, *buffer_size), hole)


def emulation_surface_drawn_rectangle(client: Area, surface: PixelRect, target: PixelRect) -> Area:
    """Where the emulation surface (at its rectangle, with its picture fitted at the target) is
    drawn so that the target covers the client rectangle."""
    return _mapped(client, surface, target)


def bars(host: PixelRect, target: PixelRect) -> list[PixelRect]:
    """The bars: the host rectangle outside the target, as left and right bars of the host's height
    and top and bottom bars of the target's width between them (each empty, at 0 or less in width
    or height, where there is no bar)."""
    x, y, w, h = host
    tx, ty, tw, th = target
    left = max(x, min(tx, x + w))
    right = max(left, min(tx + tw, x + w))
    top = max(y, min(ty, y + h))
    bottom = max(top, min(ty + th, y + h))
    return [
        (x, y, left - x, h),
        (right, y, x + w - right, h),
        (left, y, right - left, top - y),
        (left, bottom, right - left, y + h - bottom),
    ]
