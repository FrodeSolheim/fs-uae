"""The shader key: a session's shader preset on the emulation surface.

shader is FS-UAE's own key in .uae configurations (taken out in fsuae.startconfig, never sent to the
core), naming a RetroArch .glslp preset. A session started with it loads the preset and sets its
pass chain on the emulation surface; a session started without it removes the chain. A preset that
cannot be found or loaded, and a chain the drawing side drops (it does not compile; the app event
FSAPP_STREAMED_CHAIN_FAILED), leave the plain picture and raise one session alert with the preset's
path; the details are in the log.
"""

import logging
import os
from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol, Self

from fsapp.eventname import EventName
from fsemu.shaders.description import ChainDescription
from fsemu.shaders.glslp import ShaderPresetError, load_preset

from fsuae.alertservice import Alert, AlertService, Scope, Severity

if TYPE_CHECKING:
    from fsapp.eventservice import Event

logger = logging.getLogger(__name__)

ALERT_ID = "shader"


class _Events(Protocol):
    def add_listener(self, name: str, listener: Callable[["Event"], None], /) -> None: ...


def find_preset(value: str, base_dir: str | None, shaders_dir: str) -> str | None:
    """The preset file the shader key's value names, or None when there is none: an absolute path
    as it is; a relative one against the configuration's base directory (the working directory when
    it has none), then in the Shaders folder (shaders_dir, "" for none)."""
    if os.path.isabs(value):
        return value if os.path.isfile(value) else None
    candidates = [os.path.join(base_dir, value) if base_dir else os.path.abspath(value)]
    if shaders_dir:
        candidates.append(os.path.join(shaders_dir, value))
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return None


def _set_emulation_surface_chain(description: ChainDescription | None) -> None:
    # Imported here, so that the module can be used (and tested) without FS-UAE's C extensions.
    from fsemu.shaders.chain import set_emulation_surface_chain

    set_emulation_surface_chain(description)


class SessionShader:
    """Sets each session's shader (start) and raises the alerts when it cannot be used."""

    _instance: Self | None = None

    @classmethod
    def instance(cls) -> Self | None:
        """The one FS-UAE made at startup, or None (in tests that start sessions without it)."""
        return cls._instance

    def set_instance(self) -> Self:
        assert type(self)._instance is None
        type(self)._instance = self
        return self

    def __init__(
        self,
        events: _Events,
        alerts: AlertService,
        shaders_dir: str,
        set_chain: Callable[[ChainDescription | None], None] = _set_emulation_surface_chain,
    ) -> None:
        self._alerts = alerts
        self._shaders_dir = shaders_dir
        self._set_chain = set_chain
        # The preset of the chain set, and its session's launch, or None.
        self._current: tuple[str, int] | None = None
        events.add_listener(EventName.FSAPP_STREAMED_CHAIN_FAILED, self._on_chain_failed)

    def start(self, value: str | None, base_dir: str | None, launch: int) -> None:
        """Sets the chain of the shader key's value (None or "" for none) for the launch's session,
        with the configuration's base directory; on the UI thread (lookup textures are decoded
        with _fsapp_image)."""
        self._current = None
        value = (value or "").strip()
        if not value:
            self._set_chain(None)
            return
        path = find_preset(value, base_dir, self._shaders_dir)
        if path is None:
            logger.warning(
                "Shader preset %r not found (configuration's base directory %s, Shaders folder %s)",
                value,
                base_dir,
                self._shaders_dir,
            )
            self._set_chain(None)
            self._raise_alert(
                value,
                "The preset file was not found next to the configuration or in the Shaders folder",
                launch,
            )
            return
        logger.info("Shader preset: %s", path)
        try:
            description = load_preset(path)
        except ShaderPresetError as error:
            # The loader has logged the details.
            logger.warning("Shader preset %s not used: %s", path, error)
            self._set_chain(None)
            self._raise_alert(path, str(error), launch)
            return
        self._current = (path, launch)
        self._set_chain(description)

    def _on_chain_failed(self, event: "Event") -> None:
        reason = event.get("strdata", "") or "the shader does not run"
        if self._current is None:
            logger.info("A pass chain failed with no shader set: %s", reason)
            return
        path, launch = self._current
        self._current = None
        self._raise_alert(path, reason[:1].upper() + reason[1:], launch)

    def _raise_alert(self, path: str, reason: str, launch: int) -> None:
        # REVIEW: Raised while the session starts, before the launch's start listeners hide the
        # workspace (app.launch._start_session), so an alert panel open then counts it as seen.
        self._alerts.add(
            Alert(
                ALERT_ID,
                Severity.WARNING,
                f"The shader {os.path.basename(path)} could not be used",
                f"{reason}. The picture is shown without it.",
                Scope.SESSION,
                path=path,
                launch=launch,
            )
        )
