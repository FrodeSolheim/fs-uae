"""A launch's live state: attached to the configuration started as the launch while it runs, with
what the session runs with (applied, from the launch's reports) and the requests made to it.

While live, an edit the live operations support is applied to the store at once and becomes one
request: one command per key it changes, sent with the launch and the request's ID. The session
answers per key with an outcome, and reports changes made in the session; these events advance
each key's confirmed choice in session order. One rule decides a requested key's value in the
store after every event: the choice of the key's newest outstanding request that is newer than its
newest applied or processed request, or, with none, its confirmed choice (explicit or implicit as
it was). A key is requested while it has such a request, and applied otherwise.

The keys are the UAE options and the FS-UAE settings (SettingKey) the live operations own. The port
device operation sends no command: the live state sets the port's device in the device assignment
and takes the request's applied outcome at once.
"""

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from uae.config.configuration import (
    LIVE_REASON,
    Append,
    ConfigChange,
    Edit,
    KeyLines,
    KeySet,
    Listener,
    SettingKey,
    StoreKey,
    Subscribers,
    Subscription,
    op_key,
)
from uae.config.liveoperations import (
    FLOPPY_DRIVES,
    DeviceAssignment,
    Operation,
    PortDeviceOperation,
    last_value,
    operation_for,
)
from uae.config.mediamap import MediaMap
from uae.config.session import (
    Command,
    CommandSender,
    LiveEvent,
    Outcome,
    ReportValues,
    SessionChange,
)

if TYPE_CHECKING:
    from uae.config.configuration import Configuration

logger = logging.getLogger(__name__)

__all__ = ["LiveState", "ReportValues", "Request"]

NO_REPORT_REASON = "Not available while the configuration is starting"
STOPPING_REASON = "The configuration is stopping"

# The keys whose values in a launch's first report are taken into the store where they differ from
# it, as changes made in the session: the floppy drive settings (not the images) and the hardware
# the configuration window shows, which a sparse .uae file leaves to the core.
FIRST_REPORT_KEYS: tuple[str, ...] = (
    *(f"floppy{drive}type" for drive in FLOPPY_DRIVES),
    *(f"floppy{drive}wp" for drive in FLOPPY_DRIVES),
    *(f"floppy{drive}sound" for drive in FLOPPY_DRIVES),
    "floppy_speed",
    "cpu_model",
    "chipset_compatible",
)

LiveStatus = Literal["requested", "applied"]

# Request IDs are numbered from 1 for the whole run, not per launch.
_last_request_id = 0


def next_request_id() -> int:
    """A new request ID (also for a test aid's requests, so that IDs stay unique)."""
    global _last_request_id
    _last_request_id += 1
    return _last_request_id


@dataclass
class Request:
    """A supported edit sent to the session: each key's choice after the edit, in the order the
    commands were sent, and the keys whose outcome is still to come."""

    id: int
    choices: dict[StoreKey, KeyLines]
    waiting: set[StoreKey] = field(default_factory=set)


class _UnconnectedSender:
    def send(self, command: Command, launch: int, request: int) -> None:
        logger.warning("No session to send %r to (launch %d, request %d)", command, launch, request)


class _UnconnectedDevices:
    def set_port_device(self, port: int, device: str) -> None:
        logger.warning("No device assignment to connect %r to port %d", device, port)


class LiveState:
    def __init__(
        self,
        launch: int,
        sender: CommandSender | None = None,
        devices: DeviceAssignment | None = None,
        media: MediaMap | None = None,
    ) -> None:
        self.launch = launch
        self._media = media
        self._sender: CommandSender = sender or _UnconnectedSender()
        if media:
            self._sender = media.sender(self._sender)
        self._devices: DeviceAssignment = devices or _UnconnectedDevices()
        self._applied: dict[str, tuple[str, ...]] = {}
        self._reported = False
        self._subscribers = Subscribers()
        self._config: "Configuration | None" = None
        self._confirmed: dict[StoreKey, KeyLines] = {}
        self._requests: dict[int, Request] = {}
        self._latest_request: dict[StoreKey, int] = {}
        # Each key's newest applied or processed request.
        self._newest_done: dict[StoreKey, int] = {}
        self._reasons: dict[StoreKey, str] = {}
        self._stopping = False

    @property
    def applied(self) -> ReportValues:
        """The values of the launch's last report (empty before its first)."""
        return self._applied

    @property
    def reported(self) -> bool:
        """Whether the launch has had a report."""
        return self._reported

    @property
    def confirmed(self) -> Mapping[StoreKey, KeyLines]:
        """Each requested key's last confirmed choice, as its explicit lines (none: implicit); at
        Start, the started configuration's."""
        return self._confirmed

    @property
    def requests(self) -> Mapping[int, Request]:
        """The requests sent, with outcomes still to come, by ID."""
        return self._requests

    @property
    def latest_request(self) -> Mapping[StoreKey, int]:
        """Each key's newest request."""
        return self._latest_request

    def status(self, key: StoreKey) -> LiveStatus:
        """Requested while the key has an outstanding request newer than its newest applied or
        processed one; applied otherwise."""
        return "requested" if self._shown_request(key) is not None else "applied"

    def rejection_reason(self, key: StoreKey) -> str:
        """The key's last rejection reason, kept until its next request or confirmation; ""."""
        return self._reasons.get(key, "")

    # Reports

    def apply_report(self, values: ReportValues) -> set[str]:
        """Replaces applied with a complete report's values; returns the keys whose values changed
        (a value, their number or their order), were added, or are missing (removed), and notifies
        them."""
        before = self._applied
        changed = {
            key for key in before.keys() | values.keys() if before.get(key) != values.get(key)
        }
        self._applied = dict(values)
        self._reported = True
        if changed:
            self._subscribers.notify(ConfigChange(options=frozenset(changed)))
        return changed

    def take_report(
        self, report: ReportValues | None, events: Sequence[LiveEvent] = ()
    ) -> set[str]:
        """Takes a report (None: none) and the events delivered with it: processes the events in
        session order, then the report, writes the values the rule decides into the configuration
        and notifies it once. Returns the keys of applied the report changed (apply_report). An
        ended launch's events change nothing. With a media map, the report's and the events' media
        paths are taken as the configuration's paths they map to."""
        if self._media:
            if report is not None:
                report = self._media.report(report)
            events = [self._media.event(event) for event in events]
        if self._config is None:
            if events:
                logger.debug("Launch %d has ended: %d events dropped", self.launch, len(events))
            return self.apply_report(report) if report is not None else set()
        before = self._statuses()
        touched: list[StoreKey] = []
        for event in events:
            self._take_event(event)
            touched.append(event.key)
        first = report is not None and not self._reported
        changed = self.apply_report(report) if report is not None else set()
        if report is not None and first:
            touched += self._take_first_report(report)
        after = self._statuses()
        # REVIEW: the first report notifies every key: check() starts accepting edits then, so
        # every row and control bound to the store checks again.
        self._config.write_live_lines(
            {key: self._decided_lines(key) for key in dict.fromkeys(touched)},
            status_changed={
                k for k in before.keys() | after.keys() if before.get(k) != after.get(k)
            },
            everything=first,
        )
        return changed

    def subscribe(self, keys: KeySet, listener: Listener) -> Subscription:
        """Calls listener after each report that changes a key in keys."""
        return self._subscribers.subscribe(keys, listener)

    # The configuration's side (Configuration calls these while the live state is attached)

    def attach(self, config: "Configuration") -> None:
        self._config = config

    def set_stopping(self) -> None:
        """The launch's session is stopping: from now on, every live change is refused (check gives
        STOPPING_REASON); notifies every key, so that what shows them checks again. Reports and
        events still come until the session has stopped."""
        if self._stopping:
            return
        self._stopping = True
        if self._config is not None:
            self._config.write_live_lines({}, everything=True)

    def end(self) -> None:
        """The launch has ended: its outstanding requests end with it, and live status and
        rejection reasons are cleared."""
        self._config = None
        self._confirmed.clear()
        self._requests.clear()
        self._latest_request.clear()
        self._newest_done.clear()
        self._reasons.clear()

    @property
    def _attached(self) -> "Configuration":
        assert self._config is not None, f"Launch {self.launch} has ended"
        return self._config

    def check(self, edit: Edit) -> str | None:
        """Why the edit is unavailable on the live configuration, or None."""
        if self._stopping:
            return STOPPING_REASON
        if not self._reported:
            return NO_REPORT_REASON
        if edit.base_model is not None:
            return LIVE_REASON
        by_operation: dict[int, tuple[Operation, list[StoreKey]]] = {}
        for op in edit.ops:
            key = op_key(op)
            if key is None or isinstance(op, Append):
                return LIVE_REASON
            operation = operation_for(key)
            if operation is None:
                return LIVE_REASON
            by_operation.setdefault(id(operation), (operation, []))[1].append(key)
        if not by_operation:
            return None
        after = self._attached.preview(edit)
        for operation, keys in by_operation.values():
            if isinstance(operation, PortDeviceOperation):
                reason = operation.check(self._applied, after, keys)
            else:
                reason = operation.check(
                    self._applied, after, [k for k in keys if isinstance(k, str)]
                )
            if reason is not None:
                return reason
        return None

    def prepare_request(self, keys: Iterable[StoreKey]) -> None:
        """Before a supported edit of these keys is applied: keeps their confirmed choices."""
        for key in keys:
            self._confirm_started(key)

    def send_request(self, keys: Sequence[StoreKey]) -> None:
        """After a supported edit is applied: makes it one request, and sends one command per key it
        changed (in the order the keys first appear in it) with the key's value. A port's device is
        set in the device assignment instead, and applied at once."""
        if not keys:
            return
        config = self._attached
        request = Request(next_request_id(), {k: config.key_lines(k) for k in keys}, set(keys))
        self._requests[request.id] = request
        for key in keys:
            self._latest_request[key] = request.id
            self._reasons.pop(key, None)
        for key in keys:
            operation = operation_for(key)
            assert operation is not None
            value = config.value(key)
            if isinstance(operation, PortDeviceOperation):
                assert isinstance(key, SettingKey)
                operation.assign(self._devices, key, value)
                self._take_event(Outcome(request.id, key, "applied", value))
            else:
                assert isinstance(key, str)
                self._sender.send(operation.command(key, value), self.launch, request.id)

    # Events

    def _take_event(self, event: LiveEvent) -> None:
        key = event.key
        self._confirm_started(key)
        match event:
            case SessionChange(_, value):
                self._confirmed[key] = self._explicit_line(key, value)
                self._reasons.pop(key, None)
            case Outcome():
                self._take_outcome(event)

    def _take_outcome(self, outcome: Outcome) -> None:
        key = outcome.key
        request = self._requests.get(outcome.request)
        if request is None or key not in request.waiting:
            logger.warning("Outcome of no outstanding request: %r", outcome)
            return
        request.waiting.discard(key)
        if not request.waiting:
            del self._requests[request.id]
        # An outcome of a request older than the key's newest applied or processed one only retires
        # it.
        if outcome.request < self._newest_done.get(key, 0):
            return
        match outcome.kind:
            case "applied" | "processed":
                self._confirmed[key] = request.choices[key]
                self._newest_done[key] = outcome.request
                self._reasons.pop(key, None)
            case "rejected":
                confirmed = self._confirmed[key]
                if outcome.value != self._attached.lines_value(key, confirmed):
                    self._confirmed[key] = self._explicit_line(key, outcome.value)
                self._reasons[key] = outcome.reason
            case "superseded":
                pass

    def _take_first_report(self, report: ReportValues) -> list[str]:
        """The first report's values of FIRST_REPORT_KEYS, where they differ from the store's, as
        changes made in the session; returns their keys."""
        keys: list[str] = []
        for key in FIRST_REPORT_KEYS:
            value = last_value(report, key)
            if value is not None and value != (self._attached.get(key) or ""):
                self._take_event(SessionChange(key, value, "start"))
                keys.append(key)
        return keys

    # The rule

    def _confirm_started(self, key: StoreKey) -> None:
        # Until its first request or event, a key has the started configuration's choice.
        if key not in self._confirmed:
            self._confirmed[key] = self._attached.key_lines(key)

    def _explicit_line(self, key: StoreKey, value: str) -> KeyLines:
        """The value confirmed explicit: one line, where the confirmed choice's first line was, or
        at the end."""
        confirmed = self._confirmed[key]
        if confirmed:
            return ((confirmed[0][0], value),)
        return ((len(self._attached.explicit_options), value),)

    def _shown_request(self, key: StoreKey) -> Request | None:
        newest_done = self._newest_done.get(key, 0)
        shown: Request | None = None
        for request in self._requests.values():
            if key in request.waiting and request.id > newest_done:
                if shown is None or request.id > shown.id:
                    shown = request
        return shown

    def _decided_lines(self, key: StoreKey) -> KeyLines:
        """The key's lines in the store, as the rule decides them."""
        request = self._shown_request(key)
        return request.choices[key] if request is not None else self._confirmed[key]

    def _statuses(self) -> dict[StoreKey, tuple[LiveStatus, str]]:
        keys = self._confirmed.keys() | self._reasons.keys()
        return {key: (self.status(key), self.rejection_reason(key)) for key in keys}
