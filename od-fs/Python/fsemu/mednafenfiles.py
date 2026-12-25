"""The files Mednafen runs (fsemu.emulatorplugins), and the BIOS files their consoles need, which
are the user's: they are not Mednafen's or FS-UAE's to distribute.

Most consoles' games are known by their file name extension. The extensions other machines share
are told apart by the files' contents, and CD images by what is on the disc (fsemu.cdimages):
console_for_file says which console a file is for. The plugin itself reports a missing BIOS file
only in the log, so FS-UAE looks for the one the file needs before it starts it (missing_firmware),
where the plugin does: in the ROMs folder, in the folders in it, and in the game's folder, with the
names in any case.
"""

import os
import zipfile
import zlib
from dataclasses import dataclass
from enum import Enum

from fsemu.cdimages import (
    CD_IMAGE_EXTENSIONS,
    DataTrack,
    Disc,
    first_data_track,
    identify_disc,
    root_directory,
)


class Console(Enum):
    """The consoles Mednafen emulates, by their names. The models that share a controller are one:
    the Famicom Disk System is the NES, the Game Boy Color the Game Boy, the SuperGrafx and the PC
    Engine CD the PC Engine, and the Neo Geo Pocket and the WonderSwan their colour models too."""

    NES = "NES"
    SNES = "SNES"
    GAME_BOY = "Game Boy"
    GAME_BOY_ADVANCE = "Game Boy Advance"
    VIRTUAL_BOY = "Virtual Boy"
    MEGA_DRIVE = "Mega Drive"
    MASTER_SYSTEM = "Master System"
    GAME_GEAR = "Game Gear"
    SATURN = "Saturn"
    PC_ENGINE = "PC Engine"
    PC_FX = "PC-FX"
    NEO_GEO_POCKET = "Neo Geo Pocket"
    WONDERSWAN = "WonderSwan"
    LYNX = "Lynx"
    PLAYSTATION = "PlayStation"


# The extensions that are only these consoles'. Not .bs, a game for the SNES's Satellaview, which
# needs the add-on's own ROM too.
_CONSOLES_BY_EXTENSION = {
    ".nes": Console.NES,
    ".unf": Console.NES,
    ".unif": Console.NES,
    ".fds": Console.NES,
    ".sfc": Console.SNES,
    ".smc": Console.SNES,
    ".swc": Console.SNES,
    ".fig": Console.SNES,
    ".gb": Console.GAME_BOY,
    ".gbc": Console.GAME_BOY,
    ".cgb": Console.GAME_BOY,
    ".gba": Console.GAME_BOY_ADVANCE,
    ".agb": Console.GAME_BOY_ADVANCE,
    ".vb": Console.VIRTUAL_BOY,
    ".vboy": Console.VIRTUAL_BOY,
    ".smd": Console.MEGA_DRIVE,
    ".sms": Console.MASTER_SYSTEM,
    ".gg": Console.GAME_GEAR,
    ".pce": Console.PC_ENGINE,
    ".sgx": Console.PC_ENGINE,
    ".ngp": Console.NEO_GEO_POCKET,
    ".ngc": Console.NEO_GEO_POCKET,
    ".ws": Console.WONDERSWAN,
    ".wsc": Console.WONDERSWAN,
    ".lnx": Console.LYNX,
}
CONSOLE_EXTENSIONS = tuple(_CONSOLES_BY_EXTENSION)

# The extensions that can be something else: a Mega Drive game, or a raw disc image (.bin); a Mega
# Drive game, or a text in Markdown (.md); a game for the SNES's Sufami Turbo, or an Atari ST disk
# image (.st); a PlayStation program, or a DOS one (.exe; .psx is only the PlayStation's); and an
# archive with a game in it, or with anything else (.zip).
SHARED_EXTENSIONS = (".bin", ".md", ".st", ".exe", ".psx", ".zip")

# The discs of the consoles Mednafen emulates: not the Mega CD, which it recognises but does not
# run.
_CONSOLES_BY_DISC = {
    Disc.PLAYSTATION: Console.PLAYSTATION,
    Disc.SATURN: Console.SATURN,
    Disc.PC_ENGINE: Console.PC_ENGINE,
    Disc.GAMES_EXPRESS: Console.PC_ENGINE,
    Disc.PC_FX: Console.PC_FX,
}


@dataclass(frozen=True)
class Firmware:
    """A BIOS file that a game needs: the console it is for, as the user knows it (also a name for
    the folder it can be in), and the file's name (Mednafen's)."""

    console: str
    name: str


def _read_start(path: str, size: int) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read(size)
    except OSError:
        return b""


def _is_mega_drive_game(start: bytes) -> bool:
    """Whether a file that starts so is a Mega Drive game: "SEGA" is in its header, which the
    console checks too (a few games have a space before it)."""
    return start[0x100:0x104] == b"SEGA" or start[0x101:0x105] == b"SEGA"


def is_playstation_program(path: str) -> bool:
    return _read_start(path, 8) == b"PS-X EXE"


def is_sufami_turbo_game(path: str) -> bool:
    return _read_start(path, 14) == b"BANDAI SFC-ADX"


def _console_by_extension(path: str) -> Console | None:
    return _CONSOLES_BY_EXTENSION.get(os.path.splitext(path)[1].lower())


def _console_for_archive(path: str) -> Console | None:
    """The console of the game in a .zip file (the first one, which Mednafen opens), or None."""
    try:
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                console = _console_by_extension(info.filename)
                if console is not None:
                    return console
                if info.filename.lower().endswith((".bin", ".md")):
                    with archive.open(info) as f:
                        if _is_mega_drive_game(f.read(0x110)):
                            return Console.MEGA_DRIVE
    # An archive that is damaged, encrypted, or packed in a way that Python does not know
    except (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError, zlib.error, EOFError):
        pass
    return None


def console_for_file(path: str) -> Console | None:
    """The console that the file is a game (or a CD image of one) for, or None for a file that is
    not for one of Mednafen's consoles."""
    console = _console_by_extension(path)
    if console is not None:
        return console
    lower_path = path.lower()
    if lower_path.endswith((".exe", ".psx")):
        return Console.PLAYSTATION if is_playstation_program(path) else None
    if lower_path.endswith(".st"):
        return Console.SNES if is_sufami_turbo_game(path) else None
    if lower_path.endswith(".zip"):
        return _console_for_archive(path)
    if lower_path.endswith((".bin", ".md")) and _is_mega_drive_game(_read_start(path, 0x110)):
        return Console.MEGA_DRIVE
    if lower_path.endswith((*CD_IMAGE_EXTENSIONS, ".bin")):
        track = first_data_track(path)
        disc = None if track is None else identify_disc(track)
        return None if disc is None else _CONSOLES_BY_DISC.get(disc)
    return None


def is_console_file(path: str) -> bool:
    """Whether the file is a game (or a CD image of one) for one of Mednafen's consoles."""
    return console_for_file(path) is not None


# The PlayStation's BIOS for each region.
_PLAYSTATION_JAPAN = Firmware("PlayStation", "scph5500.bin")
_PLAYSTATION_AMERICA = Firmware("PlayStation", "scph5501.bin")
_PLAYSTATION_EUROPE = Firmware("PlayStation", "scph5502.bin")


def needed_firmware(path: str) -> Firmware | None:
    """The BIOS file that the file's console needs to run it, or None when it needs none (or is not
    a console's file)."""
    lower_path = path.lower()
    if lower_path.endswith(".fds"):
        return Firmware("Famicom Disk System", "disksys.rom")
    if lower_path.endswith(".lnx"):
        return Firmware("Atari Lynx", "lynxboot.img")
    if lower_path.endswith((".exe", ".psx")):
        # Mednafen runs a program, which has no region, on its default model.
        return _PLAYSTATION_JAPAN if is_playstation_program(path) else None
    if not lower_path.endswith((*CD_IMAGE_EXTENSIONS, ".bin")):
        return None
    if lower_path.endswith(".bin") and _is_mega_drive_game(_read_start(path, 0x110)):
        return None
    track = first_data_track(path)
    disc = None if track is None else identify_disc(track)
    if track is None or disc is None:
        return None
    if disc is Disc.PLAYSTATION:
        return _playstation_firmware(track)
    if disc is Disc.SATURN:
        return _saturn_firmware(track)
    if disc is Disc.PC_ENGINE:
        return Firmware("PC Engine CD", "syscard3.pce")
    if disc is Disc.GAMES_EXPRESS:
        return Firmware("PC Engine CD", "gecard.pce")
    if disc is Disc.PC_FX:
        return Firmware("PC-FX", "pcfx.rom")
    return None


def _playstation_firmware(track: DataTrack) -> Firmware:
    """The BIOS of the region that Mednafen finds for the disc (CalcDiscSCEx in its psx.cpp): from
    the name of the program SYSTEM.CNF starts (SLUS_012.34), else from the licence text in the
    system area."""
    system_area = track.read(4, 8)
    firmware = _region_by_program(track) or _region_by_licence(system_area[:0x48])
    if firmware is None or firmware is _PLAYSTATION_JAPAN:
        # The Japanese BIOS takes only its own system area: other discs run on the American one.
        text = b" " * 10 + b"Licensed  by" + b" " * 10 + b"Sony Computer Entertainment Inc."
        japanese = (
            system_area[:0x41] in (text + b"\x00", text + b"\n")
            and zlib.crc32(system_area[0x800 : 0x800 + 0x3278]) == 0x0069C087
        )
        return _PLAYSTATION_JAPAN if japanese else _PLAYSTATION_AMERICA
    return firmware


def _region_by_program(track: DataTrack) -> Firmware | None:
    sector = root_directory(track).get("SYSTEM.CNF")
    if sector is None:
        return None
    text = track.read(sector).decode("latin-1").upper()
    _, found, rest = text.partition("BOOT")
    rest = rest.lstrip(" \t")
    if not found or not rest.startswith("="):
        return None
    rest = rest[1:].lstrip(" \t")
    if not rest.startswith("CDROM:"):
        return None
    program = rest[len("CDROM:") :].lstrip("\\")
    for separator in "_.;":
        program = program.partition(separator)[0]
    if len(program) != 4 or program[0] != "S" or program[1] not in "CLI":
        return None
    return {
        "E": _PLAYSTATION_EUROPE,
        "U": _PLAYSTATION_AMERICA,
        "K": _PLAYSTATION_JAPAN,
        "B": _PLAYSTATION_JAPAN,
        "P": _PLAYSTATION_JAPAN,
    }.get(program[2])


def _region_by_licence(text: bytes) -> Firmware | None:
    licence = bytes(c for c in text if 0x20 < c < 0x80).lower()
    if b"licensedby" not in licence:
        return None
    if b"america" in licence:
        return _PLAYSTATION_AMERICA
    if b"europe" in licence:
        return _PLAYSTATION_EUROPE
    return _PLAYSTATION_JAPAN


def _saturn_firmware(track: DataTrack) -> Firmware:
    """The BIOS of the first of the disc's regions in Mednafen's order (region_strings in its
    ss.cpp); without any, the Japanese, its default."""
    # REVIEW: Mednafen also takes only the regions whose security code is on the disc.
    regions = track.read(0)[0x40:0x50].decode("latin-1")
    for region in "UJKEBTAL":
        if region in regions:
            japanese = region in "JT"
            return Firmware("Saturn", "sega_101.bin" if japanese else "mpr-17933.bin")
    return Firmware("Saturn", "sega_101.bin")


def missing_firmware(path: str, roms_dir: str) -> Firmware | None:
    """The BIOS file that the file needs, when it is in none of the places the plugin looks for it;
    None when it is there, or none is needed."""
    firmware = needed_firmware(path)
    if firmware is None:
        return None
    folders = [roms_dir]
    try:
        with os.scandir(roms_dir) as entries:
            folders += [entry.path for entry in entries if entry.is_dir()]
    except OSError:
        pass
    folders.append(os.path.dirname(path))
    for folder in folders:
        try:
            if any(name.lower() == firmware.name for name in os.listdir(folder)):
                return None
        except OSError:
            pass
    return firmware
