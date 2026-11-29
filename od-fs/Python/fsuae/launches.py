"""The current launch. Each configuration started is a launch, numbered from 1; the number goes with
the configuration to the core, which stamps the configuration reports with the launch whose
configuration the session runs with. The started configuration itself is live while its launch is
current: the launch's LiveState is attached to it. A launch ends when another starts."""

import logging
from dataclasses import dataclass

from uae.config.configuration import Configuration
from uae.config.liveoperations import DeviceAssignment
from uae.config.livestate import LiveState
from uae.config.session import CommandSender

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Launch:
    config: Configuration
    live: LiveState


_last_launch = 0
_current: _Launch | None = None


def start(
    config: Configuration,
    sender: CommandSender | None = None,
    devices: DeviceAssignment | None = None,
) -> LiveState:
    """Ends the current launch and makes config live as a new launch, whose requests go through
    sender, and whose ports' devices are set in devices (the device assignment); returns its
    LiveState. Call it when the configuration is sent to the session, not before it can fail."""
    global _last_launch, _current
    _last_launch += 1
    if _current is not None:
        _current.config.detach()
        _current = None
    live = LiveState(_last_launch, sender, devices)
    config.attach(live)
    _current = _Launch(config, live)
    logger.info("Current launch: %d", live.launch)
    return live


def current() -> LiveState | None:
    """The current launch's LiveState, or None before the first launch."""
    return _current.live if _current is not None else None


def current_configuration() -> Configuration | None:
    """The current launch's configuration, or None before the first launch."""
    return _current.config if _current is not None else None
