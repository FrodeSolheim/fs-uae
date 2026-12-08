"""FS-UAE's global settings: those outside the configurations, chosen in the settings window and
kept in the settings file (`Settings.ini` in the base directory, or FS-UAE 3's and FS-UAE
Launcher's `Data/Settings.ini` when only that exists). The file has FS-UAE Launcher's format (a
`[settings]` section of `key = value` lines), and keys that mean the same keep the Launcher's
names, so that a Launcher `Settings.ini` copied over works. A key that is not set has its
default, which the code that reads it knows; setting a key to its default removes it from the
file.

FS-UAE Launcher and FS-UAE 3 use the same file, so a save merges: the file is read again, only the
keys this process changed since it last read or saved it are applied, and every other key and
section (FS-UAE Launcher's `[launcher]` with its `version` included) is kept in its order. The file
is replaced atomically; there is no lock, since settings are saved rarely and by hand."""

import configparser
import contextlib
import logging
import os
from typing import Self

from fsgui.signal import Signal

logger = logging.getLogger(__name__)

SECTION = "settings"


class SettingsService:
    """The global settings, each a string ("" is not set). Each change is saved at once and emitted
    with its key."""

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

    def __init__(self, path: str | None) -> None:
        """Reads the settings from the file at path (none in memory only, for tests). A missing
        file is no settings; one that cannot be read is logged, and not written over."""
        self.path = path
        self.changed = Signal[[str]]()
        self._values: dict[str, str] = {}
        self._changed_keys: set[str] = set()
        if path is not None:
            self._load(path)

    def get(self, key: str) -> str:
        return self._values.get(key, "")

    def keys(self) -> list[str]:
        """The keys that are set, sorted."""
        return sorted(self._values)

    def set(self, key: str, value: str) -> None:
        """Sets the key ("" removes it), saves the settings and emits changed, when the value is
        new."""
        if value == self.get(key):
            return
        if value:
            self._values[key] = value
        else:
            del self._values[key]
        self._changed_keys.add(key)
        self._save()
        self.changed.emit(key)

    def _read(self, path: str, not_done: str) -> configparser.ConfigParser | None:
        """The settings file read into a parser, an empty one when it does not exist, or None when
        it cannot be read, which is logged with what is not done for it."""
        parser = _parser()
        try:
            with open(path, encoding="UTF-8") as f:
                parser.read_file(f)
        except FileNotFoundError:
            pass
        except (OSError, UnicodeDecodeError, configparser.Error) as e:
            logger.error("Could not read %s, so %s: %s", path, not_done, e)
            return None
        return parser

    def _load(self, path: str) -> None:
        parser = self._read(path, "it is left as it is")
        if parser is None:
            return
        if parser.has_section(SECTION):
            for key, value in parser.items(SECTION):
                # The Launcher's own keys, which it did not mean to keep.
                if key.startswith("__") or not value:
                    continue
                self._values[key] = value
        logger.info("Read %d settings from %s", len(self._values), path)

    def _save(self) -> None:
        if self.path is None:
            return
        parser = self._read(self.path, "the settings are not saved")
        if parser is None:
            return
        if not parser.has_section(SECTION):
            parser.add_section(SECTION)
        for key in sorted(self._changed_keys):
            if key in self._values:
                parser.set(SECTION, key, self._values[key])
            else:
                parser.remove_option(SECTION, key)
        temp_path = f"{self.path}.{os.getpid()}.tmp"
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(temp_path, "w", encoding="UTF-8", newline="\n") as f:
                parser.write(f)
            os.replace(temp_path, self.path)
        except OSError as e:
            logger.error("Could not save %s: %s", self.path, e)
            with contextlib.suppress(OSError):
                os.remove(temp_path)
            return
        self._changed_keys.clear()


def _parser() -> configparser.ConfigParser:
    # Keys as they are written (not lowercased), and values without interpolation.
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # type: ignore[assignment, method-assign]
    return parser
