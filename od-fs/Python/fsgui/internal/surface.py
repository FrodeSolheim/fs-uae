from fsapp.api.surface.v1 import Canvas, PointerShape, Shadow
from fsapp.api.surface.v1 import Surface as SurfaceHandle

from ..types import Size
from .id import get_next_id


class Surface:
    """A window's surface: its version 1 handle (handle), and the position fsgui last placed it
    at."""

    def __init__(self, handle: SurfaceHandle) -> None:
        self.handle = handle
        self._position = 0, 0
        self.id = get_next_id()
        self._text_input_area: tuple[int, int, int, int] | None = None
        self._text_input_cursor = 0
        self._pointer_shape = PointerShape.DEFAULT

    def destroy(self) -> None:
        self.handle.destroy()

    def get_size(self) -> Size:
        return self.handle.size

    def resize(self, size: tuple[int, int]) -> None:
        self.handle.resize(size)

    def canvas(self) -> Canvas:
        """A new canvas for drawing in the surface's buffer (take a new one after a resize)."""
        return self.handle.canvas()

    def commit(self) -> None:
        """Commits what was drawn in the surface (the whole surface): it shows with the UI frame."""
        self.handle.commit()

    def get_position(self) -> tuple[int, int]:
        """Where fsgui last placed the surface, in host window pixels."""
        return self._position

    def set_position(self, position: tuple[int, int]) -> None:
        self._position = position
        self.handle.set_position(*position)

    def set_visible(self, visible: bool) -> None:
        if visible:
            self.handle.show()
        else:
            self.handle.hide()

    def set_focusable(self, focusable: bool) -> None:
        """Whether the surface may take keyboard focus."""
        self.handle.set_focusable(focusable)

    def set_raise_on_press(self, raise_on_press: bool) -> None:
        """Whether a press raises the surface's tree, or only focuses it."""
        self.handle.set_raise_on_press(raise_on_press)

    def set_text_input(self, text_input: bool) -> None:
        """Whether the surface asks for text input while it has the keys."""
        self.handle.set_text_input(text_input)

    def set_text_input_area(self, area: tuple[int, int, int, int] | None, cursor: int = 0) -> None:
        """Where the text being edited is (pixels relative to the surface), and the caret's offset
        in it, for the host's input method; None for nowhere."""
        if area != self._text_input_area or cursor != self._text_input_cursor:
            self._text_input_area = area
            self._text_input_cursor = cursor
            self.handle.set_text_input_area(area, cursor)

    def set_pointer_shape(self, shape: PointerShape) -> None:
        """The pointer's shape over the surface."""
        if shape != self._pointer_shape:
            self._pointer_shape = shape
            self.handle.set_pointer_shape(shape)

    def set_shadow(self, shadow: Shadow | None) -> None:
        """The surface's shadow in its pixels, or None; asked of fsapp only when it changes."""
        if shadow != self.handle.shadow:
            self.handle.set_shadow(shadow)

    def request_clipboard_text(self) -> None:
        """Asks for the clipboard's text, which comes as ClipboardText."""
        self.handle.request_clipboard_text()

    def request_focus(self) -> None:
        """Asks fsapp for keyboard focus: the window hears whether it got it from FocusIn."""
        self.handle.request_focus()

    def set_key_target(self, surface: SurfaceHandle | None) -> None:
        """Names the surface in this top-level's tree that gets the keys while the tree has
        keyboard focus, or with None this surface itself."""
        self.handle.set_key_target(surface)

    def raise_surface(self) -> None:
        """Asks fsapp to raise the surface in front of the others in its band (or of its kind)."""
        self.handle.raise_()

    def raise_or_lower_surface(self) -> None:
        """Asks fsapp to lower the surface when nothing in front of it in its band overlaps it
        (keeping keyboard focus), and otherwise to raise it."""
        self.handle.raise_or_lower()

    def lower_surface(self) -> None:
        """Asks fsapp to lower the surface behind the others in its band (or of its kind)."""
        self.handle.lower()
