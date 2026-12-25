"""The Settings window's switches: a two-way switch (TwoWaySwitch, "FS-UAE | Native") and a toggle
switch with its label (ToggleSwitch, "Logo"), and the small square buttons' look
(SMALL_BUTTON_STYLE, the startup size's reset). Each switch takes focus, shows fsgui's focus ring
(fsuae/gui/settingsbox.py) and works by keyboard: the arrow keys choose a two-way switch's option,
Space (or Return) toggles a switch, and Left and Right turn it off and on."""

from collections.abc import Sequence

from fsapp.api.surface.v1 import Keycode, KeyDown
from fsgui.font import UI_DESCRIPTION_FONT_SIZE, UI_FONT_SIZE, Font
from fsgui.signal import Signal
from fsgui.theme import DEFAULT_CONTROL_HEIGHT, FlatStyle
from fsgui.types import Position, Size, TColour
from fsuae.gui.settingsbox import (
    KeyboardFocus,
    dimmed,
    is_activation_key,
    paint_rounded_box,
)
from fsuae.gui.theme import fsuae_theme

# Every control's height: fsgui's default.
CONTROL_HEIGHT = DEFAULT_CONTROL_HEIGHT

# A two-way switch: its track's corners and padding, the gap between its options, an option's
# height, its text's padding at the sides and its corners, and the options' font.
# 4, a little rounder than the controls (CONTROL_RADIUS).
TRACK_RADIUS = 4
TRACK_PADDING = 2
OPTION_GAP = 2
OPTION_HEIGHT = CONTROL_HEIGHT - 2 * TRACK_PADDING
OPTION_PADDING = 14
# Concentric with the track's corners.
OPTION_RADIUS = TRACK_RADIUS - TRACK_PADDING
OPTION_FONT = Font("UI", UI_DESCRIPTION_FONT_SIZE, Font.SEMI_BOLD)
# The chosen option's shadow: its offset down and its opacity.
SHADOW_OFFSET = 1
SHADOW_ALPHA = 0x2A

# A toggle switch: its label's font, the gap to the switch, the switch's size, and its knob's
# diameter and inset.
TOGGLE_LABEL_FONT = Font("UI", UI_FONT_SIZE)
TOGGLE_LABEL_GAP = 8
TOGGLE_WIDTH = 34
TOGGLE_HEIGHT = 20
KNOB_SIZE = 16
KNOB_INSET = 2

# A small square button, as the app's other small buttons, at the controls' height; dimmed while
# disabled.
SMALL_BUTTON_STYLE = FlatStyle(height=CONTROL_HEIGHT, gradient=True, disabled_opacity=0.45)


def _shadow(theme_shadow: tuple[int, int, int]) -> TColour:
    return (*theme_shadow, SHADOW_ALPHA)


class TwoWaySwitch(KeyboardFocus):
    """A choice of two (or more) options side by side on a track, the chosen one raised: one Tab
    stop; a press on an option, the arrow keys (left and right, up and down) or Space choose.
    selected is emitted with the chosen option's index when the user chooses another."""

    def __init__(
        self, options: Sequence[str], index: int = 0, *, data: Sequence[object] | None = None
    ) -> None:
        """data is each option's data (item_data, find_index_by_data), as a choice's items have;
        by default the option's text."""
        super().__init__(font=OPTION_FONT)
        self.options = list(options)
        self.data: list[object] = list(data) if data is not None else list(options)
        assert len(self.data) == len(self.options)
        self.index = index
        self.selected = Signal[[int]]()
        self.enable_hover_state()

    def item_data(self, index: int) -> object:
        return self.data[index]

    def find_index_by_data(self, data: object) -> int | None:
        return self.data.index(data) if data in self.data else None

    def set_index(self, index: int) -> None:
        if index != self.index:
            self.index = index
            self.refresh()

    def _option_widths(self) -> list[float]:
        return [self.font.measure_text(text)[0] + 2 * OPTION_PADDING for text in self.options]

    def calculate_min_width(self) -> float:
        widths = self._option_widths()
        return sum(widths) + OPTION_GAP * (len(widths) - 1) + 2 * TRACK_PADDING

    def calculate_min_height(self, width: float) -> float:
        return CONTROL_HEIGHT

    def describe_text(self) -> str:
        return self.options[self.index]

    def focus_ring_rect(self) -> tuple[Position, Size, float]:
        return (0, 0), self.size, TRACK_RADIUS

    def _option_rects(self) -> list[tuple[float, float, float, float]]:
        x = float(TRACK_PADDING)
        rects = []
        for width in self._option_widths():
            rects.append((x, float(TRACK_PADDING), width, float(OPTION_HEIGHT)))
            x += width + OPTION_GAP
        return rects

    def _choose(self, index: int) -> None:
        index %= len(self.options)
        if index != self.index:
            self.set_index(index)
            self.selected.emit(index)

    def on_left_click(self) -> None:
        if not self.enabled:
            return
        x, _ = self.get_mouse_position()
        for index, (left, _, width, _) in enumerate(self._option_rects()):
            if x < left + width + OPTION_GAP / 2:
                self._choose(index)
                return
        self._choose(len(self.options) - 1)

    def on_key_press(self, event: KeyDown) -> bool:
        if not self.enabled:
            return False
        match event.keycode:
            case Keycode.LEFT | Keycode.UP:
                self._choose(max(self.index - 1, 0))
            case Keycode.RIGHT | Keycode.DOWN:
                self._choose(min(self.index + 1, len(self.options) - 1))
            case _ if is_activation_key(event):
                self._choose(self.index + 1)
            case _:
                return False
        self.set_keyboard_focus()
        return True

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        paint_rounded_box(dc, (0, 0, *self.size), TRACK_RADIUS, theme.switch_track)
        dc.set_font(self.font)
        for index, rect in enumerate(self._option_rects()):
            chosen = index == self.index
            if chosen:
                x, y, width, height = rect
                shadow = (x, y + SHADOW_OFFSET, width, height)
                paint_rounded_box(dc, shadow, OPTION_RADIUS, _shadow(theme.shadow))
                paint_rounded_box(dc, rect, OPTION_RADIUS, theme.switch_selected)
            colour = theme.primary_text if chosen else theme.switch_unselected_text
            dc.set_text_colour(colour if self.enabled else dimmed(colour, theme))
            dc.draw_text_centred(self.options[index], rect[:2], rect[2:], horizontally=True)


class ToggleSwitch(KeyboardFocus):
    """An on/off switch after its label ("Logo"), or alone with an empty label (a row's setting,
    named by name for the UI tree): a press on either, or Space, toggles it, and toggled is
    emitted with the new state. Disabled, it keeps its state and is drawn at DIMMED_OPACITY."""

    def __init__(self, label: str, checked: bool = False, *, name: str = "") -> None:
        super().__init__(font=TOGGLE_LABEL_FONT)
        self.label = label
        self.accessible_name = name or label
        self.checked = checked
        self.toggled = Signal[[bool]]()

    def set_checked(self, checked: bool) -> None:
        if checked != self.checked:
            self.checked = checked
            self.refresh()

    def calculate_min_width(self) -> float:
        if not self.label:
            return TOGGLE_WIDTH
        return self.font.measure_text(self.label)[0] + TOGGLE_LABEL_GAP + TOGGLE_WIDTH

    def calculate_min_height(self, width: float) -> float:
        return CONTROL_HEIGHT

    def describe_text(self) -> str:
        return self.accessible_name

    def describe_value(self) -> bool:
        return self.checked

    def _track(self) -> tuple[float, float, float, float]:
        """The switch's track (without its label)."""
        return (
            self.width - TOGGLE_WIDTH,
            (self.height - TOGGLE_HEIGHT) / 2,
            float(TOGGLE_WIDTH),
            float(TOGGLE_HEIGHT),
        )

    def focus_ring_rect(self) -> tuple[Position, Size, float]:
        x, y, width, height = self._track()
        return (x, y), (width, height), TOGGLE_HEIGHT / 2

    def _toggle(self) -> None:
        if not self.enabled:
            return
        self.checked = not self.checked
        self.refresh()
        self.toggled.emit(self.checked)

    def on_left_click(self) -> None:
        self._toggle()

    def _set(self, checked: bool) -> None:
        if checked != self.checked:
            self._toggle()

    def on_key_press(self, event: KeyDown) -> bool:
        """With focus: Space or Return toggles it, Left turns it off and Right on (the knob's
        way)."""
        match event.keycode:
            case Keycode.LEFT:
                self._set(False)
            case Keycode.RIGHT:
                self._set(True)
            case _ if is_activation_key(event):
                self._toggle()
            case _:
                return False
        self.set_keyboard_focus()
        return True

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)

        def shown(colour: TColour) -> TColour:
            return colour if self.enabled else dimmed(colour, theme)

        if self.label:
            label_width = self.width - TOGGLE_LABEL_GAP - TOGGLE_WIDTH
            dc.set_font(self.font)
            dc.set_text_colour(shown(theme.primary_text))
            dc.draw_text_centred(self.label, (0, 0), (label_width, self.height))
        track = self._track()
        radius = TOGGLE_HEIGHT / 2
        track_colour = theme.accent if self.checked else theme.toggle_off_track
        paint_rounded_box(dc, track, radius, shown(track_colour))
        knob_x = (
            track[0] + TOGGLE_WIDTH - KNOB_INSET - KNOB_SIZE
            if self.checked
            else track[0] + KNOB_INSET
        )
        knob_y = track[1] + KNOB_INSET
        knob_radius = KNOB_SIZE / 2
        shadow = (knob_x, knob_y + SHADOW_OFFSET, float(KNOB_SIZE), float(KNOB_SIZE))
        if self.enabled:
            paint_rounded_box(dc, shadow, knob_radius, _shadow(theme.shadow))
        knob = (knob_x, knob_y, float(KNOB_SIZE), float(KNOB_SIZE))
        paint_rounded_box(dc, knob, knob_radius, shown(theme.toggle_knob))
