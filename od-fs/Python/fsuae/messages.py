import logging
from typing import Any

import _fsapp_channel
from uae.config.session import Command, FloppyCommand, OptionCommand, WriteProtectCommand

logger = logging.getLogger(__name__)

# The FS-UAE messages are the ordered command channel to the session (od-fs/fs/uae/messages.h):
# the session handles them in order at the frame boundary, before the report.

# A hard reset. This message would make sense for net play clients
FSUAE_MESSAGES_RESET = 10001

FSUAE_MESSAGES_RESTART_WITH_CONFIG = 10002

# Example of "local" message that does not make sense to broadcast for net play
FSUAE_MESSAGES_ADD_ROM = 10003
FSUAE_MESSAGES_EARLY_STOP = 10004

# Sets a UAE option: <launch>\n<request>\n<name>=<value>.
FSUAE_MESSAGES_SET_OPTION = 10015
# Inserts an image into a floppy drive, or ejects ("" for the path):
# <launch>\n<request>\n<drive>\n<path>.
FSUAE_MESSAGES_FLOPPY = 10016
# Write-protects a floppy drive's disk (1), or makes it writable (0):
# <launch>\n<request>\n<drive>\n<1|0>.
FSUAE_MESSAGES_WRITE_PROTECT = 10017
# Stops the launch's session (<launch>); the core then waits for the next start, and sends the
# session's stopped event once the shutdown is complete.
FSUAE_MESSAGES_STOP = 10018
# Runs an emulator plugin's session as a launch: <launch>\n<plugin>\n<module>\n<file>.
FSUAE_MESSAGES_START_PLUGIN = 10019

_channel = None


# FIXME: Could also be MessageService instead


def post_fsuae_message(type: int, data: str = "") -> None:
    _fsapp_channel.add_message(_channel, type, data)


def set_option(name: str, value: str, launch: int, request: int = 0) -> None:
    """Sets a UAE option in the session: a request of the launch with its ID, or, with request 0,
    a command that is not a request. The session answers a request with an outcome."""
    post_fsuae_message(FSUAE_MESSAGES_SET_OPTION, f"{launch}\n{request}\n{name}={value}")


def insert_floppy(drive: int, path: str, launch: int, request: int = 0) -> None:
    """Inserts an image into a floppy drive (0 to 3), or ejects its disk with path "": a request of
    the launch with its ID, or, with request 0, a command that is not a request. The session
    answers a request with an outcome when the drive has the image, or is empty."""
    post_fsuae_message(FSUAE_MESSAGES_FLOPPY, f"{launch}\n{request}\n{drive}\n{path}")


def write_protect(drive: int, protect: bool, launch: int, request: int = 0) -> None:
    """Write-protects a floppy drive's disk, or makes it writable (the disk is reinserted): a
    request of the launch with its ID, or, with request 0, a command that is not a request. The
    session answers a request with processed once it has handled the command."""
    data = f"{launch}\n{request}\n{drive}\n{1 if protect else 0}"
    post_fsuae_message(FSUAE_MESSAGES_WRITE_PROTECT, data)


class ChannelSender:
    """Sends a live configuration's commands to the session through the channel (the CommandSender
    that Start gives the launch)."""

    def send(self, command: Command, launch: int, request: int) -> None:
        match command:
            case OptionCommand(key, value):
                set_option(key, value, launch, request)
            case FloppyCommand(drive, path):
                insert_floppy(drive, path, launch, request)
            case WriteProtectCommand(drive, protect):
                write_protect(drive, protect, launch, request)


def hard_reset() -> None:
    """Resets the Amiga (a hard reset), after the commands sent before it."""
    post_fsuae_message(FSUAE_MESSAGES_RESET)


def stop_session(launch: int) -> None:
    """Stops the launch's session, after the commands sent before it, through the core's normal
    shutdown (its floppies and hard drives flushed and closed). The core then waits for the next
    start, and sends the stopped event (uae.config.session.SessionStopped) with the launch once
    the shutdown is complete. The core ignores it (logged) when the launch's session is not the one
    that runs."""
    post_fsuae_message(FSUAE_MESSAGES_STOP, str(launch))


# def process_fsuae_messages() -> None:
#     pass


def set_fsuae_channel(channel: Any) -> None:
    global _channel

    _channel = channel
