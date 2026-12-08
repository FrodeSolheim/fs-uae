"""The open configurations: the configuration of each open configuration window (the running one
too, whose window stays open while it runs), with the name the window shows, for what is about all
of them: the ROMs the ROM manager marks as needed, and the dock's ROMs tile's warning state. The
windows (fsuae/configwindow.py) add, update and remove theirs; changed is emitted each time."""

from dataclasses import dataclass

from fsgui.signal import Signal
from uae.config.configuration import Configuration


@dataclass(frozen=True)
class OpenConfiguration:
    name: str
    config: Configuration


_open: dict[int, OpenConfiguration] = {}

# Emitted when a configuration is added, updated (its window refreshed: it may need other ROMs now)
# or removed.
changed: Signal[[]] = Signal()


def configurations() -> list[OpenConfiguration]:
    """The open configurations, in the order their windows were opened."""
    return list(_open.values())


def update(owner: object, name: str, config: Configuration) -> None:
    """Adds the owner's configuration, or updates it, with the name its window shows."""
    _open[id(owner)] = OpenConfiguration(name, config)
    changed.emit()


def remove(owner: object) -> None:
    if _open.pop(id(owner), None) is not None:
        changed.emit()
