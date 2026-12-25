import logging
import os

from fsapp.api.surface._handover import CHROME_BAND, set_band
from fsapp.api.surface.v1 import Band
from fsgui.borderlesswindow import BorderlessWindow
from fsgui.scale import get_scale, line_to_pixels, scaled
from fsgui.types import PixelSize
from fsgui.window import Window
from fsuae.gui.theme import fsuae_theme

from app.mainwindowtitlebar import TITLE_BAR_HEIGHT, MainWindowTitleBar

logger = logging.getLogger(__name__)

# The border inside the outline around the client area, on the sides and the bottom, in the title
# bar's colour, in design units; 0 for none.
INNER_BORDER = 0
# Whether the inner border is also below the title bar.
INNER_BORDER_AT_TOP = False


# REVIEW: The chrome in pixels rather than design units.
class MainWindowBorder:
    """The main window's title bar, border and outline, drawn by fsgui windows around the client
    area. Its sizes (top, left, right, bottom, outline) are in pixels, as the host window's size and
    fsapp's hit test are, so that the border windows add up exactly to the host window's size and
    the client area starts at a whole pixel at any scale; its windows are placed in design units,
    those pixels over the scale."""

    # Set by the main window.
    title_bar: MainWindowTitleBar

    def __init__(self, *, native_decorations: bool = False):
        # With the desktop's title bar and borders, there are none of FS-UAE's, except the title
        # bar's space in full screen.
        self._native = native_decorations
        self._maximized = False
        self._fullscreen = False

        # The borders' colours are the theme's chrome background, in the chrome outline.
        self.top_border = _MainWindowTopBorder()
        self.left_border = _MainWindowLeftBorder()
        self.right_border = _MainWindowRightBorder()
        self.bottom_border = _MainWindowBottomBorder()

        show_extra_borders = True

        # For Wayland at least, when asking for a borderless window we do not get shadows either.
        # Workaround for now at least is to draw an outline around the window.

        # FIXME: Maybe detect Wayland/Linux here... -Not entirely correct yet, we could be
        # running on XWayland...
        # In design units.
        if os.environ.get("WAYLAND_DISPLAY") and not native_decorations:
            self._outline = 1
        else:
            self._outline = 0

        self._thickness = INNER_BORDER

        self._show_extra_borders = show_extra_borders

        # If the width or height is 0, the windows will not be drawn or handled at all by the
        # rendering code, so we can always "show" the borders regardless.

        # FIMXE: Hidden for now -- for now, we just let the background color of the window show
        # through in order to get the outline. Not using thick borders right now.

        self.border_hack = False
        # if self.border_hack:
        # self.top_border.show()
        # self.left_border.show()
        # self.right_border.show()
        # self.bottom_border.show()

    @property
    def outline(self) -> int:
        """The outline's width in pixels, a line."""
        return line_to_pixels(self._outline, get_scale())

    @property
    def _side(self) -> int:
        """The side and bottom borders' thickness in pixels."""
        if not self._show_extra_borders:
            return 0
        return scaled(self._thickness) + self.outline

    @property
    def top(self) -> int:
        # In fullscreen, the title bar keeps its space although it is shown only at times, so that
        # it does not cover the windows when it shows.
        if self._fullscreen:
            return scaled(TITLE_BAR_HEIGHT)
        if self._native:
            return 0
        if self._maximized:
            return scaled(TITLE_BAR_HEIGHT)
        return scaled(TITLE_BAR_HEIGHT) + self.outline + self._inner_top

    @property
    def _inner_top(self) -> int:
        """The inner border below the title bar, in pixels."""
        if not INNER_BORDER_AT_TOP or not self._show_extra_borders:
            return 0
        return scaled(self._thickness)

    @property
    def left(self) -> int:
        return 0 if (self._fullscreen or self._maximized or self._native) else self._side

    @property
    def right(self) -> int:
        return 0 if (self._fullscreen or self._maximized or self._native) else self._side

    @property
    def bottom(self) -> int:
        return 0 if (self._fullscreen or self._maximized or self._native) else self._side

    def _resize_border(self, fullscreen: bool, maximized: bool, size: PixelSize) -> None:
        """Places the title bar and the border around the client area of a host window of size (in
        pixels)."""
        logger.debug("MainWindow._reposition_borders %r", size)
        self._fullscreen = fullscreen
        self._maximized = maximized

        show_border = not fullscreen and not maximized and not self._native

        self.top_border.set_visible(show_border)
        self.left_border.set_visible(show_border)
        self.right_border.set_visible(show_border)
        self.bottom_border.set_visible(show_border)

        scale = get_scale()
        top = self.top

        if self._native and not fullscreen:
            # The title bar is hidden; placed in full screen's place.
            self.title_bar.set_position((0, -scaled(TITLE_BAR_HEIGHT) / scale))
            self.title_bar.set_size((size[0] / scale, TITLE_BAR_HEIGHT))
            return

        if fullscreen or maximized:
            self.title_bar.set_position((0, -top / scale))
            self.title_bar.set_size((size[0] / scale, top / scale))
            return

        left = self.left
        right = self.right
        bottom = self.bottom
        outline = self.outline
        client_width = size[0] - left - right
        client_height = size[1] - top - bottom

        def place(window: Window, x: int, y: int, width: int, height: int) -> None:
            window.set_position((x / scale, y / scale))
            window.set_size((width / scale, height / scale))

        title_bar_height = top - outline - self._inner_top
        place(
            self.title_bar, -left + outline, -top + outline, size[0] - 2 * outline, title_bar_height
        )
        place(self.top_border, -left, -top, size[0], top)
        place(self.left_border, -left, 0, left, client_height)
        place(self.right_border, client_width, 0, right, client_height)
        place(self.bottom_border, -left, client_height, size[0], bottom)


class _MainWindowBorderWindow(BorderlessWindow):
    def __init__(self) -> None:
        # A panel to fsgui (not one of the UI's windows), in front of everything else to fsapp.
        super().__init__(band=Band.PANEL)
        set_band(self.get_surface(), CHROME_BAND)
        # The host window's border, not a window of its own: a click on it leaves the keys where
        # they are.
        self.set_focusable(False)

    def paint_chrome_border(self, *, top: bool, right: bool, bottom: bool, left: bool) -> None:
        """The border filled with the chrome's background, its outline on the given sides."""
        theme = fsuae_theme(self.theme)
        dc = self.create_dc()
        dc.set_fill_colour(theme.chrome_background)
        dc.draw_filled_rectangle((0, 0), self.size)
        dc.set_pen_colour(theme.chrome_outline)
        dc.draw_outline((0, 0), self.size, top=top, right=right, bottom=bottom, left=left)


class _MainWindowTopBorder(_MainWindowBorderWindow):
    def on_paint(self) -> None:
        self.paint_chrome_border(top=True, right=True, bottom=False, left=True)


class _MainWindowLeftBorder(_MainWindowBorderWindow):
    def on_paint(self) -> None:
        self.paint_chrome_border(top=False, right=False, bottom=False, left=True)


class _MainWindowRightBorder(_MainWindowBorderWindow):
    def on_paint(self) -> None:
        self.paint_chrome_border(top=False, right=True, bottom=False, left=False)


class _MainWindowBottomBorder(_MainWindowBorderWindow):
    def on_paint(self) -> None:
        self.paint_chrome_border(top=False, right=True, bottom=True, left=True)
