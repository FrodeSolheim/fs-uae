from fsgui.reactive import Var
from uae.config.configuration import port_device_key


class PortDevices:
    """The host device chosen for each joystick port (FS-UAE's joystick_port_<n> settings, not UAE
    options): a device's name, "none", or "auto" (or "") to let FS-UAE choose one. The device
    assignment (DeviceRobotService) connects them; it is the live configuration's device
    assignment (uae.config.liveoperations.DeviceAssignment)."""

    def __init__(self) -> None:
        self.joystick_port_0 = Var("")
        self.joystick_port_1 = Var("")
        self.joystick_port_2 = Var("")
        self.joystick_port_3 = Var("")

    def set_port_device(self, port: int, device: str) -> None:
        var: Var[str] = getattr(self, port_device_key(port))
        var.set(device)
