"""MultiView's window: a picture shown with the Amiga's pixel shape, zoomed by whole factors, with a
line about it below. A picture with colour cycling cycles, paused and resumed with Tab (as in
Deluxe Paint), Space or a click on the picture. An icon is shown as its images (an IconView): Tab,
Space or a click switch between its first image set and the grid of all of them; below them the
palette's and the pixel shape's switches (also P and A), and what the icon holds.

What the window shows is its content (PictureContent or IconContent), which lays out its widgets in
the window and takes its keys."""

import logging
import os
from collections.abc import Callable
from typing import Protocol

from app.filedialog import FileDialog
from fsapp.api.surface.v1 import Keycode, KeyDown, Keymod
from fsapp.timerservice import TimerService
from fsgui.image import Image
from fsgui.keys import has_shortcut_modifiers
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.segmentedchoice import SegmentedChoice
from fsgui.spacer import Spacer
from fsgui.types import Size, TColour
from fsgui.widget import Widget

from fsuae.gui.workspacewindow import WorkspaceWindow

from . import can_show, icon, ilbm
from .cycler import ColourCycler
from .iconmodel import PALETTES, Icon, Palette
from .iconview import IconView
from .iff import IFFError

logger = logging.getLogger(__name__)

# Around the picture, where the window is larger than it.
BACKGROUND_COLOUR: TColour = (0x20, 0x20, 0x20, 0xFF)


def _file_type(name: str, extensions: list[str]) -> tuple[str, str]:
    """A file type for the file requester, with its extensions in its name (a host dialog may show
    only the name)."""
    listed = ", ".join("." + extension for extension in extensions)
    return (f"{name} ({listed})", ";".join(extensions))


# The file types the file requester offers, any file first: MultiView recognises a file by its
# contents, and many Amiga pictures have no extension.
PICTURE_EXTENSIONS = ["iff", "ilbm", "lbm", "pic"]
ICON_EXTENSIONS = ["info"]
FILE_TYPES = [
    ("All files", "*"),
    _file_type("Pictures", PICTURE_EXTENSIONS),
    _file_type("Icons", ICON_EXTENSIONS),
]

# The folder the file requester opened a file from last, where it starts next time.
_last_directory: str | None = None

# The largest picture area the window opens with, in design units: the zoom is the largest whole
# factor that fits (at least 1).
MAX_OPEN_SIZE: Size = (800, 600)

# The narrowest an icon's window or a message's opens.
MIN_TEXT_WIDTH = 400

# An icon's tool types shown at most, the last line saying how many more there are.
MAX_TOOL_TYPE_LINES = 12
# Lines about an icon up to this long set the window's width; longer ones are cut to it.
MAX_FITTED_LINE = 60

ASPECT_NAMES = ("Correct aspect", "Square pixels")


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


class Content(Protocol):
    """What a MultiView window shows, laid out in the window when it is made."""

    min_width: float

    def toggle(self) -> None:
        """Tab, Space or a click on the view: the content's main switch."""

    def on_key(self, keycode: int, shift: bool) -> None:
        """Another key, without shortcut modifiers."""


class PictureContent:
    """A picture, with a line about it below that starts with where the data came from (source),
    if given. A picture with colour cycling cycles; toggle pauses and resumes it."""

    min_width: float = 0

    def __init__(self, window: Widget, picture: ilbm.Picture, source: str | None) -> None:
        self.picture = picture
        self.source = source
        self.view = PictureView(picture, opening_zoom(picture))
        self.view.fill().expand()
        self._cycler: ColourCycler | None = None
        self._info = _add_text(self._info_text(), 8)
        if picture.can_cycle:
            self._cycler = ColourCycler(picture, self.view.set_pixels, TimerService.get())
            self.view.on_click = self.toggle
            window.on_destroy(self._cycler.stop)
            self._cycler.play()
            self._info.set_text(self._info_text())

    def toggle(self) -> None:
        """Pauses or resumes the colour cycling, if the picture has any."""
        if self._cycler is None:
            return
        self._cycler.toggle()
        self._info.set_text(self._info_text())
        logger.info("MultiView: colour cycling %s", "on" if self._cycler.playing else "paused")

    def on_key(self, keycode: int, shift: bool) -> None:
        pass

    def _info_text(self) -> str:
        parts = [] if self.source is None else [self.source]
        parts.append(self.picture.describe())
        parts.extend(f"{what}: {text}" for what, text in self.picture.texts)
        if self._cycler is not None:
            if self._cycler.playing:
                parts.append("colour cycling (Tab to pause)")
            else:
                parts.append("colour cycling paused (Tab to resume)")
        return " – ".join(parts)


class IconContent:
    """An icon's images (an IconView, if it has any) with the palette's and the pixel shape's
    switches under them, and what the icon holds, its first line where the data came from (source),
    if given. toggle switches between the first image set and the grid of all of them."""

    min_width: float = MIN_TEXT_WIDTH

    def __init__(self, icon: Icon, what: str, source: str | None) -> None:
        self.icon = icon
        self.source = source
        self.view: IconView | None = None
        self.palette_choice: SegmentedChoice | None = None
        self.aspect_choice: SegmentedChoice | None = None
        if icon.problems:
            logger.warning("MultiView: %s is damaged: %s", what, " ".join(icon.problems))
        if icon.image_sets:
            self.view = IconView(icon, MAX_OPEN_SIZE)
            self.view.fill().expand()
            self.view.on_click = self.toggle
            self._add_controls()
            if self.view.problems:
                logger.warning("MultiView: %s: %s", what, " ".join(self.view.problems))
        Spacer(height=8)
        with HorizontalLayout():
            Spacer(width=8)
            column = VerticalLayout()
            column.expand()
            with column:
                for line in self._lines():
                    Label(line, elide=len(line) > MAX_FITTED_LINE).fill()
            Spacer(width=8)
        Spacer(height=8)
        logger.info("MultiView: %s, %s icon", what, icon.type_name)

    def _add_controls(self) -> None:
        Spacer(height=8)
        with HorizontalLayout():
            Spacer(width=8)
            self.palette_choice = SegmentedChoice([palette.name for palette in PALETTES])
            self.palette_choice.selected.connect(lambda index: self.set_palette(PALETTES[index]))
            Spacer(width=8)
            self.aspect_choice = SegmentedChoice(list(ASPECT_NAMES))
            self.aspect_choice.selected.connect(lambda index: self.set_square(index == 1))
        self._update_controls()

    def _update_controls(self) -> None:
        view = self.view
        assert view is not None and self.palette_choice and self.aspect_choice
        self.palette_choice.set_index(PALETTES.index(view.palette))
        self.palette_choice.set_enabled(view.uses_palette)
        self.aspect_choice.set_index(1 if view.square else 0)

    def toggle(self) -> None:
        if self.view is None:
            return
        self.view.set_grid(not self.view.grid)
        self._update_controls()

    def on_key(self, keycode: int, shift: bool) -> None:
        if keycode == Keycode.P:
            self._step_palette(-1 if shift else 1)
        elif keycode == Keycode.A and self.view is not None:
            self.set_square(not self.view.square)

    def set_square(self, square: bool) -> None:
        """Draws the images with square pixels, or each image set with its own pixel shape."""
        if self.view is None:
            return
        self.view.set_square(square)
        self._update_controls()

    def set_palette(self, palette: Palette) -> None:
        """Draws the planar images with the palette, on its background."""
        if self.view is None:
            return
        self.view.set_palette(palette)
        self._update_controls()
        logger.info("MultiView: %s palette", palette.name)

    def _step_palette(self, step: int) -> None:
        if self.view is None or not self.view.uses_palette:
            return
        index = PALETTES.index(self.view.palette)
        self.set_palette(PALETTES[(index + step) % len(PALETTES)])

    def _lines(self) -> list[str]:
        icon = self.icon
        lines = [] if self.source is None else [self.source]
        lines.append(f"Type: {icon.type_name}")
        lines.extend(icon.notes)
        if self.view is not None:
            lines.extend(f"Images: {text}" for text in self.view.describe_sets())
        else:
            lines.append("Images: none")
        if icon.default_tool is not None:
            lines.append(f"Default tool: {icon.default_tool}")
        tool_types = [f"  {text}" for text in icon.tool_types]
        if icon.folded_tool_types is not None:
            at, count = icon.folded_tool_types
            tool_types.insert(at, f"  NewIcons image data ({count} lines)")
        if tool_types:
            lines.append("Tool types:")
            if len(tool_types) > MAX_TOOL_TYPE_LINES:
                shown = MAX_TOOL_TYPE_LINES - 1
                lines.extend(tool_types[:shown])
                lines.append(f"  and {len(tool_types) - shown} more")
            else:
                lines.extend(tool_types)
        problems = icon.problems + (self.view.problems if self.view else [])
        lines.extend(f"Damaged: {problem}" for problem in problems)
        if self.view is not None:
            lines.append("Keys: Tab grid, P palette, A aspect")
        return lines


class MessageContent:
    """A message saying why the data cannot be shown."""

    min_width: float = MIN_TEXT_WIDTH

    def __init__(self, what: str, error: object) -> None:
        logger.warning("MultiView could not show %s: %s", what, error)
        _add_text(f"Could not show {what}: {error}", 24, wrap=True)

    def toggle(self) -> None:
        pass

    def on_key(self, keycode: int, shift: bool) -> None:
        pass


class MultiViewWindow(WorkspaceWindow):
    """A window showing a file's data, its name in the title bar: a picture or an icon, a line
    about it starting with where the data came from (source), if given. With an error (the file
    could not be read), or data MultiView cannot show, it shows a message instead."""

    def __init__(
        self,
        name: str,
        data: bytes,
        *,
        source: str | None = None,
        error: Exception | None = None,
    ) -> None:
        super().__init__(name, padding=0)
        self.name = name
        self.data = data
        self.source = source
        self.picture: ilbm.Picture | None = None
        self.icon: Icon | None = None
        VerticalLayout()
        self.content = self._make_content(name, error)
        self.resize_to_fit_content(self.content.min_width)

    def _make_content(self, name: str, error: Exception | None) -> Content:
        what = name if self.source is None else f"{name} ({self.source})"
        if error is not None:
            return MessageContent(what, error)
        if not can_show(self.data, name):
            return MessageContent(what, "not a picture or an icon that MultiView knows")
        if not ilbm.is_ilbm(self.data):
            self.icon = icon.read(self.data)
            return IconContent(self.icon, what, self.source)
        try:
            self.picture = ilbm.decode(self.data)
        except IFFError as e:
            return MessageContent(what, e)
        logger.info("MultiView: %s, %s", what, self.picture.describe())
        return PictureContent(self, self.picture, self.source)

    def toggle(self) -> None:
        """Tab, Space or a click: pauses or resumes a picture's colour cycling, or switches an
        icon's view between its first image set and the grid of all of them."""
        self.content.toggle()

    def on_key_down(self, event: KeyDown) -> None:
        if event.repeat or has_shortcut_modifiers(event):
            return
        if event.keycode in (Keycode.TAB, Keycode.SPACE):
            self.toggle()
        else:
            self.content.on_key(event.keycode, bool(event.modifiers & Keymod.SHIFT))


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


def open_data(data: bytes, name: str, *, source: str | None = None) -> MultiViewWindow:
    """Opens the data (a file's contents, named) in a new MultiView window, centred and shown.
    source says where the data came from (for a file on a disk image, the image's file name and
    the file's path on it), at the start of the window's information line."""
    return _show(MultiViewWindow(name, data, source=source))


def open_file(path: str) -> MultiViewWindow:
    """Opens the file in a new MultiView window, centred and shown."""
    name = os.path.basename(path)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        return _show(MultiViewWindow(name, b"", error=e))
    return open_data(data, name)


def _show(window: MultiViewWindow) -> MultiViewWindow:
    window.center_window()
    window.show()
    return window


def open_file_requester() -> None:
    """Asks for a file with the host's file dialog (any file at the start, or pictures or
    icons: MultiView recognises a file by its contents), and opens it in a new MultiView window."""

    def on_accept(dialog: FileDialog) -> None:
        global _last_directory
        path = dialog.get_file()
        _last_directory = os.path.dirname(path)
        open_file(path)

    FileDialog(None, on_accept=on_accept, file_type=FILE_TYPES, directory=_last_directory).show()
