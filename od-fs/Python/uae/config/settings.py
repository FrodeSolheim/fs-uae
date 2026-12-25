"""The settings the configuration window shows, as views over a configuration's UAE options and
FS-UAE settings (derived settings). Each declares the keys it reads, gets its value from the
configuration, is explicit when any of its options is, and returns edits that the caller applies:
a setting writes nothing itself."""

import logging
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from uae.config.basemodels import get_base_model
from uae.config.configuration import (
    Configuration,
    Edit,
    KeySet,
    Op,
    Revert,
    RevertSetting,
    Set,
    SetSetting,
    default_fs_setting,
    is_auto_device,
    port_device_key,
    port_mode_key,
)
from uae.config.configurationview import ConfigurationView
from uae.config.liveoperations import (
    DRIVE_DISABLED,
    SWAP_LIST_KEYS,
    SWAP_LIST_SIZE,
    last_value,
)

# Model-independent options: UAE options with the same value in every base model (a test checks the
# tables). A line at that value pins nothing, since no model change can change it, so choosing that
# value removes the line, and a setting made only of these options is not marked explicit in the
# window (no Default button). A line a file has at that value stays until the setting is chosen.
MODEL_INDEPENDENT_OPTIONS = frozenset({"ntsc"})


def is_model_independent(keys: KeySet) -> bool:
    """Whether a setting's keys are all model-independent options."""
    return (
        bool(keys.options)
        and keys.options <= MODEL_INDEPENDENT_OPTIONS
        and not keys.option_prefixes
        and not keys.settings
        and not keys.everything
    )


def option_edit(config: Configuration, key: str, value: str) -> Edit:
    """Sets a UAE option; a model-independent option at the base model's value is reverted."""
    if key in MODEL_INDEPENDENT_OPTIONS and value == config.base_value(key):
        return Edit.of(Revert(key))
    return Edit.of(Set(key, value))


PortMode = Literal["nothing", "mouse", "joystick", "cd32 gamepad"]
PORT_MODES: tuple[PortMode, ...] = ("nothing", "mouse", "joystick", "cd32 gamepad")


# A floppy drive's type when it is enabled by choosing an image: 3.5" DD.
DRIVE_ENABLED = "0"


class FloppyDrive:
    """A floppy drive's image path; "" is an empty drive."""

    def __init__(self, drive: int) -> None:
        self.drive = drive
        self.key = f"floppy{drive}"
        self.type_key = f"floppy{drive}type"
        self.keys = KeySet.of(options=(self.key, self.type_key))

    def get(self, config: Configuration) -> str:
        return config.get(self.key) or ""

    def edit(self, config: Configuration, path: str) -> Edit:
        if not path:
            # Ejected: the base model's floppy, if it has one, is replaced by an empty drive.
            if config.base_value(self.key):
                return Edit.of(Set(self.key, ""))
            return Edit.of(Revert(self.key))
        # A disabled drive (by the base model or the user) is enabled as a 3.5" DD drive. While
        # live, only a drive the session has disabled: the live configuration refuses that edit, and
        # an insertion into a drive the session has enabled is the image alone.
        if self._is_disabled(config):
            return Edit.of(Set(self.key, path), Set(self.type_key, DRIVE_ENABLED))
        return Edit.of(Set(self.key, path))

    def status_text(self, view: ConfigurationView, otherwise: str = "") -> str:
        """What the drive's row says of it: "Inserting" or "Ejecting" while its image is requested,
        else otherwise (a reason, or nothing)."""
        if view.status(self.key) == "requested":
            return "Inserting" if view.get(self.key) else "Ejecting"
        return otherwise

    def _is_disabled(self, config: Configuration) -> bool:
        if config.live is not None:
            return last_value(config.live.applied, self.type_key) == DRIVE_DISABLED
        return config.get(self.type_key) == DRIVE_DISABLED

    def drive_type(self, config: Configuration) -> str:
        """The drive's type (DRIVE_DISABLED: disabled)."""
        return config.get(self.type_key) or ""

    def type_edit(self, config: Configuration, drive_type: str) -> Edit:
        """Sets the drive's type; DRIVE_DISABLED disables it (ejecting first)."""
        if drive_type == DRIVE_DISABLED:
            return self.disable_edit(config)
        return self.enable_edit(config, drive_type)

    def disable_edit(self, config: Configuration) -> Edit:
        """Disables the drive, ejecting first: the drive reset that the type change causes in the
        session then finds the drive empty."""
        return Edit.combine(self.edit(config, ""), Edit.of(Set(self.type_key, DRIVE_DISABLED)))

    def enable_edit(self, config: Configuration, drive_type: str = DRIVE_ENABLED) -> Edit:
        """Enables the drive, as a 3.5" DD drive unless another type is given."""
        return Edit.of(Set(self.type_key, drive_type))

    def is_explicit(self, config: Configuration) -> bool:
        return config.is_explicit(self.key) or config.is_explicit(self.type_key)

    def revert_edit(self, config: Configuration) -> Edit:
        return Edit.of(Revert(self.key), Revert(self.type_key))


class SwapList:
    """The swap list: the disks a floppy drive's Insert offers, in order (the UAE options
    diskimage0 to diskimage19; an empty place is skipped)."""

    keys = KeySet.of(options=SWAP_LIST_KEYS)

    def get(self, config: Configuration) -> list[str]:
        return [path for key in SWAP_LIST_KEYS if (path := config.get(key))]

    def edit(self, config: Configuration, paths: Sequence[str]) -> Edit:
        """The swap list with these disks, in this order, in the first places (at most
        SWAP_LIST_SIZE), and the other places removed."""
        if len(paths) > SWAP_LIST_SIZE:
            raise ValueError(f"A swap list has at most {SWAP_LIST_SIZE} disks, not {len(paths)}")
        ops: list[Op] = [Set(key, path) for key, path in zip(SWAP_LIST_KEYS, paths, strict=False)]
        ops.extend(Revert(key) for key in SWAP_LIST_KEYS[len(paths) :] if config.is_explicit(key))
        return Edit(tuple(ops))

    def is_explicit(self, config: Configuration) -> bool:
        return any(config.is_explicit(key) for key in SWAP_LIST_KEYS)

    def revert_edit(self, config: Configuration) -> Edit:
        return Edit(tuple(Revert(key) for key in SWAP_LIST_KEYS))


# The base models with a CD-ROM drive and no floppy drives.
CD_MODELS = frozenset({"CD32", "CDTV"})


class CDDrive:
    """A CD-ROM drive's image (the UAE option cdimage<n>); "" is an empty drive."""

    def __init__(self, drive: int) -> None:
        self.drive = drive
        self.key = f"cdimage{drive}"
        self.keys = KeySet.of(options=(self.key,))

    def get(self, config: Configuration) -> str:
        """The image's path, without the options the core writes after it (",image" and the
        like, after a comma that comes after the file name's extension)."""
        value = config.get(self.key) or ""
        if value.startswith('"'):
            end = value.find('"', 1)
            return value[1:end] if end > 0 else value[1:]
        comma = value.rfind(",")
        if comma >= 0 and comma > value.rfind("."):
            value = value[:comma]
        return "" if value in ("empty", ".", "autodetect") else value

    def edit(self, config: Configuration, path: str) -> Edit:
        if not path:
            if config.base_value(self.key):
                return Edit.of(Set(self.key, ""))
            return Edit.of(Revert(self.key))
        return Edit.of(Set(self.key, path))

    def is_explicit(self, config: Configuration) -> bool:
        return config.is_explicit(self.key)

    def revert_edit(self, config: Configuration) -> Edit:
        return Edit.of(Revert(self.key))


class UAEOption:
    """A setting that is one UAE option."""

    def __init__(self, key: str) -> None:
        self.key = key
        self.keys = KeySet.of(options=(key,))

    def get(self, config: Configuration) -> str:
        return config.get(self.key) or ""

    def edit(self, config: Configuration, value: str) -> Edit:
        return option_edit(config, self.key, value)

    def is_explicit(self, config: Configuration) -> bool:
        return config.is_explicit(self.key)

    def revert_edit(self, config: Configuration) -> Edit:
        return Edit.of(Revert(self.key))


class FloppyDriveSettings:
    """A floppy drive's image, type and write protection, explicit and reverted together."""

    def __init__(self, drive: int) -> None:
        self.drive = FloppyDrive(drive)
        self.write_protection = UAEOption(f"floppy{drive}wp")
        self.keys = self.drive.keys.union(self.write_protection.keys)

    def is_write_protected(self, config: Configuration) -> bool:
        return self.write_protection.get(config) == "true"

    def write_protection_edit(self, config: Configuration, protected: bool) -> Edit:
        return self.write_protection.edit(config, "true" if protected else "false")

    def is_explicit(self, config: Configuration) -> bool:
        return self.drive.is_explicit(config) or self.write_protection.is_explicit(config)

    def revert_edit(self, config: Configuration) -> Edit:
        return Edit.combine(
            self.drive.revert_edit(config), self.write_protection.revert_edit(config)
        )


class FSUAESetting:
    """A setting that is one FS-UAE setting."""

    def __init__(self, key: str) -> None:
        self.key = key
        self.keys = KeySet.of(settings=(key,))

    def is_explicit(self, config: Configuration) -> bool:
        return config.is_fs_setting_explicit(self.key)

    def revert_edit(self, config: Configuration) -> Edit:
        return Edit.of(RevertSetting(self.key))


class HardDrive(FSUAESetting):
    """A hard drive's path (FS-UAE 3's hard_drive_<n>); "" is no hard drive. Only a WHDLoad archive
    for now."""

    def __init__(self, drive: int) -> None:
        super().__init__(f"hard_drive_{drive}")
        self.drive = drive

    def get(self, config: Configuration) -> str:
        return config.get_fs_setting(self.key)

    def edit(self, config: Configuration, path: str) -> Edit:
        return Edit.of(SetSetting(self.key, path))


class WHDLoadArguments(FSUAESetting):
    """The WHDLoad game on DH0 that the configuration boots, as FS-UAE Launcher's whdload_args: the
    slave (a file name found anywhere on the drive, or a path from its root), then WHDLoad's
    arguments, such as "Game.slave PRELOAD". "" boots no WHDLoad game (the archive is mounted as it
    is). Filled in from the archive when one is chosen (detect_whdload_arguments in
    fsuae/whdload/runpreparation.py)."""

    def __init__(self) -> None:
        super().__init__("whdload_args")

    def get(self, config: Configuration) -> str:
        return config.get_fs_setting(self.key)

    def edit(self, config: Configuration, arguments: str) -> Edit:
        return Edit.of(SetSetting(self.key, arguments))


class WHDLoadVersion(FSUAESetting):
    """The WHDLoad version the WHDLoad game on DH0 runs with, as FS-UAE Launcher's whdload_version
    (a configuration's, which the game database sets for some games): "" for FS-UAE's default
    (DEFAULT_WHDLOAD_VERSION in fsuae/whdload/runpreparation.py)."""

    def __init__(self) -> None:
        super().__init__("whdload_version")

    def get(self, config: Configuration) -> str:
        return config.get_fs_setting(self.key)

    def edit(self, config: Configuration, version: str) -> Edit:
        return Edit.of(SetSetting(self.key, version))


class SharedVolume(FSUAESetting):
    """Whether the configuration mounts the data folder's Shared folder as the volume Shared: when
    it starts, after its other hard drives (shared_volume = 1): not a hard drive with a path, so the
    configuration means the Shared folder wherever the data folder is. A configuration with a
    volume of that name of its own keeps it instead (uae/config/volumes.py)."""

    def __init__(self) -> None:
        super().__init__("shared_volume")

    def get(self, config: Configuration) -> bool:
        return config.get_fs_setting(self.key) == "1"

    def edit(self, config: Configuration, on: bool) -> Edit:
        return Edit.of(SetSetting(self.key, "1") if on else RevertSetting(self.key))


# What FS-UAE 5 starts WHDLoad archives with, as FS-UAE Launcher did (its A1200 model with
# fast_memory = 8192): the A1200 base model as it is (cycle-exact, 24-bit addressing, 2 MB chip
# memory) with 8 MB Zorro II fast memory, as explicit options on it (also in
# od-fs/Python/fsuae/whdload/runpreparation.py). Until a configuration is made for each game from
# its archive. Not cycle-exact (with 32 MB Zorro III memory, as before 2026-11-28), Sierra's games
# (Space Quest 4, with JOTD's slaves) exit during their intro, and WHDLoad with them.
WHDLOAD_MODEL_ID = "A1200"
WHDLOAD_OPTIONS = (("fastmem_size", "8"),)


def whdload_configuration(archive_path: str, arguments: str) -> Configuration:
    """A new configuration that boots this WHDLoad archive with these WHDLoad arguments (the slave
    and its arguments, WHDLoadArguments)."""
    config = Configuration(WHDLOAD_MODEL_ID)
    config.apply(Edit(tuple(Set(key, value) for key, value in WHDLOAD_OPTIONS)))
    config.apply(whdload_archive_edit(config, archive_path, arguments))
    return config


# What floppy images dropped on the workspace are played on: the Amiga 500, as it is.
FLOPPY_MODEL_ID = "A500"


def floppy_configuration(paths: Sequence[str]) -> Configuration:
    """A new configuration that boots the first of these floppy images from DF0, with all of them
    (the first SWAP_LIST_SIZE) in the swap list."""
    config = Configuration(FLOPPY_MODEL_ID)
    config.apply(
        Edit.combine(
            FloppyDrive(0).edit(config, paths[0]),
            SwapList().edit(config, paths[:SWAP_LIST_SIZE]),
        )
    )
    return config


def whdload_archive_edit(config: Configuration, archive_path: str, arguments: str) -> Edit:
    """The archive on DH0, booted into its WHDLoad game with these WHDLoad arguments (none: not
    booted into it), with what its name asks for."""
    return Edit.combine(
        HardDrive(0).edit(config, archive_path),
        WHDLoadArguments().edit(config, arguments),
        archive_name_edit(config, archive_path),
    )


def is_mt32_archive(archive_path: str) -> bool:
    """Whether the archive's name says the game plays its music on an MT-32 (`_MT32` in WHDLoad
    archive names, for the versions set up for it)."""
    name = os.path.basename(archive_path).upper()
    return "MT32" in name or "MT-32" in name


def is_ntsc_archive(archive_path: str) -> bool:
    """Whether the archive's name says it is an NTSC version (`_NTSC` in WHDLoad archive names).
    WHDLoad opens an NTSC display for it, which needs an NTSC Amiga: the boot drive has no NTSC
    monitor driver for a PAL one."""
    return "NTSC" in os.path.basename(archive_path).upper()


def archive_name_edit(config: Configuration, archive_path: str) -> Edit:
    """What the archive's name asks for: an Auto MT-32 for an MT-32 version, and an NTSC Amiga for
    an NTSC version."""
    edits: list[Edit] = []
    if is_mt32_archive(archive_path):
        edits.append(MidiOutput().edit(config, MIDI_AUTO_MT32))
    if is_ntsc_archive(archive_path):
        edits.append(VideoStandard().edit(config, "ntsc"))
    return Edit.combine(*edits)


VideoStandardName = Literal["pal", "ntsc"]
VIDEO_STANDARDS: tuple[VideoStandardName, ...] = ("pal", "ntsc")


class VideoStandard:
    """PAL or NTSC (the UAE option ntsc, model-independent: PAL is no line)."""

    key = "ntsc"
    keys = KeySet.of(options=(key,))

    def get(self, config: Configuration) -> VideoStandardName:
        return "ntsc" if config.get(self.key) == "true" else "pal"

    def edit(self, config: Configuration, standard: VideoStandardName) -> Edit:
        return option_edit(config, self.key, "true" if standard == "ntsc" else "false")

    def is_explicit(self, config: Configuration) -> bool:
        return config.is_explicit(self.key)

    def revert_edit(self, config: Configuration) -> Edit:
        return Edit.of(Revert(self.key))


CPU_MODELS = ("68000", "68010", "68020", "68030", "68040", "68060")

# The core's chipset compatibility names (cscompa in cfgfile.cpp); "-" is none.
CHIPSET_COMPATIBILITIES = (
    "-",
    "Generic",
    "CDTV",
    "CDTV-CR",
    "CD32",
    "A500",
    "A500+",
    "A600",
    "A1000",
    "A1200",
    "A2000",
    "A3000",
    "A3000T",
    "A4000",
    "A4000T",
    "Velvet",
    "Casablanca",
    "DraCo",
)


class PortDevice(FSUAESetting):
    """The host device connected to a joystick port (FS-UAE 3's joystick_port_<n>): a device's
    name, NO_DEVICE, or "" for the device FS-UAE chooses (automatic; implicit, so not saved)."""

    NO_DEVICE = "none"

    def __init__(self, port: int) -> None:
        super().__init__(port_device_key(port))
        self.port = port
        # The other port's device too, which an edit takes the device from.
        self.keys = KeySet.of(settings=(self.key, port_device_key(1 - port)))

    def get(self, config: Configuration) -> str:
        value = config.get_fs_setting(self.key)
        return "" if is_auto_device(value) else value

    def edit(self, config: Configuration, device: str) -> Edit:
        """Connects the device; a device the other port has is taken from it (that port reverts
        to the device FS-UAE chooses), in the same edit."""
        # Automatic means that FS-UAE chooses, so it is a revert.
        if is_auto_device(device):
            return self.revert_edit(config)
        other = PortDevice(1 - self.port)
        if device != self.NO_DEVICE and other.get(config) == device:
            return Edit.of(SetSetting(self.key, device), RevertSetting(other.key))
        return Edit.of(SetSetting(self.key, device))


class JoystickPort(FSUAESetting):
    """What is connected to a joystick port (FS-UAE 3's joystick_port_<n>_mode)."""

    def __init__(self, port: int) -> None:
        super().__init__(port_mode_key(port))
        self.port = port

    def get(self, config: Configuration) -> PortMode:
        value = config.get_fs_setting(self.key)
        for mode in PORT_MODES:
            if mode == value:
                return mode
        return "nothing"

    def edit(self, config: Configuration, mode: PortMode) -> Edit:
        return Edit.of(SetSetting(self.key, mode))


# The controller a joystick port gets on a model, of the two that only differ by the model.
CONTROLLER_MODES: tuple[PortMode, ...] = ("joystick", "cd32 gamepad")


def model_edit(config: Configuration, model_id: str) -> Edit:
    """The edit that makes model_id the base model. The other settings are kept, the joystick ports
    too, but a port set to a joystick or a CD32 gamepad gets the one the model has (a CD32 gamepad
    on the CD32, a joystick on the others), implicit when it is the model's default for the port.
    Implicit port modes follow the model by themselves."""
    model = get_base_model(model_id)
    controller: PortMode = "cd32 gamepad" if model.id == "CD32" else "joystick"
    ops: list[Op] = []
    for port in (0, 1):
        key = port_mode_key(port)
        mode = config.explicit_fs_settings.get(key)
        if mode not in CONTROLLER_MODES or mode == controller:
            continue
        if default_fs_setting(model, key) == controller:
            ops.append(RevertSetting(key))
        else:
            ops.append(SetSetting(key, controller))
    return Edit.of(*ops, base_model=model.id)


class SoundBoards:
    """The sound boards in a configuration, of those the emulation core has (names as in their
    options, <name>_rom_file). Every sound board is single only in the core, so a board is either
    in the configuration or not."""

    def __init__(self, board_names: Sequence[str]) -> None:
        self.board_names = tuple(board_names)
        self.keys = KeySet.of(option_prefixes=(f"{name}_rom" for name in self.board_names))

    def get(self, config: Configuration) -> list[str]:
        return [name for name in self.board_names if config.get(f"{name}_rom_file")]

    def add_edit(self, config: Configuration, name: str) -> Edit:
        if config.get(f"{name}_rom_file"):
            return Edit()
        return Edit.of(Set(f"{name}_rom_file", ":ENABLED"))

    def remove_edit(self, config: Configuration, name: str) -> Edit:
        """Reverts a board the user added; disables one the base model has."""
        ops: list[Op] = [Revert(key) for key in config.explicit_keys(f"{name}_rom")]
        if config.base_value(f"{name}_rom_file"):
            ops.append(Set(f"{name}_rom_file", ""))
        return Edit(tuple(ops))

    def is_explicit(self, config: Configuration) -> bool:
        return any(config.explicit_keys(f"{name}_rom") for name in self.board_names)

    def revert_edit(self, config: Configuration) -> Edit:
        return Edit(
            tuple(
                Revert(key)
                for name in self.board_names
                for key in config.explicit_keys(f"{name}_rom")
            )
        )


# The MIDI output, as WinUAE's: a host MIDI device's name, or a built-in synthesizer (MIDI_MT32,
# MIDI_CM32L; midiemu.cpp). The core sends the serial port's data there when the Amiga sets the MIDI
# rate (od-fs/parser_fs.cpp, setbaud).
MIDI_OUTPUT_KEY = "fs.midiout_device_name"
MIDI_MT32 = "Munt MT-32"
MIDI_CM32L = "Munt CM-32L"
# The Auto outputs, FS-UAE's own: what the game plays its music on, without a device. They are
# resolved when the configuration starts to the output FS-UAE's global settings choose for it
# (resolve_midi_output), so the core never sees them. WinUAE never reads FS-UAE's option.
MIDI_AUTO_MT32 = "auto:mt32"
MIDI_AUTO_GENERAL_MIDI = "auto:gm"
MIDI_AUTO_OUTPUTS = (MIDI_AUTO_MT32, MIDI_AUTO_GENERAL_MIDI)
# Read, and replaced when the MIDI output changes: WinUAE's option in a .uae file, and the serial
# port with MIDI devices that FS-UAE 5 used before (fs.serial_port=midi:<output>[,<input>]).
WINUAE_MIDI_OUTPUT_KEY = "win32.midiout_device_name"
SERIAL_PORT_KEY = "fs.serial_port"
SERIAL_MIDI_PREFIX = "midi:"
MIDI_NONE = "none"
_NO_MIDI_OUTPUT = ("", MIDI_NONE)


def _named_output(config: Configuration, key: str) -> str:
    """The MIDI output a key names, or "" for none."""
    value = config.get(key) or ""
    if key == SERIAL_PORT_KEY:
        if not value.startswith(SERIAL_MIDI_PREFIX):
            return ""
        value = value[len(SERIAL_MIDI_PREFIX) :].split(",", 1)[0]
    return "" if value.lower() in _NO_MIDI_OUTPUT else value


class MidiOutput:
    """Where MIDI from the serial port goes: "" (nowhere), MIDI_MT32 or MIDI_CM32L (the built-in
    synthesizers) or a host MIDI output device's name."""

    keys = KeySet.of(options=(MIDI_OUTPUT_KEY, WINUAE_MIDI_OUTPUT_KEY, SERIAL_PORT_KEY))

    def get(self, config: Configuration) -> str:
        for key in (MIDI_OUTPUT_KEY, WINUAE_MIDI_OUTPUT_KEY, SERIAL_PORT_KEY):
            output = _named_output(config, key)
            if output:
                return output
        return ""

    def edit(self, config: Configuration, output: str) -> Edit:
        """Sets the output in place, and reverts the other keys that name one (the core reads
        them too); "" is an explicit none (the core reads it as no device). Choosing the explicit
        output changes nothing."""
        if self.is_explicit(config) and self.get(config) == output:
            return Edit()
        return Edit.of(
            Set(MIDI_OUTPUT_KEY, output or MIDI_NONE),
            *(
                Revert(key)
                for key in (WINUAE_MIDI_OUTPUT_KEY, SERIAL_PORT_KEY)
                if _named_output(config, key)
            ),
        )

    def is_explicit(self, config: Configuration) -> bool:
        return (
            config.is_explicit(MIDI_OUTPUT_KEY)
            or config.is_explicit(WINUAE_MIDI_OUTPUT_KEY)
            or self._is_midi_port_explicit(config)
        )

    def _is_midi_port_explicit(self, config: Configuration) -> bool:
        if not config.is_explicit(SERIAL_PORT_KEY):
            return False
        return (config.get(SERIAL_PORT_KEY) or "").startswith(SERIAL_MIDI_PREFIX)

    def _other_keys(self, config: Configuration) -> list[str]:
        keys = [WINUAE_MIDI_OUTPUT_KEY]
        if self._is_midi_port_explicit(config):
            keys.append(SERIAL_PORT_KEY)
        return keys

    def revert_edit(self, config: Configuration) -> Edit:
        return Edit.of(Revert(MIDI_OUTPUT_KEY), *(Revert(k) for k in self._other_keys(config)))


# The global settings (fsuae/services/settingsservice.py) that choose the Auto outputs' devices: an
# output as MidiOutput has them, MIDI_NONE, or "" for the default. FS-UAE 4's names, where "" chose
# an external Munt or FluidSynth by its device name.
MT32_DEVICE_SETTING = "midi_mt32_device"
GENERAL_MIDI_DEVICE_SETTING = "midi_out_device"
# PortMidi's default output device, as the core reads it (od-fs/midi.cpp).
MIDI_DEFAULT_DEVICE = "default"


class GlobalSettings(Protocol):
    def get(self, key: str) -> str:
        """The global setting's value, or "" for its default."""
        ...


# The global setting (FS-UAE 3's initial_input_grab) that, set to 0, stops an emulation session from
# grabbing the input (the mouse) when it starts, and the configuration key (FS-UAE's own) that
# overrides it for a configuration.
INITIAL_INPUT_GRAB_SETTING = "initial_input_grab"
INITIAL_INPUT_GRAB_KEY = "fs.initial_input_grab"

# The values of a yes/no option that mean no (UAE's and FS-UAE 3's), compared in lowercase.
_NO_VALUES = ("0", "false", "no", "off")


def initial_input_grab(
    setting: Callable[[str], str], config_value: str | None = None, magic_mouse: str | None = None
) -> bool:
    """Whether a session grabs the input when it starts: the configuration's value
    (fs.initial_input_grab) when it has one, else the global setting (setting gives its value, ""
    when not set), on unless 0 (or false, no, off). Mouse
    integration (UAE's magic_mouse) turns it off: the mouse reaches the Amiga without the grab."""
    if magic_mouse is not None and magic_mouse.strip().lower() in ("1", "true", "yes"):
        return False
    value = config_value.strip() if config_value is not None else ""
    if not value:
        value = setting(INITIAL_INPUT_GRAB_SETTING).strip()
    return value.lower() not in _NO_VALUES


# The global setting, and FS-UAE's own option in a configuration, for whether the area fit shows the
# area in whole steps (fs/emu/layout.h): the user's choice, not the data's.
INTEGER_SCALING_SETTING = "integer_scaling"
INTEGER_SCALING_KEY = "fs.integer_scaling"


def integer_scaling(setting: Callable[[str], str], config_value: str | None = None) -> bool:
    """Whether the area fit shows the area in whole steps: the configuration's value
    (fs.integer_scaling) when it has one, else the global setting (setting gives its value, ""
    when not set), on unless 0 (or false, no, off)."""
    value = config_value.strip() if config_value is not None else ""
    if not value:
        value = setting(INTEGER_SCALING_SETTING).strip()
    return value.lower() not in _NO_VALUES


# The global setting (FS-UAE 3's full_keyboard, also an option there) that, set to 1, starts every
# emulation session in full keyboard emulation (fs/app/main.h), and the configuration key (FS-UAE's
# own) that overrides it for a configuration.
FULL_KEYBOARD_SETTING = "full_keyboard"
FULL_KEYBOARD_KEY = "fs.full_keyboard"

# The values of a yes/no option that mean yes, compared in lowercase.
_YES_VALUES = ("1", "true", "yes", "on")


def full_keyboard(setting: Callable[[str], str], config_value: str | None = None) -> bool:
    """Whether a session starts in full keyboard emulation: the configuration's value
    (fs.full_keyboard) when it has one, else the global setting (setting gives its value, ""
    when not set), off unless 1 (or true, yes, on)."""
    value = config_value.strip() if config_value is not None else ""
    if not value:
        value = setting(FULL_KEYBOARD_SETTING).strip()
    return value.lower() in _YES_VALUES


# The global setting (FS-UAE Launcher's) that, set to 0, stops PRELOAD from being added to WHDLoad
# arguments that do not have it.
WHDLOAD_PRELOAD_SETTING = "whdload_preload"


# The global setting with the WHDLoad version a game runs with when its configuration chooses none
# ("" for FS-UAE's default). Its key is the configuration's (WHDLoadVersion).
WHDLOAD_VERSION_SETTING = "whdload_version"


# The global settings (FS-UAE Launcher's whdload_splash_delay, and two more) for WHDLoad's options
# in S/WHDLoad.prefs: ButtonWait when 1, and SplashDelay and ConfigDelay (1/50 s, -1 for a Start
# button, 0 for no splash window), always written, with their defaults when not set.
WHDLOAD_BUTTON_WAIT_SETTING = "whdload_button_wait"
WHDLOAD_SPLASH_DELAY_SETTING = "whdload_splash_delay"
WHDLOAD_CONFIG_DELAY_SETTING = "whdload_config_delay"

# The delays' defaults (1/50 s): the values in the S/WHDLoad.prefs that comes with WHDLoad (its
# option documentation gives none).
DEFAULT_WHDLOAD_SPLASH_DELAY = 200
DEFAULT_WHDLOAD_CONFIG_DELAY = 400
# The delay that adds a Start button to the splash window and keeps it open until it is pressed.
WHDLOAD_START_BUTTON_DELAY = -1


def whdload_prefs_settings(settings: GlobalSettings) -> tuple[bool, int, int]:
    """ButtonWait, SplashDelay and ConfigDelay for S/WHDLoad.prefs from the global settings."""
    return (
        settings.get(WHDLOAD_BUTTON_WAIT_SETTING) == "1",
        whdload_delay(settings, WHDLOAD_SPLASH_DELAY_SETTING),
        whdload_delay(settings, WHDLOAD_CONFIG_DELAY_SETTING),
    )


def whdload_delay_default(key: str) -> int:
    """The delay setting's default (1/50 s)."""
    if key == WHDLOAD_SPLASH_DELAY_SETTING:
        return DEFAULT_WHDLOAD_SPLASH_DELAY
    return DEFAULT_WHDLOAD_CONFIG_DELAY


def whdload_delay(settings: GlobalSettings, key: str, *, warn: bool = True) -> int:
    """The delay setting's value (1/50 s), as parse_whdload_delay reads it."""
    return parse_whdload_delay(key, settings.get(key), warn=warn)


def parse_whdload_delay(key: str, value: str, *, warn: bool = True) -> int:
    """A value of the delay setting key (1/50 s): its default when it is "", or not a number from
    -1 (logged, unless not warn)."""
    if not value:
        return whdload_delay_default(key)
    try:
        delay = int(value)
    except ValueError:
        delay = -2
    if delay < -1:
        if warn:
            logging.getLogger(__name__).warning(
                "%s = %s is not a number from -1, the default is used", key, value
            )
        return whdload_delay_default(key)
    return delay


def whdload_preload(settings: GlobalSettings) -> bool:
    """Whether PRELOAD is added to WHDLoad arguments that do not have it (as FS-UAE Launcher did,
    unless whdload_preload = 0)."""
    return settings.get(WHDLOAD_PRELOAD_SETTING) != "0"


def adds_preload(arguments: str, preload: bool) -> bool:
    """Whether PRELOAD is added to these WHDLoad arguments when the game starts."""
    return preload and bool(arguments.strip()) and "PRELOAD" not in arguments.upper().split()


@dataclass(frozen=True)
class MidiDefaults:
    """The outputs the Auto outputs stand for."""

    mt32: str = MIDI_MT32
    general_midi: str = MIDI_DEFAULT_DEVICE

    @classmethod
    def from_settings(cls, settings: GlobalSettings) -> "MidiDefaults":
        return cls(
            settings.get(MT32_DEVICE_SETTING) or cls.mt32,
            settings.get(GENERAL_MIDI_DEVICE_SETTING) or cls.general_midi,
        )


def resolve_midi_output(output: str, defaults: MidiDefaults) -> str:
    """The output an Auto output stands for; any other output as it is."""
    if output.lower() == MIDI_AUTO_MT32:
        return defaults.mt32
    if output.lower() == MIDI_AUTO_GENERAL_MIDI:
        return defaults.general_midi
    return output


def resolve_midi_options(
    options: Sequence[tuple[str, str]], defaults: MidiDefaults
) -> list[tuple[str, str]]:
    """The options with the Auto outputs in the MIDI output options resolved, for the core."""
    keys = (MIDI_OUTPUT_KEY, WINUAE_MIDI_OUTPUT_KEY)
    return [
        (key, resolve_midi_output(value, defaults) if key in keys else value)
        for key, value in options
    ]
