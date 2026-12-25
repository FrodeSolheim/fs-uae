from fsapp.api.surface.v1 import Band, Configure, Role, SurfaceEvent

from .scale import get_scale, rect_to_pixels, to_pixels
from .theme import BoxShadow
from .types import PixelRect, PixelSize
from .window import Window

TRANSPARENT = (0x00, 0x00, 0x00, 0x00)


class DecorationWindow(Window):
    """A window that is only its decorations: a title bar (without its buttons, unless the class
    sets shows_buttons) and the borders, in the focused look, translucent around a transparent
    client area, so that it can be in front of a surface shown there (such as a sibling of its
    surface). It ignores pointer input and cannot be dragged, so buttons are only drawn. It is drawn
    at its size, and can be drawn scaled elsewhere (set_drawn_rectangle)."""

    shows_buttons = False

    def __init__(
        self,
        title: str,
        *,
        role: Role = Role.TOP_LEVEL,
        parent: Window | None = None,
        band: Band = Band.NORMAL,
    ) -> None:
        super().__init__(title, role=role, parent=parent, band=band)
        self.style.background_color = TRANSPARENT
        self._surface.handle.set_translucent(True)
        self.focused = True
        if self._title_bar is not None:
            self._title_bar.set_active(True)
            for button in self._title_bar.buttons():
                button.set_hidden(not self.shows_buttons)

    def frame_pixels(self) -> tuple[int, int, int, int]:
        """The decorations' widths in pixels at the scale: left, top, right and bottom."""
        scale = get_scale()
        return (
            to_pixels(self._left_border, scale),
            to_pixels(self._top_border, scale),
            to_pixels(self._right_border, scale),
            to_pixels(self._bottom_border, scale),
        )

    def client_rect_in_buffer(self) -> PixelRect:
        """The client area's rectangle in the window's buffer, in pixels."""
        return rect_to_pixels((self._left_border, self._top_border), self.get_size(), get_scale())

    def buffer_size(self) -> PixelSize:
        return self.get_surface_size()

    def set_drawn_rectangle(self, rectangle: tuple[float, float, float, float] | None) -> None:
        """Where the window is drawn in the host window (pixels, sub-pixel edges), scaled, or with
        None where it is."""
        self._surface.handle.set_drawn_rectangle(rectangle)

    def set_opacity(self, opacity: float) -> None:
        """The window's opacity, from 0 to 1 (as by default)."""
        self._surface.handle.set_opacity(opacity)

    def get_shadow(self) -> BoxShadow | None:
        """The theme's window shadow, as cast by the window it stands for, also as a child or in
        another band. It is cast outside the window's box only, so not into the client area, and
        follows the drawn rectangle and the opacity."""
        return self.theme.window_shadow

    def widget_at(self, x: float, y: float) -> str | None:
        """None: the window ignores pointer input, so no widget of it takes a press."""
        return None

    def _handle_surface_event(self, event: SurfaceEvent) -> None:
        if isinstance(event, Configure):
            super()._handle_surface_event(event)
