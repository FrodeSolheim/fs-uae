"""The Settings window's boxes: a group's settings in a box (SettingsBox) under its heading
(fsuae/gui/groupheading.py), one row each (SettingRow): the setting's label, with a tag after it
("Next start") and its description under it, at the left, and its controls at the right. And the
keyboard focus ring that the controls in them show (KeyboardFocus)."""

from typing import TYPE_CHECKING

from fsapp.api.surface.v1 import DeviceKind, Keycode, KeyDown, Navigation, NavigationEvent
from fsgui.drawingcontext import DrawingContext
from fsgui.font import UI_FONT_SIZE, Font
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.path import Path
from fsgui.theme import Theme, mixed
from fsgui.types import Size, TColour
from fsgui.widget import Widget
from fsuae.gui.description import Description, PathDescription
from fsuae.gui.theme import fsuae_theme, primary_text, secondary_text

# The box's outline and corners.
# 4, a little rounder than the controls (CONTROL_RADIUS).
BOX_RADIUS = 4
# A row's padding (top and bottom, left and right), the space between its label and its controls,
# between its label and its description, and after the label to its tag.
ROW_PADDING = (12, 16)
ROW_GAP = 16
DESCRIPTION_GAP = 2
TAG_GAP = 8
# A row's label.
ROW_LABEL_FONT = Font("UI", UI_FONT_SIZE, Font.SEMI_BOLD)

# A tag: its height, its text's padding at the sides, its corners and its font.
TAG_HEIGHT = 18
TAG_PADDING = 7
TAG_RADIUS = 9
TAG_FONT = Font("UI", 11, Font.BOLD)

# A dimmed row (a setting that does not apply now) is drawn at this opacity.
DIMMED_OPACITY = 0.5


def dimmed(colour: TColour, theme: Theme) -> TColour:
    """The colour at DIMMED_OPACITY over the box's background."""
    return mixed(fsuae_theme(theme).card_background, colour, DIMMED_OPACITY)


def dimmed_primary_text(theme: Theme) -> TColour:
    return dimmed(primary_text(theme), theme)


def dimmed_secondary_text(theme: Theme) -> TColour:
    return dimmed(secondary_text(theme), theme)


def paint_rounded_box(
    dc: DrawingContext,
    rect: tuple[float, float, float, float],
    radius: float,
    fill: TColour,
    outline: TColour | None = None,
    outline_width: float = 1,
) -> None:
    """A box with rounded corners (radius in design units) at rect (design units), filled, in an
    outline (lines of outline_width, at whole pixels) inside it."""
    x, y, width, height = dc.rect_to_view_pixels(rect[:2], rect[2:])
    pixels = dc.pixel_view
    scaled_radius = radius * dc.scale
    if outline is not None:
        line = dc.design_line_to_pixels(outline_width)
        pixels.set_fill_colour(outline)
        pixels.fill_path(Path().rounded_rectangle(x, y, width, height, (scaled_radius,) * 4))
        x, y, width, height = x + line, y + line, width - 2 * line, height - 2 * line
        scaled_radius = max(scaled_radius - line, 0)
    pixels.set_fill_colour(fill)
    pixels.fill_path(Path().rounded_rectangle(x, y, width, height, (scaled_radius,) * 4))


# The mixin's base: Widget to the type checker, nothing at run time, so that it goes before any
# widget class (fsgui wraps every Widget subclass's __init__, which a mixin deriving from Widget
# would bring in front of the widget's own).
if TYPE_CHECKING:
    _FocusBase = Widget
else:
    _FocusBase = object


class KeyboardFocusMixin(_FocusBase):
    """A control that takes focus (a press or Tab gives it); its window draws the focus ring
    around it (focus_ring_rect) while the window shows keyboard focus (fsgui's
    Window.keyboard_focus_shown: from Tab or the arrow keys, until a pointer press). It takes the
    arrow keys' navigation, which follows their KeyDown, so that the window does not act on it as
    well."""

    def accepts_focus(self) -> bool:
        return self.enabled

    def set_keyboard_focus(self) -> None:
        """Gives the control focus from the keyboard: with its ring."""
        self.grab_focus()
        self.get_window().set_keyboard_focus_shown(True)

    def on_navigate(self, event: NavigationEvent) -> bool:
        return event.device.kind == DeviceKind.KEYBOARD and event.value in (
            Navigation.UP,
            Navigation.DOWN,
            Navigation.LEFT,
            Navigation.RIGHT,
            Navigation.ACCEPT,
        )


class KeyboardFocus(KeyboardFocusMixin, Widget):
    """A widget with KeyboardFocusMixin."""


def is_activation_key(event: KeyDown) -> bool:
    return event.keycode in (Keycode.SPACE, Keycode.RETURN, Keycode.KP_ENTER)


class Tag(Widget):
    """A tag after a setting's label, in capitals' weight but as written ("Next start"): the
    accent's text on its tint, in a pill."""

    def __init__(self, text: str) -> None:
        super().__init__(font=TAG_FONT)
        self.text = text

    def calculate_min_width(self) -> float:
        return self.font.measure_text(self.text)[0] + 2 * TAG_PADDING

    def calculate_min_height(self, width: float) -> float:
        return TAG_HEIGHT

    def describe_text(self) -> str:
        return self.text

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        paint_rounded_box(dc, (0, 0, *self.size), TAG_RADIUS, theme.tag_background)
        dc.set_font(self.font)
        dc.set_text_colour(theme.accent_foreground)
        dc.draw_text_centred(self.text, (0, 0), self.size, horizontally=True)


class SettingRow(Widget):
    """A setting in a box: its label (with a tag after it, if any) and its description under it at
    the left, taking the width the controls leave, and its controls (made in `with row.controls`)
    at the right, both centred in the row's height; a divider above it unless it is the box's
    first. A dimmed row (set_dimmed) draws its label and description at DIMMED_OPACITY; its
    controls dim themselves. With path, the description is a path (PathDescription): on one line,
    its start elided."""

    def __init__(
        self, label: str, description: str = "", *, tag: str = "", path: bool = False
    ) -> None:
        super().__init__()
        self.first = False
        self.dimmed = False
        self.left = Widget()
        with self.left:
            VerticalLayout(gap=DESCRIPTION_GAP)
            with Widget().fill(), HorizontalLayout(gap=TAG_GAP):
                self.label = Label(label, font=ROW_LABEL_FONT, text_color=primary_text)
                self.tag = Tag(tag) if tag else None
            self.description = (PathDescription if path else Description)(description).fill()
            self.description.set_hidden(not description)
        self.controls = Widget()
        with self.controls:
            HorizontalLayout(gap=8)

    def set_description(self, text: str) -> None:
        self.description.set_text(text)
        self.description.set_hidden(not text)

    def set_dimmed(self, dimmed: bool) -> None:
        self.dimmed = dimmed
        self.label.set_text_color(dimmed_primary_text if dimmed else primary_text)
        self.description.set_text_color(dimmed_secondary_text if dimmed else secondary_text)

    def _left_width(self, width: float) -> float:
        return max(width - 2 * ROW_PADDING[1] - self.controls.calculate_min_width() - ROW_GAP, 0)

    def calculate_min_width(self) -> float:
        return (
            2 * ROW_PADDING[1]
            + self.left.calculate_min_width()
            + ROW_GAP
            + self.controls.calculate_min_width()
        )

    def calculate_min_height(self, width: float) -> float:
        left = self.left.calculate_min_height(self._left_width(width))
        controls = self.controls.calculate_min_height(self.controls.calculate_min_width())
        return 2 * ROW_PADDING[0] + max(left, controls)

    def layout_children(self) -> None:
        width, height = self.size
        inner = height - 2 * ROW_PADDING[0]
        left_width = self._left_width(width)
        left_height = self.left.calculate_min_height(left_width)
        self.left.move((ROW_PADDING[1], ROW_PADDING[0] + (inner - left_height) / 2))
        self.left.set_size_internal((left_width, left_height))
        self.left.layout_children()
        controls_size: Size = (
            self.controls.calculate_min_width(),
            self.controls.calculate_min_height(self.controls.calculate_min_width()),
        )
        self.controls.move(
            (
                width - ROW_PADDING[1] - controls_size[0],
                ROW_PADDING[0] + (inner - controls_size[1]) / 2,
            )
        )
        self.controls.set_size_internal(controls_size)
        self.controls.layout_children()

    def on_paint(self) -> None:
        if self.first:
            return
        dc = self.create_dc()
        dc.set_fill_colour(fsuae_theme(self.theme).settings_row_divider)
        dc.draw_filled_rectangle((0, 0), (self.width, 1))


class SettingsBox(Widget):
    """A box of settings: card_background in settings_box_outline with rounded corners, its rows
    (SettingRow, made in `with box`) one under the other, or, with padding, other content inside
    that padding (top, right, bottom, left)."""

    def __init__(
        self,
        *,
        padding: tuple[float, float, float, float] = (0, 0, 0, 0),
        gap: float = 0,
    ) -> None:
        super().__init__()
        self._box_padding = padding
        VerticalLayout(gap=gap)

    def _rows(self) -> list[SettingRow]:
        return [child for child in self._children if isinstance(child, SettingRow)]

    def calculate_min_width(self) -> float:
        top, right, bottom, left = self._box_padding
        return left + right + super().calculate_min_width()

    def calculate_min_height(self, width: float) -> float:
        top, right, bottom, left = self._box_padding
        return top + bottom + super().calculate_min_height(width - left - right)

    def layout_children(self) -> None:
        rows = self._rows()
        for index, row in enumerate(rows):
            row.first = index == 0
        assert self.layout is not None
        top, right, bottom, left = self._box_padding
        self.layout.x = left
        self.layout.y = top
        self.layout.width = self.width - left - right
        self.layout.height = self.height - top - bottom
        self.layout.layout_children()

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        paint_rounded_box(
            dc, (0, 0, *self.size), BOX_RADIUS, theme.card_background, theme.settings_box_outline
        )
