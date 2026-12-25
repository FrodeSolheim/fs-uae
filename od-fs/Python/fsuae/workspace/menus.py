"""The workspace's menus, after the Workbench's: Workspace (New configuration and Open file…, as the
dock's New and Open; Backdrop: Show icons and Show drop panel, Title bar: Show logo and Show
version, and Show dock, saved settings; Settings, About, Quit…), Window (Close and Update, for
the active window), Icons (Open, for the selected icon in the active window) and Tools (the
Utilities drawer's tools, run as their icons run them, as programs add themselves to Workbench's
Tools menu, and the ROM manager). The right button held on the workspace shows them
(fsgui/menustrip.py)."""

import logging

import _fsapp
from fsapp.api.surface.v1 import Band
from fsgui.button import Button
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.menustrip import MENU_SEPARATOR, Menu, MenuItem, Submenu
from fsgui.spacer import Spacer
from fsgui.windowmanager import WindowManager

from fsuae.gui.workspacewindow import WorkspaceWindow
from fsuae.services.settingsservice import SettingsService
from fsuae.windowdecorations import (
    TITLEBAR_LOGO_SETTING,
    TITLEBAR_VERSION_SETTING,
    native_window_decorations,
    title_bar_shows_logo,
    title_bar_shows_version,
)

from . import (
    dock_shown,
    drop_panel_shown,
    icons_shown,
    set_dock_shown,
    set_drop_panel_shown,
    set_icons_shown,
    utilities,
)
from .drawerwindow import DrawerWindow
from .icon import WorkspaceIcon, selected_icon

logger = logging.getLogger(__name__)


def workspace_menus() -> list[Menu]:
    return [
        Menu(
            "Workspace",
            [
                MenuItem("New configuration", open_new_configuration),
                MenuItem("Open file…", open_file_requester),
                MENU_SEPARATOR,
                Submenu(
                    "Backdrop",
                    [
                        MenuItem(
                            "Show icons",
                            toggle_icons,
                            checked=lambda: icons_shown(SettingsService.instance()),
                        ),
                        MenuItem(
                            "Show drop panel",
                            toggle_drop_panel,
                            checked=lambda: drop_panel_shown(SettingsService.instance()),
                        ),
                    ],
                ),
                Submenu(
                    "Title bar",
                    [
                        MenuItem(
                            "Show logo",
                            toggle_title_bar_logo,
                            checked=lambda: title_bar_shows_logo(SettingsService.instance()),
                        ),
                        MenuItem(
                            "Show version",
                            toggle_title_bar_version,
                            checked=lambda: title_bar_shows_version(SettingsService.instance()),
                        ),
                    ],
                    # As the Settings window's row: FS-UAE's own title bar only.
                    enabled=lambda: not native_window_decorations(SettingsService.instance()),
                ),
                MenuItem(
                    "Show dock",
                    toggle_dock,
                    checked=lambda: dock_shown(SettingsService.instance()),
                ),
                MENU_SEPARATOR,
                MenuItem("Settings", open_settings),
                MenuItem("About", open_about),
                MenuItem("Quit…", QuitWindow.open),
            ],
        ),
        Menu(
            "Window",
            [
                MenuItem("Close", close_active_window, enabled=lambda: active_window() is not None),
                MenuItem(
                    "Update", update_active_drawer, enabled=lambda: active_drawer() is not None
                ),
            ],
        ),
        Menu(
            "Icons",
            [
                MenuItem("Open", open_active_icon, enabled=lambda: active_icon() is not None),
            ],
        ),
        Menu("Tools", [*tool_items(), MENU_SEPARATOR, MenuItem("ROM manager", open_rom_manager)]),
    ]


def tool_items() -> list[MenuItem]:
    """The Utilities drawer's tools, each ending in "…" when it asks for more before it acts."""
    items = []
    for tool in utilities().contents or []:
        if tool.action is not None:
            items.append(MenuItem(tool.name + ("…" if tool.asks_first else ""), tool.action))
    return items


def toggle_icons() -> None:
    """Backdrop > Show icons: the volumes' icons on the backdrop, or not (saved)."""
    settings = SettingsService.instance()
    set_icons_shown(settings, not icons_shown(settings))


def toggle_drop_panel() -> None:
    """Backdrop > Show drop panel: the drop panel in the middle of the workspace, or not (saved)."""
    settings = SettingsService.instance()
    set_drop_panel_shown(settings, not drop_panel_shown(settings))


def toggle_dock() -> None:
    """Show dock: the dock along the bottom, or not (saved; app/maindock.py follows)."""
    settings = SettingsService.instance()
    set_dock_shown(settings, not dock_shown(settings))


def open_new_configuration() -> None:
    """New configuration, as the dock's New: a window with a new configuration."""
    from fsuae.configwindow import new_configuration

    new_configuration()


def open_file_requester() -> None:
    """Open file…, as the dock's Open: asks for files and opens them in configuration windows (a
    file an emulator plugin runs starts in it)."""
    from fsuae.alertservice import AlertService
    from fsuae.configwindow import ConfigurationWindow, open_configuration_dialog

    parent = ConfigurationWindow.last_focused()
    open_configuration_dialog(parent, AlertService.instance())


def open_settings() -> None:
    """Settings, as the dock's Settings: the Settings window."""
    from fsuae.settingswindow import SettingsWindow

    SettingsWindow.instance().show()


def open_rom_manager() -> None:
    """Tools > ROM manager, as the dock's ROMs: over the configuration window that had the focus
    last, if any."""
    from fsuae.configwindow import ConfigurationWindow
    from fsuae.roms.rommanagerwindow import ROMManagerWindow

    ROMManagerWindow.open(over=ConfigurationWindow.last_focused())


def toggle_title_bar_logo() -> None:
    """Title bar > Show logo, as the Settings window's switch (titlebar_logo, "0" when off)."""
    settings = SettingsService.instance()
    settings.set(TITLEBAR_LOGO_SETTING, "0" if title_bar_shows_logo(settings) else "")


def toggle_title_bar_version() -> None:
    """Title bar > Show version, as the Settings window's switch (titlebar_version)."""
    settings = SettingsService.instance()
    settings.set(TITLEBAR_VERSION_SETTING, "0" if title_bar_shows_version(settings) else "")


def open_about() -> None:
    from fsuae.aboutwindow import AboutWindow

    AboutWindow.instance().show()


def active_window() -> WorkspaceWindow | None:
    """The active window, as the Workbench's Window menu acts on: the focused top-level workspace
    window, unless it is on the backdrop (in the background band). None when none is focused, or
    the backdrop is active."""
    focused = WindowManager.get().focused_window
    if focused is None:
        return None
    window = focused.get_top_level_window()
    if not isinstance(window, WorkspaceWindow) or window.band == Band.BACKGROUND:
        return None
    return window


def close_active_window() -> None:
    """Closes the active window, as its close gadget does."""
    window = active_window()
    if window is not None:
        window.close()


def active_drawer() -> DrawerWindow | None:
    """The active window if it is a drawer window that shows a folder (Update reads it again)."""
    window = active_window()
    if isinstance(window, DrawerWindow) and window.item.folder is not None:
        return window
    return None


def update_active_drawer() -> None:
    """Window > Update: reads the active drawer's folder again, as Workbench's Update does."""
    drawer = active_drawer()
    if drawer is not None:
        drawer.update_contents()


def active_icon() -> WorkspaceIcon | None:
    """The selected icon if it is in the active window, as the Workbench's icon menu acts on: the
    focused window, or the backdrop when no window has the focus or a window on the backdrop (in
    the background band: an icon's, the emulator window) has it. The right press that shows the
    menus leaves the focus where it is (fsapp), wherever it is."""
    icon = selected_icon()
    if icon is None:
        return None
    window = icon.get_window().get_top_level_window()
    focused = WindowManager.get().focused_window
    if focused is not None:
        focused = focused.get_top_level_window()
    if focused is window:
        return icon
    backdrop_active = focused is None or focused.band == Band.BACKGROUND
    if backdrop_active and window.band == Band.BACKGROUND:
        return icon
    return None


def open_active_icon() -> None:
    icon = active_icon()
    if icon is not None:
        icon.open()


class QuitWindow(WorkspaceWindow):
    """Asks whether to quit FS-UAE, as the Workbench's Quit… does. Quit closes the host window, as
    its close button does."""

    has_zoom_gadget = False
    has_back_gadget = False

    _instance: "QuitWindow | None" = None

    @classmethod
    def open(cls) -> "QuitWindow":
        """Opens the window, or brings it to the front if it is open."""
        window = cls._instance
        if window is None or window.is_destroyed():
            window = cls()
            cls._instance = window
        return window.show()

    def __init__(self) -> None:
        super().__init__("Quit")
        self.padding = (24, 24, 24, 24)
        VerticalLayout(gap=24)
        Label("Do you really want to quit FS-UAE?")
        with HorizontalLayout(gap=8):
            Spacer(expand=True)
            Button("Cancel").on_activate(self.close)
            self.quit_button = Button("Quit").on_activate(self.quit)
        self.resize_to_fit_content(360)
        self.center_window()

    def quit(self) -> None:
        logger.info("Workspace: quit")
        self.close()
        _fsapp.close_window()
