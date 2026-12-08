"""The ADF Viewer's problems list: the problems found in a disk's filesystem, a row each, scrolled
by the wheel and drawing only the rows in view (a badly damaged disk can have a problem per block).
A click on a problem tells its owner."""

from collections.abc import Sequence

from fsgui.signal import Signal
from fsgui.widget import Widget

from .filesystem import Problem
from .scrolling import RowScroll

ROW_HEIGHT = 20
PADDING = 8
VISIBLE_ROWS = 4
THUMB_WIDTH = 4
THUMB_MARGIN = 3
NO_PROBLEMS = "No problems found."


class ProblemList(Widget):
    """problem_clicked tells the problem a click was on."""

    def __init__(self, problems: Sequence[Problem], *, parent: Widget | None = None) -> None:
        super().__init__(parent=parent)
        self.problems = problems
        self.problem_clicked: Signal[[Problem]] = Signal()
        self._scroll = RowScroll(self, ROW_HEIGHT, lambda: len(self.lines()))

    def set_problems(self, problems: Sequence[Problem]) -> None:
        """Lists another disk's problems (the image read again)."""
        self.problems = problems
        self._scroll.keep_within()
        self.refresh()

    def lines(self) -> list[str]:
        """The rows' texts."""
        return [problem.message for problem in self.problems] or [NO_PROBLEMS]

    def calculate_min_width(self) -> float:
        return 200

    def calculate_min_height(self, width: float) -> float:
        return VISIBLE_ROWS * ROW_HEIGHT

    def get_max_scroll(self) -> float:
        return self._scroll.max

    def scroll_to(self, scroll: float) -> None:
        self._scroll.scroll_to(scroll)

    def on_resize(self) -> None:
        self._scroll.keep_within()

    def on_wheel(self, dx: float, dy: float) -> bool:
        self._scroll.wheel(dy)
        return True

    def on_left_press(self) -> None:
        _, y = self.get_mouse_position()
        row = self._scroll.row_at(y)
        if 0 <= row < len(self.problems):
            self.problem_clicked.emit(self.problems[row])

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = self.theme
        width, height = self.get_size()
        dc.set_fill_colour(theme.field_background)
        dc.draw_filled_rectangle((0, 0), (width, height))
        lines = self.lines()
        dc.set_text_colour(theme.field_text if self.problems else theme.disabled_text)
        text_top = (ROW_HEIGHT - dc.measure_text("X")[1]) / 2
        for row in self._scroll.rows_in_view():
            dc.draw_text(lines[row], (PADDING, self._scroll.row_y(row) + text_top))
        if self._scroll.max > 0:
            top, thumb = self._scroll.thumb()
            dc.set_fill_colour(theme.scroll_thumb)
            dc.draw_filled_rectangle(
                (width - THUMB_WIDTH - THUMB_MARGIN, top), (THUMB_WIDTH, thumb)
            )
        dc.set_pen_colour(theme.field_outline)
        dc.draw_outline((0, 0), (width, height))
