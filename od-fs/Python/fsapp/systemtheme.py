"""The system's theme (light or dark), as SDL reports it: fsapp reads it on the main thread when it
starts and when it changes (od-fs/fsapp/fsapp-main.h), and queues the app event
SYSTEM_THEME_CHANGED_EVENT (EventName.FSAPP_SYSTEM_THEME_CHANGED) with the new theme as intdata
when it changes."""

from enum import IntEnum

import _fsapp

from fsapp.eventname import EventName


class SystemTheme(IntEnum):
    """SDL_SystemTheme: unknown when the system has no preference or SDL cannot tell (common on
    Linux without xdg-desktop-portal's color-scheme)."""

    UNKNOWN = 0
    LIGHT = 1
    DARK = 2


SYSTEM_THEME_CHANGED_EVENT = EventName.FSAPP_SYSTEM_THEME_CHANGED


def to_system_theme(value: int) -> SystemTheme:
    try:
        return SystemTheme(value)
    except ValueError:
        return SystemTheme.UNKNOWN


def get_system_theme() -> SystemTheme:
    """The system's theme, as fsapp last read it."""
    return to_system_theme(_fsapp.get_system_theme())
