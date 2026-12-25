"""The plugin API's core: what a plugin's entry points are given, and the door to the API's parts.

A plugin's Plugin.ini names an entry point for each half it has:

    [python]
    ui = mypackage.ui:setup
    emulation = mypackage.emulation:setup

The UI half's setup(plugin) is called once, at the end of FS-UAE's start-up, in the main
interpreter on the UI thread, with a UIPlugin; it gets the surface API (plugin.surface_api(1)), the
session API (plugin.session_api(1)), the picture API (plugin.picture_api(1)) and the window API
(plugin.window_api(1)) from it. The emulation half's setup(plugin) is called at each session's
first frame boundary, in the emulation interpreter, with an EmulationPlugin; it gets the emulation
API from it (plugin.emulation_api(1)). This core changes only by addition. The parts are versioned
on their own, each in a module per version (fsapp.api.surface.v1, fsuae.api.session.v1,
fsuae.api.picture.v1, fsuae.api.window.v1, fsuae.api.emulation.v1); every version 1 is
provisional.
"""

from typing import TYPE_CHECKING, Protocol

from fsuae.api.emulation import v1 as _emulation_v1

if TYPE_CHECKING:
    # Only for the types: importing them costs the emulation interpreter time at a frame boundary.
    from fsapp.api.surface import v1 as _surface_v1

    from fsuae.api.picture import v1 as _picture_v1
    from fsuae.api.session import v1 as _session_v1
    from fsuae.api.window import v1 as _window_v1


class EmulationPlugin(Protocol):
    """The plugin object given to an emulation half's setup(plugin). Keep it to get API objects
    after setup."""

    @property
    def name(self) -> str:
        """Plugin.ini's [plugin] name, else the plugin folder's name."""
        ...

    @property
    def folder(self) -> str:
        """The plugin's folder, the one with its Plugin.ini."""
        ...

    @property
    def version(self) -> str:
        """Plugin.ini's [plugin] version, or "" when it has none."""
        ...

    def emulation_api(self, version: int) -> _emulation_v1.EmulationAPI:
        """The emulation API of a version, bound to this plugin: the same object for a version
        for the whole session. An unknown version raises ValueError."""
        ...


class UIPlugin(Protocol):
    """The plugin object given to a UI half's setup(plugin). Keep it to get API objects after
    setup."""

    @property
    def name(self) -> str:
        """Plugin.ini's [plugin] name, else the plugin folder's name."""
        ...

    @property
    def folder(self) -> str:
        """The plugin's folder, the one with its Plugin.ini."""
        ...

    @property
    def version(self) -> str:
        """Plugin.ini's [plugin] version, or "" when it has none."""
        ...

    def surface_api(self, version: int) -> "_surface_v1.SurfaceAPI":
        """The surface API of a version, bound to this plugin: the same object for a version as
        long as the UI runs. Its surfaces, timers and UI frame callbacks are the plugin's, and an
        exception in a callback is logged with the plugin's name. An unknown version raises
        ValueError."""
        ...

    def session_api(self, version: int) -> "_session_v1.SessionAPI":
        """The session API of a version (FS-UAE's sessions), bound to this plugin: the same object
        for a version as long as the UI runs. Its handlers are the plugin's, and an exception in
        one is logged with the plugin's name. An unknown version raises ValueError."""
        ...

    def picture_api(self, version: int) -> "_picture_v1.PictureAPI":
        """The picture API of a version (how the emulated picture is shown), bound to this plugin:
        the same object for a version as long as the UI runs. Its picture is the plugin's
        override. An unknown version raises ValueError."""
        ...

    def window_api(self, version: int) -> "_window_v1.WindowAPI":
        """The window API of a version (FS-UAE's main window), bound to this plugin: the same
        object for a version as long as the UI runs. Its title is the plugin's override. An
        unknown version raises ValueError."""
        ...


__all__ = ["EmulationPlugin", "UIPlugin"]
