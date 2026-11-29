"""Playing a picture's colour cycling in time (the picture gives its pixels at any time of it,
ilbm.Picture.pixels_at)."""

import math
from collections.abc import Callable
from typing import Protocol

from .ilbm import Picture


class CancellableTimer(Protocol):
    def cancel(self) -> None: ...


class Timers(Protocol):
    """The clock and timers the cycler runs on: fsapp's TimerService (or a stand-in in tests)."""

    def now_us(self) -> int: ...

    def call_at(self, time_us: int, callback: Callable[[], None]) -> CancellableTimer: ...


class ColourCycler:
    """Plays a picture's colour cycling: on each step of any of its ranges, gives on_pixels the
    picture's pixels at that time. The time is the cycling's own, which stands still while paused.
    A timer wakes it at the next step, so it costs nothing between steps; when a UI frame comes
    late, the steps it missed are skipped."""

    def __init__(
        self, picture: Picture, on_pixels: Callable[[bytes], None], timers: Timers
    ) -> None:
        self._picture = picture
        self._on_pixels = on_pixels
        self._timers = timers
        # The cycling time while paused, in microseconds.
        self._paused_at_us = 0
        # The clock time at which the cycling time was 0, while playing.
        self._origin_us: int | None = None
        self._timer: CancellableTimer | None = None
        self._steps = picture.cycle_steps(0.0)

    @property
    def playing(self) -> bool:
        return self._origin_us is not None

    def play(self) -> None:
        if self._origin_us is None:
            self._origin_us = self._timers.now_us() - self._paused_at_us
            self._schedule()

    def pause(self) -> None:
        if self._origin_us is not None:
            self._paused_at_us = self._timers.now_us() - self._origin_us
            self._origin_us = None
            self._cancel()

    def toggle(self) -> None:
        if self.playing:
            self.pause()
        else:
            self.play()

    def stop(self) -> None:
        """Pauses for good (the window is gone)."""
        self.pause()

    def _cancel(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _seconds(self) -> float:
        assert self._origin_us is not None
        return (self._timers.now_us() - self._origin_us) / 1_000_000

    def _schedule(self) -> None:
        assert self._origin_us is not None
        next_change = self._picture.next_cycle_change(self._seconds())
        if math.isinf(next_change):
            return
        # A microsecond after the step, so that the step has been reached when the timer runs.
        time_us = self._origin_us + int(next_change * 1_000_000) + 1
        self._timer = self._timers.call_at(time_us, self._on_timer)

    def _on_timer(self) -> None:
        self._timer = None
        if self._origin_us is None:
            return
        seconds = self._seconds()
        steps = self._picture.cycle_steps(seconds)
        if steps != self._steps:
            self._steps = steps
            self._on_pixels(self._picture.pixels_at(seconds))
        self._schedule()
