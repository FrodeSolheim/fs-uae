"""The performance overlay (fsemu's performance graph), kept in the global setting performance_gui:
the view that is on (simple, detailed or sidebars, as in a configuration's fs.performance_gui), and
not set while it is off. The setting is handed to fsemu at startup and when it changes, and follows
the Alt+O shortcut, so that the next start shows what was shown last. FSEMU_PERFORMANCE_GUI in the
environment chooses the view at startup instead, and a configuration's fs.performance_gui when its
session starts; neither changes the setting."""

import os
from collections.abc import Callable

from fsapp.eventservice import Event, EventService

from fsuae.services.settingsservice import SettingsService

PERFORMANCE_OVERLAY_SETTING = "performance_gui"
PERFORMANCE_OVERLAY_VARIABLE = "FSEMU_PERFORMANCE_GUI"
# The app event fsemu sends when the shortcut has changed the view (fs/emu/perfgui.h).
PERFORMANCE_OVERLAY_EVENT = "FSEMU_PERFORMANCE_GUI"
OFF = "off"
SIMPLE = "simple"
VIEWS = (SIMPLE, "detailed", "sidebars")


def get_performance_overlay(settings: SettingsService) -> str:
    """The view the setting turns on, or OFF (also for a value that is not a view)."""
    value = settings.get(PERFORMANCE_OVERLAY_SETTING)
    return value if value in VIEWS else OFF


def follow_performance_overlay(
    settings: SettingsService, events: EventService, set_view: Callable[[str], object]
) -> None:
    """Hands the setting to set_view (fsemu.set_performance_gui) now and whenever it changes, and
    saves the view the shortcut changed to in it."""
    from_shortcut = False

    def on_changed(key: str) -> None:
        # Not a view the shortcut chose: fsemu has it already, or a later one.
        if key == PERFORMANCE_OVERLAY_SETTING and not from_shortcut:
            set_view(get_performance_overlay(settings))

    def on_shortcut(event: Event) -> None:
        nonlocal from_shortcut
        view = event.get("strdata")
        from_shortcut = True
        try:
            settings.set(PERFORMANCE_OVERLAY_SETTING, view if view in VIEWS else "")
        finally:
            from_shortcut = False

    if not os.environ.get(PERFORMANCE_OVERLAY_VARIABLE):
        set_view(get_performance_overlay(settings))
    settings.changed.connect(on_changed)
    events.add_listener(PERFORMANCE_OVERLAY_EVENT, on_shortcut)
