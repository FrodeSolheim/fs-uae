"""A test aid for headless runs: FSUAE_TEST_LAUNCHES starts .uae files as new launches, restarts the
session and stops it at given times, for od-fs/tests/configreport and od-fs/tests/lifecycle.

The variable is a comma-separated list of <seconds>:<item>, the seconds counted from when the UI
starts (fractions allowed). An item is one of:

- The path of a .uae file, started as the command line starts one, or of a .fs-uae file, started as
  the configuration window's Start starts its configuration; either through the launch lifecycle
  (with a session running, it stops first).
- The path of a file an emulator plugin runs (fsemu.emulatorplugins), started in it as the command
  line starts one, through the launch lifecycle.
- "reset", which resets the current launch's session as the session window's Reset does.
- "restart", which posts the restart input action (the core's own restart, with the options the
  session runs with).
- "stop", which stops the current launch's session through the launch lifecycle, with nothing to
  start after it.
- "core:<path>", which sends a .uae file's start message to the core at once as a new launch, past
  the launch lifecycle (which never sends one while a session runs or stops), for tests of the
  core's own handling of it: Python does not follow that launch, which ends at once.
- "core-stop:<launch>", which sends the stop command for the launch number to the core, past the
  launch lifecycle (which only stops its current launch), for tests of the core's own handling of
  it.
- A command of FSUAE_TEST_SET_OPTIONS (fsuae/testoptions.py), sent as that variable sends it, so
  that commands and Starts can be sent together in order.

The items with the same seconds are handled in one UI frame, in their order. A path cannot have a
comma.
"""

import functools
import logging
import os
from collections.abc import Callable

import fsemu
from fsapp.timerservice import TimerService
from fsemu.emulatorplugins import emulator_plugin_for_file
from fsuae import launches, messages, testoptions
from fsuae.startconfig import restart_with_options
from fsuae.testoptions import parse_timed
from uae.config.files import load_configuration, load_uae_file
from uae.inputevent import InputEvent

from app.launch import reset_session, start_configuration, start_emulator_plugin

logger = logging.getLogger(__name__)

VARIABLE = "FSUAE_TEST_LAUNCHES"
RESTART = "restart"
STOP = "stop"
RESET = "reset"
CORE_START = "core:"
CORE_STOP = "core-stop:"


def parse(value: str) -> dict[float, list[str]]:
    """The items by their time in seconds."""
    return parse_timed(VARIABLE, value, "<item>", lambda item: item or None)


def handle(items: list[str], start_file: Callable[[str], None]) -> None:
    for item in items:
        if item == RESTART:
            logger.info("Restart input action (%s)", VARIABLE)
            fsemu.post(InputEvent.SPC_RESTART)
        elif item == RESET:
            logger.info("Reset (%s)", VARIABLE)
            reset_session()
        elif item == STOP:
            current = launches.current_launch()
            preparing = launches.preparing()
            if current is not None:
                logger.info("Stop launch %d (%s)", current.number, VARIABLE)
            elif preparing is not None:
                logger.info("Stop launch %d while prepared (%s)", preparing.number, VARIABLE)
            else:
                logger.warning("Stop: no current launch (%s)", VARIABLE)
                continue
            launches.stop()
        elif item.startswith(CORE_STOP):
            number = int(item.removeprefix(CORE_STOP))
            logger.info("Stop command for launch %d, past the lifecycle (%s)", number, VARIABLE)
            messages.stop_session(number)
        elif item.startswith(CORE_START):
            send_start_message(item.removeprefix(CORE_START))
        elif (plugin := emulator_plugin_for_file(item)) is not None:
            logger.info("Start %s in the %s plugin (%s)", item, plugin.title, VARIABLE)
            start_emulator_plugin(item, plugin)
        elif item.endswith(".fs-uae"):
            logger.info("Start %s (%s)", item, VARIABLE)
            start_fs_uae_file(item)
        elif not item.endswith(".uae") and (command := testoptions.parse_command(item)):
            testoptions.send(command)
        else:
            logger.info("Start %s (%s)", item, VARIABLE)
            start_file(item)


def start_fs_uae_file(path: str) -> None:
    """Starts a .fs-uae file's configuration as the configuration window's Start does (its error
    is reported, show_start_error)."""
    path = os.path.abspath(path)
    loaded, _ = load_configuration(path)
    start_configuration(loaded.configuration, path)


def send_start_message(path: str) -> None:
    """Sends the .uae file's start message to the core as a new launch, past the launch lifecycle;
    the launch ends at once in Python, which does not follow it."""
    path = os.path.abspath(path)
    _, options = load_uae_file(path)
    launch = launches.prepare()
    logger.info(
        "Start message of %s as launch %d, past the lifecycle (%s)", path, launch.number, VARIABLE
    )
    restart_with_options(options, launch.number, os.path.dirname(path))
    launches.preparing_failed(launch)


def init(timer_service: TimerService, start_file: Callable[[str], None]) -> None:
    """Sets the timers for the items FSUAE_TEST_LAUNCHES asks for (none without it); start_file
    starts a .uae file as the command line does."""
    value = os.environ.get(VARIABLE, "")
    if not value:
        return
    for at, items in parse(value).items():
        timer_service.call_after(at, functools.partial(handle, items, start_file))
