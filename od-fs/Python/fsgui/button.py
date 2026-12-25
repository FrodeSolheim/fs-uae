from typing import TYPE_CHECKING, Any, Callable, Self

from .font import Font
from .theme import CONTROL_RADIUS, FlatStyle
from .types import Position, Size, TColour
from .widget import Widget

if TYPE_CHECKING:
    from fsapp.api.surface.v1 import KeyDown


class BaseButton(Widget):
    def __init__(
        self,
        *,
        on_activate: Any = None,
        parent: Widget | None = None,
        size: Size | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(parent=parent, size=size, name=name)
        self._pressed = False
        self._hover = False
        # The text the button shows (empty for a button that shows none).
        self.text = ""

        self.__on_activate = on_activate

        self.enable_hover_state()
        self.enable_pressed_state()

    # # FIXME: better name
    # def is_hover(self):
    #     return self._hover

    # Not sure if this one is needed...
    # Use is_mouse_pressed() instead?
    def is_pressed(self) -> bool:
        return self.is_mouse_pressed()

    def on_activate(self, on_activate: Callable[[], None]) -> Self:
        self._handlers.setdefault("on_activate", []).append(on_activate)
        return self

    def _on_activate(self) -> None:
        self._call_handlers("on_activate")
        if self.__on_activate:
            self.__on_activate()

    # def on_left_press(self):
    #     self._pressed = True

    #     # FIXME: Actually: button needs mouse grab support (explicit or
    #     # implicit) in order to reset pressed state...

    def on_left_click(self) -> None:
        if not self.enabled:
            return
        self._on_activate()

    def on_key_press(self, event: "KeyDown") -> bool:
        """With focus (a push button's): Space or Return presses it."""
        from fsapp.api.surface.v1 import Keycode

        if event.keycode not in (Keycode.SPACE, Keycode.RETURN, Keycode.KP_ENTER):
            return False
        if self.enabled:
            self._on_activate()
        return True

    @property
    def pressed(self) -> bool:
        return self.is_mouse_pressed()

    def describe_text(self) -> str:
        return self.text

    # def on_left_release(self):
    #     self._pressed = False


class CustomButton(BaseButton):
    pass


class Button(BaseButton):
    def __init__(
        self,
        text: str,
        *,
        on_activate: Callable[[], None] | None = None,
        parent: Widget | None = None,
        size: Size | None = None,
        font: Font | None = None,
        style: FlatStyle | None = None,
        padding: float | None = None,
        name: str | None = None,
    ) -> None:
        """With a style, the button has the flat look (FlatStyle) instead of the button images.
        padding is the space beside the text (by default the theme's control_padding, when the
        button is made)."""
        super().__init__(on_activate=on_activate, parent=parent, size=size, name=name)
        if font is not None:
            self.font = font
        self._flat = style
        if padding is None:
            padding = self.theme.control_padding
        self.padding = (0, padding, 0, padding)

        self.text = text

        # # FIXME: Only load image one time..! -Not for each button
        # # style manager / style service?
        # # or cache in static class methods

        # self.normal_image = Image.from_resource("Widgets/button.9p.png")
        # self.pressed_image = Image.from_resource(
        #     "Widgets/button-pressed.9p.png"
        # )

    def accepts_focus(self) -> bool:
        return self.enabled

    def focus_ring_rect(self) -> "tuple[Position, Size, float] | None":
        radius = self._flat.radius if self._flat is not None else CONTROL_RADIUS
        return (0, 0), self.size, radius

    def calculate_min_height(self, width: float) -> float:
        return self._flat.height if self._flat is not None else self.theme.control_height

    def calculate_min_width(self) -> float:
        tw, _ = self.font.measure_text(self.text)
        width = tw + self.padding[1] + self.padding[3]
        return width if self._min_width is None else max(width, self._min_width)

    # def get_text(self) -> str:
    #     return self.text

    def get_text_colour(self) -> TColour:
        if self._flat is not None:
            return self.theme.flat_text_colour(self._flat, self.enabled)
        return super().get_text_colour()

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = self.theme
        if self._flat is not None:
            pressed = self.enabled and self.is_mouse_pressed() and self.is_mouse_hovering()
            theme.paint_flat_box(
                dc,
                self.size,
                self._flat,
                enabled=self.enabled,
                pressed=pressed,
                hover=self.is_mouse_hovering(),
            )
            dc.set_text_colour(theme.flat_text_colour(self._flat, self.enabled))
        else:
            theme.paint_button(
                dc,
                (0, 0),
                self.size,
                enabled=self.enabled,
                pressed=self.pressed,
                hover=self.is_mouse_hovering(),
            )

        # pressed = self.is_pressed()
        # hover = self.is_mouse_hovering()

        # if self.enabled:
        #     if hover:
        #         if pressed:
        #             image = self.pressed_image
        #         else:
        #             # FIXME
        #             image = self.normal_image
        #     else:
        #         image = self.normal_image
        # else:
        #     # FIXME: disabled_image
        #     image = self.normal_image

        # w, h = self.get_size()
        # dc.draw_image_stretched(image, (0, 0), (w, h))

        available = self.width - self.padding[1] - self.padding[3]

        # dc.draw_text(self._text, ((ww - tw) // 2, 6))
        dc.draw_text_centred(
            self.text, (self.padding[3], 0), (available, self.height), horizontally=True
        )

    def set_text(self, text: str) -> None:
        self.text = text
        self.refresh()
