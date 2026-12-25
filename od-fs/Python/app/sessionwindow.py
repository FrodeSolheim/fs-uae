"""The F12 session window: a bar along the bottom of the main window's client area for acting on the
running session, with Reset, Pause or Resume, Stop, and Configuration. A borderless top-level in the
panel band, as wide as the client area and moved along its bottom edge when the client area changes
(a resize, fullscreen), above the dock (app/dock.py), which is shown with the UI too;
app/uiwindows.py shows and hides it with the UI while a session runs, and hides it when Stop has
ended the launch. The client area, not the host window: like the title bar, the bar stays inside
the outline the main window draws around it (app/mainwindowborder.py, on Wayland).

fsgui has no focus movement between a window's widgets, so the bar handles navigation itself while
it has the keyboard focus: left and right move a highlight between the buttons (shown only while it
has the focus), accept presses the highlighted one, and back or menu give the focus back."""

import logging
from collections.abc import Callable

from fsapp.api.surface.v1 import Band, Navigation, NavigationEvent
from fsemu.pause import Pause
from fsgui.borderlesswindow import BorderlessWindow
from fsgui.button import Button
from fsgui.layout import HorizontalLayout
from fsgui.windowmanager import WindowManager, get_client_size
from fsuae import launches
from fsuae.gui.theme import fsuae_theme, session_background

from app.launch import reset_session

logger = logging.getLogger(__name__)


class SessionButton(Button):
    """A button of the bar, outlined while navigation has it highlighted."""

    def __init__(self, text: str, name: str) -> None:
        super().__init__(text, name=name)
        self.highlighted = False

    def accepts_focus(self) -> bool:
        # The bar moves its own highlight between its buttons (navigation), not widget focus.
        return False

    def set_highlighted(self, highlighted: bool) -> None:
        if highlighted != self.highlighted:
            self.highlighted = highlighted
            self.refresh()

    def on_paint(self) -> None:
        super().on_paint()
        if self.highlighted:
            dc = self.create_dc()
            dc.set_pen_colour(fsuae_theme(self.theme).session_highlight)
            dc.draw_outline((0, 0), self.size, width=2)


class SessionWindow(BorderlessWindow):
    def __init__(
        self,
        pause: Pause,
        *,
        on_configuration: Callable[[], None],
        on_back: Callable[[], None],
        bottom_margin: float = 0,
    ) -> None:
        """on_configuration shows the live configuration's window; on_back gives the focus back to
        the UI window that had it. bottom_margin is how far above the client area's bottom edge the
        bar is (above the dock)."""
        super().__init__("Session", padding=(8, 12, 8, 12), band=Band.PANEL)
        self.style.background_color = session_background
        self._pause = pause
        self._on_back = on_back
        self._bottom_margin = bottom_margin
        with HorizontalLayout(gap=8):
            # Named for tests (the automation channel's widget paths).
            self.reset_button = SessionButton("Reset", "reset").on_activate(self._reset)
            self.pause_button = SessionButton("Pause", "pause").on_activate(self._toggle_pause)
            self.stop_button = SessionButton("Stop", "stop").on_activate(self._stop)
            self.configuration_button = SessionButton("Configuration", "configuration").on_activate(
                on_configuration
            )
        self.buttons = [
            self.reset_button,
            self.pause_button,
            self.stop_button,
            self.configuration_button,
        ]
        # The highlighted button's index (shown only while the bar has the focus).
        self._highlight = 0
        self.resize_to_fit_content()
        self.on(pause.changed, self._on_pause_changed)
        self._show_pause_state()
        self._follow_client_area()
        self.on(WindowManager.get().client_size_changed, self._follow_client_area)

    def update_state(self) -> None:
        """Reset, Pause and Stop are enabled while the session runs (not once it is stopping), and
        Configuration while the current launch has a configuration."""
        running = launches.session_running()
        for button in (self.reset_button, self.pause_button, self.stop_button):
            button.set_enabled(running)
        self.configuration_button.set_enabled(launches.current_configuration() is not None)

    def highlighted(self) -> str | None:
        """The highlighted button's label, or None while the bar does not have the focus."""
        for button in self.buttons:
            if button.highlighted:
                return button.text
        return None

    def _reset(self) -> None:
        reset_session()

    def _stop(self) -> None:
        """Stops the session; app/uiwindows.py goes back to the workspace when the launch has
        ended."""
        launches.stop()
        self.update_state()

    def _toggle_pause(self) -> None:
        self._pause.set_paused(not self._pause.paused)

    def _on_pause_changed(self, _paused: bool) -> None:
        self._show_pause_state()

    def _show_pause_state(self) -> None:
        text = "Resume" if self._pause.paused else "Pause"
        if text != self.pause_button.text:
            self.pause_button.set_text(text)
        logger.info('Session window: the pause button says "%s"', text)

    def _follow_client_area(self) -> None:
        """As wide as the client area, along its bottom edge (above the bottom margin)."""
        width, height = get_client_size()
        if self.get_width() != width:
            self.set_width(width)
        position = (0, height - self._bottom_margin - self.get_height())
        if self.get_position() != position:
            self.move(position)

    def on_paint(self) -> None:
        super().on_paint()
        dc = self.create_window_dc()
        dc.set_pen_colour(fsuae_theme(self.theme).session_outline)
        dc.draw_outline((0, 0), self.get_window_size(), right=False, bottom=False, left=False)

    def on_focus(self) -> None:
        super().on_focus()
        # REVIEW: Each time the bar gets the focus, the highlight starts at the first enabled button
        # (Reset, unless the session is stopping).
        self._highlight = next((i for i, b in enumerate(self.buttons) if b.enabled), 0)
        self._show_highlight()

    def on_blur(self) -> None:
        super().on_blur()
        self._show_highlight()

    def _show_highlight(self) -> None:
        for index, button in enumerate(self.buttons):
            button.set_highlighted(self.focused and index == self._highlight)

    def _move_highlight(self, step: int) -> None:
        """Highlights the next enabled button to the left (step -1) or right (1), if any."""
        index = self._highlight + step
        while 0 <= index < len(self.buttons):
            if self.buttons[index].enabled:
                self._highlight = index
                self._show_highlight()
                return
            index += step

    def on_navigation(self, event: NavigationEvent) -> None:
        match event.value:
            case Navigation.LEFT:
                self._move_highlight(-1)
            case Navigation.RIGHT:
                self._move_highlight(1)
            case Navigation.ACCEPT:
                self.buttons[self._highlight].on_left_click()
            case Navigation.BACK | Navigation.MENU:
                self._on_back()
            case _:
                pass
