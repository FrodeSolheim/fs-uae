"""The theme's choice as cards (ThemeCards): "Match system", "Light" and "Dark", each with a
miniature FS-UAE window in its colours (the system's split down the middle, light and dark) and a
radio indicator with its name. One radio group: a press on a card chooses it, and the chosen card
is the group's one Tab stop, where the arrow keys choose the card before or after it."""

from collections.abc import Sequence
from dataclasses import dataclass

from fsapp.api.surface.v1 import Keycode, KeyDown
from fsgui.drawingcontext import DrawingContext
from fsgui.font import Font
from fsgui.layout import HorizontalLayout
from fsgui.signal import Signal
from fsgui.theme import mixed
from fsgui.types import Position, Size, TColour
from fsgui.widget import Widget
from fsuae.gui.settingsbox import KeyboardFocus, is_activation_key, paint_rounded_box
from fsuae.gui.theme import FSUAEDarkTheme, FSUAETheme, fsuae_theme

# The cards' gap, and a card's size, corners and padding (12, and 14 at the bottom).
CARD_GAP = 12
CARD_WIDTH = 160
# 4, a little rounder than the controls (CONTROL_RADIUS).
CARD_RADIUS = 4
CARD_PADDING = 12
CARD_BOTTOM_PADDING = 14
# The chosen card's outline (the accent), and the others'.
CHOSEN_OUTLINE = 2
# The space between the preview and the label line.
CONTENT_GAP = 11
# The preview's height and corners, and its title bar's and dock's heights.
PREVIEW_HEIGHT = 52
PREVIEW_RADIUS = 3
PREVIEW_BAR = 9
# The dots on the preview's desktop: their spacing and size.
PREVIEW_DOT_SPACING = 4
PREVIEW_DOT_SIZE = 1
# The label line: the radio indicator's diameter, its ring (chosen: 2), its dot, the gap to the
# name, and the name's font.
RADIO_SIZE = 16
RADIO_RING = 1.5
RADIO_CHOSEN_RING = 2
RADIO_DOT = 8
NAME_GAP = 7
NAME_FONT = Font("UI", 14, Font.SEMI_BOLD)

CARD_HEIGHT = CARD_PADDING + PREVIEW_HEIGHT + CONTENT_GAP + RADIO_SIZE + CARD_BOTTOM_PADDING

_LIGHT = FSUAETheme()
_DARK = FSUAEDarkTheme()


@dataclass(frozen=True)
class ThemeOption:
    """A card: its setting value ("" for the system's), its name, and its preview's halves (one
    theme, or light and dark)."""

    value: str
    name: str
    previews: tuple[FSUAETheme, ...]


THEME_OPTIONS = (
    ThemeOption("", "Match system", (_LIGHT, _DARK)),
    ThemeOption("light", "Light", (_LIGHT,)),
    ThemeOption("dark", "Dark", (_DARK,)),
)


def _paint_preview(
    dc: DrawingContext,
    rect: tuple[float, float, float, float],
    themes: Sequence[FSUAETheme],
    outline: TColour,
) -> None:
    """A miniature FS-UAE window: a title bar with the logo and a line of text, the dotted desktop
    and the dock with three tiles, in rect's outline; each theme paints its share of the width,
    left to right."""
    x, y, width, height = rect
    paint_rounded_box(dc, rect, PREVIEW_RADIUS, outline)
    inner = (x + 1, y + 1, width - 2, height - 2)
    share = inner[2] / len(themes)
    for index, theme in enumerate(themes):
        left = inner[0] + share * index
        _paint_window(dc, inner, (left, left + share), theme)


def _paint_window(
    dc: DrawingContext,
    rect: tuple[float, float, float, float],
    span: tuple[float, float],
    theme: FSUAETheme,
) -> None:
    """The miniature window in rect, in the theme's colours, only where x is within span."""
    x, y, width, height = rect

    def fill(left: float, top: float, w: float, h: float, colour: TColour) -> None:
        right = min(left + w, span[1])
        left = max(left, span[0])
        if right > left:
            dc.set_fill_colour(colour)
            dc.draw_filled_rectangle((left, top), (right - left, h))

    fill(x, y, width, height, theme.client_background)
    dots = mixed(theme.client_background, (0, 0, 0, 0xFF), 0.12)
    desktop_top = y + PREVIEW_BAR
    desktop_bottom = y + height - PREVIEW_BAR
    dot_y = desktop_top + PREVIEW_DOT_SPACING / 2
    while dot_y < desktop_bottom - PREVIEW_DOT_SIZE:
        dot_x = x + PREVIEW_DOT_SPACING / 2
        while dot_x < x + width - PREVIEW_DOT_SIZE:
            fill(dot_x, dot_y, PREVIEW_DOT_SIZE, PREVIEW_DOT_SIZE, dots)
            dot_x += PREVIEW_DOT_SPACING
        dot_y += PREVIEW_DOT_SPACING
    # The title bar: the logo and a short line of text.
    fill(x, y, width, PREVIEW_BAR, theme.chrome_title_bar)
    fill(x + 3, y + 2, 5, 5, theme.accent)
    fill(x + 11, y + 4, 22, 1.5, mixed(theme.chrome_title_bar, theme.primary_text, 0.6))
    # The dock with three tiles.
    fill(x, desktop_bottom, width, PREVIEW_BAR, theme.dock_background)
    colours = theme.category_colours
    tiles = (colours["floppies"], colours["hd"], colours["cpu"])
    tile_x = x + width / 2 - (3 * 5 + 2 * 3) / 2
    for colour in tiles:
        fill(tile_x, desktop_bottom + 2, 5, 5, colour)
        tile_x += 8


class ThemeCard(KeyboardFocus):
    """A theme's card: its preview, and its radio indicator and name; the chosen card in the
    accent's outline, a card under the pointer in option_card_hover_outline."""

    def __init__(self, option: ThemeOption, cards: "ThemeCards") -> None:
        super().__init__(font=NAME_FONT)
        self.option = option
        self.cards = cards
        self.chosen = False
        self.enable_hover_state()

    def accepts_focus(self) -> bool:
        return self.chosen

    def calculate_min_width(self) -> float:
        return CARD_WIDTH

    def focus_ring_rect(self) -> tuple[Position, Size, float]:
        return (0, 0), self.size, CARD_RADIUS

    def calculate_min_height(self, width: float) -> float:
        return CARD_HEIGHT

    def describe_text(self) -> str:
        return self.option.name

    def describe_value(self) -> bool:
        return self.chosen

    def on_left_click(self) -> None:
        self.cards.choose(self.option.value)

    def on_key_press(self, event: KeyDown) -> bool:
        match event.keycode:
            case Keycode.LEFT | Keycode.UP:
                self.cards.step(self, -1)
            case Keycode.RIGHT | Keycode.DOWN:
                self.cards.step(self, 1)
            case _ if is_activation_key(event):
                self.cards.choose(self.option.value)
            case _:
                return False
        return True

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        rect = (0.0, 0.0, *self.size)
        if self.chosen:
            outline = theme.accent_foreground
        elif self.is_mouse_hovering():
            outline = theme.option_card_hover_outline
        else:
            outline = theme.option_card_outline
        width = CHOSEN_OUTLINE if self.chosen else 1
        paint_rounded_box(dc, rect, CARD_RADIUS, theme.option_card_background, outline, width)
        preview = (
            float(CARD_PADDING),
            float(CARD_PADDING),
            self.width - 2 * CARD_PADDING,
            float(PREVIEW_HEIGHT),
        )
        _paint_preview(dc, preview, self.option.previews, theme.option_preview_outline)
        line_y = CARD_PADDING + PREVIEW_HEIGHT + CONTENT_GAP
        self._paint_radio(dc, theme, CARD_PADDING, line_y)
        dc.set_font(self.font)
        dc.set_text_colour(theme.primary_text)
        name_x = CARD_PADDING + RADIO_SIZE + NAME_GAP
        dc.draw_text_centred(self.option.name, (name_x, line_y), (self.width - name_x, RADIO_SIZE))

    def _paint_radio(self, dc: DrawingContext, theme: FSUAETheme, x: float, y: float) -> None:
        radius = RADIO_SIZE / 2
        circle = (x, y, float(RADIO_SIZE), float(RADIO_SIZE))
        if self.chosen:
            paint_rounded_box(
                dc,
                circle,
                radius,
                theme.radio_background,
                theme.accent_foreground,
                RADIO_CHOSEN_RING,
            )
            dot = (x + radius - RADIO_DOT / 2, y + radius - RADIO_DOT / 2)
            paint_rounded_box(
                dc,
                (*dot, float(RADIO_DOT), float(RADIO_DOT)),
                RADIO_DOT / 2,
                theme.accent_foreground,
            )
        else:
            paint_rounded_box(
                dc, circle, radius, theme.radio_background, theme.radio_outline, RADIO_RING
            )


class ThemeCards(Widget):
    """The cards side by side, CARD_GAP apart, the one with value chosen. chosen is emitted with a
    card's value when the user chooses it (a press, the arrow keys, Space)."""

    def __init__(self, value: str = "") -> None:
        super().__init__()
        self.chosen = Signal[[str]]()
        HorizontalLayout(gap=CARD_GAP)
        self.cards = [ThemeCard(option, self) for option in THEME_OPTIONS]
        self.set_value(value)

    @property
    def value(self) -> str:
        return next(card.option.value for card in self.cards if card.chosen)

    def set_value(self, value: str) -> None:
        """Shows the card with value chosen (System's for a value that is none of them)."""
        if value not in [option.value for option in THEME_OPTIONS]:
            value = ""
        for card in self.cards:
            chosen = card.option.value == value
            if chosen != card.chosen:
                card.chosen = chosen
                card.refresh()

    def choose(self, value: str) -> None:
        if value != self.value:
            self.set_value(value)
            self.chosen.emit(value)

    def step(self, card: ThemeCard, step: int) -> None:
        """Chooses the card step from card (no further than the first or the last), with the focus
        from the keyboard."""
        index = min(max(self.cards.index(card) + step, 0), len(self.cards) - 1)
        target = self.cards[index]
        self.choose(target.option.value)
        target.set_keyboard_focus()
