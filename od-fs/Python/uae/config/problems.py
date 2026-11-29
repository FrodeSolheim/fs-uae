"""Problems of a configuration that do not keep it from starting (warnings), for the configuration
window's problem banner. What blocks Start is app/launch.py's start_problem."""

from collections.abc import Collection
from dataclasses import dataclass

from uae.config.configuration import Configuration
from uae.config.settings import JoystickPort, PortDevice

PORTS = (1, 0)


@dataclass(frozen=True)
class Problem:
    title: str
    description: str


def port_problems(config: Configuration, connected: Collection[str]) -> list[Problem]:
    """The joystick ports' problems, given the names of the connected input devices: both ports
    receiving input from the same host device, and a device chosen for a port that is not
    connected. Only the ports something is connected to on the Amiga's side count, and only
    devices chosen by name (not Auto or Nothing)."""
    devices = {
        port: device
        for port in PORTS
        if JoystickPort(port).get(config) != "nothing"
        and (device := PortDevice(port).get(config))
        and device != PortDevice.NO_DEVICE
    }
    problems: list[Problem] = []
    if len(devices) == 2 and devices[0] == devices[1]:
        problems.append(
            Problem(
                "Same device in both ports",
                f"Port 0 and port 1 both receive input from {devices[0]}.",
            )
        )
    for port, device in devices.items():
        if device not in connected:
            problems.append(
                Problem(
                    "Device not connected",
                    f"{device}, chosen for port {port}, is not connected.",
                )
            )
    return problems
