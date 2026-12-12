import time
from collections.abc import Callable
from typing import Self

from .easing import ease_in_out_cubic
from .types import Size
from .widget import Widget

# While indeterminate: the moving part's width (a fraction of the track), and the time it takes to
# sweep across the track and back.
PART_WIDTH = 0.3
PERIOD_SECONDS = 2.0


class ProgressBar(Widget):
    """How far something has come: a value from 0 to 1, or None for indeterminate, shown as a part
    sweeping across the track and back, in UI frames requested only while the bar is shown. clock
    gives the motion's time in seconds."""

    def __init__(
        self,
        value: float | None = 0.0,
        *,
        parent: Widget | None = None,
        size: Size | None = None,
        name: str | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(parent=parent, size=size, name=name)
        self._clock = clock
        # When the motion started (when the bar became indeterminate).
        self._motion_start = 0.0
        self._value: float | None = None
        self.set_value(value)

    @property
    def value(self) -> float | None:
        return self._value

    def set_value(self, value: float | None) -> Self:
        """Sets the value, clamped to 0 to 1, or None for indeterminate."""
        if value is not None:
            value = min(max(value, 0.0), 1.0)
        if value != self._value:
            if value is None:
                self._motion_start = self._clock()
            self._value = value
            self.refresh()
        return self

    def describe_value(self) -> float | None:
        return self._value

    def calculate_min_width(self) -> float:
        return self.theme.progress_bar_min_width

    def calculate_min_height(self, width: float) -> float:
        return self.theme.progress_bar_height

    def on_paint(self) -> None:
        theme = self.theme
        value = self._value
        if value is None:
            part = self._moving_part()
            # The next UI frame. Only a shown bar is painted, so the motion stops while it or its
            # window is hidden, and goes on when it is shown again.
            self.refresh()
        else:
            part = (0.0, value)
        # The track at the theme's height, centred in a taller bar.
        height = min(theme.progress_bar_height, self.height)
        y = (self.height - height) / 2
        theme.paint_progress_bar(
            self.create_dc(), (0, y), (self.width, height), part, enabled=self.enabled
        )

    def _moving_part(self) -> tuple[float, float]:
        """The moving part, from the left end at the motion's start, there and back each period."""
        phase = ((self._clock() - self._motion_start) / PERIOD_SECONDS) % 1.0
        sweep = 2 * phase if phase < 0.5 else 2 - 2 * phase
        start = (1 - PART_WIDTH) * ease_in_out_cubic(sweep)
        return (start, start + PART_WIDTH)
