"""The volumes and devices of a configuration's hard drives, as UAE's options give them, and the
Shared volume a configuration with shared_volume = 1 gets when it starts (SharedVolume in
uae/config/settings.py): the data folder's Shared folder as the volume Shared: on the next free DH
device, after the other hard drives, not bootable; none when the configuration has a volume called
Shared of its own (Amiga Forever's systems mount its Shared folder so), which it keeps.

The options, as WinUAE writes them (a path may itself have commas and colons, so only the fields
before it are read):

- filesystem2 = <access>,<device>:<volume>:<path>,<boot priority>
- filesystem = <access>,<volume>:<path> (no device name)
- uaehf<n> = <kind>,<access>,<device>:<volume>:<path>,... (a folder; for a hard file, the device)
- hardfile2 = <access>,<device>:<path>,... and hardfile = ... (a device, no volume)"""

import re
from collections.abc import Iterable

SHARED_VOLUME = "Shared"
# Not bootable: the Amiga boots from its floppy or its own hard drives, as before.
SHARED_BOOT_PRIORITY = -128

_UAEHF = re.compile(r"uaehf\d+")


def _fields(value: str, count: int) -> list[str]:
    """The value's first count comma-separated fields (the last one with the rest)."""
    return value.split(",", count - 1)


def volume_names(options: Iterable[tuple[str, str]]) -> list[str]:
    """The volume names the hard drive options give, in order."""
    names = []
    for key, value in options:
        if key == "filesystem2":
            fields = _fields(value, 2)
            if len(fields) == 2 and fields[1].count(":") >= 2:
                names.append(fields[1].split(":", 2)[1])
        elif key == "filesystem":
            fields = _fields(value, 2)
            if len(fields) == 2 and ":" in fields[1]:
                names.append(fields[1].split(":", 1)[0])
        elif _UAEHF.fullmatch(key):
            fields = _fields(value, 3)
            if len(fields) == 3 and fields[0] == "dir" and fields[2].count(":") >= 2:
                names.append(fields[2].split(":", 2)[1])
    return names


def volume_folders(options: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """The (volume name, folder) of each folder the hard drive options mount, in order, the paths
    as the options give them (perhaps relative to the configuration's base folder)."""
    folders = []
    for key, value in options:
        if key == "filesystem2":
            fields = _fields(value, 2)
            if len(fields) == 2 and fields[1].count(":") >= 2:
                _, name, path = fields[1].split(":", 2)
                folders.append((name, _path_before_options(path)))
        elif key == "filesystem":
            fields = _fields(value, 2)
            if len(fields) == 2 and ":" in fields[1]:
                name, path = fields[1].split(":", 1)
                folders.append((name, path))
        elif _UAEHF.fullmatch(key):
            fields = _fields(value, 3)
            if len(fields) == 3 and fields[0] == "dir" and fields[2].count(":") >= 2:
                _, name, path = fields[2].split(":", 2)
                folders.append((name, _path_before_options(path)))
    return folders


def _path_before_options(text: str) -> str:
    """The path at the start of the rest of a filesystem2 or uaehf value: up to the first field
    after it that is a whole number, the boot priority (uaehf has more fields after it), so that a
    path may have commas of its own, unless one is followed by a number."""
    parts = text.split(",")
    for i in range(1, len(parts)):
        if re.fullmatch(r"-?\d+", parts[i].strip()):
            return ",".join(parts[:i])
    return text


def device_names(options: Iterable[tuple[str, str]]) -> set[str]:
    """The device names (DH0, ...) the hard drive options use, upper case."""
    devices = set()
    for key, value in options:
        if key in ("filesystem2", "hardfile2", "hardfile"):
            fields = _fields(value, 2)
            if len(fields) == 2 and ":" in fields[1]:
                devices.add(fields[1].split(":", 1)[0].upper())
        elif _UAEHF.fullmatch(key):
            fields = _fields(value, 3)
            if len(fields) == 3 and ":" in fields[2]:
                devices.add(fields[2].split(":", 1)[0].upper())
    return devices


def has_volume(options: Iterable[tuple[str, str]], name: str) -> bool:
    """Whether the options mount a volume of the name (case ignored, as AmigaOS compares names)."""
    return any(volume.casefold() == name.casefold() for volume in volume_names(options))


def next_device(options: Iterable[tuple[str, str]]) -> str:
    """The first DH<n> device that the options do not use."""
    used = device_names(options)
    n = 0
    while f"DH{n}" in used:
        n += 1
    return f"DH{n}"


def shared_volume_option(options: list[tuple[str, str]], folder: str) -> tuple[str, str] | None:
    """The option that mounts the folder as the read-write volume Shared: on the next free DH
    device, not bootable, to come after the options' other hard drives; None when the options have
    a volume called Shared of their own."""
    if has_volume(options, SHARED_VOLUME):
        return None
    device = next_device(options)
    return ("filesystem2", f"rw,{device}:{SHARED_VOLUME}:{folder},{SHARED_BOOT_PRIORITY}")
