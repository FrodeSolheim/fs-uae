"""The plugin API's core: what a plugin's entry points are given, and the door to the API's parts.

A plugin's Plugin.ini names an entry point for each half it has:

    [python]
    ui = mypackage.ui:setup
    emulation = mypackage.emulation:setup

The UI half's setup(plugin) is called once, at the end of FS-UAE's start-up, in the main
interpreter on the UI thread, with a UIPlugin; it gets the surface API from it
(plugin.surface_api(1)). The emulation half's setup(plugin) is called at each session's first frame
boundary, in the emulation interpreter, with an EmulationPlugin; it gets the emulation API from it
(plugin.emulation_api(1)). This core changes only by addition. The parts are versioned on their
own; the surface API's version 1 (fsapp.surfaceapi.v1) and the emulation API's
(fsuae_plugin.emulation.v1) are provisional.
"""

from typing import TYPE_CHECKING, Protocol

from fsuae_plugin.emulation import v1 as _emulation_v1

if TYPE_CHECKING:
    # Only for the types: importing it costs the emulation interpreter time at a frame boundary.
    from fsapp.surfaceapi import v1 as _surface_v1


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


__all__ = ["EmulationPlugin", "UIPlugin"]
