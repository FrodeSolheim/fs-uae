"""WHDLoad archives (`.lha`) as game variants: the file list, the variant UUID, the WHDLoad
arguments, and the values the archive's name gives.

The file list and the UUID follow FS-UAE Launcher's old WHDLoad importer, so that an archive gives
the variant it was imported as. The slave and the arguments are found as FS-UAE 5 finds them
(`fsuae/whdload/runpreparation.py`).
"""

import hashlib
import json
import urllib.parse
from dataclasses import dataclass
from typing import Any

from lhafile import LhaFile

from .amigaicon import AmigaIconError, read_tool_types
from .variant import variant_uuid

# The arguments come from the one icon whose SLAVE= tool type names a slave in the archive. Of
# several such icons: the one giving the arguments asked for (an earlier version's), else the one
# named after its drawer (`Game/Game.info`), else all of them if they give the same arguments.
FROM_ICON = "icon"
# Otherwise: the first slave (fewest path components, then alphabetical), with PRELOAD. A guess,
# to be checked by a person.
DEFAULT = "default"


class NotAWHDLoadArchiveError(ValueError):
    """The archive has no slave, or is a bootable hard drive archive."""


@dataclass(frozen=True)
class WHDLoadArguments:
    # The WHDLoad arguments, starting with the slave (`whdload_args`).
    arguments: str
    # FROM_ICON or DEFAULT.
    source: str
    # The icons whose SLAVE= tool type names a slave in the archive.
    icons: list[str]


@dataclass(frozen=True)
class WHDLoadArchive:
    # `file_list`: {"name", "sha1", "size", "comment"} for each file, {"name"} for each empty
    # directory, names under DH0/, sorted by name.
    file_list: list[dict[str, Any]]
    uuid: str
    arguments: WHDLoadArguments


def read_whdload_archive(path: str, preferred_arguments: str = "") -> WHDLoadArchive:
    """Reads a WHDLoad archive. When several icons name a slave, the one whose arguments are
    `preferred_arguments` (ignoring case and spaces; the earlier version's) is chosen. Raises
    `NotAWHDLoadArchiveError`, and lhafile's errors for an archive that cannot be read."""
    with open(path, "rb") as f:
        archive = LhaFile(f)
        names = {info.filename for info in archive.infolist()}
        uaem_names = any(name.endswith(".uaem") for name in names)
        entries: list[tuple[str, str]] = []
        icons: dict[str, bytes] = {}
        for info in archive.infolist():
            name = info.filename
            if name.endswith(".uaem"):
                continue
            comment = _comment(info.comment)
            if name + ".uaem" in names:
                # FS-UAE's metadata file: protection bits, date and the comment, URL-quoted.
                metadata = archive.read(name + ".uaem").decode("UTF-8").split("\n")[0].strip()
                comment = urllib.parse.unquote(metadata[32:])
            if name.lower().endswith(".info"):
                # Icons are not part of the variant: they often differ between copies of the
                # same install, and are not needed to run it.
                icons[name] = archive.read(name)
                continue
            if entries and entries[-1][0].endswith("/") and name.startswith(entries[-1][0]):
                # A directory is listed only when it is empty.
                del entries[-1]
            entries.append((name, comment))
        entries.sort()

        file_list: list[dict[str, Any]] = []
        sha1s = []
        for name, comment in entries:
            if name.endswith("/"):
                file_list.append({"name": "DH0/" + name})
                continue
            data = archive.read(name)
            sha1 = hashlib.sha1(data).hexdigest()
            sha1s.append(sha1)
            name = name.replace("\\", "/")
            if uaem_names:
                name = urllib.parse.unquote(name)
            item: dict[str, Any] = {"name": "DH0/" + name, "sha1": sha1, "size": len(data)}
            if comment:
                item["comment"] = comment
            file_list.append(item)

    slaves = [item["name"][4:] for item in file_list if item["name"].lower().endswith(".slave")]
    if not slaves:
        raise NotAWHDLoadArchiveError(f"{path}: no slave")
    if any(item["name"].lower() == "dh0/s/startup-sequence" for item in file_list):
        raise NotAWHDLoadArchiveError(f"{path}: a root-level S/Startup-Sequence")
    return WHDLoadArchive(
        file_list, variant_uuid(sha1s), _arguments(slaves, icons, preferred_arguments)
    )


def whdload_variant_values(archive_name: str, archive: WHDLoadArchive) -> dict[str, str]:
    """The values of the variant made from an archive, from the archive and from its name (without
    `.lha`, as `Game_v1.3_AGA_0042`): the name, the version and markers after it."""
    parts = archive_name.split("_")
    name, markers = parts[0], parts[1:]
    file_list_json = json.dumps(archive.file_list, sort_keys=True)
    values = {
        "platform": "Amiga",
        "_type": "2",
        "x_name": f"{name} ({', '.join(['Amiga', 'WHDLoad', *markers])})",
        "variant_name": ", ".join(["WHDLoad", *markers]),
        "file_list": file_list_json,
        "whdload_args": archive.arguments.arguments,
        "dh0_sha1": hashlib.sha1(file_list_json.encode("UTF-8")).hexdigest(),
        "kickstart": "2.0+",
        "fast_memory": "8192",
        "whdload_archive": archive_name,
    }
    if "MT32" in markers:
        values["serial_port"] = "midi://mt32"
    if "AGA" in markers or "CD32" in markers:
        values["chipset"] = "AGA"
    if "NTSC" in markers:
        values["video_standard"] = "NTSC"
    return values


def _arguments(slaves: list[str], icons: dict[str, bytes], preferred: str) -> WHDLoadArguments:
    slaves.sort(key=lambda path: (path.count("/"), path.lower()))
    by_lower = {slave.lower(): slave for slave in slaves}
    found = []
    for icon_path, data in sorted(icons.items()):
        try:
            arguments = _icon_arguments(read_tool_types(data))
        except AmigaIconError:
            continue
        if arguments is None:
            continue
        slave_arg, other = arguments
        directory = icon_path.rpartition("/")[0]
        slave_path = f"{directory}/{slave_arg}" if directory else slave_arg
        if slave_path.replace("\\", "/").lower() in by_lower:
            found.append((icon_path, [_quote(slave_arg), *other]))
    icon_paths = [icon_path for icon_path, _ in found]
    names = [slave.rpartition("/")[2].lower() for slave in slaves]
    if len({tuple(arguments) for _, arguments in found}) > 1:
        preferred_found = [item for item in found if _same_arguments(item[1], preferred)]
        if preferred_found:
            found = preferred_found
        else:
            found = [item for item in found if _drawer_icon(item[0])]
    if found and len({tuple(arguments) for _, arguments in found}) == 1:
        return WHDLoadArguments(" ".join(found[0][1]), FROM_ICON, icon_paths)
    slave = slaves[0]
    name = slave.rpartition("/")[2]
    first = _quote(slave if names.count(name.lower()) > 1 else name)
    return WHDLoadArguments(f"{first} PRELOAD", DEFAULT, icon_paths)


def _same_arguments(arguments: list[str], other: str) -> bool:
    return " ".join(arguments).lower().split() == other.lower().split()


def _drawer_icon(icon_path: str) -> bool:
    """Whether the icon is named after the drawer it is in (`Game/Game.info`)."""
    parts = icon_path.split("/")
    return len(parts) >= 2 and parts[-1].lower() == parts[-2].lower() + ".info"


def _icon_arguments(tool_types: list[str]) -> tuple[str, list[str]] | None:
    """The WHDLoad arguments in an icon's tool types: (the SLAVE= value, the other arguments), or
    None without a SLAVE= tool type. Tool types are cut at `;` comments, disabled ones (in
    parentheses) are left out, as are other tool types starting with `***` (`*** Colors ROMIcon
    ***`), and NewIcons image data (from `*** DON'T EDIT THE FOLLOWING LINES!! ***` on) is not
    arguments. Raises `AmigaIconError` for a tool type with binary data."""
    slave = None
    arguments = []
    for tool_type in tool_types:
        if tool_type.lstrip().startswith("***"):
            if "DON'T EDIT" in tool_type.upper():
                break
            continue
        tool_type = tool_type.split(";", 1)[0].strip()
        if not tool_type or tool_type.startswith("("):
            continue
        if any(ord(c) < 0x20 or 0x7F <= ord(c) < 0xA0 for c in tool_type):
            raise AmigaIconError(f"tool type with binary data: {tool_type!r}")
        if tool_type.lower().startswith("slave="):
            if slave is None:
                slave = tool_type[6:].strip().strip('"')
        else:
            arguments.append(_quote_tool_type(tool_type))
    if not slave:
        return None
    return slave, arguments


def _comment(comment: str | bytes | None) -> str:
    # lhafile gives a comment from a comment extended header as bytes.
    if comment is None:
        return ""
    if isinstance(comment, bytes):
        return comment.decode("ISO-8859-1")
    return comment


def _quote(arg: str) -> str:
    """An AmigaDOS argument, quoted when it has spaces (`*` escapes inside quotes)."""
    if " " not in arg:
        return arg
    return '"' + arg.replace("*", "**").replace('"', '*"') + '"'


def _quote_tool_type(tool_type: str) -> str:
    """A tool type as an argument: `KEY=value with spaces` becomes `KEY="value with spaces"`."""
    if " " not in tool_type or '"' in tool_type:
        return tool_type
    key, sep, value = tool_type.partition("=")
    return f'{key}="{value}"' if sep else f'"{tool_type}"'
