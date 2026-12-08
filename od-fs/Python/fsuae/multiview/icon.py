"""Reading Amiga Workbench icons (.info files: a DiskObject, its images and texts) into a
description (fsuae.multiview.iconmodel): the icon's type, default tool, tool types and image sets,
and what could not be read. read() is the one entry point, for every kind of icon; the formats'
images are read by their own modules: planar, newicons, glowicons and pngicon (PNG icons, whose
images are left encoded, for the UI to decode).

amitools' icon package parses the DiskObject, strictly: a damaged icon is read again with the
sections after the damage switched off, so that what comes before them is still shown, and each
section dropped is listed as a problem. Nothing but data that is not an icon at all raises.
"""

from amitools.icon import IconFile

from . import glowicons, newicons, planar, pngicon
from .iconmodel import (
    MAGIC_WB,
    PALETTES,
    WORKBENCH_1_3,
    WORKBENCH_2_0,
    Icon,
    IconError,
    IconImage,
    IconType,
    ImageSet,
    Palette,
    icon_type,
)
from .planar import PlanarSet
from .pngicon import PngSet, is_png_icon

__all__ = [
    "MAGIC_WB",
    "PALETTES",
    "WORKBENCH_1_3",
    "WORKBENCH_2_0",
    "Icon",
    "IconError",
    "IconImage",
    "IconType",
    "ImageSet",
    "Palette",
    "PlanarSet",
    "PngSet",
    "is_icon",
    "is_png_icon",
    "read",
]

MAGIC = 0xE310
VERSION = 1

_DRAWER_TYPES = (IconType.DISK, IconType.DRAWER, IconType.GARBAGE)

# The parts after the images that a damaged icon is read again without, the last part in the file
# first: where each is switched off in the DiskObject (offset and size). The drawer data comes
# before the images: dropped, the images are read where they would be without it (for a pointer
# set by mistake), so not for icons that have drawer data.
_SECTIONS = (
    ("the drawer's view settings", 47, 1),
    ("the tool window", 70, 4),
    ("the tool types", 54, 4),
    ("the default tool", 50, 4),
    ("the selected image", 26, 4),
    ("the drawer data", 66, 4),
)


def is_icon(data: bytes) -> bool:
    """Whether the data starts as an icon (a DiskObject's magic number and version; the first 4
    bytes are enough)."""
    return (
        len(data) >= 4
        and int.from_bytes(data[:2]) == MAGIC
        and int.from_bytes(data[2:4]) == VERSION
    )


def read(data: bytes) -> Icon:
    """Reads an icon, or a PNG image as a PNG icon. A damaged one gives what could be read, with
    its problems.

    Raises:
        IconError: If the data is not an icon.
    """
    if data.startswith(pngicon.PNG_SIGNATURE):
        return pngicon.read(data)
    if not is_icon(data):
        raise IconError("Not an icon")
    parsed, dropped, error = _parse(data)
    if parsed is None:
        icon = Icon(icon_type(data[48]) if len(data) > 48 else IconType.UNKNOWN)
        icon.problems.append(f"Could not read the images and texts ({error})")
        return icon
    icon = Icon(icon_type(parsed.disk_object.icon_type))
    problems = icon.problems
    if dropped:
        problems.append(f"Could not read {_join(dropped[::-1])} ({error})")
    try:
        icon.default_tool = parsed.default_tool
    except Exception as e:
        problems.append(f"Could not read the default tool ({e})")
    try:
        icon.tool_types = [entry.raw for entry in parsed.tool_types.entries]
    except Exception as e:
        problems.append(f"Could not read the tool types ({e})")
    _add_newicons(icon)
    blob, count, tail = _classic_images_and_tail(parsed)
    planar_set = planar.read_set(data, blob, count, problems)
    if planar_set is not None:
        icon.image_sets.append(planar_set)
    try:
        icon.image_sets[:0] = glowicons.read_sets(tail, problems)
    except Exception as e:
        problems.append(f"Could not read the GlowIcons ({e})")
    return icon


def _classic_images_and_tail(parsed: IconFile) -> tuple[bytes, int, bytes | None]:
    """The planar images' data (Image structures and bitplanes) and their count, and the bytes
    after the classic data, from amitools' parsed icon: it has no public API for them."""
    raw = parsed._parsed
    return raw.main_icons_blob, raw.num_main_icons, raw.glowicons


def _add_newicons(icon: Icon) -> None:
    try:
        found = newicons.read(icon.tool_types)
    except Exception as e:
        icon.problems.append(f"Could not read the NewIcons images ({e})")
        return
    if found is None:
        return
    icon.tool_types = found.tool_types
    icon.folded_tool_types = found.folded
    icon.problems.extend(found.problems)
    if found.normal is not None:
        icon.image_sets.append(newicons.NewIconsSet(found.normal, found))


def _parse(data: bytes) -> tuple[IconFile | None, list[str], str]:
    """amitools' strict reading, again without each part after the images in turn (latest first)
    until it reads: the icon (or None), the parts dropped and the first error."""
    copy = bytearray(data)
    dropped: list[str] = []
    error = ""
    for name, offset, size in (("", 0, 0), *_SECTIONS):
        if name:
            if not any(copy[offset : offset + size]):
                continue
            if name == "the drawer data" and copy[48] in _DRAWER_TYPES:
                continue
            copy[offset : offset + size] = bytes(size)
            dropped.append(name)
        try:
            return IconFile.from_bytes(bytes(copy), strict=True), dropped, error
        except Exception as e:
            error = error or str(e)
    return None, dropped, error


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
