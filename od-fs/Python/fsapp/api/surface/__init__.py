"""The surface API: the public, versioned API of fsapp's surfaces, for fsgui and plugins.

A client asks for the version it is written for, and gets that version's behaviour from every later
FS-UAE: api = surface_api(1). The version's interfaces, enums and events are in its module
(fsapp.api.surface.v1), which imports in plain Python. Everything else in fsapp is private.

Provisional: version 1 may still change until it is declared stable.
"""

from . import v1

__all__ = ["surface_api"]


def surface_api(version: int) -> v1.SurfaceAPI:
    """A new API object of the given version, which must be 1.

    Raises:
        ValueError: For another version.
    """
    if version != 1:
        raise ValueError(f"surface API version {version} does not exist (only 1 does)")
    # Imported here: the implementation needs FS-UAE's native modules, the public modules do not.
    from . import _impl_v1

    return _impl_v1.SurfaceAPI()
