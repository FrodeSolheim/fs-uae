"""The ROMs FS-UAE has: the ROM files found in the scanned folders (romfolders.py), with their
subfolders, which the emulation core is given (add_rom), and importing ROM files into the ROMs
directory (romimport.py).

A scan reads and checksums the files on a worker thread, and the UI thread takes its ROMs when it
is done, all at once: until then, the ROMs and the core's ROM list are the last scan's."""

import hashlib
import logging
import os
import threading
import time
import zlib
from collections.abc import Callable
from dataclasses import replace

from fsgui.signal import Signal

from fsuae.roms.rom import ROM
from fsuae.roms.romfile import ROMKeyMissingError, read_rom
from fsuae.roms.romfolders import (
    AMIGA_FOREVER_NAME,
    SETTING,
    RomFolder,
    folder_name,
    rom_folders,
    same_path,
    with_folder,
    without_folder,
)
from fsuae.roms.romimport import MAX_ROM_SIZE, ROM_EXTENSIONS, ImportResult, import_roms
from fsuae.services.pathservice import PathService
from fsuae.services.settingsservice import SettingsService

logger = logging.getLogger(__name__)


class _Scan:
    """A scan of the folders; roms is what it found, once done (None: cancelled, or it failed)."""

    def __init__(self, folders: list[str]) -> None:
        self.folders = folders
        self.cancelled = False
        self.roms: list[ROM] | None = None
        self.thread: threading.Thread | None = None


class ROMService:
    def __init__(
        self,
        path_service: PathService,
        is_known_rom: Callable[[int], bool] = lambda crc32: False,
        add_rom: Callable[[str, str], object] = lambda path, crc32: None,
        *,
        rom_id: Callable[[str], int] = lambda crc32: -1,
        clear_roms: Callable[[], None] = lambda: None,
        settings: SettingsService | None = None,
        call_from_thread: Callable[[Callable[[], object]], None] | None = None,
    ) -> None:
        """The core's side (fsuae/hardware.py's functions): is_known_rom tells whether the core
        knows a ROM (by CRC32), add_rom adds one to its ROM list (its path and CRC32 in hex),
        rom_id gives a ROM's WinUAE ROM ID (by CRC32 in hex), and clear_roms empties the list.
        settings keeps the folders the user has added and removed (none: in memory only).
        call_from_thread hands a function to the UI thread (TimerService.call_from_thread): with
        it, scans run on a worker thread; without, at once."""
        self.path_service = path_service
        self._is_known_rom = is_known_rom
        self._add_rom = add_rom
        self._rom_id = rom_id
        self._clear_roms = clear_roms
        self._settings = settings if settings is not None else SettingsService(None)
        self._call_from_thread = call_from_thread
        self.roms: list[ROM] = []
        # Emitted when the folders or the ROMs have changed (a folder added or removed, a scan
        # done, an import).
        self.changed: Signal[[]] = Signal()
        # Emitted when a scan starts and when it ends (scanning).
        self.scanning_changed: Signal[[]] = Signal()
        self._scan: _Scan | None = None
        self._when_scanned: list[Callable[[], object]] = []

    # --- The folders ---

    def _found_folders(self) -> list[tuple[str, str]]:
        """The folders found automatically that exist (path and name): FS-UAE 3's and FS-UAE
        Launcher's Kickstarts folder, then Amiga Forever's ROM folder."""
        found = [(path, folder_name(path)) for path in self.path_service.rom_dirs[1:]]
        amiga_forever = self.path_service.amiga_forever_service.get_shared_rom_dir()
        if amiga_forever and os.path.isdir(amiga_forever):
            found.append((amiga_forever, AMIGA_FOREVER_NAME))
        return found

    def folders(self) -> list[RomFolder]:
        """The folders scanned, in the order the core searches them: the ROMs directory first."""
        return rom_folders(
            self.path_service.roms_dir,
            self._found_folders(),
            self._settings.get(SETTING),
            self.path_service.base_dir,
        )

    def folder(self, path: str) -> RomFolder | None:
        return next((f for f in self.folders() if same_path(f.path, path)), None)

    def roms_in(self, folder: str) -> list[ROM]:
        return [rom for rom in self.roms if same_path(rom.folder, folder)]

    def add_folder(self, path: str) -> RomFolder | None:
        """Scans the folder from now on (nothing is copied): starts a scan, and emits changed; the
        folder, or None when it is not a folder."""
        if not os.path.isdir(path):
            logger.warning("Not adding %s to the ROM folders: not a folder", path)
            return None
        path = os.path.abspath(path)
        folder = self.folder(path)
        if folder is not None:
            return folder
        found = [p for p, _ in self._found_folders()]
        self._settings.set(
            SETTING,
            with_folder(
                self._settings.get(SETTING),
                path,
                self.path_service.roms_dir,
                found,
                self.path_service.base_dir,
            ),
        )
        folder = self.folder(path)
        assert folder is not None
        self.start_scan()
        self.changed.emit()
        return folder

    def remove_folder(self, path: str) -> None:
        """Stops scanning the folder (no file is deleted): starts a scan, and emits changed. The
        ROMs directory cannot be removed."""
        folder = self.folder(path)
        if folder is None or not folder.removable:
            return
        found = [p for p, _ in self._found_folders()]
        self._settings.set(
            SETTING,
            without_folder(
                self._settings.get(SETTING), folder.path, found, self.path_service.base_dir
            ),
        )
        logger.info("Not scanning %s for ROMs any more", folder.path)
        self.start_scan()
        self.changed.emit()

    def rescan(self) -> None:
        """Scans every folder again, for ROMs added to them or deleted from them meanwhile."""
        self.start_scan()

    # --- Scanning ---

    @property
    def scanning(self) -> bool:
        return self._scan is not None

    def scan(self) -> None:
        """Scans every folder, and waits for it."""
        self.start_scan()
        self.wait_for_scan()

    def start_scan(self) -> None:
        """Scans every folder: when it is done, the core is given the ROMs it knows, in the folders'
        order (its ROM list made again), and changed is emitted. A scan running is cancelled."""
        if self._scan is not None:
            self._scan.cancelled = True
        started = self._scan is None
        scan = _Scan([folder.path for folder in self.folders()])
        self._scan = scan
        if self._call_from_thread is None:
            self._walk(scan)
            self._finish(scan)
            return
        scan.thread = threading.Thread(target=self._run, args=(scan,), name="rom-scan", daemon=True)
        scan.thread.start()
        if started:
            self.scanning_changed.emit()

    def wait_for_scan(self) -> None:
        """Waits for the scan running, if any, and takes its ROMs now."""
        scan = self._scan
        if scan is None:
            return
        if scan.thread is not None:
            scan.thread.join()
        self._finish(scan)

    def when_scanned(self, callback: Callable[[], object]) -> None:
        """Calls callback when no scan runs: now, or once the last scan started is done."""
        if self._scan is None:
            callback()
        else:
            self._when_scanned.append(callback)

    def _run(self, scan: _Scan) -> None:
        """On the worker thread."""
        self._walk(scan)
        assert self._call_from_thread is not None
        self._call_from_thread(lambda: self._finish(scan))

    def _walk(self, scan: _Scan) -> None:
        """Reads the folders' ROMs into scan.roms (on the worker thread, or at once)."""
        t1 = time.monotonic()
        roms: list[ROM] = []
        try:
            for folder in scan.folders:
                roms.extend(self._scan_folder(folder, scan))
        except Exception:
            logger.exception("ROM scan failed: the ROMs found before are kept")
            return
        if scan.cancelled:
            return
        scan.roms = roms
        t2 = time.monotonic()
        logger.debug("Scanned ROMs in %0.1f ms", (t2 - t1) * 1000)

    def _finish(self, scan: _Scan) -> None:
        """Takes the scan's ROMs, unless a newer scan has started, or it was taken already."""
        if scan is not self._scan:
            return
        self._scan = None
        if scan.roms is not None:
            self.roms = []
            self._clear_roms()
            for rom in scan.roms:
                self._add(replace(rom, id=self._rom_id(rom.crc32)))
        self.changed.emit()
        self.scanning_changed.emit()
        callbacks, self._when_scanned = self._when_scanned, []
        for callback in callbacks:
            callback()

    def _add(self, rom: ROM, *, known: bool = False) -> None:
        """Adds the ROM, and gives it to the core when the core knows it (known, or by its ID)."""
        if any(same_path(r.path, rom.path) for r in self.roms):
            return
        self.roms.append(rom)
        if known or rom.id >= 0:
            self._add_rom(rom.path, rom.crc32)

    def _scan_folder(self, folder: str, scan: _Scan | None = None) -> list[ROM]:
        """The ROMs in the folder, not identified yet (id -1); stops when scan is cancelled."""
        logger.debug("Scanning %r for ROMs", folder)
        roms: list[ROM] = []
        for root, _dirs, files in os.walk(folder):
            # Sorted, for the log.
            for file in sorted(files):
                if scan is not None and scan.cancelled:
                    return roms
                path = os.path.join(root, file)
                if os.path.splitext(file)[1].lower() not in ROM_EXTENSIONS:
                    continue
                try:
                    if os.stat(path).st_size > MAX_ROM_SIZE:
                        logger.debug("Ignoring %s (larger than a ROM)", path)
                        continue
                except OSError:
                    continue
                rom = self._scan_rom(path, folder)
                if rom is not None:
                    roms.append(rom)
        return roms

    def _scan_rom(self, path: str, folder: str) -> ROM | None:
        # An encrypted Amiga Forever ROM gets the checksums of the ROM in it, which identify it
        # (also to the emulation core, which decrypts it when it loads it).
        try:
            data = read_rom(path)
        except ROMKeyMissingError as e:
            logger.warning("Ignoring %s", e)
            return None
        except OSError as e:
            logger.warning("Cannot read %s: %s", path, e)
            return None
        crc32 = f"{zlib.crc32(data):08x}"
        sha1 = hashlib.sha1(data).hexdigest()
        logger.debug("Found %s (CRC32 %s)", path, crc32)
        return ROM(path=path, sha1=sha1, crc32=crc32, folder=folder)

    # --- Importing ---

    def import_files(self, paths: list[str]) -> ImportResult:
        """Imports the ROMs in the files, folders and zip archives (romimport.py) into the ROMs
        directory, adds the Kickstarts and other ROMs the core knows to its ROM list, and emits
        changed when any was imported. A ROM is already there when the ROMs directory has it: one
        found only in another folder is copied."""
        roms_dir = self.path_service.roms_dir
        result = import_roms(
            paths,
            roms_dir,
            self._is_known_rom,
            {rom.sha1 for rom in self.roms_in(roms_dir)},
        )
        for imported in result.imported:
            if imported.mt32:
                continue
            # REVIEW: Adds to the core's ROM list from the UI thread, as the scan at start does;
            # while a session runs, the emulation thread reads the list when it loads ROMs (at a
            # reset or a new configuration).
            self._add(
                ROM(
                    path=imported.path,
                    sha1=imported.sha1,
                    crc32=imported.crc32,
                    id=self._rom_id(imported.crc32),
                    folder=roms_dir,
                ),
                known=True,
            )
        logger.info("ROM import: %s", result.summary(paths))
        if result.imported:
            # A scan running may not see the files copied: one that does.
            if self.scanning:
                self.start_scan()
            self.changed.emit()
        return result
