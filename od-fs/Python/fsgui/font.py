from enum import Enum

from fsapp.api.surface.v1 import Font as LoadedFont

from .scale import get_scale, scaled, units_from_pixel_size

# The size of widgets' text, in design units.
UI_FONT_SIZE = 14
# The size of descriptions: the line or two of explanation under a setting (in the secondary text
# colour), in design units.
UI_DESCRIPTION_FONT_SIZE = 13
# The size of windows' titles in their title bars, in design units.
UI_TITLE_FONT_SIZE = 14


class FontWeight(Enum):
    """A font's weight, its value as in CSS (a variable font's weight axis)."""

    NORMAL = 400
    MEDIUM = 500
    SEMI_BOLD = 600
    BOLD = 700
    EXTRA_BOLD = 800
    BLACK = 900


class Font:
    NORMAL = FontWeight.NORMAL
    MEDIUM = FontWeight.MEDIUM
    SEMI_BOLD = FontWeight.SEMI_BOLD
    BOLD = FontWeight.BOLD
    EXTRA_BOLD = FontWeight.EXTRA_BOLD
    BLACK = FontWeight.BLACK

    # def __init__(self, font):
    #     self._font = font

    def __init__(
        self,
        name: str = "UI",
        size: int = UI_FONT_SIZE,
        weight: FontWeight = FontWeight.NORMAL,
        *,
        letter_spacing: float = 0,
        hinting: bool = True,
    ):
        """size is in design units: the font is loaded at size times the scale, in pixels. The
        font is the variable font <name>Variable.ttf or <name>[<axes>].ttf in the fonts directories,
        at the weight and with size as its optical size, or else the file <name>-<weight>.ttf; name
        can start with a subdirectory ("Inter/Inter" for Inter/InterVariable.ttf); "UI" is the UI's
        font. letter_spacing, in ems (as CSS's), is added between the characters of the font's
        text. Without hinting, the glyphs keep their outlines' heights instead of being fitted
        to the pixel grid, where neighbouring sizes can get the same height."""
        self.name = name
        self.size = size
        self.weight = weight
        self.letter_spacing = letter_spacing
        self.hinting = hinting

    @property
    def font(self) -> LoadedFont:
        """The loaded font at the current scale."""
        from .fontmanager import FontManager

        size = scaled(self.size)
        return FontManager.get().get_with_cache(
            self.name,
            size,
            self.weight,
            optical_size=self.size,
            letter_spacing=self.letter_spacing * size,
            hinting=self.hinting,
        )

    # FIXME: Remove alias?
    @property
    def _font(self) -> LoadedFont:
        return self.font

    def measure_text(self, text: str) -> tuple[int, int]:
        """The text's size in design units (rounded up)."""
        return units_from_pixel_size(self.font.measure(text), get_scale())
