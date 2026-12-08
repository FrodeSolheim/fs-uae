"""What the emulation core and the host offer for a configuration: sound boards, MIDI devices and
the ROMs found."""

from dataclasses import dataclass
from typing import Literal

import _fsuae_main
from uae.config.roms import MODEL_ROMS, ModelRomPaths

Bus = Literal["zorro2", "zorro3", "clockport", "pci", "isa", "other"]


@dataclass(frozen=True)
class SoundBoard:
    # The name in its options: <name>_rom_file.
    name: str
    friendly_name: str
    manufacturer: str | None
    # "isa" is a card for an x86 bridgeboard.
    bus: Bus
    single_only: bool


def list_sound_boards() -> list[SoundBoard]:
    boards: list[SoundBoard] = []
    for name, friendly_name, manufacturer, bus, single_only in _fsuae_main.list_sound_boards():
        boards.append(SoundBoard(name, friendly_name, manufacturer, bus, single_only))
    return boards


def has_midi_devices() -> bool:
    """Whether FS-UAE is built with PortMidi, for the host's MIDI devices."""
    return _fsuae_main.has_midi_devices()


def list_midi_output_devices() -> list[str]:
    """The names of the host's MIDI output devices; empty without PortMidi."""
    return _fsuae_main.list_midi_output_devices()


def add_rom(path: str, crc32: str) -> bool:
    """Adds a scanned ROM (CRC32 in hex) to the core's ROM list; whether the core knows it. Only
    before the emulation starts."""
    return _fsuae_main.add_rom(path, int(crc32, 16))


def is_known_rom(crc32: int) -> bool:
    """Whether the core knows the ROM with this CRC32 (as add_rom finds it)."""
    return _fsuae_main.is_known_rom(crc32)


def rom_id(crc32: str) -> int:
    """The WinUAE ROM ID of the ROM with this CRC32 (in hex), or -1 when the core does not know
    it."""
    return _fsuae_main.rom_id(int(crc32, 16))


def clear_roms() -> None:
    """Empties the core's ROM list (add_rom adds to it)."""
    _fsuae_main.clear_roms()


def find_rom(ids: tuple[int, ...]) -> str:
    """The path of the first ROM found among those FS-UAE has scanned, by WinUAE ROM ID; empty
    when none was found."""
    return _fsuae_main.find_rom(ids) if ids else ""


def find_model_roms(model_id: str) -> ModelRomPaths:
    """The base model's Kickstart and extended ROM among the ROMs FS-UAE has scanned."""
    roms = MODEL_ROMS[model_id]
    combined = find_rom(roms.combined)
    if combined:
        return ModelRomPaths(combined, combined=True)
    return ModelRomPaths(find_rom(roms.kickstart), find_rom(roms.extended))
