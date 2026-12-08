"""The workspace's menus, after the Workbench's: Workspace (Utilities; About…, Quit…) and Icons
(Open, for the selected icon in the active window). The right button held on the workspace shows
them (fsgui/menustrip.py)."""

import logging

import _fsapp
from fsapp.surfaceapi.v1 import Band
from fsgui.button import Button
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.menustrip import MENU_SEPARATOR, Menu, MenuItem
from fsgui.spacer import Spacer
from fsgui.windowmanager import WindowManager

from fsuae.gui.workspacewindow import WorkspaceWindow

from . import open_utilities
from .icon import WorkspaceIcon, selected_icon

logger = logging.getLogger(__name__)


def workspace_menus() -> list[Menu]:
    return [
        Menu(
            "Workspace",
            [
                MenuItem("Utilities", open_utilities),
                MENU_SEPARATOR,
                MenuItem("About…", open_about),
                MenuItem("Quit…", QuitWindow.open),
            ],
        ),
        Menu(
            "Icons",
            [
                MenuItem("Open", open_active_icon, enabled=lambda: active_icon() is not None),
            ],
        ),
    ]


def open_about() -> None:
    from fsuae.aboutwindow import AboutWindow

    AboutWindow.instance().show()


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
