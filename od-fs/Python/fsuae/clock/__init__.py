"""The workspace's Clock, after the Workbench 3.1 Clock: opened from the Utilities drawer
(open_clock) and toggled with Mod+T (setup_clock_app). The modules: model (the settings, formats
and alarm, without the UI), face (the analogue face), clockwindow (the Clock, its menus and its two
windows) and setalarmwindow. The UI is imported when used, so that the model can be imported
without FS-UAE's C extensions (its tests)."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fsuae.servicecontainer import ServiceContainer


def open_clock() -> None:
    """Opens the Clock, or brings its window to the front if it is open."""
    from .clockwindow import Clock

    Clock.open()


def setup_clock_app(services: "ServiceContainer") -> None:
    """Toggles the Clock with Mod+T."""
    import _fsapp
    from fsapp.api.surface.v1 import Keycode

    from .clockwindow import Clock

    _fsapp.register_shortcut(Keycode.T, _fsapp.SHORTCUT_MOD, Clock.toggle)
