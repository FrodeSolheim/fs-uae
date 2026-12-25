"""The Clock's model, without the UI: its settings, the original's four digital formats, how dates
and times are written, when the clock is next updated, and when the alarm goes off. Times are the
wall clock's local time, read again at every update, so that a sleep or a change of the system
clock is caught up with at the next update."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

# The month names in the Clock's dates. Until FS-UAE has a locale setting, dates are written as
# AmigaDOS writes them (19-Dec-26) and other times on the 24-hour clock (07:30): format_date and
# format_time are where the locale is to come in.
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# How long the digital clock shows the date and the time each, in turn, with Date on (the
# original's 2 seconds were too short; a divisor of 30, so that each minute starts with the time).
DIGITAL_DATE_PERIOD = 3


class ClockMode(Enum):
    ANALOGUE = "analogue"
    DIGITAL = "digital"


@dataclass(frozen=True)
class DigitalFormat:
    """One of the digital clock's formats, as the original's Digital Format submenu has them: its
    example, which the menu shows, and whether it is on the 12-hour clock and has seconds."""

    example: str
    twelve_hour: bool
    seconds: bool


DIGITAL_FORMATS = (
    DigitalFormat("16:00", False, False),
    DigitalFormat("4:00 PM", True, False),
    DigitalFormat("16:00:00", False, True),
    DigitalFormat("4:00:00 PM", True, True),
)


@dataclass
class ClockSettings:
    """The Clock's settings, as its menus change them: the mode, Date, Seconds (the analogue
    clock's second hand), the digital format (an index in DIGITAL_FORMATS, as the original's
    FORMAT tooltype), and the alarm, on or off, and its time (hours, minutes). The defaults are
    the original icon's tooltypes (SECONDS, DATE, FORMAT=0) and its Set Alarm window's time with
    no alarm set (12:00)."""

    mode: ClockMode = ClockMode.ANALOGUE
    date: bool = True
    seconds: bool = True
    digital_format: int = 0
    alarm: bool = False
    alarm_time: tuple[int, int] = (12, 0)


def format_date(now: datetime) -> str:
    """The date as the Clock writes it: 19-Dec-26."""
    return f"{now.day:02d}-{MONTHS[now.month - 1]}-{now.year % 100:02d}"


def format_time(hours: int, minutes: int) -> str:
    """A time of day as FS-UAE writes it (the alarm's): 07:30."""
    return f"{hours:02d}:{minutes:02d}"


def format_digital(now: datetime, digital_format: DigitalFormat) -> str:
    """The time in a digital format, as the original writes it: 16:00, 4:00 PM, 16:00:00,
    4:00:00 PM (the hour without a leading zero)."""
    if digital_format.twelve_hour:
        text = f"{now.hour % 12 or 12}:{now.minute:02d}"
    else:
        text = f"{now.hour}:{now.minute:02d}"
    if digital_format.seconds:
        text += f":{now.second:02d}"
    if digital_format.twelve_hour:
        text += " AM" if now.hour < 12 else " PM"
    return text


def digital_widest(digital_format: DigitalFormat) -> list[str]:
    """Texts as wide as the format's widest times, to measure (as the original measures
    00:00:00 AM): its longest times, AM and PM, with every figure a 0."""
    texts = []
    for hour in (10, 22):
        text = format_digital(datetime(2000, 1, 1, hour, 0, 0), digital_format)
        texts.append("".join("0" if c.isdigit() else c for c in text))
    return texts


def digital_title(settings: ClockSettings, now: datetime) -> str:
    """What the digital clock shows: the time in its format, and with Date on, the date instead
    every other DIGITAL_DATE_PERIOD seconds."""
    if settings.date and (now.second // DIGITAL_DATE_PERIOD) % 2 == 1:
        return format_date(now)
    return format_digital(now, DIGITAL_FORMATS[settings.digital_format])


def update_period(settings: ClockSettings) -> int:
    """How often the clock changes what it shows, in seconds: every second with a second hand, a
    digital format with seconds, or the digital clock's date and time taking turns; else every
    minute."""
    if settings.mode == ClockMode.ANALOGUE:
        return 1 if settings.seconds else 60
    if settings.date or DIGITAL_FORMATS[settings.digital_format].seconds:
        return 1
    return 60


def next_update_delay(now: float, period: int) -> float:
    """The seconds from now (the wall clock's, in seconds since the epoch) until a little after the
    start of the next period (second or minute), so that the wall clock has passed it when the
    timer runs (timers run on fsapp's monotonic clock)."""
    return period - now % period + 0.002


class AlarmWatch:
    """When the alarm goes off: when the local time has reached the alarm time since the last
    check, once for each day's alarm. Checked at every update, so that it goes off at most an
    update period late (a minute with Seconds off), and after a sleep, late, when the computer
    wakes. A clock set back does not ring the same day's alarm again."""

    def __init__(self) -> None:
        self._last: datetime | None = None
        # The alarm (its date and time) that last went off.
        self._rang: datetime | None = None

    def check(self, now: datetime, settings: ClockSettings) -> datetime | None:
        """The alarm that goes off now (its date and time), or None."""
        previous = self._last
        self._last = now
        if not settings.alarm or previous is None:
            return None
        hours, minutes = settings.alarm_time
        today = now.replace(hour=hours, minute=minutes, second=0, microsecond=0)
        # Yesterday's too: a sleep from before it until after midnight.
        for alarm in (today - timedelta(days=1), today):
            if previous < alarm <= now and alarm != self._rang:
                self._rang = alarm
                return alarm
        return None
