"""MultiView's window: a picture shown with the Amiga's pixel shape, zoomed by whole factors, with a
line about it below. A picture with colour cycling cycles, paused and resumed with Tab (as in
Deluxe Paint), Space or a click on the picture."""

import logging
import os
from collections.abc import Callable

from fsapp.surfaceapi.v1 import Keycode, KeyDown
from fsapp.timerservice import TimerService
from fsgui.image import Image
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.spacer import Spacer
from fsgui.types import Size, TColour
from fsgui.widget import Widget

from fsuae.gui.workspacewindow import WorkspaceWindow

from . import ilbm
from .cycler import ColourCycler
from .iff import IFFError

logger = logging.getLogger(__name__)

# Around the picture, where the window is larger than it.
BACKGROUND_COLOUR: TColour = (0x20, 0x20, 0x20, 0xFF)

# The largest picture area the window opens with, in design units: the zoom is the largest whole
# factor that fits (at least 1).
MAX_OPEN_SIZE: Size = (800, 600)


class PictureView(Widget):
    """A picture, drawn with its pixel aspect at the largest whole zoom that fits the widget (in
    pixels, so that it stays sharp at any display scale), centred on a dark background."""

    def __init__(self, picture: ilbm.Picture, zoom: int) -> None:
        super().__init__()
        self.picture = picture
        self.image = Image.from_pixels((picture.width, picture.height), picture.pixels)
        across, down = picture.pixel_aspect
        # The picture with its pixel aspect, in pixels at zoom 1.
        self.shaped_size = (picture.width * across, picture.height * down)
        self.zoom = zoom

        # Called on a click on the picture.
        self.on_click: Callable[[], None] | None = None

    def set_pixels(self, pixels: bytes) -> None:
        """Shows other pixels of the picture's size (a step of its colour cycling)."""
        self.image = Image.from_pixels((self.picture.width, self.picture.height), pixels)
        self.refresh()

    def on_left_click(self) -> None:
        if self.on_click is not None:
            self.on_click()

    def calculate_min_width(self) -> float:
        return self.shaped_size[0] * self.zoom

    def calculate_min_height(self, width: float) -> float:
        return self.shaped_size[1] * self.zoom

    def on_paint(self) -> None:
        view = self.create_dc().pixel_view
        width, height = view.size
        view.fill_colour = BACKGROUND_COLOUR
        view.draw_filled_rectangle((0, 0), (width, height))
        shaped_width, shaped_height = self.shaped_size
        factor = min(width // shaped_width, height // shaped_height)
        if factor >= 1:
            w, h = shaped_width * factor, shaped_height * factor
        else:
            # Smaller than the picture: fitted, no longer sharp.
            scale = min(width / shaped_width, height / shaped_height)
            w, h = max(1, round(shaped_width * scale)), max(1, round(shaped_height * scale))
        view.draw_image_sharp(self.image, ((width - w) // 2, (height - h) // 2), (w, h))


def opening_zoom(picture: ilbm.Picture) -> int:
    """The largest whole zoom at which the picture (with its pixel aspect) fits MAX_OPEN_SIZE."""
    across, down = picture.pixel_aspect
    width, height = picture.width * across, picture.height * down
    return max(1, min(int(MAX_OPEN_SIZE[0] // width), int(MAX_OPEN_SIZE[1] // height)))


class MultiViewWindow(WorkspaceWindow):
    """A window showing a file: its name in the title bar, the picture, and a line about it."""

    def __init__(self, path: str) -> None:
        super().__init__(os.path.basename(path), padding=0)
        self.path = path
        self.picture: ilbm.Picture | None = None
        self._cycler: ColourCycler | None = None
        VerticalLayout()
        try:
            with open(path, "rb") as f:
                picture = ilbm.decode(f.read())
        except (OSError, IFFError) as e:
            logger.warning("MultiView could not show %s: %s", path, e)
            self._add_text(f"Could not show {os.path.basename(path)}: {e}", 24, wrap=True)
            self.resize_to_fit_content(400)
            return
        logger.info("MultiView: %s, %s", path, picture.describe())
        self.picture = picture
        self._view = PictureView(picture, opening_zoom(picture))
        self._view.fill().expand()
        self._info = self._add_text(self._info_text(), 8)
        self.resize_to_fit_content()
        if picture.can_cycle:
            self._cycler = ColourCycler(picture, self._view.set_pixels, TimerService.get())
            self._view.on_click = self.toggle_cycling
            self.on_destroy(self._cycler.stop)
            self._cycler.play()
            self._info.set_text(self._info_text())

    def toggle_cycling(self) -> None:
        """Pauses or resumes the colour cycling, if the picture has any."""
        if self._cycler is None:
            return
        self._cycler.toggle()
        self._info.set_text(self._info_text())
        logger.info("MultiView: colour cycling %s", "on" if self._cycler.playing else "paused")

    def on_key_down(self, event: KeyDown) -> None:
        if event.keycode in (Keycode.TAB, Keycode.SPACE) and not event.repeat:
            self.toggle_cycling()

    @staticmethod
    def _add_text(text: str, space: float, *, wrap: bool = False) -> Label:
        """Adds a label with the text to the layout, with space around it."""
        Spacer(height=space)
        with HorizontalLayout():
            Spacer(width=space)
            label = Label(text, wrap=wrap)
            label.expand()
            Spacer(width=space)
        Spacer(height=space)
        return label

    def _info_text(self) -> str:
        assert self.picture is not None
        parts = [self.picture.describe()]
        parts.extend(f"{what}: {text}" for what, text in self.picture.texts)
        if self._cycler is not None:
            if self._cycler.playing:
                parts.append("colour cycling (Tab to pause)")
            else:
                parts.append("colour cycling paused (Tab to resume)")
        return " – ".join(parts)


def open_file(path: str) -> MultiViewWindow:
    """Opens the file in a new MultiView window, centred and shown."""
    window = MultiViewWindow(path)
    window.center_window()
    window.show()
    return window
