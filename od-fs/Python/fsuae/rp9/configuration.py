"""The configuration an RP9 package makes: what its manifest decides, as explicit settings on the
base model for its system, with the package's disks as package paths.

`package_configuration` is a pure function of the package (as read by fsuae.rp9.package) and the
ROM lookup (hardware.find_rom in FS-UAE, a stand-in in the tests): it reads no disks and writes
nothing but the log, where it says what of the manifest it does not apply (the compatibility
flags, the CPU's speed, JIT, silent drives, the clip, other peripherals, values it does not know).
A package it cannot make a configuration for is refused with an RP9Error that says why.
"""

import logging
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from uae.config.configuration import Configuration, Edit, Set
from uae.config.liveoperations import DRIVE_DISABLED, FLOPPY_DRIVES, SWAP_LIST_SIZE
from uae.config.roms import MODEL_ROMS
from uae.config.settings import (
    CPU_MODELS,
    FloppyDrive,
    JoystickPort,
    SwapList,
    VideoStandard,
)

from fsuae.rp9.package import (
    Item,
    Medium,
    NotAnRP9PackageError,
    RP9Error,
    RP9Package,
)
from fsuae.rp9.paths import package_path

logger = logging.getLogger(__name__)

# The path of the first of the WinUAE ROM IDs that the ROM scan found, "" for none
# (hardware.find_rom).
FindROM = Callable[[tuple[int, ...]], str]


class UnsupportedError(RP9Error):
    """The package needs what FS-UAE cannot run yet. what names it ("a CD32", "a hard drive")."""

    def __init__(self, path: str, what: str) -> None:
        super().__init__(path, f"needs {what}, which is not supported")
        self.what = what


class KickstartMissingError(RP9Error):
    """The Kickstart the package needs was not found; kickstart is its name."""

    def __init__(self, path: str, kickstart: str) -> None:
        super().__init__(path, f"needs {kickstart}, which was not found")
        self.kickstart = kickstart


class NothingToRunError(RP9Error):
    """The package has no disks to run (a video, or a picture-only entry)."""

    def __init__(self, path: str) -> None:
        super().__init__(path, "has nothing to run")


# The base model for each system the manifests name (an A2000 is an A500, which FS-UAE has).
SYSTEM_MODELS = {
    "a-500": "A500",
    "a-2000": "A500",
    "a-500plus": "A500+",
    "a-600": "A600",
    "a-1000": "A1000",
    "a-1200": "A1200",
    "a-3000": "A3000",
    "a-4000": "A4000",
    "a-4xxx": "A4000",
}


# The systems FS-UAE cannot run yet, by the names the user is told they need.
UNSUPPORTED_SYSTEMS = {
    "a-walker": "the Amiga Walker",
    "a-aros": "AROS",
    "a-cdtv": "a CDTV",
    "a-cd32": "a CD32",
}

# The media FS-UAE cannot run yet, by the names the user is told they need. The keys are the media
# elements' names as Amiberry reads them (rp9_manifest.cpp: floppy, harddrive, cd, tape, snapshot);
# Amiga Forever 11's manifests have only floppy and harddrive.
UNSUPPORTED_MEDIA = {
    "harddrive": "a hard drive",
    "cd": "a CD",
    "tape": "a tape",
    "snapshot": "a snapshot",
}


def _system_name(system: str) -> str:
    return UNSUPPORTED_SYSTEMS.get(system) or f"the system {system or '(none)'}"


def _check_supported(package: RP9Package) -> None:
    """Refuses a package that needs what FS-UAE cannot run yet: a boot disk (from Amiga Forever's
    Shared folder), media other than floppies, or add-ons. These come before a package with no
    floppies, which has nothing to run, so that the user is told what it needs."""
    manifest = package.manifest
    if manifest.configuration.boot is not None:
        raise UnsupportedError(package.path, "a boot disk from Amiga Forever's Shared folder")
    for medium in (*manifest.media.hard_drives, *manifest.media.others):
        what = UNSUPPORTED_MEDIA.get(medium.kind) or f"the medium {medium.kind}"
        raise UnsupportedError(package.path, what)
    if manifest.addons:
        raise UnsupportedError(package.path, "add-ons")


@dataclass(frozen=True)
class Kickstart:
    """A Kickstart a manifest asks for: its name (what the user is told is missing) and its WinUAE
    ROM IDs (rommgr.cpp), several only for dumps of the same Kickstart."""

    name: str
    ids: tuple[int, ...]


def _model_kickstart(model_id: str) -> Kickstart:
    roms = MODEL_ROMS[model_id]
    return Kickstart(roms.name, roms.kickstart)


# The Kickstarts by the manifests' codes: the variant for a model where it has its own (else the
# one under None). The model's own Kickstarts are MODEL_ROMS', so that they are recognised as such.
# REVIEW: Kickstart 3.1 on an A500, A500+ or A600 is 40.063 (ID 14), the only one for them, not
# 40.068; and 2.05 is the A600's 37.350 (ID 10) only, as the A600 model's, not the older 37.299 and
# 37.300 (IDs 8 and 9) Amiberry also tries.
KICKSTARTS: dict[str, dict[str | None, Kickstart]] = {
    # PAL first (NTSC first for an NTSC title: _KICKSTART_110_NTSC).
    "110": {None: Kickstart("Kickstart 1.1 (31.034)", (3, 2))},
    "120": {None: _model_kickstart("A1000")},
    "130": {
        None: _model_kickstart("A500"),
        "A3000": Kickstart("Kickstart 1.3 (34.005) A3000", (32,)),
    },
    "204": {
        None: _model_kickstart("A500+"),
        "A3000": Kickstart("Kickstart 2.04 (37.175) A3000", (71,)),
    },
    "205": {None: _model_kickstart("A600")},
    "300": {
        None: Kickstart("Kickstart 3.0 (39.106) A1200", (11,)),
        "A4000": Kickstart("Kickstart 3.0 (39.106) A4000", (12,)),
    },
    "310": {
        None: Kickstart("Kickstart 3.1 (40.063)", (14,)),
        "A1200": _model_kickstart("A1200"),
        "A3000": _model_kickstart("A3000"),
        "A4000": _model_kickstart("A4000"),
    },
}


_KICKSTART_110_NTSC = Kickstart("Kickstart 1.1 (31.034)", (2, 3))


def package_configuration(package: RP9Package, find_rom: FindROM) -> Configuration:
    """A new configuration for the package's title, as explicit settings on the model for its
    system: its Kickstart (the ROM found, unless it is the model's own), CPU and FPU, memory, floppy
    drives, joystick port and video standard, and its disks in the order of their priorities in the
    enabled drives, DF0 first, and all of them in the swap list (the first 20), as package paths.
    What it does not apply is logged, once. Raises UnsupportedError (also for a boot disk, media
    other than floppies and add-ons), KickstartMissingError, NothingToRunError or
    NotAnRP9PackageError (a disk the manifest names is not in the package)."""
    path = package.path
    configuration = package.manifest.configuration
    model_id = SYSTEM_MODELS.get(configuration.system)
    if model_id is None:
        raise UnsupportedError(path, _system_name(configuration.system))
    _check_supported(package)
    disks = _disks(package)
    if not disks:
        raise NothingToRunError(path)
    config = Configuration(model_id)
    config.apply(_kickstart_edit(package, model_id, find_rom))
    # The peripherals by kind (cpu, floppy, …).
    peripherals: dict[str, list[Item]] = {}
    for peripheral in configuration.peripherals:
        peripherals.setdefault(peripheral.text, []).append(peripheral)
    not_applied = [f"compatibility {flag}" for flag in configuration.compatibility]
    not_applied.extend(
        f"peripheral {_described(peripheral)}"
        for peripheral in configuration.peripherals
        if peripheral.text not in APPLIED_PERIPHERALS
    )
    # Each step adds what it does not apply to not_applied.
    config.apply(_cpu_edit(peripherals.get("cpu", []), not_applied))
    # After the CPU: the core's cpu_model resets the FPU.
    config.apply(_fpu_edit(config, peripherals.get("fpu", []), not_applied))
    config.apply(_memory_edit(config, configuration.ram, "a-501" in peripherals, not_applied))
    config.apply(_drives_edit(config, peripherals.get("floppy", []), not_applied))
    config.apply(_joystick_edit(config, peripherals.get("input-joystick", []), not_applied))
    config.apply(_video_edit(config, configuration.video, not_applied))
    package_file = os.path.abspath(path)
    # The drives enabled: DF0 and the drives the manifest lists (the others are disabled).
    drives = [n for n in FLOPPY_DRIVES if FloppyDrive(n).drive_type(config) != DRIVE_DISABLED]
    paths = [package_path(package_file, disk) for disk in disks]
    config.apply(
        Edit.combine(
            *(
                FloppyDrive(drive).edit(config, path)
                for drive, path in zip(drives, paths, strict=False)
            )
        )
    )
    # All the disks in the swap list, as many as it has places.
    config.apply(SwapList().edit(config, paths[:SWAP_LIST_SIZE]))
    if len(disks) > SWAP_LIST_SIZE:
        not_applied.append(f"swap list {', '.join(disks[SWAP_LIST_SIZE:])}")
    if configuration.clip is not None:
        not_applied.append("clip")
    not_applied.extend(package.manifest.warnings)
    if not_applied:
        logger.info("%s: not applied: %s", path, ", ".join(not_applied))
    return config


# The peripherals the configuration has (others are logged as not applied, as are the compatibility
# flags, the CPU's speed and the clip).
APPLIED_PERIPHERALS = frozenset({"a-501", "cpu", "fpu", "floppy", "input-joystick"})


# The FPUs the core knows (fpu_model).
FPU_MODELS = ("68881", "68882", "68040", "68060")


def _cpu_edit(cpus: Sequence[Item], not_applied: list[str]) -> Edit:
    """The cpu peripheral's type as the CPU model (with 32-bit addressing above the 68020)."""
    sets: dict[str, str] = {}
    for peripheral in cpus:
        cpu = peripheral.get("type")
        if cpu in CPU_MODELS:
            sets["cpu_model"] = cpu
            if int(cpu) > 68020:
                sets["cpu_24bit_addressing"] = "false"
        elif cpu is not None:
            not_applied.append(f"cpu type={cpu}")
        not_applied.extend(
            f"cpu {key}={value}" for key, value in peripheral.attributes if key != "type"
        )
    return Edit.of(*(Set(key, value) for key, value in sets.items()))


def _fpu_edit(config: Configuration, fpus: Sequence[Item], not_applied: list[str]) -> Edit:
    """The fpu peripheral's type as the FPU (config has the CPU already)."""
    fpu = ""
    for peripheral in fpus:
        fpu = peripheral.get("type") or ""
        if fpu not in FPU_MODELS:
            not_applied.append(f"fpu type={fpu}")
            fpu = ""
    if not fpu:
        return Edit.of()
    if _cpu(config) < 68020:
        # The core has no FPU with a 68000 or 68010 (fixup_cpu).
        not_applied.append(f"fpu type={fpu} (needs a 68020 or later)")
        return Edit.of()
    return Edit.of(Set("fpu_model", fpu))


# The floppy drive types (floppy<n>type) by the floppy peripheral's type.
DRIVE_TYPES = {"dd": "0", "hd": "1"}


def _drives_edit(config: Configuration, floppies: Sequence[Item], not_applied: list[str]) -> Edit:
    """Each floppy peripheral's unit enabled with its type (dd unless it says hd), and the model's
    other drives but DF0 disabled. The manifests list only the drives a title needs beyond DF0 (DF1
    and up; DF0 itself only to make it an HD drive), so a title that lists none had only DF0 where
    it was tested, which also leaves a 512 KB Amiga the memory an external drive would take; its
    other disks are in the swap list. Amiberry keeps the model's drives instead."""
    edits = []
    listed = {0}
    for peripheral in floppies:
        unit = peripheral.get("unit") or ""
        drive_type = DRIVE_TYPES.get(peripheral.get("type") or "dd")
        if not unit.isdigit() or int(unit) not in FLOPPY_DRIVES or drive_type is None:
            not_applied.append(f"peripheral {_described(peripheral)}")
            continue
        listed.add(int(unit))
        edits.append(FloppyDrive(int(unit)).enable_edit(config, drive_type))
    edits.extend(
        FloppyDrive(drive).disable_edit(config)
        for drive in FLOPPY_DRIVES
        if drive not in listed and FloppyDrive(drive).drive_type(config) != DRIVE_DISABLED
    )
    return Edit.combine(*edits)


def _joystick_edit(
    config: Configuration, joysticks: Sequence[Item], not_applied: list[str]
) -> Edit:
    """A joystick in the port each input-joystick peripheral's unit names."""
    edits = []
    for peripheral in joysticks:
        unit = peripheral.get("unit")
        if unit in ("0", "1"):
            edits.append(JoystickPort(int(unit)).edit(config, "joystick"))
        else:
            not_applied.append(f"peripheral {_described(peripheral)}")
    return Edit.combine(*edits)


def _video_edit(config: Configuration, video: str, not_applied: list[str]) -> Edit:
    """The video standard, PAL or NTSC, where the manifest gives it."""
    if video == "pal":
        return VideoStandard().edit(config, "pal")
    if video == "ntsc":
        return VideoStandard().edit(config, "ntsc")
    if video:
        not_applied.append(f"video {video}")
    return Edit.of()


def _described(item: Item) -> str:
    """A configuration element for the log: its text and its attributes."""
    return " ".join([item.text, *(f"{key}={value}" for key, value in item.attributes)])


# The UAE memory options by the manifest's RAM types, with the size of the options' units.
_KB = 1024
_MB = 1024 * _KB
MEMORY_OPTIONS = {
    "chip": ("chipmem_size", 512 * _KB),
    "slow": ("bogomem_size", 256 * _KB),
    "bogo": ("bogomem_size", 256 * _KB),
    "fast": ("fastmem_size", _MB),
    "z3": ("z3mem_size", _MB),
}


def _memory_edit(
    config: Configuration, rams: Sequence[Item], a501: bool, not_applied: list[str]
) -> Edit:
    """The <ram> sizes (in bytes) as the UAE memory options, and the A501's slow memory, with what
    the model needs for them (config has the CPU already)."""
    sets: dict[str, str] = {}
    for ram in rams:
        kind = ram.get("type") or ""
        value = _memory_value(kind, ram.text)
        if value is None:
            not_applied.append(f"ram {kind}={ram.text}")
            continue
        key, units = value
        if key == "z3mem_size":
            # Zorro III memory is above the 24-bit address space.
            if _cpu(config) < 68020:
                not_applied.append(f"ram {kind}={ram.text} (needs a 68020 or later)")
                continue
            sets["cpu_24bit_addressing"] = "false"
        elif key == "chipmem_size" and units > 1 and config.get("chipset") == "ocs":
            # An OCS Agnus has 512 KB of chip memory at most; an ECS Agnus up to 2 MB.
            # REVIEW: the manifests do not say which Agnus; two of Amiga Forever's A500 titles ask
            # for 2 MB.
            sets["chipset"] = "ecs_agnus"
        sets[key] = str(units)
    # REVIEW: without an a-501, the model's slow memory stays (an A500 has 512 KB).
    # The A501 is 512 KB of slow memory where the model (or the <ram>) does not have it already.
    if a501:
        slow = sets.get("bogomem_size") or config.get("bogomem_size") or "0"
        if not slow.isdigit() or int(slow) < A501_UNITS:
            sets["bogomem_size"] = str(A501_UNITS)
    return Edit.of(*(Set(key, value) for key, value in sets.items()))


# The A501's 512 KB of slow memory, in bogomem_size's units.
A501_UNITS = 2


def _memory_value(kind: str, text: str) -> tuple[str, int] | None:
    """The UAE option and its value for a <ram> type and size, None for a type not known or a size
    the option cannot have."""
    option = MEMORY_OPTIONS.get(kind)
    size = _size(text)
    if option is None or size is None:
        return None
    key, unit = option
    if key == "chipmem_size" and size == 256 * _KB:
        # The core's chip memory below 512 KB: 0 is 256 KB.
        return key, 0
    if size % unit != 0:
        return None
    return key, size // unit


def _cpu(config: Configuration) -> int:
    model = config.get("cpu_model") or ""
    return int(model) if model.isdigit() else 68000


def _size(text: str) -> int | None:
    return int(text) if text.isdigit() else None


def _disks(package: RP9Package) -> list[str]:
    """The entry names of the package's floppies, in the order of their priorities (then the
    manifest's; none last)."""
    floppies = package.manifest.media.floppies

    def order(item: tuple[int, Medium]) -> tuple[bool, int, int]:
        index, floppy = item
        return (floppy.priority <= 0, floppy.priority, index)

    names = []
    for _, floppy in sorted(enumerate(floppies), key=order):
        entry = package.entry_name(floppy.name)
        if entry is None:
            raise NotAnRP9PackageError(package.path, f"its disk {floppy.name} is not in it")
        names.append(entry)
    return names


def _kickstart_edit(package: RP9Package, model_id: str, find_rom: FindROM) -> Edit:
    """Nothing for the model's own Kickstart (or none asked for), else the ROM found as
    kickstart_rom_file."""
    configuration = package.manifest.configuration
    code = configuration.system_rom() or package.manifest.description.system_rom
    if not code:
        return Edit.of()
    kickstart = _kickstart(package.path, code, model_id, configuration.video == "ntsc")
    if kickstart.ids == MODEL_ROMS[model_id].kickstart:
        return Edit.of()
    rom = find_rom(kickstart.ids)
    if not rom:
        raise KickstartMissingError(package.path, kickstart.name)
    return Edit.of(Set("kickstart_rom_file", rom))


def _kickstart(path: str, code: str, model_id: str, ntsc: bool) -> Kickstart:
    variants = KICKSTARTS.get(code)
    if variants is None:
        raise UnsupportedError(path, f"the Kickstart {code}")
    if code == "110" and ntsc:
        return _KICKSTART_110_NTSC
    return variants.get(model_id, variants[None])
