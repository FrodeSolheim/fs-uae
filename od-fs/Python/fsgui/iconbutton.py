import os
from collections.abc import Callable

from .button import BaseButton
from .image import Image
from .resources import get_images_dirs
from .scale import get_scale
from .theme import CONTROL_RADIUS, FlatStyle
from .types import Position, Size, TColour
from .widget import Widget

# The icon's size in design units.
ICON_SIZE = 16


class IconButton(BaseButton):
    """A square button showing an icon: an SVG image from the images directories, rendered at the
    scale's pixel size in the button's text colour. tooltip says what the button does, for a tooltip
    to show, and accessible_name names it for assistive technology, when it needs more than the
    tooltip (fsgui has neither tooltips nor accessibility yet). With a style, the button has the
    flat look (FlatStyle), as high as the style and as wide."""

    def __init__(
        self,
        icon: str,
        *,
        tooltip: str = "",
        accessible_name: str = "",
        on_activate: Callable[[], None] | None = None,
        parent: Widget | None = None,
        style: FlatStyle | None = None,
    ) -> None:
        super().__init__(on_activate=on_activate, parent=parent)
        self.tooltip = tooltip
        self.accessible_name = accessible_name or tooltip
        self._flat = style
        self._icon_path = _find_image(icon)
        # The rendered icon, per pixel size and colour.
        self._images: dict[tuple[int, TColour], Image] = {}

    def accepts_focus(self) -> bool:
        return self.enabled

    def focus_ring_rect(self) -> tuple[Position, Size, float] | None:
        radius = self._flat.radius if self._flat is not None else CONTROL_RADIUS
        return (0, 0), self.size, radius

    def calculate_min_width(self) -> float:
        return self._flat.height if self._flat is not None else self.theme.control_height

    def calculate_min_height(self, width: float) -> float:
        return self._flat.height if self._flat is not None else self.theme.control_height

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
            colour = theme.flat_text_colour(self._flat, self.enabled)
        else:
            theme.paint_button(
                dc,
                (0, 0),
                self.size,
                enabled=self.enabled,
                pressed=self.pressed,
                hover=self.is_mouse_hovering(),
            )
            colour = theme.text if self.enabled else theme.disabled_text
        scale = get_scale()
        image = self._image(round(ICON_SIZE * scale), colour)
        dc.draw_image(
            image,
            ((self.width - image.width / scale) / 2, (self.height - image.height / scale) / 2),
        )

    def _image(self, pixels: int, colour: TColour) -> Image:
        key = (pixels, colour)
        image = self._images.get(key)
        if image is None:
            image = Image.from_svg(self._icon_path, (pixels, pixels)).tint(*colour)
            self._images[key] = image
        return image


def _find_image(name: str) -> str:
    for images_dir in get_images_dirs():
        path = os.path.join(images_dir, name)
        if os.path.exists(path):
            return path
    raise FileNotFoundError(name)
