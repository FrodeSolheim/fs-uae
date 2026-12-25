"""Chooses the plugins once a run, at the start of the UI's start-up (choose, before a session
can start), for both halves, and loads their UI halves in the main interpreter at its end (start;
both from app/app_init.py), giving each the surface API bound to it.

A UI half lives as long as the UI does. An exception in one of its callbacks is logged with its
name, and it goes on; one in its setup turns it off: its surfaces, timers and UI frame callbacks
are removed, its session API handlers too and its overrides (the title, the picture) given back,
and its package is unloaded.
"""

from collections.abc import Callable

import _fsuae_plugin
from fsapp.api.surface import _impl_v1, v1

from fsuae.api.picture import v1 as picture_v1
from fsuae.api.plugin import _discovery, _loading, _uiparts
from fsuae.api.session import v1 as session_v1
from fsuae.api.window import v1 as window_v1


def _log(text: str) -> None:
    for line in text.rstrip("\n").split("\n"):
        _fsuae_plugin.log(line)


class _Half:
    """A plugin's UI half: the client its API objects are bound to."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.client = _impl_v1.Client(name, self._failed)
        self.parts_client = _uiparts.Client(name, self._failed)

    def _failed(self, what: str) -> None:
        _log(f"{self.name} failed in {what}:\n{_loading.format_exc()}")

    def turn_off(self) -> None:
        self.client.close()
        self.parts_client.close()


class _UIPlugin:
    """fsuae.api.plugin.UIPlugin."""

    def __init__(self, choice: _discovery.Choice, half: _Half) -> None:
        self.name = choice.name
        self.folder = choice.folder
        self.version = choice.version
        self._half = half
        self._v1: _impl_v1.SurfaceAPI | None = None
        self._session_v1: _uiparts.SessionAPI | None = None
        self._picture_v1: _uiparts.PictureAPI | None = None
        self._window_v1: _uiparts.WindowAPI | None = None

    def surface_api(self, version: int) -> v1.SurfaceAPI:
        if version != 1:
            raise ValueError(f"No surface API version {version}; there is version 1")
        if self._v1 is None:
            self._v1 = _impl_v1.SurfaceAPI(self._half.client)
        return self._v1

    def session_api(self, version: int) -> session_v1.SessionAPI:
        if version != 1:
            raise ValueError(f"No session API version {version}; there is version 1")
        if self._session_v1 is None:
            self._session_v1 = _uiparts.SessionAPI(self._half.parts_client)
        return self._session_v1

    def picture_api(self, version: int) -> picture_v1.PictureAPI:
        if version != 1:
            raise ValueError(f"No picture API version {version}; there is version 1")
        if self._picture_v1 is None:
            self._picture_v1 = _uiparts.PictureAPI(self._half.parts_client)
        return self._picture_v1

    def window_api(self, version: int) -> window_v1.WindowAPI:
        if version != 1:
            raise ValueError(f"No window API version {version}; there is version 1")
        if self._window_v1 is None:
            self._window_v1 = _uiparts.WindowAPI(self._half.parts_client)
        return self._window_v1


_halves: list[_Half] = []
# The run's choice of plugins (choose), or None before it is made.
_choices: list[_discovery.Choice] | None = None


def _setup(choice: _discovery.Choice, half: _Half) -> Callable[[Callable[..., object]], object]:
    return lambda setup: setup(_UIPlugin(choice, half))


def choose(folders: list[str] | None = None) -> None:
    """Chooses the plugins in folders (by default the plugin folders, none when Python plugins are
    turned off) for the run, and hands those with an emulation half to every session."""
    global _choices
    if folders is None:
        folders = _fsuae_plugin.folders()
        if folders is None:
            _log("Python plugins are turned off (FSUAE_PYTHON_PLUGINS=0)")
            _choices = []
            return
    _choices = _discovery.choose(folders, _log)
    emulation = [choice for choice in _choices if _discovery.EMULATION in choice.entry_points]
    _fsuae_plugin.set_emulation_choices(_discovery.dumps(emulation), len(emulation))


def start(folders: list[str] | None = None) -> None:
    """Loads the UI halves of the run's chosen plugins, choosing them first if not chosen yet, or
    from folders when given."""
    if folders is not None or _choices is None:
        choose(folders)
    if not _choices:
        # None chosen (or Python plugins turned off), which is logged already.
        return
    for choice in _choices:
        entry_point = choice.entry_points.get(_discovery.UI)
        if entry_point is None:
            continue
        half = _Half(choice.name)
        # BaseException: SystemExit too, which would end the UI thread, and with it FS-UAE.
        try:
            loaded = _loading.load(choice, entry_point, _setup(choice, half), _log)
        except BaseException:
            half.turn_off()
            _log(f"Could not load the plugin in {choice.folder}:\n{_loading.format_exc()}")
            continue
        if loaded:
            _log(f"Loaded {choice.name}'s UI half ({choice.folder})")
            _halves.append(half)
    if not _halves:
        _log("No Python plugins with a UI half")
