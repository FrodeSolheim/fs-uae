from dataclasses import dataclass

from fsgui.drawingcontext import GradientStops, gradient_colour
from fsgui.types import Colour, TColour


@dataclass(frozen=True)
class BrandedStyle:
    """A workspace window's branded look (WorkspaceWindow.branded_style), instead of the theme's:
    one vertical gradient behind the whole window, its title bar included, inside an outline, and
    the title bar's text, glyphs and gadgets in fixed colours, the same in the light and the dark
    appearance. The gadgets' background is gadget at an alpha (0 to 1) over the gradient; an
    inactive window's title and glyphs are at inactive_opacity over what is behind them."""

    gradient: GradientStops
    outline: TColour
    title_text: TColour = Colour.WHITE
    gadget: tuple[int, int, int] = (0xFF, 0xFF, 0xFF)
    gadget_alpha: float = 0.14
    gadget_hover_alpha: float = 0.24
    gadget_pressed_alpha: float = 0.32
    inactive_opacity: float = 0.7

    def background_at(self, offset: float) -> TColour:
        """The gradient's colour at offset (0 at the window's top, 1 at its bottom)."""
        return gradient_colour(self.gradient, offset)
