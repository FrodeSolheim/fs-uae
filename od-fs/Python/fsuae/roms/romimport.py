"""Importing ROM files: the files, folders and zip archives the user gives are read, each ROM in
them identified by its contents, and the ones recognised copied into the ROMs directory (Kickstarts
and the other ROMs the emulation core knows) or its MT-32 ROM folder (mt32roms.py). Encrypted Amiga
Forever ROMs are identified decrypted and copied as they are, encrypted, with their rom.key, which
goes into the ROMs directory with them; one with another key than the ROMs directory's is left out
(key_conflicts), and one whose key cannot be read (key_unreadable: a single file given in a
Flatpak's sandbox, where its folder is not reachable) too. A rom.key given by itself goes into the
ROMs directory as its key, unless that has another one. Files that are not recognised are left
out."""

import hashlib
import logging
import os
import zipfile
import zlib
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field

from fsuae.roms.mt32roms import KNOWN_ROMS, mt32_rom_dir
from fsuae.roms.romfile import (
    KEY_FILE_NAME,
    ROMKeyMissingError,
    decrypt,
    is_encrypted,
    is_key,
    read_rom,
)

logger = logging.getLogger(__name__)

# The extensions the Kickstart scan reads (romservice.py), and with zip archives, the files read in
# a folder; a file given by itself is read whatever its name.
ROM_EXTENSIONS = {".a1200", ".a3000", ".a4000", ".a500", ".a600", ".bin", ".rom"}
ARCHIVE_EXTENSIONS = {".zip"}
# Larger files are not ROMs.
MAX_ROM_SIZE = 8 * 1024 * 1024


@dataclass(frozen=True)
class ImportedRom:
    path: str
    sha1: str
    crc32: str
    # Whether it went to the MT-32 ROM folder (else it is a ROM the core knows).
    mt32: bool


@dataclass
class ImportResult:
    imported: list[ImportedRom] = field(default_factory=list)
    # ROMs the folders already had.
    already_there: int = 0
    unrecognised: int = 0
    # Files that could not be read, or ROMs that could not be written.
    failed: int = 0
    # Encrypted ROMs left out (their names): their rom.key could not be read, or the ROMs
    # directory has another rom.key.
    key_unreadable: list[str] = field(default_factory=list)
    key_conflicts: list[str] = field(default_factory=list)
    # Amiga Forever ROM keys given by themselves: copied as the ROMs directory's rom.key, the same
    # as its own, or another key than its own (their names: left out).
    keys_imported: int = 0
    keys_already_there: int = 0
    other_keys: list[str] = field(default_factory=list)

    def summary(self, sources: Sequence[str] = ()) -> str:
        """What the import did, in one short line: how many ROMs were copied into which folders (by
        their names), then what was left out; "No ROMs found in <source>" when nothing was
        recognised (sources: the paths imported)."""
        counts: dict[str, int] = {}
        for rom in self.imported:
            folder = os.path.basename(os.path.dirname(rom.path))
            counts[folder] = counts.get(folder, 0) + 1
        parts: list[str] = []
        if counts:
            copied = [
                f"{_count(n, 'ROM') if i == 0 else n} into {folder}"
                for i, (folder, n) in enumerate(counts.items())
            ]
            parts.append(f"Imported {' and '.join(copied)}")
        if self.keys_imported:
            parts.append(
                f"{KEY_FILE_NAME} too" if counts else f"Imported {KEY_FILE_NAME} into ROMs"
            )
        if self.keys_already_there:
            parts.append(f"{KEY_FILE_NAME} already present")
        if self.already_there:
            noun = str(self.already_there) if counts else _count(self.already_there, "ROM")
            parts.append(f"{noun} already present")
        left_out = self.failed or self.key_unreadable or self.key_conflicts or self.other_keys
        if not parts and not left_out:
            return f"No ROMs found in {_sources(sources)}" if sources else "No ROMs found"
        if self.unrecognised:
            parts.append(f"{_count(self.unrecognised, 'file')} not recognised")
        if self.failed:
            parts.append(f"{_count(self.failed, 'file')} could not be read or copied")
        if self.key_unreadable:
            n = _count(len(self.key_unreadable), "encrypted ROM")
            parts.append(f"{n} not imported: {KEY_FILE_NAME} could not be read")
        if self.key_conflicts:
            n = _count(len(self.key_conflicts), "encrypted ROM")
            parts.append(f"{n} not imported: the ROMs folder has another {KEY_FILE_NAME}")
        if self.other_keys:
            parts.append(f"{KEY_FILE_NAME} not imported: the ROMs folder has another one")
        text = ", ".join(parts)
        # A sentence that starts with the file's name keeps its case.
        return text if text.startswith(KEY_FILE_NAME) else text[0].upper() + text[1:]

    def folder(self) -> str:
        """The folder the ROMs were copied into (the ROMs directory, when some went into it and
        some into its MT-32 folder), or "" when none were."""
        folders = [os.path.dirname(rom.path) for rom in self.imported if not rom.mt32]
        folders += [os.path.dirname(rom.path) for rom in self.imported if rom.mt32]
        return folders[0] if folders else ""


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _sources(paths: Sequence[str]) -> str:
    if len(paths) == 1:
        return os.path.basename(os.path.normpath(paths[0])) or paths[0]
    return f"the {len(paths)} items"


@dataclass(frozen=True)
class Candidate:
    """A file that may be a ROM: its name (for the copy and the log) and its contents (decrypted),
    or None when it could not be read; for an encrypted ROM, also the file as it is (raw) and its
    key, or key_unreadable when the key could not be read (data None)."""

    name: str
    data: bytes | None
    raw: bytes | None = None
    key: bytes | None = None
    key_unreadable: bool = False

    @property
    def file_data(self) -> bytes | None:
        """What a copy of the file has: the encrypted file as it is, else its contents."""
        return self.raw if self.raw is not None else self.data


def candidates(paths: list[str]) -> Iterator[Candidate]:
    """The files that may be ROMs among the paths: files, the ROM files and archives in folders (and
    their subfolders), and the files in zip archives."""
    for path in paths:
        if os.path.isdir(path):
            for root, _dirs, files in os.walk(path):
                for name in sorted(files):
                    ext = os.path.splitext(name)[1].lower()
                    if ext in ROM_EXTENSIONS or ext in ARCHIVE_EXTENSIONS:
                        yield from _file_candidates(os.path.join(root, name))
        else:
            yield from _file_candidates(path)


def _file_candidates(path: str) -> Iterator[Candidate]:
    name = os.path.basename(path)
    if os.path.splitext(name)[1].lower() in ARCHIVE_EXTENSIONS:
        yield from _zip_candidates(path)
        return
    try:
        if os.path.getsize(path) > MAX_ROM_SIZE:
            logger.debug("Ignoring %s (larger than a ROM)", path)
            yield Candidate(name, b"")
            return
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        logger.warning("Cannot read %s: %s", path, e)
        yield Candidate(name, None)
        return
    if not is_encrypted(raw):
        yield Candidate(name, raw)
        return
    key_path = os.path.join(os.path.dirname(path), KEY_FILE_NAME)
    try:
        with open(key_path, "rb") as f:
            key = f.read()
        data = decrypt(raw, key)
    except (OSError, ValueError) as e:
        # In a Flatpak's sandbox, a file chosen or dropped alone is all that is reachable.
        logger.warning(
            "Cannot import %s: it is encrypted, and %s could not be read (%s)", path, key_path, e
        )
        yield Candidate(name, None, key_unreadable=True)
        return
    yield Candidate(name, data, raw=raw, key=key)


def _zip_candidates(path: str) -> Iterator[Candidate]:
    try:
        with zipfile.ZipFile(path) as archive:
            infos = [i for i in archive.infolist() if not i.is_dir()]
            # An Amiga Forever ROM key in the archive decrypts its encrypted ROMs.
            keys = [i for i in infos if os.path.basename(i.filename).lower() == KEY_FILE_NAME]
            key = archive.read(keys[0]) if keys else None
            for info in infos:
                name = os.path.basename(info.filename)
                if info in keys:
                    continue
                if info.file_size > MAX_ROM_SIZE:
                    yield Candidate(name, b"")
                    continue
                data = archive.read(info)
                if not is_encrypted(data):
                    yield Candidate(name, data)
                    continue
                if not key:
                    logger.warning("Cannot import %s in %s: no %s", name, path, KEY_FILE_NAME)
                    yield Candidate(name, None, key_unreadable=True)
                    continue
                yield Candidate(name, decrypt(data, key), raw=data, key=key)
    except (OSError, zipfile.BadZipFile) as e:
        logger.warning("Cannot read %s: %s", path, e)
        yield Candidate(os.path.basename(path), None)


def _sha1s_in(folder: str) -> set[str]:
    """The SHA-1s of the ROM files directly in the folder."""
    sha1s: set[str] = set()
    try:
        names = os.listdir(folder)
    except OSError:
        return sha1s
    for name in names:
        path = os.path.join(folder, name)
        if os.path.splitext(name)[1].lower() not in ROM_EXTENSIONS or not os.path.isfile(path):
            continue
        try:
            if os.path.getsize(path) <= MAX_ROM_SIZE:
                sha1s.add(hashlib.sha1(read_rom(path)).hexdigest())
        except (OSError, ROMKeyMissingError):
            pass
    return sha1s


def _free_path(folder: str, name: str) -> str:
    """A path in the folder for a new file named name, numbered when the name is taken."""
    base, ext = os.path.splitext(name)
    path = os.path.join(folder, name)
    number = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{base} ({number}){ext}")
        number += 1
    return path


def _read_key(folder: str) -> bytes | None:
    """The folder's rom.key, None when it has none. Raises OSError when it cannot be read."""
    try:
        with open(os.path.join(folder, KEY_FILE_NAME), "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


def _write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = path + ".partial"
    with open(temp, "wb") as f:
        f.write(data)
    os.replace(temp, path)


def import_roms(
    paths: list[str],
    roms_dir: str,
    is_known_rom: Callable[[int], bool],
    known_sha1s: set[str],
) -> ImportResult:
    """Imports the ROMs in the paths (files, folders and zip archives) into the ROMs directory:
    the MT-32 and CM-32L ROMs into its MT-32 ROM folder under the names the core loads them by,
    and the ROMs the core knows (is_known_rom, by CRC32) into the directory itself, under their own
    names (with .rom unless they have a ROM extension). A ROM that is already there (in
    known_sha1s, the ROMs found in the ROMs directory, or in the MT-32 ROM folder) is not copied
    again. An encrypted Amiga Forever ROM is copied as it is, and its rom.key into the ROMs
    directory unless that has it already; with another rom.key there, it is left out."""
    result = ImportResult()
    mt32_dir = mt32_rom_dir(roms_dir)
    mt32_sha1s = _sha1s_in(mt32_dir)
    known = set(known_sha1s)
    for candidate in candidates(paths):
        data = candidate.data
        if candidate.key_unreadable:
            result.key_unreadable.append(candidate.name)
            continue
        if data is None:
            result.failed += 1
            continue
        if candidate.key is None and is_key(candidate.name, data):
            _import_key(roms_dir, candidate.name, data, result)
            continue
        sha1 = hashlib.sha1(data).hexdigest()
        crc32 = zlib.crc32(data)
        mt32 = KNOWN_ROMS.get(sha1)
        if mt32 is not None:
            if sha1 in mt32_sha1s:
                result.already_there += 1
                continue
            if candidate.key is not None:
                # The core loads MT-32 ROMs by name, and does not decrypt them.
                logger.warning("Not importing %s: an encrypted MT-32 ROM", candidate.name)
                result.failed += 1
                continue
            path = os.path.join(mt32_dir, f"{mt32[1]}.rom")
            if os.path.exists(path):
                # A file of that name with other contents: left as it is.
                logger.warning("Not importing %s: %s exists", candidate.name, path)
                result.failed += 1
                continue
        elif data and is_known_rom(crc32):
            if sha1 in known:
                result.already_there += 1
                continue
            name = candidate.name
            if os.path.splitext(name)[1].lower() not in ROM_EXTENSIONS:
                name += ".rom"
            path = _free_path(roms_dir, name)
            if candidate.key is not None and not _with_key(roms_dir, candidate, result):
                continue
        else:
            logger.info("Not importing %s: not a ROM FS-UAE knows", candidate.name)
            result.unrecognised += 1
            continue
        file_data = candidate.file_data
        assert file_data is not None
        try:
            _write(path, file_data)
        except OSError as e:
            logger.warning("Cannot write %s: %s", path, e)
            result.failed += 1
            continue
        logger.info("Imported %s as %s", candidate.name, path)
        (mt32_sha1s if mt32 is not None else known).add(sha1)
        result.imported.append(ImportedRom(path, sha1, f"{crc32:08x}", mt32 is not None))
    return result


def _with_key(roms_dir: str, candidate: Candidate, result: ImportResult) -> bool:
    """Whether the ROMs directory has the encrypted candidate's rom.key, written there when it has
    none; with another one (or one that cannot be read or written), the candidate is left out."""
    key_path = os.path.join(roms_dir, KEY_FILE_NAME)
    try:
        existing = _read_key(roms_dir)
    except OSError as e:
        logger.warning("Not importing %s: cannot read %s: %s", candidate.name, key_path, e)
        result.failed += 1
        return False
    if existing is None:
        assert candidate.key is not None
        try:
            _write(key_path, candidate.key)
        except OSError as e:
            logger.warning("Not importing %s: cannot write %s: %s", candidate.name, key_path, e)
            result.failed += 1
            return False
        logger.info("Imported %s with %s", KEY_FILE_NAME, candidate.name)
        return True
    if existing != candidate.key:
        logger.warning("Not importing %s: %s is another key than its own", candidate.name, key_path)
        result.key_conflicts.append(candidate.name)
        return False
    return True


def _import_key(roms_dir: str, name: str, key: bytes, result: ImportResult) -> None:
    """A ROM key given by itself: the ROMs directory's rom.key, unless that has another one."""
    key_path = os.path.join(roms_dir, KEY_FILE_NAME)
    try:
        existing = _read_key(roms_dir)
        if existing is None:
            _write(key_path, key)
    except OSError as e:
        logger.warning("Not importing %s: %s", name, e)
        result.failed += 1
        return
    if existing is None:
        logger.info("Imported %s as %s", name, key_path)
        result.keys_imported += 1
    elif existing == key:
        result.keys_already_there += 1
    else:
        logger.warning("Not importing %s: %s is another key", name, key_path)
        result.other_keys.append(name)
