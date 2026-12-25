import logging
from dataclasses import dataclass

import _fsapp
from fsapp import surfaceevent
from fsapp.api.surface.v1 import Configure, PointerMotion
from fsapp.surfaceevent import WindowEvent, WindowState
from fsgui import scale, windowmanager
from fsgui.signal import Signal
from fsgui.types import PixelPosition, PixelSize, Size, TColour
from fsgui.windowmanager import WindowManager, get_reserved_bottom

from app.mainwindowborder import MainWindowBorder
from app.mainwindowtitlebar import TITLE_BAR_HEIGHT, MainWindowTitleBar

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BackgroundDots:
    """Dots on the host window's background colour, where nothing covers it (fsapp's background
    dots), in design units: a grid spacing apart from the client area's top left corner, the dots'
    radius growing from min_radius there to max_radius in the bottom right corner of the client
    area above its reserved bottom (the dock), along the diagonal."""

    spacing: float
    min_radius: float
    max_radius: float
    colour: TColour


# The background dots in pixels, as _fsapp.set_window_background_dots takes them: the spacing, the
# area (x, y, width, height), the smallest and largest radius, and the colour.
BackgroundDotsPixels = tuple[int, tuple[int, int, int, int], tuple[float, float], TColour]


def background_dots_pixels(
    dots: BackgroundDots,
    ratio: float,
    client_origin: PixelPosition,
    client_size: PixelSize,
    reserved_bottom: float,
) -> BackgroundDotsPixels:
    """The dots in pixels for a client area at client_origin of client_size (pixels), at ratio
    pixels per design unit, with reserved_bottom design units at its bottom: the spacing rounded to
    whole pixels (at least 1), so that every dot sits on the pixel grid alike, and the radii
    scaled."""
    spacing = scale.round_to_pixels(dots.spacing, ratio)
    height = max(client_size[1] - scale.to_pixels(reserved_bottom, ratio), 0)
    area = (client_origin[0], client_origin[1], client_size[0], height)
    return spacing, area, (dots.min_radius * ratio, dots.max_radius * ratio), dots.colour


class MainWindow:
    _instance: "MainWindow"

    @classmethod
    def get(cls):
        # print("MainWindow.get", cls._instance)
        # if cls._instance is None:
        #     cls._instance = MainWindow()
        # return cls._instance
        return cls._instance

    @classmethod
    def set(cls, instance: "MainWindow"):
        # print("MainWindow.set", instance)
        cls._instance = instance

    def __init__(
        self,
        title: str,
        size: Size,
        *,
        fullscreen: bool = False,
        native_decorations: bool = False,
        version: str = "",
        prerelease: str = "",
    ):
        """size is the client size (inside the title bar and the border): the host window is
        created that size times the display scale, with its title bar and border. The title bar
        shows title and version apart, and the prerelease stage (such as "alpha") in a pill after
        the title; the host window's title has the title and version. With native_decorations,
        the host window has the desktop's title bar and borders instead, and size is its client
        area's; the title bar is not shown, except that full screen keeps its space as with
        FS-UAE's own."""
        # The scale the border and the client area are computed at: fsgui's, which follows its
        # surfaces' configures (until the first, the display scale predicted for the window).
        self._scale = scale.get_scale()
        client_pixels = scale.scaled_pair(size)

        self.show_extra_borders = True

        # FIXME: Possible some duplicate code with window here, maybe have a WindowDecoration
        # helper class

        # MainWindow cannot draw decorations itself sing the normal surface drawing code, because
        # there is no backing surface (on purpose, to conserve resources). So we need to either
        # create separate surposes for the border parts when we want custom borders, or some kind
        # of API to instruct the C renderer how to draw the border.

        # self.frame = MainWindowDecorations()

        self._native_decorations = native_decorations
        self.border = MainWindowBorder(native_decorations=native_decorations)
        # Emitted when prerelease_pill_rect() may have changed.
        self.prerelease_pill_changed = Signal[[]]()

        self.title_bar = MainWindowTitleBar(
            title, size=(size[0], TITLE_BAR_HEIGHT), version=version, prerelease=prerelease
        )
        if not native_decorations:
            self.title_bar.show()
        self.border.title_bar = self.title_bar

        # The host window's size in pixels.
        self._real_width = client_pixels[0] + self.border.left + self.border.right
        self._real_height = client_pixels[1] + self.border.top + self.border.bottom

        print("FS-UAE real size", self._real_width, self._real_height)

        self._width: float = size[0]
        self._height: float = size[1]
        windowmanager.set_client_size(size)

        real_size = (self._real_width, self._real_height)

        self._background_colour = (0, 0, 0, 255)
        self._background_dots: BackgroundDots | None = None
        # What was last sent to fsapp.
        self._background_dots_pixels: BackgroundDotsPixels | None = None

        # The size is in pixels.
        self._default_title = title
        self._version = version
        host_title = self._host_title(title)
        self._window = _fsapp.create_window(host_title, real_size, fullscreen, native_decorations)

        MainWindow.set(self)

        # The host window's size in pixels comes with each configure.
        surfaceevent.set_window_handler(self._on_window_event)

        self._maximized = False
        self._fullscreen = fullscreen

        # self._size = size

        # Account for all windows being offset by origin; origin starts below title bar
        # self.title_bar.set_position((0, -self._top_border))

        # self.border._resize_border(self._fullscreen, real_size)
        # self.border._fullscreen = fullscreen
        # self.border._resize_border(fullscreen, real_size)
        # self.border._resize_border(self._fullscreen, self._maximized, real_size)
        self._update_border()
        # The reserved bottom comes with it.
        WindowManager.get().client_size_changed.connect(self._update_background_dots)

    def set_background_colour(self, colour: TColour):
        self._background_colour = colour
        _fsapp.set_window_background_color(self._window, colour)

    def set_background_dots(self, dots: BackgroundDots | None) -> None:
        """Draws dots on the background colour (none with None, as at the start), following the
        client area's size, the scale and the reserved bottom."""
        self._background_dots = dots
        self._update_background_dots()

    def _update_background_dots(self) -> None:
        if self._background_dots is None:
            pixels: BackgroundDotsPixels = (0, (0, 0, 0, 0), (0.0, 0.0), (0, 0, 0, 0))
        else:
            client_size = (
                self._real_width - self.border.left - self.border.right,
                self._real_height - self.border.top - self.border.bottom,
            )
            pixels = background_dots_pixels(
                self._background_dots,
                self._scale,
                self.get_client_origin(),
                client_size,
                get_reserved_bottom(),
            )
        if pixels != self._background_dots_pixels:
            self._background_dots_pixels = pixels
            _fsapp.set_window_background_dots(self._window, *pixels)

    def get_size(self) -> Size:
        """The client area's size (inside the title bar and the border)."""
        return (self._width, self._height)

    def get_window_size(self) -> PixelSize:
        """The host window's size in pixels."""
        return (self._real_width, self._real_height)

    def get_client_origin(self) -> PixelPosition:
        """Where the client area starts in the host window, in pixels: fsgui's windows are placed
        relative to it."""
        return (self.border.left, self.border.top)

    @property
    def fullscreen(self) -> bool:
        return self._fullscreen

    def _host_title(self, title: str) -> str:
        return f"{title}  {self._version}" if self._version else title

    def set_title(self, title: str | None) -> None:
        """Shows title in the title bar and as the host window's title (with the version after
        it, as at the start), or with None, the title the window was created with."""
        title = self._default_title if title is None else title
        self.title_bar.set_title(title)
        _fsapp.set_window_title(self._host_title(title))
        self.prerelease_pill_changed.emit()

    def set_title_bar_parts(self, *, logo: bool, version: bool) -> None:
        """Shows the app's icon (the logo) and the version in the title bar, or not; the
        prerelease pill moves with the name."""
        self.title_bar.set_shows_logo(logo)
        self.title_bar.set_shows_version(version)
        self.prerelease_pill_changed.emit()

    def prerelease_pill_rect(self) -> tuple[float, float, float, float] | None:
        """The title bar's prerelease pill in the client area's design units (x, y, width,
        height), or None while the title bar does not show it (in fullscreen, or with no
        stage)."""
        if self._fullscreen or not self.title_bar.visible:
            return None
        rect = self.title_bar.prerelease_pill_rect()
        if rect is None:
            return None
        x, y = self.title_bar.get_position()
        return (x + rect[0], y + rect[1], rect[2], rect[3])

    def on_fullscreen(self) -> None:
        # FIXME: IMPORTANT! size is incorrect, must be updated first ?!?
        print("on_fullscreen size =", self.width, self.height)
        self.title_bar.set_visible(not self.fullscreen and not self._native_decorations)
        # if self.fullscreen:
        #     self.title_bar.set_y(0)
        #     self.title_bar.set_width(self.width)
        #     # self.title_bar.set_width(1920)

    @property
    def height(self) -> float:
        return self._height

    def is_maximized(self):
        return self._maximized

    def on_maximize(self) -> None:
        pass

    def on_resize(self) -> None:
        pass

    # def set_is_maximized(self, maximized):
    #     self._maximized = maximized

    # def set_is_minimized(self, minimized):
    #     self._minimized = minimized

    def _update_border(self):
        self.border._resize_border(
            self._fullscreen, self._maximized, (self._real_width, self._real_height)
        )
        origin = self.get_client_origin()
        windowmanager.set_client_origin(scale.position_from_pixels(origin, self._scale))
        self._update_background_dots()
        self.prerelease_pill_changed.emit()

    def _resize(self, size: PixelSize) -> None:
        logger.debug("MainWindow._resize %r", size)
        # self.border._resize_border(self._fullscreen, self._maximized, size)
        # self.border._resize_border(size)
        self._update_border()

        # FIXME: This needs to call MainTitleBar.on_resize somehow...
        self.on_resize()

    def _update_size(self, window_size: PixelSize) -> None:
        """The host window has window_size in pixels."""
        # Must update _size before calling _resize()
        self._real_width = window_size[0]
        self._real_height = window_size[1]

        client_width = window_size[0] - self.border.left - self.border.right
        client_height = window_size[1] - self.border.top - self.border.bottom
        self._width = client_width / self._scale
        self._height = client_height / self._scale
        windowmanager.set_client_size((self._width, self._height))

        self._resize(window_size)
        self._update_background_dots()

    def _on_window_event(self, event: WindowEvent) -> None:
        match event:
            case Configure(width=width, height=height, scale=display_scale):
                # fsgui's windows get the scale from their own configures (and are rescaled by
                # fsgui); the border and the client area follow it here.
                new_scale = scale.normalize_scale(display_scale)
                if new_scale != self._scale:
                    self._scale = new_scale
                    self._update_size((width, height))
                else:
                    self.update_size((width, height))
            case WindowState(maximized=maximized, fullscreen=fullscreen):
                self.update_maximized(maximized)
                self.update_fullscreen(fullscreen)
            case PointerMotion(x=x, y=y):
                origin = self.get_client_origin()
                WindowManager.get().handle_host_pointer_motion((x - origin[0], y - origin[1]))
            case _:
                pass

    def update_size(self, window_size: PixelSize) -> None:
        if window_size != self.get_window_size():
            self._update_size(window_size)

    def update_maximized(self, maximized: bool) -> None:
        if maximized != self._maximized:
            self._maximized = maximized
            # FIXME: Can we remove this later by making sure the border's resize method is
            # called sufficiently early?
            # self.border._maximized = self._maximized
            self._update_border()
            # The host window's new size can come before the state: the client area loses the
            # border either way.
            self._update_size((self._real_width, self._real_height))

    def update_fullscreen(self, fullscreen: bool) -> None:
        # The real size may not have changed, but the client certain will, if the title bar is
        # toggled, so we need to call _update_size here.
        if fullscreen != self._fullscreen:
            # The order of operations are imporant, first the _fullscreen property must be set
            # so _update_order works correctly.
            self._fullscreen = fullscreen
            # Then we must call _update_border, so client size calculations are correct afterwards
            self._update_border()
            # And then we can update the client size
            self._update_size((self._real_width, self._real_height))

            # self._top_border = 0 if self.fullscreen else self.title_bar.height

            # FIXME: Can we remove this later by making sure the border's resize method is
            # called sufficiently early?
            # self.border._fullscreen = self._fullscreen
            # self.border._resize_border()
            # self._update_border()

            # FIXME: on_enter_fullscreen, on_leave_fullscreen ?
            self.on_fullscreen()

    # # FIXME: SOON UNUSED / DEPRECATED
    # def update_state(self, window_size: Size, sdl_window_flags):
    #     # Must update fullscreen state before updating size, hmm, actually...
    #     # Well, order is important - resize depends on knowing the correct
    #     # border size, which is determined by fullscreen mode.

    #     fullscreen = sdl_window_flags & Flags.SDL_WINDOW_FULLSCREEN
    #     if fullscreen != self._fullscreen:
    #         self._fullscreen = fullscreen
    #         self._top_border = 0 if self.fullscreen else self.title_bar.height

    #         # FIXME: on_enter_fullscreen, on_leave_fullscreen ?
    #         self.on_fullscreen()

    #     if window_size != self.get_window_size():
    #         self._update_size(window_size)
    #     maximized = sdl_window_flags & Flags.SDL_WINDOW_MAXIMIZED
    #     if maximized != self._maximized:
    #         self._maximized = maximized

    @property
    def width(self) -> float:
        return self._width

    # def on_paint(self) -> None:
    #     dc = DrawingContext(self)
    #     # FIXME: Hackish to set origin in DrawingConext constructor and then reset..
    #     dc.origin = (0, 0)
    #     return dc

    #     self.paint_background()
    #     self.paint_border()

    # def paint_background(self) -> None:
    #     # surface = self.surface.get_surface()
    #     fill = self.style.background_color
    #     # fsapp.draw_filled_rectangle(surface, (0, 0), self.get_size(), fill)

    #     # dc = self.create_dc()
    #     # dc.set_fill_color(fill)
    #     # dc.draw_filled_rectangle((0, 0), self.get_size())

    #     dc = self.create_window_dc()
    #     dc.set_fill_colour(fill)
    #     dc.draw_filled_rectangle((self._left_border, self._top_border), self.get_size())
    #     # self.draw_border()

    #     # for child in self._children:
    #     #     # self.draw_child(child)
    #     #     child.draw_background()
