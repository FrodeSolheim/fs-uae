"""Loads the plugins in the emulation interpreter and calls their handlers (used by the C side,
fs/uae/pythonplugins.cpp)."""

import io
import sys

import _fsuae_plugin

from fsuae.api.emulation import v1
from fsuae.api.plugin import _discovery, _loading


class _LogWriter(io.TextIOBase):
    """print and tracebacks go to FS-UAE's log, a line at a time."""

    def __init__(self) -> None:
        self._buffer = ""

    def writable(self) -> bool:
        return True

    def write(self, text: str) -> int:
        self._buffer += text
        *lines, self._buffer = self._buffer.split("\n")
        for line in lines:
            _fsuae_plugin.log(line)
        return len(text)


sys.stdout = sys.stderr = _LogWriter()


class _Memory:
    """v1.Memory, on the native module, which raises LookupError for what is not RAM or ROM."""

    def read_u8(self, address: int) -> int:
        try:
            return _fsuae_plugin.read_u8(address)
        except LookupError as error:
            raise v1.UnreadableAddress(str(error)) from None

    def read_u16(self, address: int) -> int:
        try:
            return _fsuae_plugin.read_u16(address)
        except LookupError as error:
            raise v1.UnreadableAddress(str(error)) from None

    def read_u32(self, address: int) -> int:
        try:
            return _fsuae_plugin.read_u32(address)
        except LookupError as error:
            raise v1.UnreadableAddress(str(error)) from None

    def read(self, address: int, length: int) -> bytes:
        try:
            return _fsuae_plugin.read(address, length)
        except LookupError as error:
            raise v1.UnreadableAddress(str(error)) from None

    def regions(self) -> list[v1.Region]:
        return [
            v1.Region(start=start, size=size, name=name)
            for start, size, name in _fsuae_plugin.regions()
        ]


class _Input:
    def rumble(self, port: int, *, low: float, high: float, duration_ms: int) -> None:
        _fsuae_plugin.rumble(port, low, high, duration_ms)


class _Half:
    """A plugin's emulation half: what it has registered, and whether it was turned off."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.frame_end: list[_Registration] = []
        self.off = False

    def turn_off(self) -> None:
        self.off = True
        for registration in self.frame_end:
            registration.cancelled = True
        self.frame_end.clear()


class _Registration:
    def __init__(self, half: _Half, handler: v1.FrameHandler) -> None:
        self.half = half
        self.handler = handler
        self.cancelled = half.off
        if not self.cancelled:
            half.frame_end.append(self)

    def cancel(self) -> None:
        if not self.cancelled:
            self.cancelled = True
            self.half.frame_end.remove(self)


class _EmulationAPI:
    """v1.EmulationAPI, bound to a plugin's half: its registrations are the half's."""

    def __init__(self, half: _Half) -> None:
        self._half = half
        self.memory = _Memory()
        self.input = _Input()

    def on_frame_end(self, handler: v1.FrameHandler) -> v1.Registration:
        return _Registration(self._half, handler)


class _EmulationPlugin:
    """fsuae.api.plugin.EmulationPlugin."""

    def __init__(self, choice: _discovery.Choice, half: _Half) -> None:
        self.name = choice.name
        self.folder = choice.folder
        self.version = choice.version
        self._half = half
        self._v1: _EmulationAPI | None = None

    def emulation_api(self, version: int) -> v1.EmulationAPI:
        if version != 1:
            raise ValueError(f"No emulation API version {version}; there is version 1")
        if self._v1 is None:
            self._v1 = _EmulationAPI(self._half)
        return self._v1


_halves: list[_Half] = []


def _load(choice: _discovery.Choice, entry_point: _discovery.EntryPoint) -> _Half | None:
    half = _Half(choice.name)
    if not _loading.load(
        choice, entry_point, lambda setup: setup(_EmulationPlugin(choice, half)), print
    ):
        return None
    return half


def start(folders: list[str]) -> bool:
    """Loads the emulation halves of the plugins in folders, choosing them first (without the
    run's choice, made at the UI's start-up); whether any was loaded."""
    return _start(_discovery.choose(folders, print))


def start_chosen(choices: str) -> bool:
    """Loads the emulation halves of the run's chosen plugins (_discovery.dumps); whether any was
    loaded."""
    return _start(_discovery.loads(choices))


def _start(choices: list[_discovery.Choice]) -> bool:
    for choice in choices:
        entry_point = choice.entry_points.get(_discovery.EMULATION)
        if entry_point is None:
            continue
        # BaseException: SystemExit too, which would make the C side's PyErr_Print exit FS-UAE.
        try:
            half = _load(choice, entry_point)
        except BaseException:
            print(f"Could not load the plugin in {choice.folder}:\n{_loading.format_exc()}", end="")
            continue
        if half is not None:
            print(f"Loaded {half.name} ({choice.folder})")
            _halves.append(half)
    return bool(_halves)


def frame_end(number: int, duration_ms: float, warp: bool, restored: bool) -> None:
    frame = v1.Frame(number=number, duration_ms=duration_ms, warp=warp, restored=restored)
    for half in _halves:
        # A copy: a handler may cancel registrations, or make new ones (called from the next frame).
        for registration in list(half.frame_end):
            if registration.cancelled:
                continue
            try:
                registration.handler(frame)
            except BaseException:
                # Turned off first: formatting the exception runs the plugin's code too.
                half.turn_off()
                print(f"{half.name} failed and is turned off for the session:")
                print(_loading.format_exc(), end="")
                break
