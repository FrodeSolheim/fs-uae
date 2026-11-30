"""The main window's dock (app/dock.py): its tiles and what they do, shown while the UI is (with the
session window above it), and Mod+D, which gives it the keyboard focus. Games, Demos, Arcade, Disks
and Help do nothing yet, and are disabled."""

import _fsapp
from fsapp.surfaceapi.v1 import Keycode
from fsgui.windowmanager import set_reserved_bottom
from fsuae.configwindow import new_configuration, open_configuration_dialog
from fsuae.roms.rommanagerwindow import ROMManagerWindow
from fsuae.settingswindow import SettingsWindow

from app.dock import DOCK_HEIGHT, Dock, DockItem
from app.uiwindows import UIWindows


def setup_dock(ui: UIWindows) -> Dock:
    """Puts the dock along the bottom of the main window's client area, shown while the UI is
    (zoomed windows stay above it), and registers Mod+D."""
    dock: Dock

    def open_configuration() -> None:
        open_configuration_dialog(dock)

    dock = Dock(
        left=[
            DockItem("new", "New", new_configuration, tooltip="New configuration"),
            DockItem("open", "Open", open_configuration, tooltip="Open configuration"),
        ],
        centre=[
            DockItem("games", "Games", None),
            DockItem("demos", "Demos", None),
            DockItem("arcade", "Arcade", None),
            DockItem("disks", "Disks", None),
            DockItem("roms", "ROMs", show_rom_manager, tooltip="ROM manager"),
        ],
        right=[
            DockItem("settings", "Settings", show_settings),
            DockItem("help", "Help", None),
        ],
    )
    dock.set_visible(ui.is_shown())
    ui.shown_changed.connect(lambda: dock.set_visible(ui.is_shown()))
    set_reserved_bottom(DOCK_HEIGHT)
    ui.session_window_margin = DOCK_HEIGHT

    def dock_shortcut() -> None:
        """Mod+D: gives the dock the keyboard focus (showing the UI if it is hidden), or from the
        dock, gives it back."""
        if dock.focused:
            dock.leave_keyboard()
            return
        if not ui.is_shown():
            ui.show(new_window=False)
        dock.enter_keyboard()

    _fsapp.register_shortcut(Keycode.D, _fsapp.SHORTCUT_MOD, dock_shortcut)
    return dock


def show_rom_manager() -> None:
    ROMManagerWindow.instance().show()


def show_settings() -> None:
    SettingsWindow.instance().show()
