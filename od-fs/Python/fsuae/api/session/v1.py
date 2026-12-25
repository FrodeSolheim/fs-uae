"""Version 1 of the session API: FS-UAE's sessions, from a plugin's UI half, on the UI thread.

Provisional: version 1 may still change until it is declared stable. FS-UAE implements the
interfaces (SessionAPI, Session, Registration). The module imports in plain Python, so a plugin's
logic can be tested outside FS-UAE with fakes of the interfaces.
"""

from collections.abc import Callable, Sequence
from typing import Protocol


class Session(Protocol):
    """A session about to start, given to the handlers of SessionAPI.on_session_starting."""

    @property
    def options(self) -> Sequence[tuple[str, str]]:
        """The session's options (UAE's, and FS-UAE's own fs.*), as (key, value) in order, with
        the ones the handlers have added so far. Paths may be relative to base_folder."""
        ...

    @property
    def base_folder(self) -> str | None:
        """The folder relative paths in the options are relative to (the configuration file's),
        or None when they are relative to the working folder."""
        ...

    def volume_folder(self, name: str) -> str | None:
        """The folder on the computer that the options mount as the volume name (case ignored, as
        AmigaOS compares names), made absolute with base_folder, or None when no folder is
        mounted with that name (hard files are not folders)."""
        ...

    def add_option(self, key: str, value: str) -> None:
        """Adds an option to the session, after its other options (a later option of the same key
        wins, as in a configuration file). Only while the handler runs: later, it raises
        RuntimeError."""
        ...


class Registration(Protocol):
    """A handler registered by a plugin's UI half. It stays until it is cancelled or the half is
    turned off; keeping this is only needed to cancel it."""

    def cancel(self) -> None:
        """Removes the handler; it is not called again. Cancelling again does nothing."""
        ...


SessionStartingHandler = Callable[[Session], object]
SessionEndedHandler = Callable[[], object]


class SessionAPI(Protocol):
    """The session API, version 1, bound to a plugin's UI half. An exception in one of its handlers
    is logged with the plugin's name, and the others still run."""

    def on_session_starting(self, handler: SessionStartingHandler) -> Registration:
        """Calls handler(session) on the UI thread when a session is about to start, after its
        launch has been prepared (WHDLoad archives unpacked, volumes added): the handler can read
        the session's options and add some. It must return quickly; the session starts after it."""
        ...

    def on_session_ended(self, handler: SessionEndedHandler) -> Registration:
        """Calls handler() on the UI thread when a session has ended."""
        ...


__all__ = [
    "Registration",
    "Session",
    "SessionAPI",
    "SessionEndedHandler",
    "SessionStartingHandler",
]
