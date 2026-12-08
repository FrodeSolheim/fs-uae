# _fsapp_font.pyi
"""Typing stubs for the `_fsapp_font` C extension (fsapp/fsapp-font.h): TrueType fonts, measured
and drawn in a surface's buffer (pixels). Call them on the UI thread."""

def load(
    path: str,
    size_px: int,
    weight: int = 0,
    optical_size: float = 0,
    letter_spacing: float = 0,
    hinting: bool = True,
    /,
) -> object:
    """Loads the font file at the path at the size (pixels). The font is freed with the capsule.
    For a variable font, weight (100 to 900, as in CSS) and optical_size (points) set those axes;
    0 leaves an axis at the font's default, and a static font ignores both. letter_spacing (pixels)
    is added between characters, with optional ligatures turned off unless it is 0. Without
    hinting, glyphs keep their outlines' heights instead of being fitted to the pixel grid.

    Raises:
        RuntimeError: If the font cannot be loaded.
    """

def measure_text(font: object, text: str, /) -> tuple[int, int]:
    """The width of the text on one line and the font's line height, in pixels."""

def measure_text_wrapped(
    font: object, text: str, wrap_width: int, line_height: int = 0, /
) -> tuple[int, int]:
    """The text's width and height in pixels, wrapped at wrap_width pixels, its lines line_height
    pixels high (with 0, the font's own height and line spacing)."""

def vertical_metrics(font: object, /) -> tuple[int, int]:
    """The capitals' height as drawn and the distance from the top of drawn text (draw_text's
    position) to the baseline, in pixels."""

def draw_text(
    font: object,
    surface: object,
    text: str,
    position: tuple[int, int],
    colour: tuple[int, int, int, int],
    clip: tuple[int, int, int, int] | None = None,
    /,
) -> None:
    """Draws the text on one line at the position in the surface's buffer, in a colour (straight
    RGBA), within the clip (_fsapp_surface). It shows once committed."""

def draw_text_wrapped(
    font: object,
    surface: object,
    text: str,
    position: tuple[int, int],
    wrap_width: int,
    colour: tuple[int, int, int, int] = (0, 0, 0, 255),
    clip: tuple[int, int, int, int] | None = None,
    line_height: int = 0,
    /,
) -> None:
    """Draws the text wrapped at wrap_width pixels at the position in the surface's buffer, in a
    colour (straight RGBA, black by default), within the clip, its lines line_height pixels apart
    with each line's text centred in its height, as CSS's line-height (with 0, the font's own line
    spacing). It shows once committed."""
