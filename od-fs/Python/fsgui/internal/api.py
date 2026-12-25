"""fsgui's surface API object (version 1): the one fsgui_init is given (a plugin's vendored copy is
given the plugin's), else FS-UAE's own, from fsapp.api.surface.surface_api(1)."""

from fsapp.api.surface import surface_api
from fsapp.api.surface.v1 import SurfaceAPI

_api: SurfaceAPI | None = None


def set_api(api: SurfaceAPI) -> None:
    global _api
    _api = api


def get_api() -> SurfaceAPI:
    global _api
    if _api is None:
        _api = surface_api(1)
    return _api
