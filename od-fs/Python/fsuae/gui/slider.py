"""The Settings window's slider (Slider): a value from a range in steps, on a thin track with a
round thumb, the track filled in the accent up to the thumb; and the value it shows beside it
(SliderValue), right-aligned in a fixed width, in the fixed-width font of the title bar's version
so that its figures stay put while the value changes. The slider takes focus, shows fsgui's focus
ring around its thumb (fsuae/gui/settingsbox.py) and works by keyboard: the arrow keys move it a
step, Page Up and Page Down a page, Home and End to its ends."""

from fsapp.api.surface.v1 import Keycode, KeyDown
from fsgui.font import Font
from fsgui.signal import Signal
from fsgui.types import Position, Size, TColour
from fsgui.widget import Widget
from fsuae.gui.settingsbox import KeyboardFocus, dimmed, paint_rounded_box
from fsuae.gui.switches import CONTROL_HEIGHT
from fsuae.gui.theme import fsuae_theme

# The slider's width, its track's height and corners, and its thumb's diameter.
SLIDER_WIDTH = 130
TRACK_HEIGHT = 4
TRACK_RADIUS = 2
THUMB_SIZE = 16

# The value beside a slider: its width (the text right-aligned in it) and its font, the title
# bar's version's (app/mainwindowtitlebar.py), whose figures are all as wide.
VALUE_WIDTH = 46
VALUE_FONT = Font("JetBrainsMono/JetBrainsMono", 13)


class Slider(KeyboardFocus):
    """A value from minimum to maximum in steps of step (whole numbers), chosen by dragging the
    thumb (a press on the track moves it there), or with the keys: the arrow keys a step, Page
    Up and Page Down page, Home and End to the ends. changed is emitted with each new value the
    user chooses, while dragging too. A value set from outside (set_value) that is not on a step
    or not in the range is kept as it is, its thumb at the nearest end; the keys move it to the
    next step. Disabled, it keeps its value and is drawn at DIMMED_OPACITY."""

    def __init__(
        self, minimum: int, maximum: int, step: int, page: int, value: int = 0, *, name: str = ""
    ) -> None:
        """name names it for the UI tree (its row's label)."""
        super().__init__()
        assert minimum < maximum and step > 0 and page >= step
        self.minimum = minimum
        self.maximum = maximum
        self.step = step
        self.page = page
        self.value = value
        self.accessible_name = name
        self.changed = Signal[[int]]()
        self._dragging = False

    def set_value(self, value: int) -> None:
        if value != self.value:
            self.value = value
            self.refresh()

    def calculate_min_width(self) -> float:
        return SLIDER_WIDTH

    def calculate_min_height(self, width: float) -> float:
        return CONTROL_HEIGHT

    def describe_text(self) -> str:
        return self.accessible_name

    def describe_value(self) -> int:
        return self.value

    def _fraction(self) -> float:
        fraction = (self.value - self.minimum) / (self.maximum - self.minimum)
        return min(max(fraction, 0.0), 1.0)

    def _thumb_centre(self) -> Position:
        travel = self.width - THUMB_SIZE
        return THUMB_SIZE / 2 + travel * self._fraction(), self.height / 2

    def focus_ring_rect(self) -> tuple[Position, Size, float]:
        x, y = self._thumb_centre()
        radius = THUMB_SIZE / 2
        return (x - radius, y - radius), (float(THUMB_SIZE), float(THUMB_SIZE)), radius

    def _snapped(self, value: float) -> int:
        """The step nearest value, in the range."""
        steps = round((value - self.minimum) / self.step)
        return min(max(self.minimum + steps * self.step, self.minimum), self.maximum)

    def _choose(self, value: int) -> None:
        if value != self.value:
            self.set_value(value)
            self.changed.emit(value)

    def _value_at_pointer(self) -> int:
        x, _ = self.get_mouse_position()
        travel = max(self.width - THUMB_SIZE, 1)
        fraction = (x - THUMB_SIZE / 2) / travel
        return self._snapped(self.minimum + fraction * (self.maximum - self.minimum))

    def on_left_press(self) -> None:
        super().on_left_press()
        if not self.enabled:
            return
        self._dragging = True
        self._choose(self._value_at_pointer())

    def on_mouse_motion(self) -> None:
        if self._dragging and self.enabled:
            self._choose(self._value_at_pointer())

    def on_left_release(self) -> None:
        super().on_left_release()
        self._dragging = False

    def _moved(self, by: int) -> int:
        """The value moved by a whole number of steps (by, a multiple of step): from a value that
        is not on a step, the first move goes to the next step that way."""
        offset = self.value - self.minimum
        if by > 0:
            base = self.minimum + (offset // self.step) * self.step
            target = base + by
        else:
            base = self.minimum - ((-offset) // self.step) * self.step
            target = base + by
        return min(max(target, self.minimum), self.maximum)

    def on_key_press(self, event: KeyDown) -> bool:
        if not self.enabled:
            return False
        match event.keycode:
            case Keycode.LEFT | Keycode.DOWN:
                self._choose(self._moved(-self.step))
            case Keycode.RIGHT | Keycode.UP:
                self._choose(self._moved(self.step))
            case Keycode.PAGEDOWN:
                self._choose(self._moved(-self.page))
            case Keycode.PAGEUP:
                self._choose(self._moved(self.page))
            case Keycode.HOME:
                self._choose(self.minimum)
            case Keycode.END:
                self._choose(self.maximum)
            case _:
                return False
        self.set_keyboard_focus()
        return True

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)

        def shown(colour: TColour) -> TColour:
            return colour if self.enabled else dimmed(colour, theme)

        x, y = self._thumb_centre()
        track_y = y - TRACK_HEIGHT / 2
        paint_rounded_box(
            dc, (0, track_y, self.width, TRACK_HEIGHT), TRACK_RADIUS, shown(theme.slider_track)
        )
        paint_rounded_box(dc, (0, track_y, x, TRACK_HEIGHT), TRACK_RADIUS, shown(theme.accent))
        radius = THUMB_SIZE / 2
        thumb = (x - radius, y - radius, float(THUMB_SIZE), float(THUMB_SIZE))
        paint_rounded_box(dc, thumb, radius, shown(theme.accent))


class SliderValue(Widget):
    """A slider's value as text ("4.0 s"), right-aligned in VALUE_WIDTH, in VALUE_FONT; dimmed
    (set_dimmed) with its row."""

    def __init__(self, text: str = "") -> None:
        super().__init__(font=VALUE_FONT)
        self.text = text
        self.dimmed = False

    def set_text(self, text: str) -> None:
        if text != self.text:
            self.text = text
            self.refresh()

    def set_dimmed(self, dimmed: bool) -> None:
        if dimmed != self.dimmed:
            self.dimmed = dimmed
            self.refresh()

    def calculate_min_width(self) -> float:
        return VALUE_WIDTH

    def calculate_min_height(self, width: float) -> float:
        return CONTROL_HEIGHT

    def describe_text(self) -> str:
        return self.text

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        colour = theme.primary_text
        dc.set_font(self.font)
        dc.set_text_colour(dimmed(colour, theme) if self.dimmed else colour)
        text_width = self.font.measure_text(self.text)[0]
        dc.draw_text_centred(self.text, (self.width - text_width, 0), (text_width, self.height))
