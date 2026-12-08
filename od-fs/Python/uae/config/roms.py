"""The base models' Kickstart ROMs, and filling them in for a configuration that names none.

Each base model has one Kickstart, as in FS-UAE 3. When it is missing, the built-in AROS is used in
its place (with_model_roms); another ROM is the user's explicit choice. ROMs are given by WinUAE's
ROM IDs (`romdata` in rommgr.cpp), so the core finds every dump of a ROM that it knows; several IDs
are given only for the same Kickstart.
"""

import re
from dataclasses import dataclass, replace

ROM_KEYS = ("kickstart_rom_file", "kickstart_ext_rom_file")
# The core's built-in AROS Kickstart and extended ROM, as a ROM option's value.
AROS = ":AROS"


@dataclass(frozen=True)
class ModelRoms:
    # What the user is told is missing.
    name: str
    kickstart: tuple[int, ...]
    extended: tuple[int, ...] = ()
    # One file with both the Kickstart and the extended ROM (the CD32's), used instead of the two.
    combined: tuple[int, ...] = ()
    # The Kickstart's and the extended ROM's own names, where they differ from name (the ROM
    # manager's list).
    kickstart_name: str = ""
    extended_name: str = ""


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
    "CD32": ModelRoms(
        "CD32 Kickstart 3.1 (40.060) and extended ROM",
        (18,),
        (19,),
        (64,),
        kickstart_name="CD32 Kickstart 3.1 (40.060)",
        extended_name="CD32 extended ROM",
    ),
    "CDTV": ModelRoms(
        "Kickstart 1.3 (34.005) and CDTV extended ROM 1.0",
        (6,),
        (20,),
        kickstart_name="Kickstart 1.3 (34.005)",
        extended_name="CDTV extended ROM 1.0",
    ),
}


@dataclass(frozen=True)
class ListedRom:
    """A ROM of the base models, as the ROM manager lists it: found when one of ids is, or one of
    combined (a file with this ROM and another in it); models are the base models that use it."""

    name: str
    ids: tuple[int, ...]
    models: tuple[str, ...]
    combined: tuple[int, ...] = ()


def listed_roms(model_ids: list[str]) -> list[ListedRom]:
    """The base models' ROMs, once each (models sharing a ROM are listed together), for the base
    models in this order: the Kickstarts by version (in model order for the same version), then
    the extended ROMs."""
    kickstarts: dict[tuple[int, ...], ListedRom] = {}
    extended: dict[tuple[int, ...], ListedRom] = {}

    def add(table: dict[tuple[int, ...], ListedRom], rom: ListedRom) -> None:
        listed = table.get(rom.ids)
        if listed is None:
            table[rom.ids] = rom
        else:
            table[rom.ids] = replace(listed, models=listed.models + rom.models)

    for model_id in model_ids:
        roms = MODEL_ROMS[model_id]
        add(
            kickstarts,
            ListedRom(roms.kickstart_name or roms.name, roms.kickstart, (model_id,), roms.combined),
        )
        if roms.extended:
            add(extended, ListedRom(roms.extended_name, roms.extended, (model_id,), roms.combined))
    return sorted(kickstarts.values(), key=lambda rom: _version(rom.name)) + list(extended.values())


def _version(name: str) -> tuple[int, ...]:
    match = re.search(r"Kickstart (\d+)\.(\d+)", name)
    return (int(match.group(1)), int(match.group(2))) if match else (0,)


def needs_model_roms(model_id: str, options: list[tuple[str, str]]) -> bool:
    """Whether the base model's own ROMs are used with these options: not when they name a
    Kickstart (the user's choice)."""
    return not dict(options).get("kickstart_rom_file")


def missing_model_rom(model_id: str, options: list[tuple[str, str]], found: ModelRomPaths) -> str:
    """The name of the model's first ROM that is missing for these options (the Kickstart, then the
    extended ROM), as the ROM manager lists it; "" when none is. A Kickstart the options name is the
    user's choice, and then nothing is missing."""
    values = dict(options)
    if values.get("kickstart_rom_file"):
        return ""
    roms = MODEL_ROMS[model_id]
    if not found.kickstart:
        return roms.kickstart_name or roms.name
    needs_extended = bool(roms.extended) and not found.combined
    if needs_extended and not found.extended and not values.get("kickstart_ext_rom_file"):
        return roms.extended_name
    return ""


def missing_model_roms(model_id: str, options: list[tuple[str, str]], found: ModelRomPaths) -> bool:
    """Whether one of the model's ROMs is missing for these options (missing_model_rom)."""
    return bool(missing_model_rom(model_id, options, found))


def with_model_roms(
    model_id: str, options: list[tuple[str, str]], found: ModelRomPaths
) -> list[tuple[str, str]]:
    """The options with the model's Kickstart and extended ROM where they leave them empty, or with
    the built-in AROS for both when one of them is missing. The base models' tables have no ROM
    paths, which differ between hosts."""
    if missing_model_roms(model_id, options, found):
        roms = {"kickstart_rom_file": AROS, "kickstart_ext_rom_file": ""}
        return [(k, roms.get(k, v)) for k, v in options] + [
            (k, v) for k, v in roms.items() if k not in dict(options)
        ]
    roms = dict(zip(ROM_KEYS, (found.kickstart, found.extended), strict=True))
    return [(k, roms[k]) if k in roms and not v and roms[k] else (k, v) for k, v in options]
