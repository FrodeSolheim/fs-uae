"""The analogue clock's face (AnalogueFace): an ellipse filling the widget, a circle when the widget
is square, as the original's face fills its window; the hour marks, the minute marks, tapered hands
and a second hand, in the theme's colours (FSUAETheme's clock_*), antialiased; and the date, when it
is shown, centred below the face, in a row of its own (DATE_HEIGHT) at the widget's bottom."""

import math
from collections.abc import Callable
from datetime import datetime

from fsgui.drawingcontext import DrawingContext
from fsgui.font import Font
from fsgui.path import Path
from fsgui.widget import Widget

from fsuae.gui.theme import fsuae_theme

# The face's rim, in design units, and the space around the face, so that the rim's outer half
# is not cut off.
RIM_WIDTH = 2
MARGIN = 2

# Where the marks are, as fractions of the radius from the centre: the hour marks' inner and
# outer ends, and the minute marks' inner end.
HOUR_MARK_INNER = 0.84
MARK_OUTER = 0.94
MINUTE_MARK_INNER = 0.89

# The hands: their length and their width at the centre, as fractions of the radius (the width
# of the shorter radius), and how far they reach back past the centre.
HOUR_HAND = (0.52, 0.085)
MINUTE_HAND = (0.78, 0.065)
SECOND_HAND_LENGTH = 0.84
SECOND_HAND_TAIL = 0.16
HAND_TAIL = 0.1

# The date's row below the face: its height, the space in it above the date's text, and the font.
DATE_HEIGHT = 36
DATE_GAP = 12
DATE_FONT = Font("UI", 14, Font.BOLD)


class AnalogueFace(Widget):
    """The analogue clock's face, showing the time set with set_time, the second hand only with
    seconds (set_seconds), and the date below it when one is set (set_date; "" for none)."""

    def __init__(self, *, parent: Widget | None = None) -> None:
        super().__init__(parent=parent)
        self.time = datetime(2000, 1, 1)
        self.seconds = True
        self.date = ""

    def set_time(self, time: datetime) -> None:
        if time != self.time:
            self.time = time
            self.refresh()

    def set_seconds(self, seconds: bool) -> None:
        if seconds != self.seconds:
            self.seconds = seconds
            self.refresh()

    def set_date(self, date: str) -> None:
        if date != self.date:
            self.date = date
            self.refresh()

    def calculate_min_width(self) -> float:
        return 80

    def calculate_min_height(self, width: float) -> float:
        return 80 + (DATE_HEIGHT if self.date else 0)

    def describe_text(self) -> str:
        text = f"Analogue clock {self.time.hour:02d}:{self.time.minute:02d}"
        return f"{text}, {self.date}" if self.date else text

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        width, height = self.get_size()
        if self.date:
            height -= DATE_HEIGHT
            dc.set_font(DATE_FONT)
            dc.set_text_colour(theme.primary_text)
            dc.draw_text_centred(
                self.date,
                (0, height + DATE_GAP),
                (width, DATE_HEIGHT - DATE_GAP),
                horizontally=True,
                elide=True,
            )
        cx, cy = width / 2, height / 2
        rx = max(cx - MARGIN - RIM_WIDTH / 2, 1)
        ry = max(cy - MARGIN - RIM_WIDTH / 2, 1)

        dc.set_fill_colour(theme.clock_face)
        dc.fill_path(Path().ellipse(cx, cy, rx, ry))
        dc.stroke_path(Path().ellipse(cx, cy, rx, ry), RIM_WIDTH, colour=theme.clock_rim)

        def at(angle: float, fraction: float, across: float = 0) -> tuple[float, float]:
            """The point at fraction of the radius along the angle (clockwise from 12, in
            radians), and across it (to the right, as a fraction of the shorter radius), on the
            ellipse's scale."""
            x = math.sin(angle) * fraction + math.cos(angle) * across * min(rx, ry) / rx
            y = -math.cos(angle) * fraction + math.sin(angle) * across * min(rx, ry) / ry
            return cx + x * rx, cy + y * ry

        unit = min(rx, ry)
        for minute in range(60):
            angle = minute * math.tau / 60
            hour_mark = minute % 5 == 0
            inner = HOUR_MARK_INNER if hour_mark else MINUTE_MARK_INNER
            line = max(unit * (0.04 if hour_mark else 0.012), 1)
            mark = Path().move_to(*at(angle, inner)).line_to(*at(angle, MARK_OUTER))
            dc.stroke_path(mark, line, colour=theme.clock_marks)

        time = self.time
        minutes = time.minute + (time.second / 60 if self.seconds else 0)
        hours = time.hour % 12 + minutes / 60
        dc.set_fill_colour(theme.clock_hands)
        self._paint_hand(dc, at, hours * math.tau / 12, *HOUR_HAND)
        self._paint_hand(dc, at, minutes * math.tau / 60, *MINUTE_HAND)
        if self.seconds:
            angle = time.second * math.tau / 60
            hand = Path().move_to(*at(angle, -SECOND_HAND_TAIL))
            hand.line_to(*at(angle, SECOND_HAND_LENGTH))
            dc.stroke_path(hand, max(unit * 0.015, 1), colour=theme.clock_second_hand)
            dc.set_fill_colour(theme.clock_second_hand)
        dc.fill_path(Path().ellipse(cx, cy, unit * 0.05, unit * 0.05))

    @staticmethod
    def _paint_hand(
        dc: DrawingContext,
        at: Callable[..., tuple[float, float]],
        angle: float,
        length: float,
        width: float,
    ) -> None:
        """A hand: a tapered shape from a little behind the centre to its tip, filled."""
        half = width / 2
        hand = Path().move_to(*at(angle, -HAND_TAIL, -half * 0.7))
        hand.line_to(*at(angle, 0, -half))
        hand.line_to(*at(angle, length, -half * 0.25))
        hand.line_to(*at(angle, length + 0.02, 0))
        hand.line_to(*at(angle, length, half * 0.25))
        hand.line_to(*at(angle, 0, half))
        hand.line_to(*at(angle, -HAND_TAIL, half * 0.7))
        dc.fill_path(hand.close())
