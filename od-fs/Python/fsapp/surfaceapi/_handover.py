"""Surfaces handed between the C side and version 1's handles (private and unstable: for the top,
such as the emulation surface's hand-over to the emulator window)."""

import _fsapp_surface

from ._capsule import SurfaceCapsule
from ._impl_v1 import Surface as _Surface
from ._impl_v1 import _surface_capsule
from .v1 import Band, Role, ScaleSupport, Surface, SurfaceEventHandler


def adopt_child(
    capsule: SurfaceCapsule,
    parent: Surface,
    scale_support: ScaleSupport,
    handler: SurfaceEventHandler | None = None,
) -> Surface:
    """Makes a surface created elsewhere, without a buffer (its content is drawn by fsapp, such as
    the emulation surface's), a child of parent, with handler (if any) getting the events that are
    routed to it, and returns a version 1 handle of it. The handle takes its size as 0 x 0 until it
    is resized, and is hidden until it is shown."""
    _fsapp_surface.set_role(capsule, Role.CHILD, _surface_capsule(parent))
    if handler is not None:
        _fsapp_surface.set_handler(capsule, handler)
    return _Surface._wrap(capsule, (0, 0), scale_support, False)


# The host window chrome's band, frontmost: in front of the panel band and the overlays. Not in
# version 1's Band, so that only the top's own code can put a surface in it.
CHROME_BAND: int = _fsapp_surface.BAND_CHROME


def set_band(top_level: Surface, band: Band | int) -> None:
    """Moves a top-level to another band (version 1 fixes it at creation), such as the emulator
    window into the panel band for the start zoom and back, or the host window chrome into
    CHROME_BAND."""
    _fsapp_surface.set_band(_surface_capsule(top_level), band)


def capsule_of(surface: Surface) -> SurfaceCapsule:
    """The surface's capsule, for fsapp's private calls that take one (such as the file dialog's
    parent)."""
    return _surface_capsule(surface)
