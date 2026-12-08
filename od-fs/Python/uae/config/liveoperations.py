"""Live operations: what a live configuration can change in its running session. Each operation owns
some UAE options, checks an edit of them against what the session has (applied) and the store, and
turns each key the edit changes into a command with the key's value after the edit (a revert sends
the base model's value).

The floppy operation inserts and ejects floppy images; the session answers each with applied,
rejected or superseded. The provisional operations, one key each, are the floppy drive settings:
the session answers processed once it has handled the command, which is weaker than an outcome (the
parser only says the option was recognised) and accepted only for these.

The port device operation sends nothing to the session: FS-UAE's device assignment connects the
ports' devices, so it carries out its part of a request itself, and the request is applied at once.
"""

from collections.abc import Sequence
from typing import Protocol

from uae.config.configuration import Configuration, SettingKey, StoreKey, port_device_key
from uae.config.session import (
    Command,
    FloppyCommand,
    OptionCommand,
    ReportValues,
    WriteProtectCommand,
)

FLOPPY_DRIVES = range(4)
# The swap list's places, the UAE options diskimage0 to diskimage19 (the core's MAX_SPARE_DRIVES).
SWAP_LIST_SIZE = 20
SWAP_LIST_KEYS = tuple(f"diskimage{index}" for index in range(SWAP_LIST_SIZE))
# The options whose values are media paths: the floppy drives and the swap list.
MEDIA_KEYS = frozenset([*(f"floppy{drive}" for drive in FLOPPY_DRIVES), *SWAP_LIST_KEYS])
DRIVE_DISABLED = "-1"


def disabled_drive_reason(drive: int) -> str:
    return f"DF{drive} is disabled; enable it first"


def last_value(values: ReportValues, key: str) -> str | None:
    """The key's last value in a report (UAE reads a repeated key's last line), or None."""
    key_values = values.get(key)
    return key_values[-1] if key_values else None


class LiveOperation(Protocol):
    @property
    def keys(self) -> frozenset[StoreKey]:
        """The UAE options the operation owns."""

    def check(self, applied: ReportValues, after: Configuration, keys: Sequence[str]) -> str | None:
        """Why the operation cannot do an edit of these keys (after: the store with the edit
        applied), or None."""

    def command(self, key: str, value: str) -> Command:
        """The command that sets the key to the value in the session."""


class FloppyOperation:
    """Inserts an image into a drive the session has enabled, or ejects one (never refused)."""

    keys = frozenset(f"floppy{drive}" for drive in FLOPPY_DRIVES)

    def check(self, applied: ReportValues, after: Configuration, keys: Sequence[str]) -> str | None:
        for key in keys:
            if not after.get(key):
                continue
            drive = _drive(key)
            type_key = f"floppy{drive}type"
            # An insertion needs the drive enabled in both the store and the session: the report
            # has a disable only a frame after its processed outcome.
            if DRIVE_DISABLED in (after.get(type_key), last_value(applied, type_key)):
                return disabled_drive_reason(drive)
        return None

    def command(self, key: str, value: str) -> Command:
        return FloppyCommand(_drive(key), value)


class ProvisionalOperation:
    """Sets one option; processed ends its request."""

    def __init__(self, key: str) -> None:
        self.key = key
        self.keys = frozenset((key,))

    def check(self, applied: ReportValues, after: Configuration, keys: Sequence[str]) -> str | None:
        return None

    def command(self, key: str, value: str) -> Command:
        return OptionCommand(key, value)


class WriteProtectOperation(ProvisionalOperation):
    """A drive's write protection, sent as the drive's write protection command (which reinserts
    the disk)."""

    def command(self, key: str, value: str) -> Command:
        return WriteProtectCommand(_drive(key), value == "true")


def _drive(key: str) -> int:
    return int(key[len("floppy")])


PORTS = range(2)
AUTO_DEVICE = "auto"


class DeviceAssignment(Protocol):
    def set_port_device(self, port: int, device: str) -> None:
        """Connects the device (a device's name, "none", or AUTO_DEVICE for the one the assignment
        chooses) to the joystick port."""


class PortDeviceOperation:
    """The joystick ports' devices (the FS-UAE settings joystick_port_<n>), set in the device
    assignment; never refused. Not the ports' modes: FS-UAE cannot switch a port's mode yet."""

    _ports = {SettingKey(port_device_key(port)): port for port in PORTS}
    keys: frozenset[StoreKey] = frozenset(_ports)

    def check(
        self, applied: ReportValues, after: Configuration, keys: Sequence[StoreKey]
    ) -> str | None:
        return None

    def assign(self, devices: DeviceAssignment, key: SettingKey, value: str) -> None:
        """Sets the port's device ("": the one the assignment chooses)."""
        devices.set_port_device(self._ports[key], value or AUTO_DEVICE)


Operation = LiveOperation | PortDeviceOperation

LIVE_OPERATIONS: tuple[Operation, ...] = (
    FloppyOperation(),
    *(ProvisionalOperation(f"floppy{drive}type") for drive in FLOPPY_DRIVES),
    *(WriteProtectOperation(f"floppy{drive}wp") for drive in FLOPPY_DRIVES),
    *(ProvisionalOperation(f"floppy{drive}sound") for drive in FLOPPY_DRIVES),
    ProvisionalOperation("floppy_speed"),
    PortDeviceOperation(),
)

_BY_KEY = {key: operation for operation in LIVE_OPERATIONS for key in operation.keys}


def operation_for(key: StoreKey) -> Operation | None:
    """The live operation that owns the UAE option or FS-UAE setting, or None."""
    return _BY_KEY.get(key)
