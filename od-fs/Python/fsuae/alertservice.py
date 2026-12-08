"""The alerts: what FS-UAE tells the user without taking the input. An alert is open until the user
dismisses it, its cause goes away (resolved) or, for a session alert, its session ends (expired);
then it moves to the history, which also takes quiet events that never needed attention. The
history keeps the newest HISTORY_LIMIT entries, for this run only."""

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from typing import Self

from fsgui.signal import Signal

logger = logging.getLogger(__name__)

HISTORY_LIMIT = 100


class Severity(Enum):
    """How serious an alert is, in rising order."""

    INFO = 0
    WARNING = 1
    ERROR = 2


class Scope(Enum):
    """What an alert is about: the running session (it expires when the session ends), or FS-UAE
    in general (it outlives sessions)."""

    SESSION = "session"
    GENERAL = "general"


class Ending(Enum):
    """How a history entry got there: an alert dismissed, resolved or expired, or a quiet event."""

    DISMISSED = "Dismissed"
    RESOLVED = "Resolved"
    EXPIRED = "Expired"
    EVENT = ""


@dataclass(frozen=True)
class AlertAction:
    """Something the user can do about an alert, beside dismissing it. name is its name for the
    automation channel."""

    name: str
    text: str
    run: Callable[[], None]


@dataclass(frozen=True)
class Alert:
    """An open alert. The body is one or two plain sentences without paths; path is the file or
    folder it is about ("" for none). time is when it was raised, in seconds since the epoch. A
    session alert has the launch of its session."""

    id: str
    severity: Severity
    title: str
    body: str
    scope: Scope
    time: float = 0
    path: str = ""
    actions: tuple[AlertAction, ...] = ()
    launch: int | None = None


@dataclass(frozen=True)
class HistoryEntry:
    """An alert that is no longer open, or a quiet event; time is when it was raised or happened."""

    severity: Severity
    title: str
    body: str
    ending: Ending
    time: float
    path: str = ""


class AlertService:
    _instance: Self

    @classmethod
    def instance(cls) -> Self:
        return cls._instance

    @classmethod
    def _set_instance(cls, instance: Self) -> None:
        assert not hasattr(cls, "_instance")
        cls._instance = instance

    def set_instance(self) -> Self:
        self._set_instance(self)
        return self

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._open: list[Alert] = []
        # Newest first.
        self._history: list[HistoryEntry] = []
        # Emitted when alerts are raised or end, and when the history changes.
        self.changed: Signal[[]] = Signal()

    def now(self) -> float:
        return self._clock()

    @property
    def alerts(self) -> Sequence[Alert]:
        """The open alerts, in the order they were raised."""
        return tuple(self._open)

    @property
    def history(self) -> Sequence[HistoryEntry]:
        """The alerts no longer open and the quiet events, newest first."""
        return tuple(self._history)

    def add(self, alert: Alert) -> None:
        """Raises the alert (at the clock's time if it has none), unless one with its id is open."""
        if any(a.id == alert.id for a in self._open):
            logger.debug("Alert %s ignored: it is open", alert.id)
            return
        if alert.scope == Scope.SESSION and alert.launch is None:
            raise ValueError("a session alert has a launch")
        if not alert.time:
            alert = replace(alert, time=self._clock())
        logger.info(
            "Alert %s (%s, %s): %s: %s%s",
            alert.id,
            alert.severity.name.lower(),
            alert.scope.value,
            alert.title,
            alert.body,
            f" ({alert.path})" if alert.path else "",
        )
        self._open.append(alert)
        self.changed.emit()

    def dismiss(self, id: str) -> None:
        """The user dismissed the open alert with the id."""
        self._end([a for a in self._open if a.id == id], Ending.DISMISSED)

    def dismiss_all(self) -> None:
        self._end(list(self._open), Ending.DISMISSED)

    def resolve(self, id: str) -> None:
        """The cause of the open alert with the id has gone away."""
        self._end([a for a in self._open if a.id == id], Ending.RESOLVED)

    def launch_started(self, launch: int) -> None:
        """Expires the session alerts of the sessions before the launch."""
        self._end(
            [a for a in self._open if a.scope == Scope.SESSION and a.launch != launch],
            Ending.EXPIRED,
        )

    def record(self, severity: Severity, title: str, body: str = "", path: str = "") -> None:
        """Adds a quiet event to the history, such as a screenshot saved."""
        logger.info("Event: %s: %s", title, body)
        self._add_history(HistoryEntry(severity, title, body, Ending.EVENT, self._clock(), path))
        self.changed.emit()

    def _end(self, ended: Sequence[Alert], ending: Ending) -> None:
        for alert in ended:
            logger.info("Alert %s %s", alert.id, ending.value.lower())
            self._open.remove(alert)
            self._add_history(
                HistoryEntry(
                    alert.severity, alert.title, alert.body, ending, alert.time, alert.path
                )
            )
        if ended:
            self.changed.emit()

    def _add_history(self, entry: HistoryEntry) -> None:
        self._history.insert(0, entry)
        del self._history[HISTORY_LIMIT:]
