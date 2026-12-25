"""The preparing panel: while a launch is prepared (fsuae.launches.preparing), from
SHOW_AFTER_SECONDS after it began, a small panel in the middle of the client area above the dock,
where the emulation will appear, shows the step being done, a progress bar (moving while the total
is not known) and Cancel, which cancels the launch (launches.cancel). It follows the launch's
progress (launches.progressed), and goes when preparing ends: the session starts, preparing fails,
or the launch is cancelled (Cancel, Stop, a newer Start, which shows its own panel after the delay).
A launch prepared in under SHOW_AFTER_SECONDS shows nothing.

It is a top-level of its own in the panel band, in front of the UI's windows: a moving bar repaints
its whole window every UI frame (fsgui paints windows whole), so the window is small. It is made
when shown and closed when it goes. It does not take the keyboard focus. Named PANEL_NAME, with its
Cancel named cancel, for the automation channel's UI tree. Sizes are design units."""

from collections.abc import Callable

from fsapp.api.surface.v1 import Band
from fsgui.borderlesswindow import BorderlessWindow
from fsgui.button import Button
from fsgui.font import Font
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.progressbar import ProgressBar
from fsgui.spacer import Spacer
from fsgui.theme import BoxShadow
from fsgui.windowmanager import WindowManager, get_client_size, get_reserved_bottom
from fsuae import launches
from fsuae.gui.theme import fsuae_theme
from fsuae.launches import Launch, Progress, Timer, Timers

# How long a launch is prepared before the panel shows.
SHOW_AFTER_SECONDS = 0.3

PANEL_NAME = "preparing-panel"
# The step before the preparing work has reported one.
FIRST_STEP = "Preparing…"
CANCEL_TEXT = "Cancel"

WIDTH = 400
PADDING = 20
GAP = 14
OUTLINE = 1
STEP_FONT = Font("UI", 13)
# As the Alerts panel's.
SHADOW = BoxShadow(offset=(0, 12), blur=30, colour=(0x1A, 0x1E, 0x27), alpha=0.35)


class PreparingPanel(BorderlessWindow):
    """The step, the progress bar and Cancel (on_cancel), centred in the client area above the
    dock."""

    raise_on_press = False

    def __init__(self, on_cancel: Callable[[], None]) -> None:
        super().__init__("Preparing", band=Band.PANEL)
        self.name = PANEL_NAME
        self.padding = (PADDING, PADDING, PADDING, PADDING)
        VerticalLayout(gap=GAP)
        self.step = Label(FIRST_STEP, font=STEP_FONT, elide=True, name="step").fill()
        self.bar = ProgressBar(None, name="progress").fill()
        with HorizontalLayout():
            Spacer(expand=True)
            Button(CANCEL_TEXT, name="cancel").on_activate(on_cancel)
        self.resize_to_fit_content(WIDTH)
        self.on(WindowManager.get().client_size_changed, self.place)
        self.place()

    def set_progress(self, progress: Progress | None) -> None:
        """Shows the progress: the step and its fraction (moving while None); FIRST_STEP, moving,
        before the first report."""
        if progress is None:
            progress = Progress(FIRST_STEP, None)
        self.step.set_text(progress.step)
        self.bar.set_value(progress.fraction)

    def place(self) -> None:
        """Centred in the client area above the dock (at its top when there is no room)."""
        client_width, client_height = get_client_size()
        width, height = self.get_window_size()
        available = client_height - get_reserved_bottom()
        self.move((max((client_width - width) / 2, 0), max((available - height) / 2, 0)))

    def get_shadow(self) -> BoxShadow | None:
        return SHADOW

    def on_paint(self) -> None:
        dc = self.create_window_dc()
        theme = fsuae_theme(self.theme)
        dc.set_pen_colour(theme.workspace_outline)
        dc.set_fill_colour(theme.card_background)
        dc.draw_filled_rectangle_with_outline((0, 0), self.get_window_size())


class PreparingPanelController:
    """Shows the preparing panel for the launch being prepared, SHOW_AFTER_SECONDS after it began
    (a timer, cancelled when preparing ends), and follows its progress; Cancel calls cancel."""

    def __init__(self, timers: Timers, cancel: Callable[[], object] = launches.cancel) -> None:
        self._timers = timers
        self._cancel_launch = cancel
        # The launch being prepared, its timer until the panel shows, and the panel once shown.
        self._launch: Launch | None = None
        self._timer: Timer | None = None
        self.panel: PreparingPanel | None = None
        launches.preparing_changed.connect(self._follow)
        launches.progressed.connect(self._progressed)
        self._follow()

    def disconnect(self) -> None:
        """Stops following the launches (for tests), and closes the panel."""
        launches.preparing_changed.disconnect(self._follow)
        launches.progressed.disconnect(self._progressed)
        self._launch = None
        self._hide()

    def _follow(self) -> None:
        launch = launches.preparing()
        if launch is self._launch:
            return
        self._launch = launch
        self._hide()
        if launch is not None:
            self._timer = self._timers.call_after(SHOW_AFTER_SECONDS, self._show)

    def _show(self) -> None:
        self._timer = None
        if self._launch is None or self.panel is not None:
            return
        self.panel = PreparingPanel(self._cancel)
        self.panel.set_progress(self._launch.progress)
        self.panel.show()

    def _hide(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        panel, self.panel = self.panel, None
        if panel is not None and not panel.is_destroyed():
            panel.close()

    def _progressed(self, launch: Launch, progress: Progress) -> None:
        if launch is self._launch and self.panel is not None:
            self.panel.set_progress(progress)

    def _cancel(self) -> None:
        """Cancel: the panel goes at once, and the launch is cancelled."""
        self._hide()
        self._cancel_launch()
