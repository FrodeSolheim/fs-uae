"""The alerts over the emulation (NotificationService): the in-session alert and its chip, and the
mouse grab, stacked in the emulator display's top right corner, below the title bar where it covers
the display (in fullscreen)."""

import logging
from dataclasses import dataclass
from typing import Protocol, Self

from fsapp.timerservice import Timer, TimerService
from fsgui.signal import Signal
from fsuae.alertservice import Severity
from fsuae.gui.alertoverlay import (
    MARGIN,
    AlertContent,
    AlertOverlay,
    Display,
    alert_scale,
    round_alert_units,
)

logger = logging.getLogger()

# Between stacked alerts, in alert units (alertoverlay.py).
ALERT_GAP = 12


class TitleBarCover(Protocol):
    """How much of the emulator display's top the title bar covers (fsuae/fsuaemainwindow.py's
    FSUAEMainWindow: in fullscreen, while the title bar is shown over the display)."""

    title_bar_cover_changed: Signal[[]]

    def title_bar_cover(self) -> int:
        """The height in pixels at the display's top that the title bar covers, 0 for none."""
        ...


@dataclass(frozen=True)
class Notification:
    """An alert that show_notification shows in full: for duration seconds, or until it is hidden
    for 0."""

    id: str
    title: str
    description: str
    severity: Severity
    duration: float


class NotificationService:
    """FS-UAE's alerts over the emulation, each shown by id in an alert overlay (alertoverlay.py),
    stacked downwards from the top right corner of the emulator display, ALERT_GAP apart, in the
    order they were shown (an alert shown again keeps its place); when one goes, the ones below it
    move up. An alert is shown in full for its duration and then goes, or until it is hidden
    (show_notification), or as its caller says, in full with a countdown or as the chip (show_full,
    start_countdown, show_chip: the in-session alert, insessionalert.py)."""

    # ----------------------------------------------------------------------------------------------
    _instance: "NotificationService"

    @classmethod
    def instance(cls) -> "NotificationService":
        return cls._instance

    @classmethod
    def _set_instance(cls, instance: Self) -> None:
        assert not hasattr(cls, "_instance")
        cls._instance = instance

    def set_instance(self) -> Self:
        self._set_instance(self)
        return self

    # ----------------------------------------------------------------------------------------------

    def __init__(
        self, display: Display, timers: TimerService, cover: TitleBarCover | None = None
    ) -> None:
        self._display = display
        self._timers = timers
        self._cover = cover
        self._notifications: dict[str, Notification] = {}
        # The alerts shown, in their order in the stack.
        self._windows: dict[str, AlertOverlay] = {}
        # The timers that hide alerts shown for a duration.
        self._hide_timers: dict[str, Timer] = {}
        display.fill_rect_changed.connect(self._relayout)
        if cover is not None:
            cover.title_bar_cover_changed.connect(self._relayout)

    def create_notification(
        self,
        id: str,
        title: str,
        description: str,
        *,
        severity: Severity = Severity.INFO,
        duration: float = 5,
    ) -> Notification:
        """Creates an alert for show_notification, replacing one with the id (one that is shown
        keeps what it shows until it is shown again). A duration of 0 means that it stays until it
        is hidden."""
        notification = Notification(id, title, description, severity, duration)
        self._notifications[id] = notification
        return notification

    def show_notification(self, id: str) -> None:
        """Shows an alert made with create_notification in full, for its duration from now."""
        notification = self._notifications.get(id)
        if notification is None:
            logger.warning(f"Notification with id '{id}' not found")
            return
        content = AlertContent(notification.severity, notification.title, notification.description)
        self.show_full(id, content)
        self._cancel_hide(id)
        if notification.duration > 0:
            self._hide_timers[id] = self._timers.call_after(
                notification.duration, lambda: self.hide_notification(id)
            )

    def show_full(self, id: str, content: AlertContent) -> None:
        """Shows the alert with the id in full, with its countdown if one runs (start_countdown)."""
        self._window(id).set_full(content)
        self._relayout()

    def start_countdown(self, id: str, duration: float) -> None:
        """Starts the countdown ring of the alert with the id, shown in full with details, again."""
        window = self._windows.get(id)
        if window is not None:
            window.start_countdown(duration)
            self._relayout()

    def show_chip(self, id: str, severity: Severity) -> None:
        """Shows the alert with the id as the chip."""
        self._window(id).set_chip(severity)
        self._relayout()

    def hide_notification(self, id: str) -> None:
        """Hides the alert with the id, if it is shown."""
        self._cancel_hide(id)
        window = self._windows.pop(id, None)
        if window is not None:
            window.hide()
            window.destroy()
            self._relayout()

    def window(self, id: str) -> AlertOverlay | None:
        """The window of the alert with the id, while it is shown."""
        return self._windows.get(id)

    def _window(self, id: str) -> AlertOverlay:
        window = self._windows.get(id)
        if window is None:
            window = AlertOverlay(id, self._timers, self._relayout)
            self._windows[id] = window
        return window

    def _cancel_hide(self, id: str) -> None:
        timer = self._hide_timers.pop(id, None)
        if timer is not None:
            timer.cancel()

    def _relayout(self) -> None:
        """Lays the alerts out at the alert scale and stacks them in the emulator display's top
        right corner, below the part of it the title bar covers."""
        x, y = self._display.get_surface_position()
        width, height = self._display.get_surface_size()
        scale = alert_scale(height)
        margin = round_alert_units(MARGIN, scale)
        gap = round_alert_units(ALERT_GAP, scale)
        right = x + width - margin
        covered = self._cover.title_bar_cover() if self._cover is not None else 0
        top = y + covered + margin
        for window in self._windows.values():
            alert_width, alert_height = window.lay_out(scale)
            window.place((right - alert_width, top))
            top += alert_height + gap
