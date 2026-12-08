"""Reading RP9 packages: the zip, its rp9-manifest.xml as immutable dataclasses, and its entries.

An RP9 package is a zip with a manifest, `rp9-manifest.xml`, and the title's media. `read_package`
opens one and checks it: the manifest (found by a case-insensitive name, at most
MANIFEST_SIZE_LIMIT bytes) must parse, name a host and a RetroPlatform Player version no newer than
SUPPORTED_PLAYER_VERSION, and the entries' names must be safe (no absolute names, no `..`, no part
Windows takes as a drive or a device) and unique after normalization (backslashes as separators,
case ignored). Elements of the manifest this module does not know are kept as warnings, not
errors.

This module depends on nothing else in FS-UAE (only the standard library; ElementTree fetches no
external entities), so it can be used and tested under a plain Python interpreter (the tests are
in od-fs/tests/rp9).
"""

import logging
import os
import re
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from xml.etree import ElementTree

logger = logging.getLogger(__name__)

MANIFEST_NAME = "rp9-manifest.xml"
# Amiga Forever's manifests are about 2 KB.
MANIFEST_SIZE_LIMIT = 256 * 1024
# The newest RetroPlatform Player version packages may ask for: the newest Amiga Forever 11's titles
# ask for. A package that asks for a newer one may need what FS-UAE does not know of.
SUPPORTED_PLAYER_VERSION = "10.0.3.0"

_NAMESPACE_PATTERN = re.compile(r"^\{[^}]*\}")


class RP9Error(Exception):
    """An RP9 package cannot be opened or started; path is the package's."""

    def __init__(self, path: str, message: str) -> None:
        super().__init__(f"{path}: {message}")
        self.path = path


class NotAnRP9PackageError(RP9Error):
    """The file is not a valid RP9 package. reason completes "<package> cannot be opened
    because …"."""

    def __init__(self, path: str, reason: str) -> None:
        super().__init__(path, f"not a valid RP9 package: {reason}")
        self.reason = reason


class PlayerVersionError(RP9Error):
    """The package asks for a newer RetroPlatform Player than SUPPORTED_PLAYER_VERSION, or does not
    say which (version "")."""

    def __init__(self, path: str, version: str) -> None:
        if version:
            message = (
                f"needs RetroPlatform Player {version} (supported: {SUPPORTED_PLAYER_VERSION})"
            )
        else:
            message = "does not say which RetroPlatform Player version it needs"
        super().__init__(path, message)
        self.version = version


class EntryNotFoundError(RP9Error):
    """The package has no entry by that name."""

    def __init__(self, path: str, name: str) -> None:
        super().__init__(path, f"has no {name}")
        self.name = name


Attributes = tuple[tuple[str, str], ...]


def attribute(attributes: Attributes, name: str) -> str | None:
    """An attribute's value, None when it is not there."""
    for key, value in attributes:
        if key == name:
            return value
    return None


@dataclass(frozen=True)
class Requirements:
    host: str
    player_version: str


@dataclass(frozen=True)
class Description:
    type: str = ""
    title: str = ""
    year: str = ""
    publisher: str = ""
    # The Kickstart the title runs on (such as 120 for Kickstart 1.2), where the configuration has
    # no <rom type="system">.
    system_rom: str = ""


@dataclass(frozen=True)
class Item:
    """An element of the configuration (a peripheral, a ROM, RAM, the boot disk): its text and its
    attributes."""

    text: str
    attributes: Attributes = ()

    def get(self, name: str) -> str | None:
        return attribute(self.attributes, name)


@dataclass(frozen=True)
class ManifestConfiguration:
    """The machine the title asks for."""

    system: str = ""
    roms: tuple[Item, ...] = ()
    ram: tuple[Item, ...] = ()
    peripherals: tuple[Item, ...] = ()
    compatibility: tuple[str, ...] = ()
    clip: Attributes | None = None
    video: str = ""
    boot: Item | None = None

    def system_rom(self) -> str | None:
        """The <rom type="system">, if any."""
        for rom in self.roms:
            if rom.get("type") == "system":
                return rom.text
        return None


@dataclass(frozen=True)
class Medium:
    """A medium in the package (or, for some hard drives, outside it): its kind (the element's
    name: floppy, harddrive, cdrom, …), its name, its priority and its attributes."""

    kind: str
    name: str
    priority: int
    attributes: Attributes = ()


@dataclass(frozen=True)
class Media:
    floppies: tuple[Medium, ...] = ()
    hard_drives: tuple[Medium, ...] = ()
    # Other media (CDs, tapes, snapshots, …), by their kind.
    others: tuple[Medium, ...] = ()


@dataclass(frozen=True)
class Manifest:
    requirements: Requirements
    # The application's OID ("" for none).
    oid: str
    description: Description
    configuration: ManifestConfiguration
    media: Media
    # The add-ons' elements, by name.
    addons: tuple[str, ...] = ()
    # What the manifest has that is not known (elements, values), for the log.
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class RP9Package:
    """A package as read: its path, its manifest, and its entries (normalized, case-folded name →
    the name in the zip)."""

    path: str
    manifest: Manifest
    entries: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))

    @property
    def title(self) -> str:
        """The title's name: the manifest's title, else the package's file name without .rp9."""
        return self.manifest.description.title or os.path.splitext(os.path.basename(self.path))[0]

    def entry_name(self, name: str) -> str | None:
        """The name in the zip of the entry name (normalized, any case) names, None for none."""
        key = _entry_key(name)
        return self.entries.get(key) if key is not None else None

    def read(self, name: str) -> bytes:
        """An entry's contents. Raises EntryNotFoundError, NotAnRP9PackageError (it cannot be
        unpacked) or OSError."""
        entry = self.entry_name(name)
        if entry is None:
            raise EntryNotFoundError(self.path, name)
        try:
            with zipfile.ZipFile(self.path) as package:
                return package.read(entry)
        except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, RuntimeError) as e:
            raise NotAnRP9PackageError(self.path, f"{entry} cannot be unpacked ({e})") from e


def read_package(path: str) -> RP9Package:
    """Reads and checks the package at path. Raises NotAnRP9PackageError, PlayerVersionError or
    OSError (it cannot be read)."""
    try:
        with zipfile.ZipFile(path) as package:
            entries = _entries(path, package)
            manifest_entry = entries.get(MANIFEST_NAME)
            if manifest_entry is None:
                raise NotAnRP9PackageError(path, f"it has no {MANIFEST_NAME}")
            info = package.getinfo(manifest_entry)
            if info.file_size > MANIFEST_SIZE_LIMIT:
                raise NotAnRP9PackageError(path, f"its {MANIFEST_NAME} is too large")
            with package.open(info) as file:
                data = file.read(MANIFEST_SIZE_LIMIT + 1)
            if len(data) > MANIFEST_SIZE_LIMIT:
                raise NotAnRP9PackageError(path, f"its {MANIFEST_NAME} is too large")
    except zipfile.BadZipFile as e:
        raise NotAnRP9PackageError(path, "it is not a zip file") from e
    except (zipfile.LargeZipFile, NotImplementedError, RuntimeError) as e:
        raise NotAnRP9PackageError(path, f"it cannot be unpacked ({e})") from e
    manifest = parse_manifest(path, data)
    _check_requirements(path, manifest.requirements)
    return RP9Package(path, manifest, MappingProxyType(entries))


# A part of a name that is not a plain file or folder name on Windows: a character Windows does not
# allow (`:` makes a drive, `C:`, which starts a path of its own when joined, or an alternate data
# stream), a device name (with any extension), or an end Windows drops (a dot or a space).
_UNSAFE_PART = re.compile(
    r'.*[<>:"|?*\x00-\x1f].*|(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?|.*[. ]',
    re.IGNORECASE | re.DOTALL,
)


def _entry_key(name: str) -> str | None:
    """An entry's normalized, case-folded name; None for an unsafe one: absolute, with `..`, or
    with a part that is not a plain name on Windows (a drive, a device; _UNSAFE_PART), so that the
    name joined to a folder stays in it on every system."""
    name = name.replace("\\", "/")
    if name.startswith("/"):
        return None
    parts = [part for part in name.split("/") if part not in ("", ".")]
    if not parts or ".." in parts or any(_UNSAFE_PART.fullmatch(part) for part in parts):
        return None
    return "/".join(parts).casefold()


def _entries(path: str, package: zipfile.ZipFile) -> dict[str, str]:
    entries: dict[str, str] = {}
    for info in package.infolist():
        if info.is_dir():
            continue
        key = _entry_key(info.filename)
        if key is None:
            raise NotAnRP9PackageError(path, f"it has an unsafe file name ({info.filename})")
        if key in entries:
            raise NotAnRP9PackageError(path, f"it has {info.filename} more than once")
        entries[key] = info.filename
    return entries


def _version(text: str) -> tuple[int, ...] | None:
    if not re.fullmatch(r"\d+(\.\d+)*", text):
        return None
    return tuple(int(part) for part in text.split("."))


def _check_requirements(path: str, requirements: Requirements) -> None:
    if not requirements.host:
        raise NotAnRP9PackageError(path, "its manifest names no host")
    version = _version(requirements.player_version)
    if version is None:
        raise PlayerVersionError(path, requirements.player_version)
    supported = _version(SUPPORTED_PLAYER_VERSION)
    assert supported is not None
    # Compared part by part, missing parts as 0 (10.0.3 is 10.0.3.0).
    width = max(len(version), len(supported))
    if version + (0,) * (width - len(version)) > supported + (0,) * (width - len(supported)):
        raise PlayerVersionError(path, requirements.player_version)


# The elements of the manifest that are read (others are warnings), below <rp9>.
_KNOWN_APPLICATION = {"description", "configuration", "media", "extras", "addon"}
_KNOWN_DESCRIPTION = {
    "type",
    "title",
    "year",
    "entity",
    "systemrom",
    "rating",
    "genre",
    "distribution",
    "language",
    "joystick",
    "mouse",
    "keyboard",
    "multiplayer",
    "minplayers",
    "maxplayers",
    "homepage",
    "text",
}


def _local(tag: object) -> str:
    return _NAMESPACE_PATTERN.sub("", tag) if isinstance(tag, str) else ""


def _text(element: ElementTree.Element) -> str:
    return (element.text or "").strip()


def _attributes(element: ElementTree.Element) -> Attributes:
    return tuple((_local(key), value) for key, value in element.attrib.items())


def _children(element: ElementTree.Element) -> list[tuple[str, ElementTree.Element]]:
    return [(_local(child.tag), child) for child in element if isinstance(child.tag, str)]


def parse_manifest(path: str, data: bytes) -> Manifest:
    """The manifest from its bytes (a byte order mark is allowed). Raises NotAnRP9PackageError."""
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError as e:
        raise NotAnRP9PackageError(path, f"its {MANIFEST_NAME} cannot be read ({e})") from e
    if _local(root.tag) != "rp9":
        raise NotAnRP9PackageError(path, f"its {MANIFEST_NAME} is not an RP9 manifest")
    warnings: list[str] = []
    host = player_version = ""
    application: ElementTree.Element | None = None
    for name, child in _children(root):
        if name == "requirements":
            for item_name, item in _children(child):
                if item_name == "host":
                    host = _text(item)
                elif item_name == "playerversion":
                    player_version = _text(item)
        elif name == "application" and application is None:
            application = child
        else:
            warnings.append(f"unknown element <{name}>")
    if application is None:
        raise NotAnRP9PackageError(path, f"its {MANIFEST_NAME} has no application")
    description = Description()
    configuration = ManifestConfiguration()
    media = Media()
    addons: list[str] = []
    for name, child in _children(application):
        if name == "description":
            description = _description(child, warnings)
        elif name == "configuration":
            configuration = _configuration(child, warnings)
        elif name == "media":
            media = _media(path, child)
        elif name == "addon":
            addons.extend(item_name for item_name, _ in _children(child))
            if not _children(child):
                addons.append("addon")
        elif name not in _KNOWN_APPLICATION:
            warnings.append(f"unknown element <{name}>")
    return Manifest(
        Requirements(host, player_version),
        application.get("oid", ""),
        description,
        configuration,
        media,
        tuple(addons),
        tuple(warnings),
    )


def _description(element: ElementTree.Element, warnings: list[str]) -> Description:
    values: dict[str, str] = {}
    publisher = ""
    for name, child in _children(element):
        if name == "entity":
            if child.get("type") == "publisher" and not publisher:
                publisher = _text(child)
        elif name in _KNOWN_DESCRIPTION:
            values.setdefault(name, _text(child))
        else:
            warnings.append(f"unknown element <description><{name}>")
    return Description(
        type=values.get("type", ""),
        title=values.get("title", ""),
        year=values.get("year", ""),
        publisher=publisher,
        system_rom=values.get("systemrom", ""),
    )


def _configuration(element: ElementTree.Element, warnings: list[str]) -> ManifestConfiguration:
    system = video = ""
    roms: list[Item] = []
    ram: list[Item] = []
    peripherals: list[Item] = []
    compatibility: list[str] = []
    clip: Attributes | None = None
    boot: Item | None = None
    for name, child in _children(element):
        item = Item(_text(child), _attributes(child))
        if name == "system":
            system = item.text
        elif name == "rom":
            roms.append(item)
        elif name == "ram":
            ram.append(item)
        elif name == "peripheral":
            peripherals.append(item)
        elif name == "compatibility":
            compatibility.append(item.text)
        elif name == "clip":
            clip = item.attributes
        elif name == "video":
            video = item.text
        elif name == "boot":
            boot = item
        else:
            warnings.append(f"unknown element <configuration><{name}>")
    return ManifestConfiguration(
        system,
        tuple(roms),
        tuple(ram),
        tuple(peripherals),
        tuple(compatibility),
        clip,
        video,
        boot,
    )


def _media(path: str, element: ElementTree.Element) -> Media:
    floppies: list[Medium] = []
    hard_drives: list[Medium] = []
    others: list[Medium] = []
    for name, child in _children(element):
        priority_text = child.get("priority", "")
        try:
            priority = int(priority_text) if priority_text else 0
        except ValueError as e:
            raise NotAnRP9PackageError(
                path, f"its {MANIFEST_NAME} has a priority that is not a number ({priority_text})"
            ) from e
        medium = Medium(name, _text(child), priority, _attributes(child))
        if name == "floppy":
            floppies.append(medium)
        elif name == "harddrive":
            hard_drives.append(medium)
        else:
            others.append(medium)
    return Media(tuple(floppies), tuple(hard_drives), tuple(others))
