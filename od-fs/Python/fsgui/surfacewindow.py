import weakref
from collections.abc import Callable

from fsapp.surfaceapi.v1 import Band, PointerEvent, SurfaceEvent, SurfaceEventHandler
from fsapp.surfaceapi.v1 import Surface as SurfaceHandle

from .borderlesswindow import BorderlessWindow
from .types import PixelPosition


class SurfaceWindow(BorderlessWindow):
    """A window without a buffer that shows a surface drawn elsewhere (such as the emulation
    surface) as its child, filling it, and as its key target, so that focusing the window gives
    that surface the keys. adopt is given the window's surface and a handler for the content's
    events, and returns the content surface, a child of it. The pointer events that reach the
    content are the window's, as if on the window (the content fills it), so that the window
    manager handles them as for any window, such as the menu opener's right press."""

    def __init__(
        self,
        title: str,
        adopt: Callable[[SurfaceHandle, SurfaceEventHandler], SurfaceHandle],
        *,
        band: Band = Band.NORMAL,
    ) -> None:
        super().__init__(title, band=band, buffer=False)
        # Weak, so that the handler does not keep the window alive.
        window_ref = weakref.ref(self)

        def handle_content_event(event: SurfaceEvent) -> None:
            window = window_ref()
            if window is not None and not window.is_destroyed() and isinstance(event, PointerEvent):
                window._handle_surface_event(event)

        self._content = adopt(self.surface.handle, handle_content_event)
        self._content.resize(*self.get_surface_size())
        self.surface.set_key_target(self._content)
        self._content.show()

    def on_paint(self) -> None:
        # No buffer to paint in.
        pass

    def place_surfaces(self, position: PixelPosition) -> None:
        super().place_surfaces(position)
        self._content.set_position(*position)
        size = self.get_surface_size()
        if self._content.size != size:
            self._content.resize(*size)
