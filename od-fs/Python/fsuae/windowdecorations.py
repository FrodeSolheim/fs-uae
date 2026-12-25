"""The main window's decorations, its title bar and borders: FS-UAE's own (custom, the default), or
the desktop's (native), from the global setting window_decorations, read when the main window is
created (a change shows from the next start). And what FS-UAE's own title bar shows: the app's icon
(titlebar_logo) and the version (titlebar_version), both on unless "0", followed as they change."""

import logging
from typing import Protocol

from fsuae.services.settingsservice import SettingsService

logger = logging.getLogger(__name__)

WINDOW_DECORATIONS_SETTING = "window_decorations"
CUSTOM = "custom"
NATIVE = "native"


def parse_window_decorations(value: str) -> str | None:
    """CUSTOM or NATIVE for the setting's value (CUSTOM when it is empty), or None when it is
    neither."""
    value = value.strip().lower()
    if not value or value == CUSTOM:
        return CUSTOM
    if value == NATIVE:
        return NATIVE
    return None


def native_window_decorations(settings: SettingsService) -> bool:
    """Whether the main window has the desktop's title bar and borders; an unknown value counts as
    custom."""
    value = settings.get(WINDOW_DECORATIONS_SETTING)
    decorations = parse_window_decorations(value)
    if decorations is None:
        logger.warning(
            "%s = %s is neither %s nor %s, ignored",
            WINDOW_DECORATIONS_SETTING,
            value,
            CUSTOM,
            NATIVE,
        )
        decorations = CUSTOM
    return decorations == NATIVE


TITLEBAR_LOGO_SETTING = "titlebar_logo"
TITLEBAR_VERSION_SETTING = "titlebar_version"


def _on_by_default(settings: SettingsService, key: str) -> bool:
    """On unless "0", as the Settings window's check box (on_by_default) writes it."""
    return settings.get(key) != "0"


def title_bar_shows_logo(settings: SettingsService) -> bool:
    return _on_by_default(settings, TITLEBAR_LOGO_SETTING)


def title_bar_shows_version(settings: SettingsService) -> bool:
    return _on_by_default(settings, TITLEBAR_VERSION_SETTING)


class TitleBarParts(Protocol):
    """What the title bar's settings are applied to (the main window, app/mainwindow.py)."""

    def set_title_bar_parts(self, *, logo: bool, version: bool) -> None: ...


def follow_title_bar_settings(settings: SettingsService, window: TitleBarParts) -> None:
    """Applies titlebar_logo and titlebar_version to the window now and whenever they change."""

    def apply() -> None:
        window.set_title_bar_parts(
            logo=title_bar_shows_logo(settings), version=title_bar_shows_version(settings)
        )

    def changed(key: str) -> None:
        if key in (TITLEBAR_LOGO_SETTING, TITLEBAR_VERSION_SETTING):
            apply()

    settings.changed.connect(changed)
    apply()
