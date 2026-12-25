"""The UI over the session: the UI's windows are hidden at Start (closing none), shown again when a
Start fails (no session runs then), and F12 shows them again as they were, with the F12 session
window while a session runs, and hides them again, with or without a session. Neither pauses nor
resumes the session. Stop on the session window goes back to the workspace once the launch has
ended: the session window hides, and the UI is shown with the configuration that ran focused.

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
from typing import Protocol

import _fsapp
from fsapp.api.surface.v1 import Band, Keycode, Keymod, Role
from fsemu.pause import Pause
from fsgui.signal import Signal
from fsgui.window import Window
from fsgui.windowmanager import WindowManager
from fsuae import launches
from fsuae.configwindow import ConfigurationWindow

from app import startzoom
from app.dock import Dock
from app.launch import (
    add_start_failure_listener,
    add_start_listener,
    launch_file,
    remove_start_failure_listener,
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


class F12Panel(Protocol):
    """What F12 opens with the UI, when it wants to: it takes the keyboard focus from the window
    the UI would focus, and gives it back to it when it closes."""

    def wanted(self) -> bool: ...

    def open(self, previous_focus: Window | None) -> None: ...


def raise_and_focus(window: Window) -> None:
    window.raise_()
    window.focus()


class UIWindows:
    def __init__(
        self,
        amiga_window: Window,
        pause: Pause,
    ) -> None:
        """amiga_window is the emulator window, which gets the focus when the UI hides; pause is
        fsemu's pause state, for the session window."""
        self._amiga_window = amiga_window
        self._pause = pause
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
        # Emitted when the UI has been shown or hidden, or is to hide when the start zoom ends.
        self.shown_changed = Signal[[]]()
        # What F12 opens with the UI, when it wants to (the Alerts panel, app/maindock.py).
        self.f12_panel: F12Panel | None = None
        # Emitted when title_bar_slide() may have changed.
        self.title_bar_slide_changed = Signal[[]]()
        WindowManager.get().window_focused.connect(self._on_window_focused)
        WindowManager.get().menu_navigation.connect(self._on_menu_navigation)
        launches.stopped.connect(self._on_stopped)

    @classmethod
    def setup(
        cls,
        amiga_window: Window,
        pause: Pause,
        start_zoom: StartZoom | None = None,
    ) -> "UIWindows":
        """The UI over the session, hidden at every Start (after the start zoom, when given, for
        Start in the default front end), toggled by F12, with Mod+B for the session window."""
        global _current
        ui = cls(amiga_window, pause)
        ui._start_zoom = start_zoom
        if start_zoom is not None:
            start_zoom.moved.connect(ui.title_bar_slide_changed.emit)
        add_start_listener(ui._on_start)
        add_start_failure_listener(ui._on_start_failed)
        _fsapp.register_shortcut(Keycode.F12, Keymod.NONE, ui.toggle)
        _fsapp.register_shortcut(Keycode.B, _fsapp.SHORTCUT_MOD, ui.session_window_shortcut)
        _current = ui
        return ui

    def close(self) -> None:
        """Stops following the Starts and the focus (the shortcuts stay registered)."""
        remove_start_listener(self._on_start)
        remove_start_failure_listener(self._on_start_failed)
        WindowManager.get().window_focused.disconnect(self._on_window_focused)
        WindowManager.get().menu_navigation.disconnect(self._on_menu_navigation)
        launches.stopped.disconnect(self._on_stopped)

    def is_shown(self) -> bool:
        return self._shown

    def hides_after_zoom(self) -> bool:
        """Whether the UI hides when the start zoom ends (it is shown until then)."""
        return self._hide_after_zoom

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
        since, and the Amiga has the focus at once; other starts, and all starts while the zoom is
        disabled (startzoom.enabled), hide the UI at once."""
        zoom = self._start_zoom
        if zoom is None:
            self.hide()
        elif started_from_front_end() and startzoom.enabled():
            self._hide_after_zoom = True
            zoom.start(on_end=self._on_zoom_end)
            self._amiga_window.focus()
            self.shown_changed.emit()
        else:
            zoom.skip()
            self.hide()

    def _on_start_failed(self) -> None:
        """A Start has failed, which leaves no session (also when one ran before it, since a Start
        stops it first): the UI shows, so that the error and the configurations can be seen, and the
        input grab is let go, as when a launch has stopped."""
        _fsapp.release_input_grab()
        if not self._shown or self._hide_after_zoom:
            self.show()

    def _on_stopped(self, launch: launches.Launch) -> None:
        """The launch has ended, by Stop or by itself (an emulator plugin's program has ended), with
        no Start after it: back to the workspace. The input grab is let go, since the focus may stay
        with the emulator window, where it would stay applied. The session window hides, the UI
        shows if it is hidden, and the window of the configuration that ran gets the focus, else the
        UI window that had it last; with neither, the workspace is empty (the drop panel shows) and
        the focus stays with the emulator window."""
        _fsapp.release_input_grab()
        if self._session_window is not None:
            self._session_window.set_visible(False)
        self._session_window_focused_last = False
        if not self._shown or self._hide_after_zoom:
            self.show()
        target: Window | None = ConfigurationWindow.find(launch.config)
        if target is None or not target.visible:
            target = self.last_focused_window()
        if target is not None:
            raise_and_focus(target)

    def _on_zoom_end(self) -> None:
        if self._hide_after_zoom:
            self.hide()

    def toggle(self) -> None:
        """F12: shows the UI if it is hidden or hides when the start zoom ends (the session window
        opens over the zoom, and the UI stays when it ends), else hides it."""
        if self._shown and not self._hide_after_zoom:
            self.hide()
            return
        panel = self.f12_panel
        if panel is not None and panel.wanted():
            # One focus request, the panel's: fsapp grants requests in order, and the FocusIn of a
            # window focused before it would take the focus from the panel.
            panel.open(self.show(focus=False))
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

    def show(self, *, focus_session_window: bool = False, focus: bool = True) -> Window | None:
        """Shows the windows hide() hid, as they were, with the session window while a session runs,
        and focuses one of them (the session window when asked to), or without focus, only raises
        it; returns it. With no session and no UI
        window to show, the workspace is empty: the drop panel shows, and New and Open are on the
        dock. During the start zoom, the emulator window goes behind them."""
        self._hide_after_zoom = False
        if self._start_zoom is not None:
            self._start_zoom.lower()
        hidden, self._hidden = self._hidden, []
        for window in hidden:
            if not window.is_destroyed():
                window.set_visible(True)
        session_window = None
        if launches.current_launch() is not None:
            session_window = self._show_session_window()
        self._shown = True
        target = self._focus_target()
        if focus_session_window and session_window is not None:
            target = session_window
        if target is not None:
            if focus:
                raise_and_focus(target)
            else:
                target.raise_()
        self.shown_changed.emit()
        return target

    def session_window_shortcut(self) -> None:
        """Mod+B: with no session, nothing; with the UI hidden, shows it with the session window
        focused; from the session window, gives the focus back; else (a UI window or the Amiga
        focused) focuses the session window."""
        if launches.current_launch() is None:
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
        shown, else the session window if it is shown (a launch with no configuration, an emulator
        plugin's, may have no other window: focusing it takes the focus, and so the input grab, from
        the emulator), else none."""
        current = launches.current_launch()
        if current is not None and current.number != self._focused_launch:
            self._focused_launch = current.number
            window = self.live_window()
            if window is not None:
                return window
        if self._session_window_focused_last and self._session_window is not None:
            return self._session_window
        last = self.last_focused_window()
        if last is not None:
            return last
        # REVIEW: With no window that had the focus left, the live window if shown, else the UI
        # window made last (the old F12 window had it before the session window replaced it).
        live_window = ConfigurationWindow.find(launches.current_configuration())
        if live_window is not None and live_window.visible:
            return live_window
        shown = [
            w
            for w in WindowManager.get().get_windows()
            if is_ui_window(w) and w.visible and not w.is_destroyed()
        ]
        if shown:
            return shown[-1]
        session_window = self._session_window
        if session_window is not None and session_window.visible:
            return session_window
        return None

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
