"""The Clock: the Workbench 3.1 Clock's two modes, menus, settings and alarm, in the workspace's
look.

Clock holds the settings, the update timer and the alarm while the Clock is open, and shows one of
its two windows: the analogue clock (AnalogueClockWindow), or the digital clock
(DigitalClockWindow), which is only a title bar showing the time. Choosing the other mode closes
the one window and opens the other where it last was, as the original reopens its window. Both
windows have the Clock's menus (Clock.menus), shown while the window is active, and their
shortcuts. The settings last until the Clock is closed: Save settings is disabled for now."""

import logging
import time
from datetime import datetime
from functools import partial
from typing import ClassVar

from fsapp.timerservice import Timer, TimerService
from fsgui.layout import VerticalLayout
from fsgui.menustrip import MENU_SEPARATOR, Menu, MenuItem, Submenu
from fsgui.types import Position

from fsuae.alertservice import Alert, Scope, Severity
from fsuae.gui.errorrequester import ErrorReports
from fsuae.gui.workspacetitlebar import title_bar_width
from fsuae.gui.workspacewindow import WorkspaceWindow

from .face import DATE_HEIGHT, AnalogueFace
from .model import (
    DIGITAL_FORMATS,
    MONTHS,
    AlarmWatch,
    ClockMode,
    ClockSettings,
    digital_title,
    digital_widest,
    format_date,
    format_time,
    next_update_delay,
    update_period,
)
from .setalarmwindow import SetAlarmWindow

logger = logging.getLogger(__name__)

# The analogue window's padding around the face, and its smallest width (its height is the
# same, so that the face is a circle as it opens).
ANALOGUE_PADDING = 12
ANALOGUE_MIN_WIDTH = 200
# Where the analogue window opens the first time (its content's top left corner).
ANALOGUE_POSITION: Position = (300, 200)


class Clock:
    """The open Clock: its settings, its window, the update timer and the alarm. One at a time
    (Clock.current)."""

    current: ClassVar["Clock | None"] = None

    @classmethod
    def open(cls) -> "Clock":
        """Opens the Clock, or brings its window to the front if it is open."""
        clock = cls.current
        if clock is None:
            clock = cls()
            cls.current = clock
            clock._show_window()
        else:
            clock.window.show()
            clock.window.raise_()
        return clock

    @classmethod
    def toggle(cls) -> None:
        """Opens the Clock, or closes it if it is open."""
        if cls.current is not None:
            cls.current.quit()
        else:
            cls.open()

    def __init__(self, settings: ClockSettings | None = None) -> None:
        self.settings = settings or ClockSettings()
        self.alarm_watch = AlarmWatch()
        self.window: ClockWindowBase = self._create_window()
        # Where each mode's window was when it closed, for opening it there again.
        self._positions: dict[ClockMode, Position] = {}
        self._timer: Timer | None = None
        # While one window is closed for the other.
        self._switching = False
        self._set_alarm_window: SetAlarmWindow | None = None

    # --- The menus ---

    def menus(self) -> list[Menu]:
        """The Clock's menus, as the original's: Project and Settings."""
        settings = self.settings
        return [
            Menu(
                "Project",
                [
                    MenuItem(
                        "Analogue",
                        lambda: self.set_mode(ClockMode.ANALOGUE),
                        checked=lambda: settings.mode == ClockMode.ANALOGUE,
                        shortcut="A",
                    ),
                    MenuItem(
                        "Digital",
                        lambda: self.set_mode(ClockMode.DIGITAL),
                        checked=lambda: settings.mode == ClockMode.DIGITAL,
                        shortcut="D",
                    ),
                    MENU_SEPARATOR,
                    MenuItem("Quit", self.quit, shortcut="Q"),
                ],
            ),
            Menu(
                "Settings",
                [
                    MenuItem("Date", self.toggle_date, checked=lambda: settings.date),
                    MenuItem("Seconds", self.toggle_seconds, checked=lambda: settings.seconds),
                    Submenu(
                        "Digital format",
                        [
                            MenuItem(
                                digital_format.example,
                                partial(self.set_digital_format, index),
                                checked=partial(self._is_digital_format, index),
                            )
                            for index, digital_format in enumerate(DIGITAL_FORMATS)
                        ],
                        # As the original's, only for the digital clock.
                        enabled=lambda: settings.mode == ClockMode.DIGITAL,
                    ),
                    MENU_SEPARATOR,
                    MenuItem(
                        "Alarm", self.toggle_alarm, checked=lambda: settings.alarm, shortcut="M"
                    ),
                    MenuItem("Set alarm…", self.open_set_alarm),
                    MENU_SEPARATOR,
                    # Disabled for now: nothing is saved yet.
                    MenuItem("Save settings", lambda: None, enabled=False),
                ],
            ),
        ]

    # --- What the menus do ---

    def set_mode(self, mode: ClockMode) -> None:
        if mode == self.settings.mode:
            return
        logger.info("Clock: %s", mode.value)
        old = self.window
        self._positions[self.settings.mode] = old.get_position()
        self.settings.mode = mode
        self._switching = True
        try:
            old.close()
        finally:
            self._switching = False
        self.window = self._create_window()
        self._show_window()

    def toggle_date(self) -> None:
        self.settings.date = not self.settings.date
        self._refit_and_update()

    def toggle_seconds(self) -> None:
        self.settings.seconds = not self.settings.seconds
        self._update()

    def set_digital_format(self, index: int) -> None:
        self.settings.digital_format = index
        self._refit_and_update()

    def _is_digital_format(self, index: int) -> bool:
        return self.settings.digital_format == index

    def toggle_alarm(self) -> None:
        self.settings.alarm = not self.settings.alarm

    def set_alarm(self, hours: int, minutes: int) -> None:
        """Sets the alarm time and turns the alarm on, as the original's Use does."""
        self.settings.alarm_time = (hours, minutes)
        self.settings.alarm = True
        logger.info("Clock: alarm at %s", format_time(hours, minutes))

    def open_set_alarm(self) -> None:
        window = self._set_alarm_window
        if window is None or window.is_destroyed():
            window = SetAlarmWindow(self)
            self._set_alarm_window = window
        window.show()
        window.raise_()

    def quit(self) -> None:
        """Closes the Clock: its window, the Set alarm window, the timer and the alarm."""
        self._close(close_window=True)

    def _close(self, *, close_window: bool) -> None:
        if Clock.current is self:
            Clock.current = None
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self._set_alarm_window is not None and not self._set_alarm_window.is_destroyed():
            self._set_alarm_window.close()
        self._set_alarm_window = None
        if close_window and not self.window.is_destroyed():
            self._switching = True
            try:
                self.window.close()
            finally:
                self._switching = False

    def window_closed(self, window: "ClockWindowBase") -> None:
        """The window is closing (its close gadget, or Quit): the Clock closes with it, unless it
        is closed for the other mode's."""
        if not self._switching and window is self.window:
            self._close(close_window=False)

    # --- Updates ---

    def _create_window(self) -> "ClockWindowBase":
        if self.settings.mode == ClockMode.ANALOGUE:
            return AnalogueClockWindow(self)
        return DigitalClockWindow(self)

    def _show_window(self) -> None:
        window = self.window
        position = self._positions.get(self.settings.mode)
        if position is None:
            position = ANALOGUE_POSITION if self.settings.mode == ClockMode.ANALOGUE else None
        if position is None:
            # The digital clock first opens where the analogue window is.
            position = self._positions.get(ClockMode.ANALOGUE, ANALOGUE_POSITION)
        window.move(position)
        self._update()
        window.show()

    def _refit_and_update(self) -> None:
        self.window.fit()
        self._update()

    def _update(self) -> None:
        """Shows the time now, checks the alarm and sets the timer for the next update: at the
        start of the next second or minute (update_period), the wall clock read again each
        time."""
        if self._timer is not None:
            self._timer.cancel()
        wall = time.time()
        now = datetime.fromtimestamp(wall)
        self.window.show_time(now)
        alarm = self.alarm_watch.check(now, self.settings)
        if alarm is not None:
            self._alarm_goes_off(alarm, now)
        delay = next_update_delay(wall, update_period(self.settings))
        self._timer = TimerService.get().call_after(delay, self._update)

    def _alarm_goes_off(self, alarm: datetime, now: datetime) -> None:
        """The alarm, information: a requester while the workspace is shown (recorded in the
        alerts' history once acknowledged), else a general alert, open until dismissed, shown over
        the emulation (ErrorReports)."""
        alarm_text = format_time(alarm.hour, alarm.minute)
        logger.info("Clock: the alarm goes off (%s)", alarm_text)
        body = f"The Clock's alarm was set for {alarm_text}."
        if (now - alarm).total_seconds() > 90:
            body += " It goes off late, as FS-UAE was not running then (the computer slept)."
        ErrorReports.instance().report(
            Alert(
                id=f"clock-alarm-{alarm.isoformat()}",
                severity=Severity.INFO,
                title=f"Alarm – {alarm_text}",
                body=body,
                scope=Scope.GENERAL,
            )
        )


class ClockWindowBase(WorkspaceWindow):
    """What the Clock's two windows share: the Clock's menus, and the Clock closing with them."""

    def __init__(self, clock: Clock, **kwargs: object) -> None:
        super().__init__("Clock", **kwargs)
        self.clock = clock

    def menus(self) -> list[Menu] | None:
        return self.clock.menus()

    def close(self) -> None:
        self.clock.window_closed(self)
        super().close()

    def fit(self) -> None:
        """Resizes the window for the settings (the digital clock's widest text)."""

    def show_time(self, now: datetime) -> None:
        """Shows the time now."""
        raise NotImplementedError


class AnalogueClockWindow(ClockWindowBase):
    """The analogue clock: the face filling the window inside its padding, and with Date on the
    date below the face (decided 2026-12-19, rather than in the title bar as the original). The
    window is as high as it is wide plus the date's row, so that the face is a circle, and grows or
    shrinks by the row when Date is turned on or off; zoomed, the face fills the workspace as an
    ellipse, as the original's face follows its window's shape."""

    def __init__(self, clock: Clock) -> None:
        super().__init__(clock, size=self.opening_size(clock.settings), padding=ANALOGUE_PADDING)
        VerticalLayout()
        self.face = AnalogueFace()
        self.face.fill().expand()
        self._date_shown = clock.settings.date

    @staticmethod
    def opening_size(settings: ClockSettings) -> tuple[float, float]:
        """The window's size: ANALOGUE_MIN_WIDTH wide, at least as wide as its title bar needs,
        and as high plus the date's row with Date on."""
        width = max(ANALOGUE_MIN_WIDTH, title_bar_width("Clock"))
        return width, width + (DATE_HEIGHT if settings.date else 0)

    def fit(self) -> None:
        date = self.clock.settings.date
        if date != self._date_shown:
            self._date_shown = date
            if not self.is_zoomed():
                width, height = self.get_size()
                self.resize((width, height + (DATE_HEIGHT if date else -DATE_HEIGHT)))

    def show_time(self, now: datetime) -> None:
        settings = self.clock.settings
        self.face.set_seconds(settings.seconds)
        self.face.set_date(format_date(now) if settings.date else "")
        self.face.set_time(now)


class DigitalClockWindow(ClockWindowBase):
    """The digital clock: only a title bar, its title the time in the chosen format, and with
    Date on the date and the time in turn, as the original's. It is as wide as its widest text, so
    that it does not change width as the time changes, and has no zoom gadget."""

    has_zoom_gadget = False

    def __init__(self, clock: Clock) -> None:
        super().__init__(clock, size=(self.width_for(clock.settings), 0), padding=0)

    @staticmethod
    def width_for(settings: ClockSettings) -> float:
        texts = digital_widest(DIGITAL_FORMATS[settings.digital_format])
        if settings.date:
            texts.extend(f"00-{month}-00" for month in MONTHS)
        return max(title_bar_width(text, zoom=False) for text in texts)

    def fit(self) -> None:
        self.resize((self.width_for(self.clock.settings), 0))

    def show_time(self, now: datetime) -> None:
        self.set_title(digital_title(self.clock.settings, now))
