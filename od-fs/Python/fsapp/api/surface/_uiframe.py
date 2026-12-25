"""The UI frame callbacks (v1.SurfaceAPI.on_ui_frame), which fsapp._frame runs each UI frame."""

import logging
from collections.abc import Callable

logger = logging.getLogger(__name__)


class Registration:
    """v1.Registration: a callback, in the order it was registered, until it is cancelled."""

    def __init__(
        self, callback: Callable[[], object], owner: "set[Registration] | None" = None
    ) -> None:
        self.callback = callback
        self.cancelled = False
        # The registrations of the client it was made for, if any (_impl_v1.Client).
        self.owner = owner

    def cancel(self) -> None:
        if not self.cancelled:
            self.cancelled = True
            _registrations.remove(self)
            if self.owner is not None:
                self.owner.discard(self)


_registrations: list[Registration] = []


def add(callback: Callable[[], object], owner: set[Registration] | None = None) -> Registration:
    registration = Registration(callback, owner)
    _registrations.append(registration)
    if owner is not None:
        owner.add(registration)
    return registration


def run() -> None:
    """Runs the callbacks in the order they were registered. An exception in one is logged, and the
    others still run. One cancelled by an earlier one in the same UI frame does not run; one
    registered by a callback runs from the next UI frame."""
    for registration in list(_registrations):
        if registration.cancelled:
            continue
        try:
            registration.callback()
        except Exception:
            logger.exception("Exception in the UI frame callback %r", registration.callback)
