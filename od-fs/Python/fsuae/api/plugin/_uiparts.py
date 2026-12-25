"""The implementation of the plugin API's parts for UI halves that FS-UAE gives (the session API,
fsuae.api.session.v1; the picture API, fsuae.api.picture.v1; the window API, fsuae.api.window.v1),
on the UI thread.

The app calls in: session_starting when a session is about to start (app/launch.py), session_ended
when it has ended, and set_backend once its main window exists (both from app/app_init.py): the
backend does what the plugins ask of FS-UAE (app/pluginbackend.py), so that this module imports
without FS-UAE's native modules, for the tests.
Each plugin's UI half has a Client, with its handlers and its overrides (the window title, the
picture), which its API objects of each part share; when several plugins override the same thing,
the latest wins, and when it gives it back, the one before it is shown again.
"""

import logging
import os
from collections.abc import Callable, Sequence
from typing import Protocol

from uae.config.pathoptions import is_relative, with_slashes
from uae.config.volumes import volume_folders

from fsuae.api.picture import v1 as picture_v1
from fsuae.api.session import v1 as session_v1

logger = logging.getLogger(__name__)


class Backend(Protocol):
    """What the plugins' overrides are applied with."""

    def set_window_title(self, title: str | None) -> None:
        """The main window's title, or None for FS-UAE's own."""
        ...

    def set_picture(self, pal: picture_v1.Picture | None, ntsc: picture_v1.Picture | None) -> None:
        """The area fit's pictures, or with neither, FS-UAE's own picture."""
        ...


_clients: list["Client"] = []
_backend: Backend | None = None


class _Registration:
    def __init__(self, handlers: list["_Registration"], handler: Callable[..., object]) -> None:
        self._handlers = handlers
        self.handler = handler
        handlers.append(self)

    def cancel(self) -> None:
        if self in self._handlers:
            self._handlers.remove(self)


class Client:
    """A plugin's UI half, as the parts know it. An exception in one of its handlers is reported
    to on_error with what failed, within the except, and it goes on."""

    def __init__(self, name: str, on_error: Callable[[str], object]) -> None:
        self.name = name
        self.closed = False
        self._on_error = on_error
        self.starting: list[_Registration] = []
        self.ended: list[_Registration] = []
        # The overrides, None when the plugin has none.
        self.title: str | None = None
        # (pal, ntsc), at least one of them set.
        self.picture: tuple[picture_v1.Picture | None, picture_v1.Picture | None] | None = None
        _clients.append(self)

    def call(self, what: str, registrations: list[_Registration], *args: object) -> None:
        for registration in list(registrations):
            if self.closed:
                return
            # BaseException: SystemExit would end the UI thread, and with it FS-UAE.
            try:
                registration.handler(*args)
            except BaseException:
                self._on_error(what)

    def check_open(self, part: str) -> None:
        if self.closed:
            raise RuntimeError(f"the {part}'s client {self.name} is closed")

    def close(self) -> None:
        """Cancels the handlers and gives back the overrides."""
        if self.closed:
            return
        self.closed = True
        self.starting.clear()
        self.ended.clear()
        had_title = self.title is not None
        had_picture = self.picture is not None
        self.title = self.picture = None
        _clients.remove(self)
        if had_title:
            _apply_title()
        if had_picture:
            _apply_picture()


def _latest(values: list[object]) -> object:
    for value in reversed(values):
        if value is not None:
            return value
    return None


def _the_backend() -> Backend | None:
    if _backend is None:
        logger.warning("A plugin's override, but FS-UAE has not set the backend to apply it")
    return _backend


def _apply_title() -> None:
    backend = _the_backend()
    if backend is not None:
        title = _latest([client.title for client in _clients])
        backend.set_window_title(title if isinstance(title, str) else None)


def _apply_picture() -> None:
    backend = _the_backend()
    if backend is None:
        return
    picture = _latest([client.picture for client in _clients])
    if isinstance(picture, tuple):
        backend.set_picture(picture[0], picture[1])
    else:
        backend.set_picture(None, None)


class _Session:
    """session_v1.Session."""

    def __init__(self, options: list[tuple[str, str]], base_folder: str | None) -> None:
        self._options = options
        self._base_folder = base_folder
        self.open = True

    @property
    def options(self) -> Sequence[tuple[str, str]]:
        return tuple(self._options)

    @property
    def base_folder(self) -> str | None:
        return self._base_folder

    def volume_folder(self, name: str) -> str | None:
        found = None
        # with_slashes: a .uae file's `\` in paths, on other hosts than Windows.
        for volume, path in volume_folders(with_slashes(list(self._options))):
            if volume.casefold() == name.casefold():
                # The last one wins, as with any option.
                found = path
        if found is None:
            return None
        if is_relative(found):
            found = os.path.join(self._base_folder or os.getcwd(), found)
        return os.path.normpath(found)

    def add_option(self, key: str, value: str) -> None:
        if not self.open:
            raise RuntimeError("options can only be added while the session starting handler runs")
        self._options.append((key, value))


class SessionAPI:
    """session_v1.SessionAPI, bound to a plugin's client."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def on_session_starting(
        self, handler: session_v1.SessionStartingHandler
    ) -> session_v1.Registration:
        self._client.check_open("session API")
        return _Registration(self._client.starting, handler)

    def on_session_ended(self, handler: session_v1.SessionEndedHandler) -> session_v1.Registration:
        self._client.check_open("session API")
        return _Registration(self._client.ended, handler)


class PictureAPI:
    """picture_v1.PictureAPI, bound to a plugin's client."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def set_picture(
        self, pal: picture_v1.Picture | None = None, ntsc: picture_v1.Picture | None = None
    ) -> None:
        self._client.check_open("picture API")
        for picture in (pal, ntsc):
            if picture is not None and not isinstance(picture, picture_v1.Picture):
                raise TypeError(f"a picture must be a Picture or None, not {picture!r}")
        self._client.picture = None if pal is None and ntsc is None else (pal, ntsc)
        _apply_picture()


class WindowAPI:
    """window_v1.WindowAPI, bound to a plugin's client."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def set_window_title(self, title: str | None) -> None:
        self._client.check_open("window API")
        self._client.title = title
        _apply_title()


def set_backend(backend: Backend | None) -> None:
    """What applies the plugins' overrides (None: nothing, for the tests)."""
    global _backend
    _backend = backend


def session_starting(options: list[tuple[str, str]], base_folder: str | None) -> None:
    """Calls the plugins' session starting handlers, which may add to options (changed in place)."""
    session = _Session(options, base_folder)
    try:
        for client in list(_clients):
            client.call("its session starting handler", client.starting, session)
    finally:
        session.open = False


def session_ended() -> None:
    """Gives back the plugins' pictures, and calls their session ended handlers."""
    picture = any(client.picture is not None for client in _clients)
    for client in _clients:
        client.picture = None
    if picture:
        _apply_picture()
    for client in list(_clients):
        client.call("its session ended handler", client.ended)
