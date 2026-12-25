"""What a live configuration exchanges with its session: the commands it sends through the ordered
command channel, and the events the session delivers with its reports (outcomes of requests,
changes made in the session and session warnings), in session order."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, Protocol, get_args

from uae.config.configuration import StoreKey

# Each key's values in a report, in the report's order.
ReportValues = Mapping[str, tuple[str, ...]]


@dataclass(frozen=True)
class OptionCommand:
    """Sets a UAE option."""

    key: str
    value: str


@dataclass(frozen=True)
class FloppyCommand:
    """Inserts an image into a floppy drive; "" ejects."""

    drive: int
    path: str


@dataclass(frozen=True)
class WriteProtectCommand:
    """Write-protects a floppy drive's disk, or makes it writable."""

    drive: int
    protect: bool


Command = OptionCommand | FloppyCommand | WriteProtectCommand


class CommandSender(Protocol):
    def send(self, command: Command, launch: int, request: int) -> None:
        """Sends a command to the launch's session, after the commands sent before it; request is
        the ID of the request it belongs to (0: none)."""


OutcomeKind = Literal["applied", "rejected", "superseded", "processed"]
OUTCOME_KINDS: tuple[OutcomeKind, ...] = get_args(OutcomeKind)


@dataclass(frozen=True)
class Outcome:
    """The session's answer to a request for one key: applied (the request's value is in effect),
    rejected (with a reason), superseded (dropped for a newer request before it took effect), or
    processed (the command was handled; for provisional operations). value is what the session now
    has for the key."""

    request: int
    key: StoreKey
    kind: OutcomeKind
    value: str = ""
    reason: str = ""


@dataclass(frozen=True)
class SessionChange:
    """A change made in the session, not by a request (the disk swapper, the first report's value
    of a key a live operation owns); cause says what made it."""

    key: str
    value: str
    cause: str = "session"


@dataclass(frozen=True)
class SessionWarning:
    """Something the user should know and act on while the session goes on (such as MT-32 ROMs
    that could not be loaded), in the session's words. The session sends each id at most once per
    launch. The body is one or two plain sentences without paths; path is the file or folder it is
    about ("" for none)."""

    id: str
    title: str
    body: str
    path: str


@dataclass(frozen=True)
class SessionFailed:
    """An emulator plugin's session could not be started, or stopped with an error: why, for the
    user, where the plugin tells it (a few lines), else "". The stopped event follows."""

    reason: str


@dataclass(frozen=True)
class SessionStopped:
    """The launch's session has stopped on a stop command: its shutdown is complete (its floppies,
    hard drives and other files flushed and closed), and the core waits for the next start."""


# The events a launch's LiveState takes; it does not take warnings, or the failed and stopped
# events.
LiveEvent = Outcome | SessionChange
Event = LiveEvent | SessionWarning | SessionFailed | SessionStopped
