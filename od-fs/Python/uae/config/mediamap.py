"""A launch's media map: the paths its session gets for media whose paths in the configuration it
cannot open (the copies of an RP9 package's disks in the launch's run directory, for their package
paths), and back. The session sees only the session's paths, and everything else (the live
configuration, its windows, Save) only the configuration's.

The live state translates through it in both directions: the floppy commands it sends (by wrapping
the launch's command sender), and what the session sends back before it takes it (the report's
floppy and swap list values, and the values of floppy outcomes and session changes). A path the map
does not know (a disk the user chose from a file) passes through unchanged.
"""

from collections.abc import Mapping
from dataclasses import replace

from uae.config.liveoperations import MEDIA_KEYS
from uae.config.session import (
    Command,
    CommandSender,
    FloppyCommand,
    LiveEvent,
    Outcome,
    ReportValues,
    SessionChange,
)


class MediaMap:
    def __init__(self, session_paths: Mapping[str, str]) -> None:
        """session_paths: the session's path for each configuration's path it has one for."""
        self._to_session = dict(session_paths)
        self._to_configuration = {session: path for path, session in self._to_session.items()}

    def __bool__(self) -> bool:
        return bool(self._to_session)

    def session_path(self, path: str) -> str:
        """The path the session gets for the configuration's path (itself when not mapped)."""
        return self._to_session.get(path, path)

    def configuration_path(self, path: str) -> str:
        """The configuration's path for the session's path (itself when not mapped)."""
        return self._to_configuration.get(path, path)

    def report(self, report: ReportValues) -> ReportValues:
        """The report with the configuration's paths for the media options' values."""
        return {
            key: tuple(map(self.configuration_path, values)) if key in MEDIA_KEYS else values
            for key, values in report.items()
        }

    def event(self, event: LiveEvent) -> LiveEvent:
        """The event with the configuration's path for a media option's value; an outcome's reason
        names the configuration's paths too."""
        if event.key not in MEDIA_KEYS:
            return event
        match event:
            case Outcome(value=value, reason=reason):
                for session_path, path in self._to_configuration.items():
                    reason = reason.replace(session_path, path)
                return replace(event, value=self.configuration_path(value), reason=reason)
            case SessionChange(value=value):
                return replace(event, value=self.configuration_path(value))
        return event

    def sender(self, sender: CommandSender) -> CommandSender:
        """sender, sending floppy commands with the session's paths."""
        return _MappingSender(self, sender)


class _MappingSender:
    def __init__(self, media: MediaMap, sender: CommandSender) -> None:
        self._media = media
        self._sender = sender

    def send(self, command: Command, launch: int, request: int) -> None:
        if isinstance(command, FloppyCommand):
            command = replace(command, path=self._media.session_path(command.path))
        self._sender.send(command, launch, request)
