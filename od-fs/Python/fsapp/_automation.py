"""The automation channel's ui.* commands on the UI thread (od-fs/fsapp/fsapp-automation-ui.h,
od-fs/Docs/Development/Automation channel.md).

The main thread defers each ui.* request (ok) and queues it for the UI thread, with its arguments
and what its capture callback took from the host window side. fsapp._frame.frame takes the queued
commands (take) at the start of the UI frame, before the UI frame's events, and handles them
(handle) after fsgui's frame has run, so that the events before a command have been delivered,
laid out and painted. Each command goes to the handler registered for its cmd, which must give it
its final reply before it returns: done(**fields), error(text), or done_when_shown(**fields)
(done with ui_frame and swap once the next UI frame's state has been shown in a swap, as ui.sync
is). A handler that raises, or returns without a reply, gets an err sent for it.
"""

import json
import logging
from collections.abc import Callable
from typing import Any

import _fsapp_automation

from . import _uitree

logger = logging.getLogger(__name__)


class UICommand:
    """A ui.* request handed to the UI thread, until its final reply."""

    def __init__(self, handle: object, cmd: str, arguments: str, captured: str | None) -> None:
        self._handle = handle
        self.cmd = cmd
        # The request's fields (those its command takes), and what the main thread captured for it
        # (parsed JSON, or None).
        self.arguments: dict[str, Any] = json.loads(arguments)
        self.data: Any = json.loads(captured) if captured is not None else None
        self.replied = False

    def done(self, **fields: Any) -> None:
        """Sends done with the fields (JSON values)."""
        self._reply()
        _fsapp_automation.reply_done(self._handle, json.dumps(fields))

    def done_when_shown(self, **fields: Any) -> None:
        """Sends done with ui_frame, swap and the fields once the next UI frame's state has been
        shown in a swap (that UI frame is requested)."""
        self._reply()
        _fsapp_automation.reply_done_when_shown(self._handle, json.dumps(fields))

    def error(self, text: str) -> None:
        """Sends err with the text."""
        self._reply()
        _fsapp_automation.reply_error(self._handle, text)

    def _reply(self) -> None:
        if self.replied:
            raise RuntimeError(f"{self.cmd} has had its reply")
        self.replied = True


UICommandHandler = Callable[[UICommand], None]

_handlers: dict[str, UICommandHandler] = {}


def register_ui_command(cmd: str, handler: UICommandHandler) -> None:
    """Registers the UI thread's handler for a ui.* command (whose C side is registered with
    fsapp_automation_ui_add_command)."""
    _handlers[cmd] = handler


def get_ui_frame() -> int:
    """The current UI frame's number (counted from 1)."""
    return _fsapp_automation.get_ui_frame()


def get_frame() -> int | None:
    """The frame number while an emulation session runs (fsapp_automation_get_frame), else None."""
    return _fsapp_automation.get_frame()


def take() -> list[UICommand]:
    """Takes the commands queued for the UI thread, in order."""
    return [UICommand(*command) for command in _fsapp_automation.take_ui_commands()]


def handle(commands: list[UICommand]) -> None:
    """Handles the commands, in order, each by its handler."""
    for command in commands:
        handler = _handlers.get(command.cmd)
        if handler is None:
            command.error(f"no handler for {command.cmd} on the UI thread")
            continue
        try:
            handler(command)
        except Exception as e:
            logger.exception("Error in the handler of %s", command.cmd)
            if not command.replied:
                command.error(f"{command.cmd} failed: {e}")
            continue
        if not command.replied:
            logger.error("The handler of %s gave no reply", command.cmd)
            command.error(f"{command.cmd} gave no reply")


def _sync(command: UICommand) -> None:
    command.done_when_shown()


def _tree(command: UICommand) -> None:
    """ui.tree: the UI tree (fsapp._uitree) of this UI frame, after its layout, inline
    or written to path; only one surface's with surface."""
    ui_frame = get_ui_frame()
    # The frame number while a session runs, the same in the tree and in done.
    frame = get_frame()
    path: str | None = command.arguments.get("path")
    try:
        tree = _uitree.build_tree(command.data, ui_frame, command.arguments.get("surface"), frame)
    except LookupError as e:
        # The surface was in the list the main thread checked, so this does not happen.
        command.error(str(e))
        return
    frame_field = {} if frame is None else {"frame": frame}
    if path is None:
        command.done(tree=tree, ui_frame=ui_frame, **frame_field)
        return
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps(tree, separators=(",", ":")) + "\n")
    except OSError as e:
        command.error(f"cannot write {path}: {e.strerror or e}")
        return
    command.done(path=path, ui_frame=ui_frame, **frame_field)


def _hittest(command: UICommand) -> None:
    """ui.hittest: the surface that fsapp's routing hit test found on the main thread, and its
    widget at the point, from the surface's describer (fsapp._uitree.hit_test)."""
    command.done(**_uitree.hit_test(command.data))


register_ui_command("ui.sync", _sync)
register_ui_command("ui.tree", _tree)
register_ui_command("ui.hittest", _hittest)
