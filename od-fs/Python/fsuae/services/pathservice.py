import logging
import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Self

from fsgameutil.resources import resource_roots

from fsuae.services.amigaforeverservice import AmigaForeverService

logger = logging.getLogger()

# FS-UAE 5's Shaders folder, in the user resources folder and in the bundled resources directory.
# Not the shaders_dir known directory (Shaders in the data folder), which FS-UAE 5 does not use.
SHADERS_FOLDER = "Shaders"


def user_shaders_dir(directories: Mapping[str, str]) -> str:
    """The Shaders folder in the user resources folder of the directories resolved at startup
    (get_directories()), or "" when it is not known."""
    user_resources = directories.get("user_resources_dir", "")
    return os.path.join(user_resources, SHADERS_FOLDER) if user_resources else ""


class PathService:
    """The directories FS-UAE uses, as resolved at startup by the native code: the same values the
    native ROM lookup and plugin loader use."""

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

    def __init__(
        self,
        directories: Mapping[str, str],
        rom_dirs: Sequence[str],
        plugin_folders: Callable[[], Sequence[str]] = lambda: [],
    ) -> None:
        """directories: _fsuae_main.get_directories(); rom_dirs: _fsuae_main.get_rom_dirs();
        plugin_folders: _fsuae_main.get_plugin_folders."""
        self._plugin_folders = plugin_folders
        # FIXME: Inject instead
        self.amiga_forever_service = AmigaForeverService.instance()
        self._directories = dict(directories)
        self._rom_dirs = list(rom_dirs)
        logger.info("Default data directory: %r", self.default_data_dir)

    @property
    def directories(self) -> dict[str, str]:
        """Every directory and file resolved at startup, keyed as get_directories() keys them."""
        return dict(self._directories)

    @property
    def default_data_dir(self) -> str:
        """The default data directory, where Paths.ini is: the portable directory in portable mode,
        also in a chosen run (which does not create it); "" when it was not found."""
        return self._directories["default_data_dir"]

    @property
    def base_dir(self) -> str:
        """The data directory: the folder the known directories are in, a configuration root."""
        return self._directories["base_dir"]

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
    def user_resources_dir(self) -> str:
        """The user resources folder (Resources): resources the user adds or FS-UAE downloads,
        looked for before the plugins' and the bundled ones. Created when first used."""
        return self._directories["user_resources_dir"]

    def plugin_folders(self) -> list[str]:
        """The plugins' own folders as of now, in the order plugins are looked for in."""
        return list(self._plugin_folders())

    def resource_roots(self) -> list[Path]:
        """The folders a resource is looked for in, in order: the user resources folder, the
        Resources folder of each plugin that has one (the plugin folders as of now), the resources
        directory (fsgameutil.resources). It looks on disk."""
        return resource_roots(
            user_resources=Path(self.user_resources_dir),
            plugin_folders=[Path(folder) for folder in self.plugin_folders()],
            bundled_resources=Path(self.resources_dir),
        )

    @property
    def roms_dir(self) -> str:
        """The ROMs directory (ROMs): where ROMs are added, and the first folder searched."""
        return self._directories["roms_dir"]

    @property
    def rom_dirs(self) -> list[str]:
        """The ROM search list without Amiga Forever's ROM folder: the ROMs directory, then
        Kickstarts when the data directory has it (the ROM scan's folders: fsuae/roms/romfolders.py
        and ROMService.folders)."""
        return list(self._rom_dirs)

    @property
    def configurations_dir(self) -> str:
        """The configurations directory (Configurations), where Save asks first."""
        return self._directories["configurations_dir"]

    @property
    def plugins_dir(self) -> str:
        """The plugins directory (Plugins), searched first for plugins."""
        return self._directories["plugins_dir"]

    @property
    def saves_dir(self) -> str:
        """The saves directory (Saves): the disks RP9 titles have changed, by title."""
        return self._directories["saves_dir"]

    @property
    def user_shaders_dir(self) -> str:
        """The user's Shaders folder (Resources/Shaders), where shader presets the user adds go;
        never created by FS-UAE, but by the Settings window's Open."""
        return user_shaders_dir(self._directories)

    @property
    def shader_dirs(self) -> list[str]:
        """The folders the shader key's relative paths are looked for in after the configuration's
        base directory, in order: the user's Shaders folder, then the bundled one
        (<resources>/Shaders), for presets that come with FS-UAE."""
        return [self.user_shaders_dir, os.path.join(self.resources_dir, SHADERS_FOLDER)]

    @property
    def kickstart_dir(self) -> str:
        """The directory users are told to put Kickstart ROMs in."""
        return self.roms_dir
