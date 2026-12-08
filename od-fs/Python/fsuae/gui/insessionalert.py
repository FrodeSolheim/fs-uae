"""The in-session alert: while the F12 workspace is hidden, a new alert is shown in full over the
emulation for a while, then shrinks into the chip, which stays while there are open alerts. In the
workspace, the open alerts are in the Alerts panel instead (fsuae/gui/alertspanel.py)."""

import logging
from collections.abc import Sequence
from typing import Protocol

from fsapp.timerservice import Timer, TimerService
from fsgui.signal import Signal
from fsuae.alertservice import Alert, AlertService
from fsuae.gui.alertoverlay import AlertContent
from fsuae.gui.notificationservice import NotificationService
from fsuae.gui.notificationtype import NotificationType

logger = logging.getLogger(__name__)


class Workspace(Protocol):
    """The F12 workspace (app/uiwindows.py's UIWindows)."""

    shown_changed: Signal[[]]

    def is_shown(self) -> bool: ...

    def hides_after_zoom(self) -> bool: ...


# How long the alert is shown in full after a new alert, in seconds.
FULL_DURATION = 30.0


class InSessionAlert:
    """Shows the open alerts over the emulation. While the F12 workspace is hidden (or is to hide
    when the start zoom ends), a new alert shows the in-session alert in full for FULL_DURATION,
    from its arrival: the most serious and, of those, the newest open alert, with the number of the
    others; another new alert shows it in full again, for FULL_DURATION from then. After that, and
    while no new alert comes, it is the chip, in the most serious open alert's severity, while there
    are open alerts. While the workspace is shown, it is hidden: an alert counts as seen there, and
    when the workspace hides again the chip comes at once. What is shown is decided in _update(), on
    every change to the alerts or the workspace."""

    def __init__(
        self,
        alerts: AlertService,
        notifications: NotificationService,
        workspace: Workspace,
        timers: TimerService,
    ) -> None:
        self._alerts = alerts
        self._notifications = notifications
        self._workspace = workspace
        self._timers = timers
        # The alerts that have been shown in full or in the workspace.
        self._seen: set[Alert] = set()
        # While the alert is shown in full: the timer that ends it.
        self._full_timer: Timer | None = None
        alerts.changed.connect(self._update)
        workspace.shown_changed.connect(self._update)
        self._update()

    def _workspace_hidden(self) -> bool:
        """Whether the workspace is hidden, or is to hide when the start zoom ends."""
        return not self._workspace.is_shown() or self._workspace.hides_after_zoom()

    def _update(self) -> None:
        alerts = self._alerts.alerts
        self._seen &= set(alerts)
        if not self._workspace_hidden():
            self._seen.update(alerts)
            self._end_full()
            self._hide()
            return
        if not alerts:
            self._end_full()
            self._hide()
            return
        new = [a for a in alerts if a not in self._seen]
        if new:
            self._seen.update(new)
            self._start_full()
        if self._full_timer is not None:
            shown = most_important(alerts)
            more = len(alerts) - 1
            content = AlertContent(shown.severity, shown.title, shown.body, more, details=True)
            self._notifications.show_full(NotificationType.ALERTS, content)
            if new:
                self._notifications.start_countdown(NotificationType.ALERTS, FULL_DURATION)
        else:
            severity = max(a.severity.value for a in alerts)
            chip = next(a.severity for a in alerts if a.severity.value == severity)
            self._notifications.show_chip(NotificationType.ALERTS, chip)

    def _hide(self) -> None:
        self._notifications.hide_notification(NotificationType.ALERTS)

    def _start_full(self) -> None:
        self._end_full()
        self._full_timer = self._timers.call_after(FULL_DURATION, self._on_full_ended)

    def _on_full_ended(self) -> None:
        self._full_timer = None
        self._update()

    def _end_full(self) -> None:
        if self._full_timer is not None:
            self._full_timer.cancel()
            self._full_timer = None


def most_important(alerts: Sequence[Alert]) -> Alert:
    """The most serious and, of those, the newest alert."""
    return max(reversed(alerts), key=lambda a: a.severity.value)
