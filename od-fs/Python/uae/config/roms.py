"""The base models' Kickstart ROMs, and filling them in for a configuration that names none.

Each base model has one Kickstart, as in FS-UAE 3, and no other Kickstart is used in its place: a
different ROM is the user's explicit choice. ROMs are given by WinUAE's ROM IDs (`romdata` in
rommgr.cpp), so the core finds every dump of a ROM that it knows; several IDs are given only for the
same Kickstart.
"""

from dataclasses import dataclass

ROM_KEYS = ("kickstart_rom_file", "kickstart_ext_rom_file")


@dataclass(frozen=True)
class ModelRoms:
    # What the user is told is missing.
    name: str
    kickstart: tuple[int, ...]
    extended: tuple[int, ...] = ()
    # One file with both the Kickstart and the extended ROM (the CD32's), used instead of the two.
    combined: tuple[int, ...] = ()


@dataclass(frozen=True)
class ModelRomPaths:
    """The model's ROMs found; empty when not found."""

    kickstart: str
    extended: str = ""
    # The Kickstart is a combined ROM, with the extended ROM in it.
    combined: bool = False


_KICKSTART_310_A4000 = ModelRoms("Kickstart 3.1 (40.068) A4000", (16, 31))

MODEL_ROMS = {
    "A500": ModelRoms("Kickstart 1.3 (34.005)", (6,)),
    "A500+": ModelRoms("Kickstart 2.04 (37.175) A500+", (7,)),
    "A600": ModelRoms("Kickstart 2.05 (37.350) A600", (10,)),
    "A1000": ModelRoms("Kickstart 1.2 (33.180)", (5,)),
    "A1200": ModelRoms("Kickstart 3.1 (40.068) A1200", (15,)),
    "A3000": ModelRoms("Kickstart 3.1 (40.068) A3000", (61,)),
    "A4000": _KICKSTART_310_A4000,
    "A4000T": _KICKSTART_310_A4000,
    "CD32": ModelRoms("CD32 Kickstart 3.1 (40.060) and extended ROM", (18,), (19,), (64,)),
    "CDTV": ModelRoms("Kickstart 1.3 (34.005) and CDTV extended ROM 1.0", (6,), (20,)),
}


def missing_model_roms(model_id: str, options: list[tuple[str, str]], found: ModelRomPaths) -> bool:
    """Whether the model's ROMs are missing for these options: a Kickstart the options name is the
    user's choice, and then nothing is missing."""
    values = dict(options)
    if values.get("kickstart_rom_file"):
        return False
    if not found.kickstart:
        return True
    needs_extended = bool(MODEL_ROMS[model_id].extended) and not found.combined
    return needs_extended and not found.extended and not values.get("kickstart_ext_rom_file")


def with_model_roms(options: list[tuple[str, str]], found: ModelRomPaths) -> list[tuple[str, str]]:
    """The options with the model's Kickstart and extended ROM where they leave them empty. The base
    models' tables have no ROM paths, which differ between hosts; without one the core uses AROS."""
    roms = dict(zip(ROM_KEYS, (found.kickstart, found.extended), strict=True))
    return [(k, roms[k]) if k in roms and not v and roms[k] else (k, v) for k, v in options]
