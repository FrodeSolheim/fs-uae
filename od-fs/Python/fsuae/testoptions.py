"""A test aid for headless runs: FSUAE_TEST_SET_OPTIONS sends commands to the session through the
ordered command channel at given times, as the UI does, for od-fs/tests/configreport.

The variable is a comma-separated list of <seconds>:<command>, the seconds counted from when the UI
starts (fractions allowed), such as "8:sound_volume_paula=10". A command is <name>=<value>, which
sets an option as a command that is not a request (for options no live operation owns; requests
are made through the live configuration, app/testedits.py), or reset, a hard reset. The commands
with the same seconds are sent in one UI frame, in their order, each followed by a pause on the UI
thread (FSUAE_TEST_SET_OPTIONS_PAUSE seconds, default 0.2), so that the emulation thread handles
each one and sends its report before the UI thread can take one: a slow UI frame with several
reports. With a pause of 0, the UI frames stay fast. A value cannot have a comma.
"""

import functools
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass

from fsapp.timerservice import TimerService

from fsuae import launches, messages

logger = logging.getLogger(__name__)

VARIABLE = "FSUAE_TEST_SET_OPTIONS"
PAUSE_VARIABLE = "FSUAE_TEST_SET_OPTIONS_PAUSE"
DEFAULT_PAUSE = 0.2


def parse_seconds(value: str) -> float | None:
    """The number of seconds in value, or None when it is not one (or is negative)."""
    try:
        seconds = float(value)
    except ValueError:
        return None
    return None if seconds < 0 else seconds


def parse_timed[T](
    variable: str, value: str, item_format: str, parse_item: Callable[[str], T | None]
) -> dict[float, list[T]]:
    """The items of a test variable's comma-separated <seconds>:<item> list by their time in
    seconds, in their order. An entry whose seconds or item (parse_item returns None) is not one is
    logged with item_format and left out."""
    items: dict[float, list[T]] = {}
    for entry in value.split(",") if value else []:
        seconds, _, text = entry.partition(":")
        at = parse_seconds(seconds)
        item = parse_item(text) if at is not None else None
        if at is None or item is None:
            logger.warning("%s: %r is not <seconds>:%s, ignored", variable, entry, item_format)
            continue
        items.setdefault(at, []).append(item)
    return items


RESET = "reset"
COMMAND_FORMAT = f"<name>=<value> or {RESET}"


@dataclass(frozen=True)
class SetOption:
    name: str
    value: str


@dataclass(frozen=True)
class Reset:
    pass


Command = SetOption | Reset


def parse_command(text: str) -> Command | None:
    """The command in an item's text, or None when it is not one."""
    if text == RESET:
        return Reset()
    name, equals, value = text.partition("=")
    return SetOption(name, value) if name and equals else None


def parse(value: str) -> dict[float, list[Command]]:
    """The commands to send by their time in seconds."""
    return parse_timed(VARIABLE, value, COMMAND_FORMAT, parse_command)


def configured_pause() -> float:
    """The pause after each option, in seconds; a value that is not a number of seconds is logged
    and the default used."""
    value = os.environ.get(PAUSE_VARIABLE, "")
    if not value:
        return DEFAULT_PAUSE
    pause = parse_seconds(value)
    if pause is None:
        logger.warning(
            "%s: %r is not a number of seconds, %s used", PAUSE_VARIABLE, value, DEFAULT_PAUSE
        )
        return DEFAULT_PAUSE
    return pause


def send(command: Command) -> None:
    """Sends a command to the session, with the current launch."""
    if isinstance(command, Reset):
        logger.info("Reset (%s)", VARIABLE)
        messages.hard_reset()
        return
    live = launches.current()
    launch = live.launch if live is not None else 0
    logger.info("Set %s = %s (%s)", command.name, command.value, VARIABLE)
    messages.set_option(command.name, command.value, launch)


def send_commands(commands: list[Command], pause: float) -> None:
    for command in commands:
        send(command)
        if pause > 0:
            time.sleep(pause)


def init(timer_service: TimerService) -> None:
    """Sets the timers for the commands that FSUAE_TEST_SET_OPTIONS asks for (none without it)."""
    value = os.environ.get(VARIABLE, "")
    if not value:
        return
    pause = configured_pause()
    for at, commands in parse(value).items():
        timer_service.call_after(at, functools.partial(send_commands, commands, pause))
