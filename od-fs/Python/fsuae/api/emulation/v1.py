"""Version 1 of the emulation API: the emulated Amiga, from a plugin's emulation half.

Provisional: version 1 may still change until it is declared stable. FS-UAE implements the
interfaces (EmulationAPI, Memory, Input, Registration); Frame and Region are values. The module
imports in plain Python, so a plugin's logic can be tested outside FS-UAE with fakes of the
interfaces.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol


class UnreadableAddress(LookupError):
    """The address is not RAM or ROM (custom chips, CIAs, unmapped space): for example, a game's
    memory while the game is not running."""


@dataclass(frozen=True, kw_only=True)
class Frame:
    """The emulated frame that has just ended."""

    # The frame number: the frames the Amiga has run in the session before this one, so the first
    # frame is 0. Pauses do not count, and a reset of the Amiga does not restart it.
    number: int
    # The emulated frame's nominal length (about 20 ms for PAL, 16.7 ms for NTSC), for turning
    # frames into milliseconds; not the time it took on the host.
    duration_ms: float
    # The emulation runs as fast as it can, in any kind of warp.
    warp: bool
    # Memory was replaced by a restored savestate since the last frame end: values may have
    # jumped, and are not events of the game.
    restored: bool


@dataclass(frozen=True, kw_only=True)
class Region:
    """RAM or ROM in the address space."""

    start: int
    size: int
    name: str


class Memory(Protocol):
    """The emulated Amiga's memory: RAM and ROM only, by physical address, as the 68000 sees it
    (big-endian). Reading anything else raises UnreadableAddress; a bad length, ValueError."""

    def read_u8(self, address: int) -> int: ...

    def read_u16(self, address: int) -> int: ...

    def read_u32(self, address: int) -> int: ...

    def read(self, address: int, length: int) -> bytes: ...

    def regions(self) -> list[Region]:
        """The RAM and ROM in the address space."""
        ...


class Input(Protocol):
    def rumble(self, port: int, *, low: float, high: float, duration_ms: int) -> None:
        """Rumble the game controller in Amiga port `port` (0 to 3), if it has one that can.

        low and high are the strengths of the low and high frequency motors, from 0.0 to 1.0. The
        rumble starts shortly after; the call does not wait for it.
        """
        ...


class Registration(Protocol):
    """A handler registered by a plugin's emulation half. It stays until it is cancelled, the
    half is turned off, or the session ends; keeping this is only needed to cancel it."""

    def cancel(self) -> None:
        """Removes the handler; it is not called again. Cancelling again does nothing."""
        ...


FrameHandler = Callable[[Frame], object]


class EmulationAPI(Protocol):
    @property
    def memory(self) -> Memory: ...

    @property
    def input(self) -> Input: ...

    def on_frame_end(self, handler: FrameHandler) -> Registration:
        """Calls handler at the end of every emulated frame, with the frame. A half may register
        several; they are called in the order they were registered.

        It runs on the emulation thread, after the frame has been handed over for display, with
        the memory as the frame left it. Keep it short: its time is taken from the next frame. A
        handler that raises turns its plugin's emulation half off for the rest of the session.
        """
        ...


__all__ = [
    "EmulationAPI",
    "Frame",
    "FrameHandler",
    "Input",
    "Memory",
    "Region",
    "Registration",
    "UnreadableAddress",
]
