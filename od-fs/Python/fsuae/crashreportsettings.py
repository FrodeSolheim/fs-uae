"""The crash reports' global settings (fsuae/services/settingsservice.py): whether to send crash
reports (ask, the default; always; never) and whether a report includes the log and the memory
dump of the stacks (1, or not set). The C side reads crash_reports too, before it starts the
crash reporter (od-fs/fsuae/fsuae-crashreporter.cpp): with never it is not started, so a change
from never takes effect at the next start."""

from enum import StrEnum

from fsuae.services.settingsservice import SettingsService

CRASH_REPORTS_SETTING = "crash_reports"
INCLUDE_LOG_SETTING = "crash_reports_include_log"
INCLUDE_MEMORY_DUMP_SETTING = "crash_reports_include_memory_dump"

# The documentation page on crash reports: what is sent, where it goes, and how to see a report
# before it is sent or have one deleted.
# REVIEW: Check that this URL resolves (the page on master in FrodeSolheim/fs-uae) before reporting
# builds ship.
CRASH_REPORTS_DOCUMENTATION_URL = (
    "https://github.com/FrodeSolheim/fs-uae/blob/master/od-fs/Docs/Crash%20reporting.md"
)

# The include choices, and why each can matter, as the Crash reports page and the crash window say
# them.
INCLUDE_LOG_TEXT = "Include the log"
INCLUDE_LOG_NOTE = (
    "The log says which configuration, hardware and Kickstart were used and what happened before "
    "the crash. It can name your games, disk images and folders."
)
INCLUDE_MEMORY_DUMP_TEXT = "Include a memory dump of the stacks"
INCLUDE_MEMORY_DUMP_NOTE = (
    "The memory dump lets the developer see the values the code was working on. It can hold "
    "pieces of paths and data, but none of the other memory: no Kickstart ROMs, disk images or "
    "files."
)


class CrashReports(StrEnum):
    """crash_reports' values. ASK is the default: it is not written to the settings file."""

    ASK = "ask"
    ALWAYS = "always"
    NEVER = "never"


def get_crash_reports(settings: SettingsService) -> CrashReports:
    """The setting, in any case; ASK when it is not set or is none of the values."""
    try:
        return CrashReports(settings.get(CRASH_REPORTS_SETTING).lower())
    except ValueError:
        return CrashReports.ASK


def set_crash_reports(settings: SettingsService, value: CrashReports) -> None:
    settings.set(CRASH_REPORTS_SETTING, "" if value == CrashReports.ASK else value.value)


def get_include_log(settings: SettingsService) -> bool:
    return settings.get(INCLUDE_LOG_SETTING) == "1"


def set_include_log(settings: SettingsService, include: bool) -> None:
    settings.set(INCLUDE_LOG_SETTING, "1" if include else "")


def get_include_memory_dump(settings: SettingsService) -> bool:
    return settings.get(INCLUDE_MEMORY_DUMP_SETTING) == "1"


def set_include_memory_dump(settings: SettingsService, include: bool) -> None:
    settings.set(INCLUDE_MEMORY_DUMP_SETTING, "1" if include else "")
