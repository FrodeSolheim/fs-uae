"""The workspace's menus (fsuae/workspace/menus.py) on the right button, as on the Amiga: held on
any of the workspace's windows, or on the backdrop without a session (the emulator window, whose
emulation surface passes its pointer events on), while the workspace is shown, it shows the menu
titles over the host window's title bar, the Amiga's screen title bar (at the top of the screen in
full screen, where there is no title bar). While a workspace window with a menu strip of its own
is active (the Clock's; WorkspaceWindow.menus), its menus are shown instead of the workspace's, as
an Amiga program's replace Workbench's while its window is active. A right press on the Amiga
during a session still goes to the Amiga, since fsapp gives it the press."""

from collections.abc import Callable

from fsapp.api.surface._handover import CHROME_BAND, set_band
from fsapp.api.surface.v1 import Role
from fsgui.menustrip import Menu, MenuBarStyle, MenuBarView, MenuTracking, Rect
from fsgui.signal import Signal
from fsgui.types import Position
from fsgui.window import Window
from fsgui.windowmanager import WindowManager, get_client_size
from fsuae.gui.theme import chrome_title_bar, primary_text
from fsuae.gui.workspacewindow import MENU_SHORTCUT_PREFIX, WorkspaceWindow
from fsuae.workspace.menus import workspace_menus

from app.mainwindow import MainWindow
from app.mainwindowtitlebar import TITLE_BAR_HEIGHT


def setup_menus(shown: Callable[[], bool], shown_changed: Signal[[]]) -> None:
    """Opens the workspace's menus on a right press while shown() is true (the workspace is),
    and closes them when it no longer is (shown_changed)."""
    window_manager = WindowManager.get()
    # The bar looks as the title bar it covers.
    bar_style = MenuBarStyle(background=chrome_title_bar, text=primary_text)
    view = MenuBarView(
        title_bar_rect,
        prepare=in_chrome_band,
        bar_style=bar_style,
        shortcut_prefix=MENU_SHORTCUT_PREFIX,
    )

    def open_menus(window: Window, pointer: Position) -> MenuTracking | None:
        # A popup (a choice's menu) closes on the press instead.
        if not shown() or window.role == Role.POPUP:
            return None
        return MenuTracking(active_menus(), view, pointer)

    def follow_shown() -> None:
        if not shown():
            window_manager.cancel_menus()

    window_manager.menu_opener = open_menus
    shown_changed.connect(follow_shown)


def active_menus() -> list[Menu]:
    """The active window's own menus (WorkspaceWindow.menus), else the workspace's. The active
    window is the focused top-level, which the right press leaves as it is."""
    focused = WindowManager.get().focused_window
    if focused is not None:
        window = focused.get_top_level_window()
        if isinstance(window, WorkspaceWindow):
            menus = window.menus()
            if menus is not None:
                return menus
    return workspace_menus()


def title_bar_rect() -> Rect:
    """Where the host window's title bar is, in the client area's units; in full screen, where it
    has none, the same height at the top of the client area."""
    title_bar = MainWindow.get().title_bar
    if title_bar.is_visible():
        x, y = title_bar.get_window_position()
        width, height = title_bar.get_window_size()
        return (x, y, width, height)
    return (0, 0, get_client_size()[0], TITLE_BAR_HEIGHT)


def in_chrome_band(window: Window) -> None:
    """The menus in front of everything, the host window's title bar and the overlays too."""
    set_band(window.get_surface(), CHROME_BAND)
