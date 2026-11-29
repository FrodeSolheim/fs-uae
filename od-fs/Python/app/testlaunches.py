"""A test aid for headless runs: FSUAE_TEST_LAUNCHES starts .uae files as new launches and restarts
the session at given times, for od-fs/tests/configreport.

The variable is a comma-separated list of <seconds>:<item>, the seconds counted from when the UI
starts (fractions allowed). An item is the path of a .uae file, started as the command line starts
one, "restart", which posts the restart input action (the core's own restart, with the options the
session runs with), or a command of FSUAE_TEST_SET_OPTIONS (fsuae/testoptions.py), sent as that
variable sends it, so that commands and Starts can be sent together in order. The items with the
same seconds are handled in one UI frame, in their order. A path cannot have a comma.
"""

import functools
import logging
import os
from collections.abc import Callable

import fsemu
from fsapp.timerservice import TimerService
from fsuae import testoptions
from fsuae.testoptions import parse_timed
from uae.inputevent import InputEvent

logger = logging.getLogger(__name__)

VARIABLE = "FSUAE_TEST_LAUNCHES"
RESTART = "restart"


def parse(value: str) -> dict[float, list[str]]:
    """The items by their time in seconds."""
    return parse_timed(VARIABLE, value, "<item>", lambda item: item or None)


def handle(items: list[str], start_file: Callable[[str], None]) -> None:
    for item in items:
        if item == RESTART:
            logger.info("Restart input action (%s)", VARIABLE)
            fsemu.post(InputEvent.SPC_RESTART)
        elif not item.endswith(".uae") and (command := testoptions.parse_command(item)):
            testoptions.send(command)
        else:
            logger.info("Start %s (%s)", item, VARIABLE)
            start_file(item)


def init(timer_service: TimerService, start_file: Callable[[str], None]) -> None:
    """Sets the timers for the items FSUAE_TEST_LAUNCHES asks for (none without it); start_file
    starts a .uae file as the command line does."""
    value = os.environ.get(VARIABLE, "")
    if not value:
        return
    for at, items in parse(value).items():
        timer_service.call_after(at, functools.partial(handle, items, start_file))
