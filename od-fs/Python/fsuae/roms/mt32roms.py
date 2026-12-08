"""The MT-32 and CM-32L ROMs: which of them the MT-32 ROM folder has, by the file names the
emulation core loads them by (midiemu.cpp), and the ROMs known by their contents, with the name each
is imported under. The checksums are Munt's (ROMInfo.cpp in od-fs/3rdparty/mt32emu), the complete
images only: split dumps are not imported."""

import os
from dataclasses import dataclass

# The folders the core looks for in the ROMs directory, the first that exists (midiemu.cpp).
FOLDER_NAMES = ("MT-32", "mt32-roms")


@dataclass(frozen=True)
class MT32Rom:
    """A ROM of a synthesizer: found in the folder under one of names (a file <name>.rom, its name
    in capitals, or the two halves <name>_a.rom and <name>_b.rom), or as all of the files of one of
    pairs (a ROM in two files)."""

    id: str
    name: str
    model: str
    names: tuple[str, ...]
    pairs: tuple[tuple[str, str], ...] = ()


MT32_MODEL = "Roland MT-32"
CM32L_MODEL = "Roland CM-32L"

MT32_CONTROL = MT32Rom(
    "mt32-control",
    "MT-32 control ROM",
    MT32_MODEL,
    (
        "mt32_control",
        "ctrl_mt32",
        "ctrl_mt32_1_07",
        "ctrl_mt32_1_06",
        "ctrl_mt32_1_05",
        "ctrl_mt32_1_04",
        "ctrl_mt32_bluer",
        "ctrl_mt32_2_04",
        "ctrl_mt32_2_07",
        "ctrl_mt32_2_06",
        "ctrl_mt32_2_03",
    ),
)
MT32_PCM = MT32Rom(
    "mt32-pcm",
    "MT-32 PCM ROM",
    MT32_MODEL,
    ("pcm_mt32", "mt32_pcm"),
    (("pcm_mt32_l", "pcm_mt32_h"),),
)
CM32L_CONTROL = MT32Rom(
    "cm32l-control",
    "CM-32L control ROM",
    CM32L_MODEL,
    ("cm32l_control", "ctrl_cm32l", "ctrl_cm32ln_1_00", "ctrl_cm32l_1_02", "ctrl_cm32l_1_00"),
)
CM32L_PCM = MT32Rom(
    "cm32l-pcm",
    "CM-32L PCM ROM",
    CM32L_MODEL,
    ("pcm_cm32l", "cm32l_pcm"),
    (("pcm_mt32", "pcm_cm32l_h"),),
)

MT32_ROMS = (MT32_CONTROL, MT32_PCM, CM32L_CONTROL, CM32L_PCM)

# The complete images Munt knows, by SHA-1: the ROM and the name it is imported under (Munt's own,
# which the core loads it by).
KNOWN_ROMS: dict[str, tuple[MT32Rom, str]] = {
    "5a5cb5a77d7d55ee69657c2f870416daed52dea7": (MT32_CONTROL, "ctrl_mt32_1_04"),
    "e17a3a6d265bf1fa150312061134293d2b58288c": (MT32_CONTROL, "ctrl_mt32_1_05"),
    "a553481f4e2794c10cfe597fef154eef0d8257de": (MT32_CONTROL, "ctrl_mt32_1_06"),
    "b083518fffb7f66b03c23b7eb4f868e62dc5a987": (MT32_CONTROL, "ctrl_mt32_1_07"),
    "7b8c2a5ddb42fd0732e2f22b3340dcf5360edf92": (MT32_CONTROL, "ctrl_mt32_bluer"),
    "5837064c9df4741a55f7c4d8787ac158dff2d3ce": (MT32_CONTROL, "ctrl_mt32_2_03"),
    "2c16432b6c73dd2a3947cba950a0f4c19d6180eb": (MT32_CONTROL, "ctrl_mt32_2_04"),
    "2869cf4c235d671668cfcb62415e2ce8323ad4ed": (MT32_CONTROL, "ctrl_mt32_2_06"),
    "47b52adefedaec475c925e54340e37673c11707c": (MT32_CONTROL, "ctrl_mt32_2_07"),
    "73683d585cd6948cc19547942ca0e14a0319456d": (CM32L_CONTROL, "ctrl_cm32l_1_00"),
    "a439fbb390da38cada95a7cbb1d6ca199cd66ef8": (CM32L_CONTROL, "ctrl_cm32l_1_02"),
    "dc1c5b1b90a4646d00f7daf3679733c7badc7077": (CM32L_CONTROL, "ctrl_cm32ln_1_00"),
    "f6b1eebc4b2d200ec6d3d21d51325d5b48c60252": (MT32_PCM, "pcm_mt32"),
    "289cc298ad532b702461bfc738009d9ebe8025ea": (CM32L_PCM, "pcm_cm32l"),
}


def mt32_rom_dir(roms_dir: str) -> str:
    """The MT-32 ROM folder the core uses: the first of FOLDER_NAMES in the ROMs directory that
    exists, or MT-32 when none does (where ROMs are imported to)."""
    for name in FOLDER_NAMES:
        path = os.path.join(roms_dir, name)
        if os.path.isdir(path):
            return path
    return os.path.join(roms_dir, FOLDER_NAMES[0])


def _has_file(names: set[str], name: str) -> bool:
    return (
        f"{name}.rom" in names
        or f"{name}.rom".upper() in names
        or {f"{name}_a.rom", f"{name}_b.rom"} <= names
    )


def found_roms(folder: str) -> set[str]:
    """The ids of the ROMs the folder has."""
    try:
        names = set(os.listdir(folder))
    except OSError:
        return set()
    return {
        rom.id
        for rom in MT32_ROMS
        if any(_has_file(names, name) for name in rom.names)
        or any(all(_has_file(names, name) for name in pair) for pair in rom.pairs)
    }
