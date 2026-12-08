"""A workspace icon: an item's picture above its label, as on the Workbench. A click selects it (one
icon is selected in the whole workspace), a double click opens it."""

import os
from collections.abc import Callable

from fsgui.drawingcontext import DrawingContext
from fsgui.font import Font
from fsgui.image import Image
from fsgui.path import Path
from fsgui.resources import get_images_dirs
from fsgui.scale import get_scale
from fsgui.widget import Widget

from fsuae.gui.theme import fsuae_theme

from .items import WorkspaceItem

# In design units. The picture is the SVG file's whole canvas, with room for its floor shadow. With
# the gap between the icons in a drawer window, an icon has 96 units for its label.
PICTURE_SIZE = (48, 48)
ICON_SIZE = (88, 72)
# The label's background, below the picture.
LABEL_TOP = PICTURE_SIZE[1] + 4
LABEL_PADDING = (6, 1)
LABEL_RADIUS = 2
HIGHLIGHT_RADIUS = 4

LABEL_FONT = Font("Inter/Inter", 13, Font.MEDIUM)

# The selected icon, anywhere in the workspace.
_selected: "WorkspaceIcon | None" = None


def selected_icon() -> "WorkspaceIcon | None":
    """The selected icon in the workspace, if any (and not destroyed)."""
    if _selected is None or _selected.is_destroyed():
        return None
    return _selected


def find_icon_image(name: str) -> str:
    for images_dir in get_images_dirs():
        path = os.path.join(images_dir, "Workspace", f"{name}.svg")
        if os.path.exists(path):
            return path
    raise FileNotFoundError(f"Workspace/{name}.svg")


class WorkspaceIcon(Widget):
    """The item's icon, which on_open opens (given the icon). backdrop: on the workspace's backdrop
    rather than in a drawer window, with its label on a background of its own."""

    def __init__(
        self,
        item: WorkspaceItem,
        on_open: Callable[["WorkspaceIcon"], None],
        *,
        backdrop: bool = False,
    ) -> None:
        super().__init__(size=ICON_SIZE, name=f"workspace-icon-{item.name.lower()}")
        self.item = item
        self._on_open = on_open
        self._backdrop = backdrop
        self._image_path = find_icon_image(item.icon)
        # The rendered picture, per size in pixels.
        self._images: dict[int, Image] = {}
        self.selected = False

    def calculate_min_width(self) -> float:
        return ICON_SIZE[0]

    def calculate_min_height(self, width: float) -> float:
        return ICON_SIZE[1]

    def select(self) -> None:
        """Selects the icon, and deselects the one that was."""
        global _selected
        previous = _selected
        if previous is not None and previous is not self and not previous.is_destroyed():
            previous._set_selected(False)
        _selected = self
        self._set_selected(True)

    def _set_selected(self, selected: bool) -> None:
        if selected != self.selected:
            self.selected = selected
            self.refresh()

    def open(self) -> None:
        self.select()
        self._on_open(self)

    def on_left_press(self) -> None:
        super().on_left_press()
        if self.get_click_count() == 2:
            self.open()
        else:
            self.select()

    def destroy(self) -> None:
        global _selected
        if _selected is self:
            _selected = None
        super().destroy()

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        scale = get_scale()
        image = self._image(round(PICTURE_SIZE[0] * scale))
        image_x = (self.width - PICTURE_SIZE[0]) / 2
        if self.selected:
            dc.set_fill_colour(theme.hover)
            dc.fill_path(
                Path().rounded_rectangle(image_x, 0, *PICTURE_SIZE, (HIGHLIGHT_RADIUS,) * 4)
            )
        dc.draw_image(image, (image_x, 0))
        self._paint_label(dc)

    def _paint_label(self, dc: DrawingContext) -> None:
        theme = fsuae_theme(self.theme)
        dc.set_font(LABEL_FONT)
        text_width, text_height = LABEL_FONT.measure_text(self.item.name)
        pad_x, pad_y = LABEL_PADDING
        width = min(text_width + 2 * pad_x, self.width)
        x = (self.width - width) / 2
        if self.selected:
            background = theme.accent
            text = theme.accent_text
        elif self._backdrop:
            # To read on whatever is behind it (the Amiga's picture during a session).
            background = theme.surface_background
            text = theme.primary_text
        else:
            background = None
            text = theme.primary_text
        if background is not None:
            dc.set_fill_colour(background)
            dc.fill_path(
                Path().rounded_rectangle(
                    x, LABEL_TOP, width, text_height + 2 * pad_y, (LABEL_RADIUS,) * 4
                )
            )
        dc.set_text_colour(text)
        dc.draw_text_centred(
            self.item.name, (0, LABEL_TOP + pad_y), (self.width, text_height), horizontally=True
        )

    def _image(self, width: int) -> Image:
        image = self._images.get(width)
        if image is None:
            image = Image.from_svg(self._image_path, (width, width))
            self._images[width] = image
        return image
