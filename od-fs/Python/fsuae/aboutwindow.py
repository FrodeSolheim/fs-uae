import logging
import os
from typing import Self

from fsapp import fsapp
from fsapp.api.surface.v1 import Keycode, KeyDown
from fsgui.font import Font, FontWeight
from fsgui.image import Image
from fsgui.label import Label
from fsgui.layout import VerticalLayout
from fsgui.scale import get_scale, size_to_pixels
from fsgui.types import TColour
from fsgui.widget import Widget

import fsuae
from fsuae.gui.brandedstyle import BrandedStyle
from fsuae.gui.workspacewindow import WorkspaceWindow

logger = logging.getLogger(__name__)

# The About window's branded look, the same in the light and the dark appearance.
ABOUT_STYLE = BrandedStyle(
    gradient=(
        (0.0, (0x2A, 0x0C, 0x30, 0xFF)),
        (0.45, (0x4A, 0x18, 0x52, 0xFF)),
        (1.0, (0x7A, 0x3A, 0x7E, 0xFF)),
    ),
    outline=(0x2A, 0x0C, 0x30, 0xFF),
)

# The window's width with its outline, and the body's padding (top, right, bottom, left) and the
# gap between its parts, in design units.
WINDOW_WIDTH = 598
PADDING = (20, 32, 32, 32)
GAP = 16

WHITE: TColour = (0xFF, 0xFF, 0xFF, 0xFF)
QUIET_TEXT: TColour = (0xE7, 0xC9, 0xEA, 0xFF)
LICENCE_TEXT: TColour = (0xFF, 0xFF, 0xFF, 0xDB)
DIVIDER: TColour = (0xFF, 0xFF, 0xFF, 0x29)

# The lockup: the app icon, and beside it the name above "Amiga emulator", in a text block as high
# as the icon and top-aligned with it. The name's baseline is NAME_BASELINE below the block's top;
# the tagline's is on the bottom edge of the icon's body, which is 104 of the icon's 128 units,
# centred (od-fs/icon, the Linux grid).
ICON_PATH = ("Icons", "FS-UAE", "Scalable.svg")
ICON_SIZE = 92
ICON_BODY_BOTTOM = 116 / 128
ICON_GAP = 20
LOCKUP_PADDING = (8, 4)
NAME_BASELINE = 59.33
TAGLINE_INDENT = 1
# The icon's drop shadow: offset down, a Gaussian blur of SHADOW_BLUR (its standard deviation is
# half of it, as CSS's), black at SHADOW_ALPHA.
SHADOW_OFFSET = 6
SHADOW_BLUR = 14
SHADOW_ALPHA = 0.40

# Orbitron (SIL OFL 1.1, Reserved Font Name "Orbitron"), in Resources/Fonts/Orbitron as released.
NAME_FONT = Font("Orbitron/Orbitron", 37, FontWeight.BLACK, letter_spacing=2 / 37)
# If Orbitron cannot be loaded.
NAME_FALLBACK_FONT = Font("UI", 37, FontWeight.BLACK, letter_spacing=2 / 37)
TAGLINE_FONT = Font("UI", 15, FontWeight.MEDIUM, letter_spacing=1 / 15)
VERSION_FONT = Font("JetBrainsMono/JetBrainsMono", 13, FontWeight.BOLD)
TEXT_FONT = Font("UI", 13)
LICENCE_LINE_HEIGHT = 18


class AboutWindow(WorkspaceWindow):
    """FS-UAE's version, who made the build, the copyright and the licence, in FS-UAE's branded
    look. Esc closes it, as the close gadget does."""

    branded_style = ABOUT_STYLE
    has_zoom_gadget = False
    _instance = None

    @classmethod
    def instance(cls) -> Self:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def set_instance(cls, instance: Self | None) -> None:
        cls._instance = instance

    def __init__(self) -> None:
        super().__init__("About")
        self.padding = PADDING

        with VerticalLayout(gap=GAP):
            _Lockup()
            with VerticalLayout(gap=4):
                _CentredLabel(fsuae.version, VERSION_FONT, WHITE)
                _CentredLabel(fsuae.origin, TEXT_FONT, QUIET_TEXT)
                _CentredLabel(
                    f"Copyright © 2011–{fsuae.copyright_year} Frode Solheim and contributors.",
                    TEXT_FONT,
                    QUIET_TEXT,
                )
            _Divider()
            with VerticalLayout(gap=16):
                for paragraph in fsuae.about_full.split("\n\n"):
                    Label(
                        paragraph,
                        font=TEXT_FONT,
                        wrap=True,
                        text_color=LICENCE_TEXT,
                        line_height=LICENCE_LINE_HEIGHT,
                    )

        # The width includes the outline.
        outline = self.get_window_size()[0] - self.get_width()
        self.resize_to_fit_content(WINDOW_WIDTH - outline)
        self.centre_in_workspace()

    def on_close(self) -> None:
        AboutWindow.set_instance(None)

    def on_key_down(self, event: KeyDown) -> None:
        if event.keycode == Keycode.ESCAPE and not event.repeat:
            self.close()


class _CentredLabel(Label):
    """A line of text centred across the width it is laid out to."""

    def __init__(self, text: str, font: Font, colour: TColour) -> None:
        super().__init__(text, font=font, text_color=colour)
        self.fill()

    def on_paint(self) -> None:
        dc = self.create_dc()
        dc.set_text_colour(self.get_text_colour())
        dc.draw_text_centred(self.get_text(), (0, 0), self.size, horizontally=True)


class _Divider(Widget):
    """A line across the body, with a margin above and below it."""

    MARGIN = 4

    def __init__(self) -> None:
        super().__init__()
        self.fill()

    def calculate_min_width(self) -> float:
        return 0

    def calculate_min_height(self, width: float) -> float:
        return 2 * self.MARGIN + 1

    def on_paint(self) -> None:
        dc = self.create_dc()
        dc.set_fill_colour(DIVIDER)
        dc.draw_blended_rectangle((0, self.MARGIN), (self.width, 1))


class _Lockup(Widget):
    """The app icon with its drop shadow, and the name and "Amiga emulator" beside it, centred
    together across the width."""

    def __init__(self) -> None:
        super().__init__()
        self.fill()
        self._icon_path = os.path.join(fsapp.resources_dir, *ICON_PATH)
        self._icons: dict[tuple[int, int], Image] = {}
        self._name_font = _name_font()

    def _text_width(self) -> float:
        name_width, _ = self._name_font.measure_text("FS-UAE")
        tagline_width, _ = TAGLINE_FONT.measure_text("Amiga emulator")
        return max(name_width, TAGLINE_INDENT + tagline_width)

    def calculate_min_width(self) -> float:
        return ICON_SIZE + ICON_GAP + self._text_width()

    def calculate_min_height(self, width: float) -> float:
        return LOCKUP_PADDING[0] + ICON_SIZE + LOCKUP_PADDING[1]

    def on_paint(self) -> None:
        dc = self.create_dc()
        x = (self.width - self.calculate_min_width()) / 2
        y = LOCKUP_PADDING[0]

        shadow = _icon_shadow(self._icon_path)
        margin = _shadow_margin()
        dc.draw_image_scaled(shadow, (x - margin, y + SHADOW_OFFSET - margin))

        # Whole pixels: the icon is rendered at its size in pixels, at a pixel position.
        pixels = size_to_pixels((ICON_SIZE, ICON_SIZE), get_scale())
        icon = self._icons.get(pixels)
        if icon is None:
            icon = Image.from_svg(self._icon_path, pixels)
            self._icons[pixels] = icon
        dc.draw_image(icon, (x, y))

        # The text by its baselines, in the pixel view: the tagline's on the pixel row where the
        # icon's body ends.
        view = dc.pixel_view
        icon_x, icon_y, _, icon_height = dc.rect_to_view_pixels((x, y), (ICON_SIZE, ICON_SIZE))
        text_x = dc.rect_to_view_pixels((x + ICON_SIZE + ICON_GAP, 0), (0, 0))[0]
        name_baseline = dc.rect_to_view_pixels((0, y + NAME_BASELINE), (0, 0))[1]
        tagline_baseline = icon_y + round(icon_height * ICON_BODY_BOTTOM)
        tagline_x = dc.rect_to_view_pixels((x + ICON_SIZE + ICON_GAP + TAGLINE_INDENT, 0), (0, 0))[
            0
        ]
        for font, colour, text, left, baseline in (
            (self._name_font, WHITE, "FS-UAE", text_x, name_baseline),
            (TAGLINE_FONT, QUIET_TEXT, "Amiga emulator", tagline_x, tagline_baseline),
        ):
            view.set_font(font)
            view.set_text_colour(colour)
            _, ascent = font.font.vertical_metrics()
            view.draw_text(text, (left, baseline - ascent))


def _name_font() -> Font:
    """Orbitron for the name, or Inter if it cannot be loaded (logged)."""
    try:
        _ = NAME_FONT.font
    except OSError as e:
        logger.warning("Could not load Orbitron (%s): the About window uses Inter", e)
        return NAME_FALLBACK_FONT
    return NAME_FONT


def _shadow_margin() -> int:
    """How far the icon's shadow reaches beyond it (three standard deviations), in design units."""
    return round(3 * SHADOW_BLUR / 2)


# The icon's shadow, at one pixel per design unit (drawn scaled: the blur hides the scaling).
_shadows: dict[str, Image] = {}


def _icon_shadow(icon_path: str) -> Image:
    """The icon's shadow: its alpha blurred, in black at SHADOW_ALPHA, with the margin around it."""
    shadow = _shadows.get(icon_path)
    if shadow is not None:
        return shadow
    margin = _shadow_margin()
    size = ICON_SIZE + 2 * margin
    icon = Image.from_svg(icon_path, (ICON_SIZE, ICON_SIZE)).pixels()
    alpha = [0.0] * (size * size)
    for row in range(ICON_SIZE):
        start = (row + margin) * size + margin
        alpha[start : start + ICON_SIZE] = icon[
            row * ICON_SIZE * 4 + 3 : (row + 1) * ICON_SIZE * 4 : 4
        ]
    for box in _gaussian_boxes(SHADOW_BLUR / 2):
        alpha = _box_blur(alpha, size, size, box)
        alpha = _transposed(_box_blur(_transposed(alpha, size, size), size, size, box), size, size)
    pixels = bytearray(size * size * 4)
    pixels[3::4] = bytes(min(round(value * SHADOW_ALPHA), 255) for value in alpha)
    shadow = Image.from_pixels((size, size), pixels)
    _shadows[icon_path] = shadow
    return shadow


def _gaussian_boxes(sigma: float, count: int = 3) -> list[int]:
    """The radii of count box blurs that together come close to a Gaussian blur of sigma."""
    ideal = (12 * sigma * sigma / count + 1) ** 0.5
    lower = int(ideal)
    if lower % 2 == 0:
        lower -= 1
    upper = lower + 2
    lower_count = round(
        (12 * sigma * sigma - count * lower * lower - 4 * count * lower - 3 * count)
        / (-4 * lower - 4)
    )
    return [(lower if i < lower_count else upper) // 2 for i in range(count)]


def _box_blur(values: list[float], width: int, height: int, radius: int) -> list[float]:
    """Each row blurred with a box of radius (a running sum), outside the rows counting as 0."""
    result = [0.0] * len(values)
    span = 2 * radius + 1
    for row in range(height):
        start = row * width
        line = values[start : start + width]
        total = sum(line[:radius])
        for x in range(width):
            if x + radius < width:
                total += line[x + radius]
            if x - radius - 1 >= 0:
                total -= line[x - radius - 1]
            result[start + x] = total / span
    return result


def _transposed(values: list[float], width: int, height: int) -> list[float]:
    return [values[y * width + x] for x in range(width) for y in range(height)]
