"""A session's shader preset on the emulation surface: the fs.shader key, else the shader setting.

fs.shader is FS-UAE's own key in .uae configurations (taken out in fsuae.startconfig, never sent to
the core), naming a RetroArch .glslp preset. A configuration without it gets the global shader
setting (the Settings window's Shaders page, SHADER_SETTING), as the monitor knobs do, and so
does an emulator plugin's session (fsuae.startconfig.start_emulator_plugin). A session
loads its preset and sets its pass chain on the emulation surface, or removes the chain when it has
none; a change of the setting applies to the running session at once, unless its configuration
sets fs.shader. A preset that cannot be found or loaded, and a chain the drawing side drops (it
does not compile; the app event FSAPP_STREAMED_CHAIN_FAILED), leave the plain picture and raise
one session alert with the preset's path; the details are in the log.

The setting's value is a preset's path relative to the Shaders folders (crt/crt-geom.glslp, as
find_presets lists them), or an absolute path for one elsewhere.
"""

import logging
import os
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Protocol, Self

from fsapp.eventname import EventName
from fsemu.shaders.description import ChainDescription
from fsemu.shaders.glslp import ShaderPresetError, load_preset

from fsuae.alertservice import Alert, AlertService, Scope, Severity

if TYPE_CHECKING:
    from fsapp.eventservice import Event

logger = logging.getLogger(__name__)

ALERT_ID = "shader"
# The global setting: the shader of configurations without fs.shader ("" for none).
SHADER_SETTING = "shader"
PRESET_SUFFIX = ".glslp"


class _Events(Protocol):
    def add_listener(self, name: str, listener: Callable[["Event"], None], /) -> None: ...


class _Changed(Protocol):
    def connect(self, listener: Callable[[str], None], /) -> object: ...


class _Settings(Protocol):
    @property
    def changed(self) -> _Changed: ...

    def get(self, key: str) -> str: ...


def find_preset(
    value: str,
    base_dir: str | None,
    shader_dirs: Sequence[str],
    *,
    next_to_configuration: bool = True,
) -> str | None:
    """The preset file the value names, or None when there is none: an absolute path as it is; a
    relative one against the configuration's base directory (the working directory when it has
    none; not without next_to_configuration, for the setting), then in each of the Shaders folders
    in order (shader_dirs: the user's, then the bundled one; "" entries are passed over)."""
    if os.path.isabs(value):
        return value if os.path.isfile(value) else None
    candidates = []
    if next_to_configuration:
        candidates.append(os.path.join(base_dir, value) if base_dir else os.path.abspath(value))
    candidates.extend(os.path.join(folder, value) for folder in shader_dirs if folder)
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return None


def find_presets(shader_dirs: Sequence[str]) -> list[str]:
    """The .glslp presets in the Shaders folders and their subfolders, as paths relative to their
    folder with /, each once (the first folder's where several have it), sorted without case.
    Hidden files and folders (a name starting with ".") are passed over."""
    found: dict[str, str] = {}
    for folder in shader_dirs:
        if not folder or not os.path.isdir(folder):
            continue
        for directory, subdirs, files in os.walk(folder):
            subdirs[:] = [name for name in subdirs if not name.startswith(".")]
            for name in files:
                if name.startswith(".") or not name.lower().endswith(PRESET_SUFFIX):
                    continue
                relative = os.path.relpath(os.path.join(directory, name), folder)
                found.setdefault(relative.replace(os.sep, "/"), folder)
    return sorted(found, key=lambda path: (path.casefold(), path))


def preset_value(path: str, shader_dirs: Sequence[str]) -> str:
    """The setting's value for a preset file chosen anywhere: its path relative to the first of the
    Shaders folders it is in, with /, else the absolute path."""
    path = os.path.abspath(path)
    for folder in shader_dirs:
        if not folder:
            continue
        relative = os.path.relpath(path, os.path.abspath(folder))
        if relative != os.pardir and not relative.startswith(os.pardir + os.sep):
            return relative.replace(os.sep, "/")
    return path


def _set_emulation_surface_chain(description: ChainDescription | None) -> None:
    # Imported here, so that the module can be used (and tested) without FS-UAE's C extensions.
    from fsemu.shaders.chain import set_emulation_surface_chain

    set_emulation_surface_chain(description)


class SessionShader:
    """Sets each session's shader (start), follows the shader setting while the session runs, and
    raises the alerts when a preset cannot be used."""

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
        shader_dirs: Sequence[str],
        set_chain: Callable[[ChainDescription | None], None] = _set_emulation_surface_chain,
        *,
        settings: _Settings | None = None,
        running_launch: Callable[[], int | None] = lambda: None,
    ) -> None:
        """settings: the global settings (the shader setting), or None for none; running_launch
        gives the launch whose session runs, or None, so that a change of the setting applies only
        to the session it was started for."""
        self._alerts = alerts
        self._shader_dirs = list(shader_dirs)
        self._set_chain = set_chain
        self._settings = settings
        self._running_launch = running_launch
        # The preset of the chain set, and its session's launch, or None.
        self._current: tuple[str, int] | None = None
        # The launch of the last session started, when its configuration has no fs.shader.
        self._follows_setting: int | None = None
        events.add_listener(EventName.FSAPP_STREAMED_CHAIN_FAILED, self._on_chain_failed)
        if settings is not None:
            settings.changed.connect(self._on_setting_changed)

    def setting(self) -> str:
        return self._settings.get(SHADER_SETTING).strip() if self._settings is not None else ""

    def start(self, value: str | None, base_dir: str | None, launch: int) -> None:
        """Sets the chain for the launch's session: of the fs.shader key's value, with the
        configuration's base directory, else (None or "") of the shader setting, else none; on the
        UI thread (lookup textures are decoded with _fsapp_image)."""
        value = (value or "").strip()
        if value:
            self._follows_setting = None
            self._apply(value, launch, base_dir=base_dir, next_to_configuration=True)
        else:
            self._follows_setting = launch
            self._apply(self.setting(), launch, base_dir=None, next_to_configuration=False)

    def _on_setting_changed(self, key: str) -> None:
        launch = self._follows_setting
        if key != SHADER_SETTING or launch is None or self._running_launch() != launch:
            return
        logger.info("Shader setting changed for the running session: %r", self.setting())
        # A new preset ends the old one's alert; a new failure raises its own.
        self._alerts.resolve(ALERT_ID)
        self._apply(self.setting(), launch, base_dir=None, next_to_configuration=False)

    def _apply(
        self, value: str, launch: int, *, base_dir: str | None, next_to_configuration: bool
    ) -> None:
        self._current = None
        if not value:
            self._set_chain(None)
            return
        path = find_preset(
            value, base_dir, self._shader_dirs, next_to_configuration=next_to_configuration
        )
        if path is None:
            logger.warning(
                "Shader preset %r not found (configuration's base directory %s, "
                "Shaders folders %s)",
                value,
                base_dir if next_to_configuration else "not used",
                ", ".join(self._shader_dirs),
            )
            self._set_chain(None)
            if os.path.isabs(value):
                reason = "The preset file was not found"
            elif next_to_configuration:
                reason = (
                    "The preset file was not found next to the configuration or in the Shaders "
                    "folder"
                )
            else:
                reason = "The preset file was not found in the Shaders folder"
            self._raise_alert(value, reason, launch)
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
