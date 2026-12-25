from fsgui.button import CustomButton
from fsgui.drawingcontext import DrawingContext
from fsgui.font import UI_TITLE_FONT_SIZE, Font, FontWeight
from fsgui.path import Path
from fsgui.types import Position, Size, TColour
from fsgui.widget import Widget
from fsgui.window import Window
from fsgui.windowtitlebar import WindowTitleBar

from .brandedstyle import BrandedStyle
from .theme import fsuae_theme

# The title bar's layout, in design units: padding at both ends, the gap between items, the gadgets'
# size and the title's own padding inside its space. The gadgets sit 6 units from the bar's edges
# and from each other, off the 4-unit grid on purpose.
PADDING = 6
GAP = 6
GADGET_SIZE = 28
TITLE_PADDING = 2

# The glyphs' outline width, in design units: antialiased, centred on the outline's rectangle.
GLYPH_STROKE = 1.6


def title_font() -> Font:
    """The title's font."""
    return Font("UI", UI_TITLE_FONT_SIZE, FontWeight.SEMI_BOLD)


def title_bar_width(title: str, *, zoom: bool = True, back: bool = True) -> float:
    """The width of a title bar that shows the title in full, with the close gadget and the zoom
    and depth gadgets that it has (WorkspaceTitleBar's layout)."""
    right_gadgets = int(zoom) + int(back)
    return (
        PADDING
        + GADGET_SIZE
        + GAP
        + 2 * TITLE_PADDING
        + title_font().measure_text(title)[0]
        + right_gadgets * (GADGET_SIZE + GAP)
        + PADDING
    )


def blended(base: TColour, colour: tuple[int, int, int], alpha: float) -> TColour:
    """The colour at alpha (0 to 1) over the opaque base colour."""
    return (
        round(base[0] + (colour[0] - base[0]) * alpha),
        round(base[1] + (colour[1] - base[1]) * alpha),
        round(base[2] + (colour[2] - base[2]) * alpha),
        base[3],
    )


class WorkspaceTitleBar(WindowTitleBar):
    """The title bar of FS-UAE's workspace windows (WorkspaceWindow): the close gadget on the
    left, the title, and the zoom and depth gadgets on the right unless left out (zoom, back). It
    keeps fsgui's dragging, and a double click brings the window to the front (a press does not).
    With a branded style, it draws no background (the window's gradient shows through) and has the
    style's colours."""

    def __init__(
        self,
        parent: Window,
        title: str,
        size: Size,
        *,
        zoom: bool = True,
        back: bool = True,
        branded: BrandedStyle | None = None,
    ):
        # Before fsgui's title bar creates the buttons and lays them out.
        self._has_zoom = zoom
        self._has_back = back
        self.branded = branded
        self._title_font = title_font()
        super().__init__(parent, title, size)

    def create_buttons(self) -> None:
        self.close_gadget = CloseGadget(self)
        self.zoom_gadget = ZoomGadget(self)
        self.back_gadget = BackGadget(self)
        self.zoom_gadget.set_hidden(not self._has_zoom)
        self.back_gadget.set_hidden(not self._has_back)

    def on_double_click(self) -> None:
        self.get_window().raise_()

    def buttons(self) -> list[Widget]:
        return [self.close_gadget, self.zoom_gadget, self.back_gadget]

    def set_active(self, active: bool) -> None:
        if self.branded is not None:
            # The gradient's top, for what asks for the bar's colour; the bar does not paint it.
            self.style.background_color = self.branded.background_at(0)
        else:
            self.style.background_color = self.theme.title_bar_colour(active)

    def foreground_colour(self) -> TColour:
        """The title's and the glyphs' colour, for an active or an inactive window (a branded
        inactive one's at the style's opacity, as alpha)."""
        if self.branded is not None:
            colour = self.branded.title_text
            if self.active:
                return colour
            return (*colour[:3], round(colour[3] * self.branded.inactive_opacity))
        theme = fsuae_theme(self.theme)
        return theme.title_bar_focused_text if self.active else theme.title_bar_unfocused_text

    def branded_background_at(self, y: float) -> TColour:
        """A branded bar's background at y in the bar: the window's gradient there."""
        assert self.branded is not None
        window = self.get_window()
        # The bar is inside the window's outline.
        top = self.get_position()[1] + window.get_position()[1] - window.get_window_position()[1]
        return self.branded.background_at((top + y) / max(window.get_window_size()[1], 1))

    @property
    def active(self) -> bool:
        """Whether the window is drawn active (it has keyboard focus, as only the topmost window
        does)."""
        return self.get_window().focused

    def _title_span(self) -> tuple[float, float]:
        """Where the title is drawn: its left and right edges, inside its padding."""
        left = PADDING + GADGET_SIZE + GAP
        right = self.width - PADDING
        for gadget in (self.zoom_gadget, self.back_gadget):
            if not gadget.is_hidden():
                right = min(right, gadget.get_position()[0] - GAP)
        return left + TITLE_PADDING, right - TITLE_PADDING

    def on_paint(self):
        dc = self.create_dc()
        if self.branded is None:
            background = self.get_background_colour()
            assert background is not None
            dc.set_fill_colour(background)
            dc.draw_filled_rectangle((0, 0), self.get_size())

        left, right = self._title_span()
        if right > left:
            dc.set_font(self._title_font)
            dc.set_text_colour(self.foreground_colour())
            dc.draw_text_centred(self._title, (left, 0), (right - left, self.height), elide=True)

    def on_resize(self):
        width, height = self.get_size()
        y = (height - GADGET_SIZE) / 2
        self.close_gadget.set_size((GADGET_SIZE, GADGET_SIZE))
        self.close_gadget.set_position((PADDING, y))
        x = width - PADDING
        # From the right: depth, then zoom.
        for gadget in (self.back_gadget, self.zoom_gadget):
            gadget.set_size((GADGET_SIZE, GADGET_SIZE))
            if not gadget.is_hidden():
                x -= GADGET_SIZE
                gadget.set_position((x, y))
                x -= GAP


class Gadget(CustomButton):
    """A gadget in FS-UAE's title bar: a square background, stronger when hovered and pressed, with
    a glyph of GLYPH_SIZE centred on it (moved to a whole pixel) in the title bar's foreground
    colour, drawn antialiased as paths."""

    GLYPH_SIZE: Size = (0, 0)

    def __init__(self, parent: WorkspaceTitleBar):
        super().__init__(parent=parent)
        self._title_bar = parent

    def on_paint(self):
        if self._title_bar.branded is not None:
            self._paint_branded(self._title_bar.branded)
            return
        dc = self.create_dc()
        title_bar = self._title_bar
        theme = fsuae_theme(self.theme)
        # The gadget's background: a colour at an alpha, blended onto the bar.
        colour, (alpha, hover_alpha, pressed_alpha) = (
            theme.gadget_focused if title_bar.active else theme.gadget_unfocused
        )
        if self.is_mouse_hovering():
            alpha = pressed_alpha if self.is_mouse_pressed() else hover_alpha
        bar = title_bar.get_background_colour()
        assert bar is not None
        dc.set_fill_colour(blended(bar, colour, alpha))
        dc.draw_filled_rectangle((0, 0), self.get_size())

        foreground = title_bar.foreground_colour()
        dc.set_fill_colour(foreground)
        dc.set_pen_colour(foreground)
        glyph_width, glyph_height = self.GLYPH_SIZE
        origin = dc.snap_to_pixels(
            ((self.width - glyph_width) / 2, (self.height - glyph_height) / 2)
        )
        self.paint_glyph(dc, origin)

    def _paint_branded(self, style: BrandedStyle) -> None:
        """The gadget in a branded title bar: its background blended over the window's gradient,
        and the glyph in an opaque colour (its outline and fill overlap, so it is not blended with
        an alpha): the title's colour over the background, at the style's opacity when the window
        is inactive."""
        dc = self.create_dc()
        if self.is_mouse_hovering():
            pressed = self.is_mouse_pressed()
            alpha = style.gadget_pressed_alpha if pressed else style.gadget_hover_alpha
        else:
            alpha = style.gadget_alpha
        dc.set_fill_colour((*style.gadget, round(alpha * 255)))
        dc.draw_blended_rectangle((0, 0), self.get_size())

        y = self.get_position()[1] + self.height / 2
        background = blended(self._title_bar.branded_background_at(y), style.gadget, alpha)
        foreground = self._title_bar.foreground_colour()
        glyph = blended(background, foreground[:3], foreground[3] / 255)
        dc.set_fill_colour(glyph)
        dc.set_pen_colour(glyph)
        glyph_width, glyph_height = self.GLYPH_SIZE
        origin = dc.snap_to_pixels(
            ((self.width - glyph_width) / 2, (self.height - glyph_height) / 2)
        )
        self.paint_glyph(dc, origin)

    def paint_glyph(self, dc: DrawingContext, origin: Position) -> None:
        """Paints the glyph with its top left corner at origin, in the fill and pen colours."""


class CloseGadget(Gadget):
    """Closes the window, as cancelling a dialog does: a filled square."""

    GLYPH_SIZE = (8, 8)

    def paint_glyph(self, dc: DrawingContext, origin: Position) -> None:
        dc.fill_path(Path().rectangle(*origin, *self.GLYPH_SIZE))

    def _on_activate(self):
        super()._on_activate()
        self.get_window().close()


class ZoomGadget(Gadget):
    """Zooms the window (Window.zoom): an outlined rectangle with a filled one in its top left
    corner."""

    GLYPH_SIZE = (14, 12)

    def paint_glyph(self, dc: DrawingContext, origin: Position) -> None:
        x, y = origin
        dc.stroke_path(Path().rectangle(x + 1, y + 1, 12, 10), GLYPH_STROKE)
        dc.fill_path(Path().rectangle(x + 1, y + 1, 6, 5))

    def _on_activate(self):
        super()._on_activate()
        self.get_window().zoom()


class BackGadget(Gadget):
    """The depth gadget: sends the window behind the others when nothing in front of it overlaps
    it, keeping it active, and otherwise brings it to the front (Window.raise_or_lower). An
    outlined rectangle overlapped by a filled one below it to the right."""

    GLYPH_SIZE = (16, 13)

    def paint_glyph(self, dc: DrawingContext, origin: Position) -> None:
        x, y = origin
        dc.stroke_path(Path().rectangle(x + 1, y + 1, 9, 7), GLYPH_STROKE)
        dc.fill_path(Path().rectangle(x + 6, y + 5, 9, 7))

    def _on_activate(self):
        super()._on_activate()
        self.get_window().raise_or_lower()
