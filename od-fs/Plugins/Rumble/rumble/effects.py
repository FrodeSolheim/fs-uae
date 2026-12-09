"""Rumble effects that last for a number of frames."""

from dataclasses import dataclass
from typing import Protocol

from fsuae_plugin.emulation.v1 import Frame

# How often a fading effect sends its strength.
FADE_STEP_FRAMES = 4


@dataclass
class _Effect:
    start: int
    frames: int
    low: float
    high: float
    fade: bool
    # Bursts of `burst` frames every `period` frames.
    period: int
    burst: int
    priority: int


class Rumble(Protocol):
    """The emulation API's input.rumble."""

    def __call__(self, port: int, *, low: float, high: float, duration_ms: int) -> None: ...


class Rumbler:
    """Plays one effect at a time on the controller in an Amiga port. A new effect replaces the one
    playing, unless that one has a higher priority."""

    def __init__(self, *, port: int, rumble: Rumble) -> None:
        self.port = port
        self.rumble = rumble
        self.effect: _Effect | None = None

    def play(
        self,
        frame: Frame,
        low: float,
        high: float,
        frames: int,
        *,
        fade: bool = False,
        bursts: tuple[int, int] | None = None,
        priority: int = 0,
    ) -> None:
        """Plays a rumble for `frames` frames: steady, fading or in bursts ((period, burst) in
        frames)."""
        if self.effect is not None and self.effect.priority > priority:
            return
        period, burst = bursts or (0, 0)
        self.effect = _Effect(frame.number, frames, low, high, fade, period, burst, priority)
        self._send(frame, 0)

    def update(self, frame: Frame) -> None:
        """Called at the end of every frame, after the game modules. A restore ends the effect
        playing: it was for what happened before it."""
        effect = self.effect
        if effect is None:
            return
        if frame.restored:
            self.effect = None
            return
        n = frame.number - effect.start
        if n < 0 or n >= effect.frames:
            self.effect = None
        elif effect.fade and n > 0 and n % FADE_STEP_FRAMES == 0:
            self._send(frame, n)
        elif effect.period and n > 0 and n % effect.period == 0:
            self._send(frame, n)

    @property
    def priority(self) -> int:
        """The playing effect's priority, or -1."""
        return -1 if self.effect is None else self.effect.priority

    def stop(self) -> None:
        self.effect = None

    def _send(self, frame: Frame, n: int) -> None:
        effect = self.effect
        if effect is None or frame.warp:
            return
        low, high = effect.low, effect.high
        if effect.fade:
            k = 1 - n / effect.frames
            low, high = low * k, high * k
            # A little longer than a step, so that the steps join.
            frames = FADE_STEP_FRAMES + 1
        elif effect.period:
            frames = min(effect.burst, effect.frames - n)
        else:
            frames = effect.frames - n
        duration_ms = round(frames * frame.duration_ms)
        self.rumble(self.port, low=low, high=high, duration_ms=duration_ms)
