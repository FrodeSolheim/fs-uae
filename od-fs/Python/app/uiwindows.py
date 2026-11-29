"""The UI over the session: the UI's windows are hidden at Start (closing none), and F12 shows them
again as they were, with the F12 session window while a session runs, and hides them again, with or
without a session. Neither pauses nor resumes the session.

The UI's windows are fsgui's top-level windows in the normal band, such as the configuration
windows. Notifications (overlays), the main window's chrome (panels to fsgui, in fsapp's chrome
band), the session window (a panel, shown and hidden here explicitly), the emulator window (the
background band) and the dock (in the normal band, shown and hidden with the UI by
app/maindock.py) are not. The file pickers are the host's dialogs, which F12 leaves as
they are.

The keyboard focus: the first F12 in a launch focuses the live configuration's window, later ones
the window that had it last of the UI windows and the session window. The session window takes the
focus only when clicked or reached by navigation's menu input on a UI window or by Mod+B, and back
or menu on it (or Mod+B) gives it back to the UI window that had it."""

import logging
from collections.abc import Callable

import _fsapp
from fsapp.surfaceapi.v1 import Band, Keycode, Keymod, Role
from fsemu.pause import Pause
from fsgui.signal import Signal
from fsgui.window import Window
from fsgui.windowmanager import WindowManager
from fsuae import launches
from fsuae.configwindow import ConfigurationWindow

from app.dock import Dock
from app.launch import (
    add_start_listener,
    launch_file,
    remove_start_listener,
    started_from_front_end,
)
from app.sessionwindow import SessionWindow
from app.startzoom import StartZoom

logger = logging.getLogger(__name__)

# How far ahead of the start zoom's last step the fullscreen title bar's slide is, in seconds: fsgui
# places the title bar a UI frame after the step, so it leads the zoom a little instead of trailing.
TITLE_BAR_LEAD = 0.05

# The UI over the session, once set up (for the test aids).
_current: "UIWindows | None" = None


def current() -> "UIWindows | None":
    return _current


def is_ui_window(window: Window) -> bool:
    return (
        window.role == Role.TOP_LEVEL
        and window.band == Band.NORMAL
        and not isinstance(window, Dock)
    )


def new_configuration_window() -> Window:
    """Opens a window with a new configuration (shown), whose menu has New, Open and Open WHDLoad
    archive."""
    return ConfigurationWindow.new().show()


def raise_and_focus(window: Window) -> None:
    window.raise_()
    window.focus()


class UIWindows:
    def __init__(
        self,
        amiga_window: Window,
        pause: Pause,
        new_window: Callable[[], Window] = new_configuration_window,
    ) -> None:
        """amiga_window is the emulator window, which gets the focus when the UI hides; pause is
        fsemu's pause state, for the session window; new_window opens a window (shown) when the UI
        is shown with nothing to show."""
        self._amiga_window = amiga_window
        self._pause = pause
        self._new_window = new_window
        self._shown = True
        # Whether the UI hides when the start zoom ends (no F12 since its Start).
        self._hide_after_zoom = False
        # The windows hide() hid, shown again by show().
        self._hidden: list[Window] = []
        # The UI window that had the keyboard focus last, and whether the session window had it
        # after it.
        self._last_focused: Window | None = None
        self._session_window_focused_last = False
        # The last launch whose configuration's window show() has focused.
        self._focused_launch: int | None = None
        # Made at the first show with a session.
        self._session_window: SessionWindow | None = None
        self._start_zoom: StartZoom | None = None
        # How far above the client area's bottom edge the session window is (the dock's height when
        # the dock is below it), set before it is made.
        self.session_window_margin: float = 0
        # Emitted when the UI has been shown or hidden.
        self.shown_changed = Signal[[]]()
        # Emitted when title_bar_slide() may have changed.
        self.title_bar_slide_changed = Signal[[]]()
        WindowManager.get().window_focused.connect(self._on_window_focused)
        WindowManager.get().menu_navigation.connect(self._on_menu_navigation)

    @classmethod
    def setup(
        cls,
        amiga_window: Window,
        pause: Pause,
        new_window: Callable[[], Window] = new_configuration_window,
        start_zoom: StartZoom | None = None,
    ) -> "UIWindows":
        """The UI over the session, hidden at every Start (after the start zoom, when given, for
        Start in the default front end), toggled by F12, with Mod+B for the session window."""
        global _current
        ui = cls(amiga_window, pause, new_window)
        ui._start_zoom = start_zoom
        if start_zoom is not None:
            start_zoom.moved.connect(ui.title_bar_slide_changed.emit)
        add_start_listener(ui._on_start)
        _fsapp.register_shortcut(Keycode.F12, Keymod.NONE, ui.toggle)
        _fsapp.register_shortcut(Keycode.B, _fsapp.SHORTCUT_MOD, ui.session_window_shortcut)
        _current = ui
        return ui

    def close(self) -> None:
        """Stops following the Starts and the focus (the shortcuts stay registered)."""
        remove_start_listener(self._on_start)
        WindowManager.get().window_focused.disconnect(self._on_window_focused)
        WindowManager.get().menu_navigation.disconnect(self._on_menu_navigation)

    def is_shown(self) -> bool:
        return self._shown

    def title_bar_slide(self) -> float | None:
        """While the UI is to hide when the start zoom ends, how far the fullscreen title bar has
        slid up out of view (the zoom's motion, 0 to 1, TITLE_BAR_LEAD ahead), else None."""
        if not self._hide_after_zoom or self._start_zoom is None:
            return None
        return self._start_zoom.motion(TITLE_BAR_LEAD)

    def last_focused_window(self) -> Window | None:
        """The UI window that had the keyboard focus last, if it is still shown."""
        last = self._last_focused
        if last is not None and not last.is_destroyed() and last.visible:
            return last
        return None

    def session_window(self) -> SessionWindow | None:
        """The session window, if it has been made (at the first show with a session)."""
        return self._session_window

    def _on_start(self) -> None:
        """A configuration has been started: Start in the default front end zooms the emulator
        window in over the UI, which hides when the zoom ends unless F12 or Mod+B has shown it
        since, and the Amiga has the focus at once; other starts hide the UI at once."""
        zoom = self._start_zoom
        if zoom is None:
            self.hide()
        elif started_from_front_end():
            self._hide_after_zoom = True
            zoom.start(on_end=self._on_zoom_end)
            self._amiga_window.focus()
        else:
            zoom.skip()
            self.hide()

    def _on_zoom_end(self) -> None:
        if self._hide_after_zoom:
            self.hide()

    def toggle(self) -> None:
        """F12: shows the UI if it is hidden or hides when the start zoom ends (the session window
        opens over the zoom, and the UI stays when it ends), else hides it."""
        if self._shown and not self._hide_after_zoom:
            self.hide()
        else:
            self.show()

    def hide(self) -> None:
        """Hides the UI's windows and the session window, and gives the focus (and the input grab
        as it was) to the Amiga."""
        for window in WindowManager.get().get_windows():
            if is_ui_window(window) and window.visible and not window.is_destroyed():
                window.set_visible(False)
                if window not in self._hidden:
                    self._hidden.append(window)
        if self._session_window is not None:
            self._session_window.set_visible(False)
        self._shown = False
        self._hide_after_zoom = False
        # The grab follows the focus: applied again if it was wanted.
        self._amiga_window.focus()
        self.shown_changed.emit()

    def show(self, *, focus_session_window: bool = False, new_window: bool = True) -> None:
        """Shows the windows hide() hid, as they were, with the session window while a session runs,
        and focuses one of them (the session window when asked to). With no session and no UI
        window to show, a window with a new configuration is opened, so that New and Open stay
        reachable, unless new_window is False (the caller opens a window of its own). During the
        start zoom, the emulator window goes behind them."""
        self._hide_after_zoom = False
        if self._start_zoom is not None:
            self._start_zoom.lower()
        hidden, self._hidden = self._hidden, []
        for window in hidden:
            if not window.is_destroyed():
                window.set_visible(True)
        session_window = None
        if launches.current() is not None:
            session_window = self._show_session_window()
        self._shown = True
        target = self._focus_target()
        if target is None and session_window is None and new_window:
            target = self._new_window()
        if focus_session_window and session_window is not None:
            target = session_window
        if target is not None:
            raise_and_focus(target)
        self.shown_changed.emit()

    def session_window_shortcut(self) -> None:
        """Mod+B: with no session, nothing; with the UI hidden, shows it with the session window
        focused; from the session window, gives the focus back; else (a UI window or the Amiga
        focused) focuses the session window."""
        if launches.current() is None:
            return
        if not self._shown or self._hide_after_zoom:
            self.show(focus_session_window=True)
        elif self._session_window_has_focus():
            self.leave_session_window()
        else:
            self.focus_session_window()

    def focus_session_window(self) -> None:
        window = self._session_window
        if window is not None and window.visible:
            raise_and_focus(window)

    def leave_session_window(self) -> None:
        """Gives the focus back to the UI window that had it, else the live configuration's
        window."""
        target = self.last_focused_window()
        if target is None:
            target = self.live_window()
        if target is not None:
            raise_and_focus(target)

    def show_live_window(self) -> None:
        """Configuration on the session window: the live configuration's window, opened if it is
        not, raised and focused."""
        window = self.live_window()
        if window is not None:
            raise_and_focus(window)

    def live_window(self) -> Window | None:
        """The live configuration's window, shown; a launch with none (its window was closed, or it
        was started from the command line) gets one, on the configuration's file."""
        config = launches.current_configuration()
        if config is None:
            return None
        window = ConfigurationWindow.find(config)
        if window is not None:
            window.set_visible(True)
            return window
        file = launch_file(config)
        if file is None:
            logger.warning("The live configuration has no file identity")
        window = ConfigurationWindow(config, file)
        window.set_visible(True)
        return window

    def _show_session_window(self) -> SessionWindow:
        window = self._session_window
        if window is None:
            window = SessionWindow(
                self._pause,
                on_configuration=self.show_live_window,
                on_back=self.leave_session_window,
                bottom_margin=self.session_window_margin,
            )
            self._session_window = window
        window.update_state()
        window.set_visible(True)
        return window

    def _session_window_has_focus(self) -> bool:
        window = self._session_window
        return window is not None and WindowManager.get().focused_window is window

    def _focus_target(self) -> Window | None:
        """The first time in a launch, the live configuration's window; later, the window that had
        the focus last, else the live configuration's window if it is shown, else the last UI window
        shown, else none."""
        live = launches.current()
        if live is not None and live.launch != self._focused_launch:
            self._focused_launch = live.launch
            window = self.live_window()
            if window is not None:
                return window
        if self._session_window_focused_last and self._session_window is not None:
            return self._session_window
        last = self.last_focused_window()
        if last is not None:
            return last
        # REVIEW: With no window that had the focus left, the live window if shown, else the UI
        # window made last (the F12 window had it before the session window replaced it).
        live_window = ConfigurationWindow.find(launches.current_configuration())
        if live_window is not None and live_window.visible:
            return live_window
        shown = [
            w
            for w in WindowManager.get().get_windows()
            if is_ui_window(w) and w.visible and not w.is_destroyed()
        ]
        return shown[-1] if shown else None

    def _on_window_focused(self, window: Window) -> None:
        if is_ui_window(window):
            self._last_focused = window
            self._session_window_focused_last = False
        elif window is self._session_window:
            self._session_window_focused_last = True

    def _on_menu_navigation(self, window: Window) -> None:
        """Navigation's menu input on a UI window (or a popup of one, which has closed) moves the
        focus to the session window."""
        if is_ui_window(window.get_top_level_window()):
            self.focus_session_window()
