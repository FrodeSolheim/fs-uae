import logging

from fsapp.api.surface.v1 import Registration, SurfaceAPI

from .resources import set_resource_dirs as set_resource_dirs

logger = logging.getLogger(__name__)

# fsgui's frame's UI frame registration.
_ui_frame: Registration | None = None


def fsgui_init(api: SurfaceAPI | None = None) -> None:
    """Starts fsgui: its frame runs in every UI frame, and it draws at the display scale until its
    surfaces' configures bring another. fsgui uses the surface API object it is given (a plugin's
    vendored copy, the plugin's: plugin.surface_api(1)), else FS-UAE's own; call it before creating
    windows. Starting it again replaces its frame's registration."""
    global _ui_frame
    print("fsgui.init")

    from ._frame import frame
    from .internal.api import get_api, set_api
    from .scale import set_scale

    if api is not None:
        set_api(api)
    api = get_api()
    set_scale(api.display_scale)
    if _ui_frame is not None:
        _ui_frame.cancel()
    _ui_frame = api.on_ui_frame(frame)
