"""Checkpoints: where a launch's preparing work, writing files one at a time, checks for a cancel
and reports how far it has come."""

from collections.abc import Callable
from dataclasses import dataclass


def _no_cancel() -> None:
    pass


def _no_report(fraction: float) -> None:
    pass


@dataclass(frozen=True)
class Checkpoints:
    """check_cancelled raises to stop the work (what it raises is passed on), and report takes the
    fraction done, from 0 to 1."""

    check_cancelled: Callable[[], None] = _no_cancel
    report: Callable[[float], None] = _no_report

    def reach(self, done: int, total: int) -> None:
        """Before the next of total files, done of them written: a cancel is checked for, and then
        the fraction done reported."""
        self.check_cancelled()
        self.report(done / total)

    def finish(self) -> None:
        """Once all are written."""
        self.report(1.0)


NO_CHECKPOINTS = Checkpoints()
