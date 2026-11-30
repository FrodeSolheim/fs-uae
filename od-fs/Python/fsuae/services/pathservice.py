import logging
import os
from collections.abc import Mapping
from typing import Self

from fsuae.services.amigaforeverservice import AmigaForeverService

logger = logging.getLogger()


class PathService:
    """The directories FS-UAE uses, as resolved at startup from Paths.ini (or by directory
    detection) by the native code: the same values the native ROM lookup and plugin loader use."""

    _instance: Self

    @classmethod
    def instance(cls) -> Self:
        return cls._instance

    @classmethod
    def _set_instance(cls, instance: Self) -> None:
        assert not hasattr(cls, "_instance")
        cls._instance = instance

    def set_instance(self) -> Self:
        self._set_instance(self)
        return self

    def __init__(self, directories: Mapping[str, str]) -> None:
        """directories: _fsuae_main.get_directories(), keyed as Paths.ini (and data_dir)."""
        # FIXME: Inject instead
        self.amiga_forever_service = AmigaForeverService.instance()
        self._directories = dict(directories)
        logger.info("Data directory: %r", self.data_dir)

    @property
    def directories(self) -> dict[str, str]:
        """Every directory and file resolved at startup, keyed as get_directories() keys them."""
        return dict(self._directories)

    @property
    def data_dir(self) -> str:
        """The data directory: the folder Paths.ini is in."""
        return self._directories["data_dir"]

    @property
    def cache_dir(self) -> str:
        """The cache directory: files FS-UAE can delete and recreate without loss of data."""
        return self._directories["cache_dir"]

    @property
    def settings_file(self) -> str:
        """The global settings (Settings.ini)."""
        return self._directories["settings_file"]

    @property
    def previous_log_file(self) -> str | None:
        """The previous log file: the log file of the session before, kept at this start, or None
        when none was kept."""
        return self._directories.get("previous_log_file")

    @property
    def logs_dir(self) -> str:
        """The logs directory: the log file, the previous log file and the crash reports folder."""
        return self._directories["logs_dir"]

    @property
    def crash_reports_dir(self) -> str:
        """The crash reports folder, made when the first crashed session's log is kept there."""
        return os.path.join(self.logs_dir, "Crash reports")

    @property
    def resources_dir(self) -> str:
        """The resources directory: data files bundled with FS-UAE."""
        return os.environ["FSAPP_RESOURCES_DIR"]

    @property
    def roms_dir(self) -> str:
        return self._directories["roms_dir"]

    def get_kickstart_dirs(self) -> list[str]:
        """The directories the Kickstart scan looks in (with their subdirectories): the ROMs
        directory and Amiga Forever's ROM folder."""
        return [self.roms_dir, self.amiga_forever_service.get_shared_rom_dir()]

    @property
    def kickstart_dir(self) -> str:
        """The directory users are told to put Kickstart ROMs in."""
        return self.roms_dir
