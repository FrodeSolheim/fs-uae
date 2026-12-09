"""fsemu's pause state for the UI: set from Python (posted to the main thread, where fsemu's pause
actions run) and followed from any source (the Mod+P shortcut, the test actions, the UI) through
the app event fsemu sends when it changes (FSEMU_PAUSED, fs/emu/control.h), on the UI thread. The
state is kept from when the object is made, so a window made later shows it."""

from typing import Self

import fsemu_c
from fsapp.eventservice import Event, EventService
from fsgui.signal import Signal

PAUSED_EVENT = "FSEMU_PAUSED"


class Pause:
    _instance: "Pause"

    @classmethod
    def instance(cls) -> "Pause":
        return cls._instance

    def set_instance(self) -> Self:
        Pause._instance = self
        return self

    def __init__(self, event_service: EventService) -> None:
        self._paused = fsemu_c.is_paused() is True
        # Emitted with the new state when it has changed.
        self.changed = Signal[[bool]]()
        event_service.add_listener(PAUSED_EVENT, self._on_paused_event)

    @property
    def paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool) -> None:
        """Asks fsemu to pause or resume; the state follows when fsemu has done it."""
        fsemu_c.set_paused(paused)

    def _on_paused_event(self, event: Event) -> None:
        paused = event.get("intdata", 0) != 0
        if paused != self._paused:
            self._paused = paused
            self.changed.emit(paused)
