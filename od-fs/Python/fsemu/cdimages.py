"""The machine a CD image is for, from what is on the disc: the Amiga's CD32 and CDTV, and the
consoles Mednafen emulates (fsemu.emulatorplugins). The same file formats hold the discs of all of
them.

The images are those emulators read: .cue, .ccd and .toc sheets with their .bin or .img files, .iso
files (the data of a disc's one data track, plain or as raw sectors), raw .bin files, and .m3u lists
of these (a game's discs: the first). A disc is recognised by the first sectors of its first data
track, as the machines' own ROMs, and Mednafen, do.
"""

import os
import re
import struct
import zlib
from dataclasses import dataclass
from enum import Enum, auto

# An image's extensions, a raw .bin file's aside (it can be anything else too).
CD_IMAGE_EXTENSIONS = (".cue", ".ccd", ".toc", ".iso", ".m3u")

_SYNC = b"\x00" + b"\xff" * 10 + b"\x00"
_SECTOR = 2048
# Where the user data is in an image's sectors, by their size: after a mode 2 sector's sub-header
# when there is only that (2336); a raw sector's (2352) depends on its mode.
_DATA_OFFSETS = {2048: 0, 2336: 8, 2352: 16}
_RAW = 2352
# The sheets are small; a file given as one that is not is not read whole.
_SHEET_SIZE = 1 << 20


class Disc(Enum):
    """The machine a disc is for."""

    CD32 = auto()
    CDTV = auto()
    # An Amiga disc that does not say which machine it is for.
    AMIGA = auto()
    PLAYSTATION = auto()
    SATURN = auto()
    PC_ENGINE = auto()
    # A PC Engine disc for the Games Express card, not the System Card.
    GAMES_EXPRESS = auto()
    PC_FX = auto()
    MEGA_CD = auto()


AMIGA_DISCS = frozenset({Disc.CD32, Disc.CDTV, Disc.AMIGA})


@dataclass(frozen=True)
class DataTrack:
    """A disc's first data track: the file it is in, its first sector's offset there, and the size
    of the file's sectors (2048, 2336 or 2352, and 96 more with the subchannels)."""

    path: str
    offset: int
    sector_size: int

    def read(self, sector: int, count: int = 1) -> bytes:
        """The user data (2048 bytes a sector) from this sector of the track; less at the end of the
        file, or none if it cannot be read."""
        data = b""
        try:
            with open(self.path, "rb") as f:
                for i in range(sector, sector + count):
                    f.seek(self.offset + i * self.sector_size)
                    data += self._user_data(f.read(self.sector_size))
        except (OSError, ValueError):
            pass
        return data

    def is_mode_2(self) -> bool:
        """Whether the sectors are mode 2, as a PlayStation disc's are (not known for an image with
        only the data)."""
        try:
            with open(self.path, "rb") as f:
                f.seek(self.offset)
                start = f.read(16)
        except (OSError, ValueError):
            return False
        return self._plain_size() == 2336 or (start[:12] == _SYNC and start[15] == 2)

    def _plain_size(self) -> int:
        """The sectors' size without the subchannels (96 bytes)."""
        size = self.sector_size
        return size if size in _DATA_OFFSETS else size - 96

    def _user_data(self, sector: bytes) -> bytes:
        offset = _DATA_OFFSETS[self._plain_size()]
        if self._plain_size() == _RAW and sector[15:16] == b"\x02":
            offset += 8
        return sector[offset : offset + _SECTOR]


def identify_cd_image(path: str) -> Disc | None:
    """The machine the CD image is for, or None for a disc of another kind (an audio CD, a PC's), or
    a file that cannot be read or is not an image."""
    track = first_data_track(path)
    return None if track is None else identify_disc(track)


def identify_disc(track: DataTrack) -> Disc | None:
    """The machine the disc with this first data track is for, or None."""
    start = track.read(0)
    if start.startswith(b"SEGA SEGASATURN "):
        return Disc.SATURN
    if start.startswith(b"SEGADISCSYSTEM"):
        return Disc.MEGA_CD
    if start.startswith(b"PC-FX:Hu_CD-ROM") or start[64:96] == b"PPPPHHHHOOOOTTTTOOOO____CCCCDDDD":
        return Disc.PC_FX
    if start.startswith(_PC_ENGINE):
        return Disc.PC_ENGINE
    volume = track.read(16)
    # The volume descriptor's system identifier: "CDTV" on the CDTV's discs and most of the CD32's,
    # and "AMIGA" or "COMMODORE" on others.
    system = volume[8:40].rstrip(b" \x00")
    if volume.startswith(b"\x01CD001"):
        if system == b"PLAYSTATION":
            return Disc.PLAYSTATION
        if system.startswith((b"CD32", b"CDTV", b"COMM", b"AMIGA")):
            names = {name.upper() for name in root_directory(track)}
            # The trademark file that each machine's ROM looks for; the CD32's is in sector 21, also
            # on discs whose directory does not name it (as UAE knows them, blkdev.cpp).
            if (
                "CD32.TM" in names
                or system.startswith(b"CD32")
                or zlib.crc32(track.read(21)) == _CD32_TRADEMARK_CRC
            ):
                return Disc.CD32
            return Disc.CDTV if "CDTV.TM" in names else Disc.AMIGA
        if zlib.crc32(track.read(20)) in _GAMES_EXPRESS_CRCS:
            return Disc.GAMES_EXPRESS
    if volume[8:28] == b"HACKER CD ROM SYSTEM":
        return Disc.GAMES_EXPRESS
    if track.read(4)[10:22] == b"Licensed  by":
        return Disc.PLAYSTATION
    return None


# "This program's copyright belongs to ..." in Japanese (Shift JIS), which the System Card checks.
_PC_ENGINE = bytes.fromhex("82b182cc8376838d834f8389838082cc92988dec8ca082cd8a948eae89ef8ed0")
_CD32_TRADEMARK_CRC = 0xE56C340F
# The path tables of discs with nothing else to know them by, as Mednafen knows them (pce.cpp).
_GAMES_EXPRESS_CRCS = (0xD7B47C06, 0x86AEC522, 0xC8D1B5EF, 0x0BDBDE64)


def root_directory(track: DataTrack) -> dict[str, int]:
    """The names (without their version, ";1") in the root directory of the disc's ISO 9660 file
    system, and the sectors the files start at; none if it has no such file system."""
    volume = track.read(16)
    if len(volume) < _SECTOR or not volume.startswith(b"\x01CD001"):
        return {}
    (extent,) = struct.unpack_from("<I", volume, 156 + 2)
    (size,) = struct.unpack_from("<I", volume, 156 + 10)
    # A root directory is a few sectors: one larger than this is not looked through to its end.
    data = track.read(extent, min(-(-size // _SECTOR), 64))
    names: dict[str, int] = {}
    position = 0
    while position + 33 < len(data):
        length = data[position]
        if length == 0:
            # The rest of the sector is not used: entries do not cross sectors.
            position = (position // _SECTOR + 1) * _SECTOR
            continue
        (sector,) = struct.unpack_from("<I", data, position + 2)
        name = data[position + 33 : position + 33 + data[position + 32]]
        names[name.decode("latin-1").partition(";")[0]] = sector
        position += length
    return names


def first_data_track(path: str) -> DataTrack | None:
    """The first data track of the disc in the image (by its extension, and contents for .iso and
    .bin files), or None if it has none or cannot be read."""
    extension = os.path.splitext(path)[1].lower()
    if extension == ".m3u":
        return _m3u_data_track(path)
    if extension == ".cue":
        return _cue_data_track(path)
    if extension == ".ccd":
        return _ccd_data_track(path)
    if extension == ".toc":
        return _toc_data_track(path)
    try:
        with open(path, "rb") as f:
            raw = f.read(12) == _SYNC
    except OSError:
        return None
    if raw:
        return DataTrack(path, 0, _RAW)
    return DataTrack(path, 0, _SECTOR) if extension == ".iso" else None


def _read_sheet(path: str) -> list[str]:
    try:
        with open(path, "rb") as f:
            data = f.read(_SHEET_SIZE)
    except OSError:
        return []
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    return text.splitlines()


def _beside(sheet: str, name: str) -> str:
    """The path of a file that a sheet names."""
    return os.path.join(os.path.dirname(sheet), name)


def _m3u_data_track(path: str) -> DataTrack | None:
    for line in _read_sheet(path):
        name = line.strip()
        # A list in a list is not followed: it could be this one.
        if name and not name.startswith("#"):
            return None if name.lower().endswith(".m3u") else first_data_track(_beside(path, name))
    return None


def _frames(msf: str) -> int:
    """A time in a sheet, minutes:seconds:frames, in sectors."""
    minutes, seconds, frames = (int(part) for part in msf.split(":"))
    return (minutes * 60 + seconds) * 75 + frames


_CUE_FILE = re.compile(r'\s*FILE\s+(?:"([^"]*)"|(\S+))\s+(\S+)', re.IGNORECASE)
_CUE_TRACK = re.compile(r"\s*TRACK\s+\d+\s+(\S+)", re.IGNORECASE)
_CUE_INDEX = re.compile(r"\s*INDEX\s+(\d+)\s+(\d+:\d+:\d+)", re.IGNORECASE)


def _cue_data_track(path: str) -> DataTrack | None:
    file = ""
    # The current track's sector size (an audio track's is a raw sector's) and whether it is data.
    size = 0
    data = False
    # The sector and the offset in the file of the last index: tracks in one file can have
    # different sector sizes.
    last_sector = 0
    offset = 0
    last_size = 0
    for line in _read_sheet(path):
        if match := _CUE_FILE.match(line):
            file = match[1] if match[1] is not None else match[2]
            last_sector = offset = last_size = 0
        elif match := _CUE_TRACK.match(line):
            mode, _, mode_size = match[1].partition("/")
            data = mode.upper() != "AUDIO"
            size = int(mode_size) if mode_size.isdecimal() else _RAW
        elif (match := _CUE_INDEX.match(line)) and file:
            sector = _frames(match[2])
            offset += (sector - last_sector) * (last_size or size)
            last_sector, last_size = sector, size
            if data and int(match[1]) == 1:
                if size not in _DATA_OFFSETS and size - 96 not in _DATA_OFFSETS:
                    return None
                return DataTrack(_beside(path, file), offset, size)
    return None


def _ccd_data_track(path: str) -> DataTrack | None:
    mode = 0
    for line in _read_sheet(path):
        key, _, value = (part.strip().upper() for part in line.partition("="))
        if key.startswith("[TRACK"):
            mode = 0
        elif key == "MODE" and value.isdecimal():
            mode = int(value)
        elif key == "INDEX 1" and mode != 0 and value.isdecimal():
            base = os.path.splitext(path)[0]
            for extension in (".img", ".IMG"):
                if os.path.isfile(base + extension):
                    return DataTrack(base + extension, int(value) * _RAW, _RAW)
            return None
    return None


_TOC_TRACK = re.compile(r"\s*TRACK\s+(\w+)(\s+RW\w*)?")
_TOC_FILE = re.compile(r'\s*(?:FILE|AUDIOFILE|DATAFILE)\s+"([^"]*)"(?:\s+#(\d+))?(?:\s+(\S+))?')
_TOC_SIZES = {
    "MODE1": 2048,
    "MODE1_RAW": 2352,
    "MODE2": 2336,
    "MODE2_FORM1": 2048,
    "MODE2_FORM_MIX": 2336,
    "MODE2_RAW": 2352,
}


def _toc_data_track(path: str) -> DataTrack | None:
    size = 0
    for line in _read_sheet(path):
        if match := _TOC_TRACK.match(line):
            size = _TOC_SIZES.get(match[1], 0)
            if size and match[2]:
                size += 96
        elif size and (match := _TOC_FILE.match(line)):
            offset = int(match[2] or 0)
            if match[3] and re.fullmatch(r"\d+:\d+:\d+", match[3]):
                offset += _frames(match[3]) * size
            return DataTrack(_beside(path, match[1]), offset, size)
    return None
