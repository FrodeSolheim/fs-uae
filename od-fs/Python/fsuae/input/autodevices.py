"""The devices that Auto gives the joystick ports, by the device assignment's rules
(DeviceRobotService): a mouse port gets the first mouse, a joystick or CD32 gamepad port the first
gamepad or joystick, or else the keyboard, of the devices no other port has; a port with nothing
connected gets none. Port 1 chooses first, so that it gets the first gamepad."""

from collections.abc import Mapping, Sequence

from fsemu.inputdevice import InputDevice

# The order in which Auto takes the devices (then by name).
TYPE_ORDER = {
    InputDevice.TYPE_GAMEPAD: 0,
    InputDevice.TYPE_JOYSTICK: 1,
    InputDevice.TYPE_KEYBOARD: 2,
    InputDevice.TYPE_MOUSE: 3,
}
PORTS = (1, 0)


def auto_devices(
    devices: Sequence[InputDevice], modes: Mapping[int, str], chosen: Mapping[int, str]
) -> dict[int, InputDevice | None]:
    """The device Auto would give each port (1 and 0), given the connected devices, each port's
    mode (PORT_MODES) and the device chosen for it (a name, or "" for Auto, or "none"). For a port
    with a device chosen, it is the device Auto would give it instead."""
    ordered = sorted(devices, key=lambda d: (TYPE_ORDER.get(d.type, len(TYPE_ORDER)), d.name))
    taken = {name for name in chosen.values() if name not in ("", "none")}
    result: dict[int, InputDevice | None] = {}

    def choose(port: int, available: set[str]) -> InputDevice | None:
        mode = modes.get(port, "nothing")
        if mode == "nothing":
            return None
        mouse = mode == "mouse"
        for device in ordered:
            if device.name in available and (device.type == InputDevice.TYPE_MOUSE) == mouse:
                return device
        return None

    names = {device.name for device in ordered}
    # The ports set to Auto first, each taking its device from the others.
    for port in PORTS:
        if chosen.get(port, "") == "":
            device = choose(port, names - taken)
            result[port] = device
            if device is not None:
                taken.add(device.name)
    # Then what Auto would give the others, with their own device available to them.
    for port in PORTS:
        if port not in result:
            result[port] = choose(port, (names - taken) | {chosen.get(port, "")})
    return result
