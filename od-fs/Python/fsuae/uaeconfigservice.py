import logging
from collections.abc import Sequence
from typing import Self

import _fsuae_main
from fsapp.eventservice import (
    Event,
    EventService,
)
from uae.config.livestate import LiveState
from uae.config.session import (
    OUTCOME_KINDS,
    LiveEvent,
    Outcome,
    ReportValues,
    SessionChange,
    SessionFailed,
    SessionStopped,
    SessionWarning,
)
from uae.config.session import Event as SessionEvent

from fsuae import capsimgwarning, launches, mt32warning
from fsuae.alertservice import Alert, AlertAction, AlertService, Scope, Severity
from fsuae.gui.errorrequester import ErrorReports
from fsuae.portdevices import PortDevices

logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)

# The actions of the session warnings, by id. A warning not here gets none.
SESSION_WARNING_ACTIONS: dict[str, tuple[AlertAction, ...]] = {
    capsimgwarning.WARNING_ID: capsimgwarning.ACTIONS,
    mt32warning.WARNING_ID: mt32warning.ACTIONS,
}


class UAEConfigService:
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

    def __init__(self, event_service: EventService, alerts: AlertService) -> None:
        self.event_service = event_service
        self.alerts = alerts
        self.event_service.add_listener(_fsuae_main.REPORT_EVENT, self.__report_sent)

        self.port_devices = PortDevices()

    def __report_sent(self, event: Event) -> None:
        # The newest report and every event not taken: the session may have replaced the report
        # that woke us, and added events. Neither when an earlier event's take got them.
        report, raw_events = _fsuae_main.take_report_and_events()
        events = [item for raw in raw_events if (item := session_event(raw)) is not None]
        self.route(report, events)

    def route(
        self, report: tuple[int, str] | None, events: Sequence[tuple[int, SessionEvent]]
    ) -> None:
        """Gives the current launch's LiveState its events (each with its launch), in session
        order, and the report if it is that launch's, in one take, and its warnings to the alert
        service, as session alerts of the warning severity; drops the events and the report of any
        other launch (made before a new launch started). A stopped event goes to the launch
        lifecycle (launches.session_stopped) last, once the stopped session's events and report have
        been taken: the next launch may start then. A failed event (an emulator plugin's, before its
        stopped event) is reported after that, as an error in answer to the user's Start."""
        live = launches.current()
        # With or without a configuration (an emulator plugin's launch has no LiveState).
        current_launch = launches.current_launch()
        current = "none" if current_launch is None else str(current_launch.number)
        kept: list[LiveEvent] = []
        stopped: list[int] = []
        failed: list[Alert] = []
        for launch, item in events:
            if isinstance(item, SessionFailed):
                if current_launch is not None and launch == current_launch.number:
                    failed.append(failed_alert(current_launch, item))
            elif isinstance(item, SessionStopped):
                if current_launch is not None and launch == current_launch.number:
                    logger.info("Session stopped: launch %d", launch)
                else:
                    logger.info(
                        "Session stopped: launch %d (the current launch is %s)", launch, current
                    )
                stopped.append(launch)
            elif live is None or launch != live.launch:
                logger.debug(
                    "Event dropped: launch %d is not the current launch (%s): %s",
                    launch,
                    current,
                    describe(item),
                )
            else:
                logger.debug("Event: launch %d, %s", launch, describe(item))
                if isinstance(item, SessionWarning):
                    self.alerts.add(
                        Alert(
                            item.id,
                            Severity.WARNING,
                            item.title,
                            item.body,
                            Scope.SESSION,
                            path=item.path,
                            actions=SESSION_WARNING_ACTIONS.get(item.id, ()),
                            launch=launch,
                        )
                    )
                else:
                    kept.append(item)
        values = None
        if report is not None:
            launch, text = report
            logger.debug("Report taken: launch %d", launch)
            if live is None or live.launch != launch:
                logger.debug(
                    "Report dropped: launch %d is not the current launch (%s)", launch, current
                )
            else:
                values = parse_report(text)
        if live is not None and (values is not None or kept):
            self._take(live, values, kept)
        for launch in stopped:
            launches.session_stopped(launch)
        for alert in failed:
            ErrorReports.instance().report(alert)

    def _take(self, live: LiveState, values: ReportValues | None, kept: list[LiveEvent]) -> None:
        changed = live.take_report(values, kept)
        if values is None:
            return
        logger.debug("Report applied: launch %d, %d keys changed", live.launch, len(changed))
        for key in sorted(changed):
            if key in values:
                logger.debug("-----> %r <- %r", key, values[key])
            else:
                logger.debug('-rem-> %r <- ""', key)


def failed_alert(launch: launches.Launch, event: SessionFailed) -> Alert:
    """The error of an emulator plugin's session that could not be started, or failed."""
    return Alert(
        f"failed:{launch.number}",
        Severity.ERROR,
        f"Cannot play {launch.name}",
        event.reason or "The emulator could not run it. See the log file.",
        Scope.GENERAL,
    )


def session_event(raw: tuple[object, ...]) -> tuple[int, SessionEvent] | None:
    """An event as the take returns it (od-fs/fs/uae/report.h), with its launch, or None
    (logged) when it is not one."""
    match raw:
        case ("outcome", int(launch), int(request), str(key), str(kind), str(value), str(reason)):
            for known in OUTCOME_KINDS:
                if kind == known:
                    return launch, Outcome(request, key, known, value, reason)
        case ("change", int(launch), str(key), str(value), str(cause)):
            return launch, SessionChange(key, value, cause)
        case ("warning", int(launch), str(id), str(title), str(body), str(path)):
            return launch, SessionWarning(id, title, body, path)
        case ("failed", int(launch), str(reason)):
            return launch, SessionFailed(reason)
        case ("stopped", int(launch)):
            return launch, SessionStopped()
    logger.warning("Not a session event, left out: %r", raw)
    return None


def describe(event: SessionEvent) -> str:
    """An event for the log."""
    if isinstance(event, Outcome):
        reason = f", reason {event.reason!r}" if event.reason else ""
        return (
            f"outcome of request {event.request}: {event.key} {event.kind}, "
            f"value {event.value!r}{reason}"
        )
    if isinstance(event, SessionWarning):
        return f"warning {event.id}: {event.title!r}, {event.body!r}, {event.path!r}"
    if isinstance(event, SessionFailed):
        return f"session failed: {event.reason!r}"
    if isinstance(event, SessionStopped):
        return "session stopped"
    return f"change made in the session ({event.cause}): {event.key} = {event.value!r}"


def parse_report(report: str) -> dict[str, tuple[str, ...]]:
    """Each key's values in a report, in its order."""
    values: dict[str, list[str]] = {}
    for line in report.split("\n"):
        if line == "" or line.startswith(";"):
            continue
        key, sep, value = line.partition("=")
        if not sep:
            logger.warning("No = in the report's line %r", line)
            continue
        values.setdefault(key, []).append(value)
    return {key: tuple(key_values) for key, key_values in values.items()}
