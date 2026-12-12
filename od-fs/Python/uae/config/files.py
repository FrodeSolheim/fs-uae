"""Reading and writing configuration files: .fs-uae (format version 5, and FS-UAE 3's files
without a version) and .uae.

A version 5 .fs-uae file has an [fs-uae] section with the version, the base model and FS-UAE's own
keys, and an [uae] section with the other explicit UAE options, written as in a .uae file (in order,
keys may repeat). Version 5 may differ from FS-UAE 3's files; those are read and converted.
"""

import logging
from dataclasses import dataclass, field
from typing import Literal

from uae.config.basemodels import base_models, parse_uae_text
from uae.config.configuration import (
    FS_SETTING_KEYS,
    PORT_DEVICE_KEYS,
    Append,
    Configuration,
    Edit,
    Op,
    Replace,
    Revert,
    Set,
    SetSetting,
    is_auto_device,
)
from uae.config.pathoptions import rebased_options, rebased_settings, with_slashes
from uae.config.root import comparable_path, is_uae_file
from uae.options.blacklisted import blacklisted_uae_options

logger = logging.getLogger(__name__)

FORMAT_VERSION = "5"

Format = Literal["fs-uae", "uae"]

# [fs-uae] keys for UAE options, written instead of an [uae] line when the option occurs once.
_FS_UAE_KEYS_FOR_OPTIONS = {
    "floppy0": "floppy_drive_0",
    "floppy1": "floppy_drive_1",
}
_OPTIONS_FOR_FS_UAE_KEYS = {v: k for k, v in _FS_UAE_KEYS_FOR_OPTIONS.items()}

# Sections FS-UAE 3 and FS-UAE Launcher files use for FS-UAE's keys.
_FS_UAE_SECTIONS = ("fs-uae", "config")


@dataclass
class LoadedConfiguration:
    configuration: Configuration
    # What could not be read: unsupported keys, unknown models and so on.
    warnings: list[str] = field(default_factory=list)


def _model_id(value: str, warnings: list[str]) -> str:
    """The base model for an amiga_model value. FS-UAE 3's variants (A1200/020 and the like) get
    their model's base model, with a warning, since the first cut has no variants."""
    for model in base_models():
        if model.id.lower() == value.lower():
            return model.id
    family = value.split("/", 1)[0]
    for model in base_models():
        if model.id.lower() == family.lower():
            warnings.append(f"amiga_model {value} is read as {model.id}")
            return model.id
    warnings.append(f"Unknown amiga_model {value}; using A500")
    return "A500"


def parse_fs_uae(text: str) -> LoadedConfiguration:
    """A .fs-uae file of format version 5, or of FS-UAE 3 (no version)."""
    warnings: list[str] = []
    fs_keys: list[tuple[str, str]] = []
    uae_lines: list[tuple[str, str]] = []
    section = ""
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            if section != "uae" and section not in _FS_UAE_SECTIONS:
                warnings.append(f"Line {number}: unknown section [{section}] is ignored")
            continue
        if "=" not in line:
            warnings.append(f"Line {number}: not a setting: {line}")
            continue
        key, value = line.split("=", 1)
        key = key.strip().lower()
        value = value.strip()
        if section == "uae":
            uae_lines.append((key, value))
        elif section in _FS_UAE_SECTIONS:
            # FS-UAE 3's way of giving UAE options, in any version.
            if key.startswith("uae_"):
                uae_lines.append((key[4:], value))
            else:
                fs_keys.append((key, value))

    values = dict(fs_keys)
    version = values.get("version")
    if version is not None and version != FORMAT_VERSION:
        warnings.append(f"Unknown format version {version}; read as version {FORMAT_VERSION}")

    config = Configuration(_model_id(values.get("amiga_model", "A500"), warnings))
    ops: list[Op] = []
    for key, value in fs_keys:
        if key in ("version", "amiga_model"):
            continue
        if key in _OPTIONS_FOR_FS_UAE_KEYS:
            ops.append(Set(_OPTIONS_FOR_FS_UAE_KEYS[key], value))
        elif key in PORT_DEVICE_KEYS and is_auto_device(value):
            # The device FS-UAE chooses: implicit.
            continue
        elif key in FS_SETTING_KEYS:
            ops.append(SetSetting(key, value))
        elif key == "whdload":
            # FS-UAE 5's earlier WHDLoad key (whdload = 1), before whdload_args.
            warnings.append(
                "whdload is replaced by whdload_args (the slave and its arguments); "
                "choose the WHDLoad archive again to fill them in"
            )
        else:
            warnings.append(f"{key} is not supported yet and is left out")
    # A key given once replaces the value an [fs-uae] key gave it; a repeated key is a list.
    counts: dict[str, int] = {}
    for key, _ in uae_lines:
        counts[key] = counts.get(key, 0) + 1
    ops += [Revert(k) for k, n in counts.items() if n > 1]
    for key, value in uae_lines:
        ops.append(Append(key, value) if counts[key] > 1 else Set(key, value))
    config.apply(Edit(tuple(ops)))
    for warning in warnings:
        logger.warning("%s", warning)
    return LoadedConfiguration(config, warnings)


def format_fs_uae(config: Configuration) -> str:
    """A .fs-uae file of format version 5 with the configuration's explicit settings; the same
    configuration is always written the same way."""
    explicit = config.explicit_options
    counts: dict[str, int] = {}
    for key, _ in explicit:
        counts[key] = counts.get(key, 0) + 1

    lines = ["[fs-uae]", f"version = {FORMAT_VERSION}", f"amiga_model = {config.base_model.id}"]
    as_fs_keys = {k for k in _FS_UAE_KEYS_FOR_OPTIONS if counts.get(k) == 1}
    for option_key, fs_key in _FS_UAE_KEYS_FOR_OPTIONS.items():
        if option_key in as_fs_keys:
            lines.append(f"{fs_key} = {config.get(option_key) or ''}".rstrip())
    fs_settings = config.explicit_fs_settings
    for key in FS_SETTING_KEYS:
        if key in fs_settings:
            lines.append(f"{key} = {fs_settings[key]}")

    uae_lines = [f"{k} = {v}".rstrip() for k, v in explicit if k not in as_fs_keys]
    if uae_lines:
        lines += ["", "[uae]", *uae_lines]
    return "\n".join(lines) + "\n"


def parse_uae(text: str) -> LoadedConfiguration:
    """A .uae file, with the base model that leaves the fewest explicit options. The header lines
    (config_*) and the options FS-UAE leaves out when loading a .uae file are dropped, as when one
    is started. On Linux and macOS, `\\` in the paths of path options becomes `/`."""
    options = [
        (k, v)
        for k, v in with_slashes(parse_uae_text(text))
        if not k.startswith("config_") and k not in blacklisted_uae_options
    ]
    return LoadedConfiguration(Configuration.from_options(options))


def format_uae(config: Configuration) -> str:
    """A .uae file with every option (the expanded options). FS-UAE settings with no UAE equivalent
    (the joystick port modes, the WHDLoad archive) have no place in it and are left out."""
    return "".join(f"{k}={v}\n" for k, v in config.expand())


def uae_file_options(text: str) -> list[tuple[str, str]]:
    """The options of a .uae file as they are sent when it is started. Unlike parse_uae, it keeps
    the values unstripped and every line with "=" (config_* included); `\\` in paths becomes `/`
    as in parse_uae."""
    options: list[tuple[str, str]] = []
    for line in text.split("\n"):
        key, sep, value = line.strip().partition("=")
        if sep:
            options.append((key.strip().lower(), value))
    return with_slashes(options)


def read_configuration_text(path: str) -> str:
    """A configuration file's text, read as UTF-8 (invalid bytes replaced)."""
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def load_configuration(path: str) -> tuple[LoadedConfiguration, Format]:
    text = read_configuration_text(path)
    if is_uae_file(path):
        return parse_uae(text), "uae"
    return parse_fs_uae(text), "fs-uae"


def load_uae_file(path: str) -> tuple[LoadedConfiguration, list[tuple[str, str]]]:
    """A .uae file loaded as load_configuration loads it, and its options as they are sent when it
    is started (uae_file_options), from one read of the file."""
    text = read_configuration_text(path)
    return parse_uae(text), uae_file_options(text)


def rebase_paths(config: Configuration, old_base: str | None, new_base: str) -> Edit | None:
    """The edit that keeps what the configuration's relative paths mean when its base directory
    becomes new_base (it is saved to a file with another base directory): each relative path in a
    path option and a path setting, relative to old_base, is written again for new_base (`./` when
    the file is under it, else absolute). None when no path changes: the base directory is the
    same, or the configuration has no base directory to resolve its relative paths against."""
    if old_base is None or comparable_path(old_base) == comparable_path(new_base):
        return None
    explicit = config.explicit_options
    options = rebased_options(explicit, old_base, new_base)
    settings = config.explicit_fs_settings
    new_settings = rebased_settings(settings, old_base, new_base)
    if options == explicit and new_settings == settings:
        return None
    return Edit.of(Replace(config.base_model.id, tuple(options), tuple(new_settings.items())))


def save_configuration(config: Configuration, path: str, format: Format) -> None:
    text = format_uae(config) if format == "uae" else format_fs_uae(config)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
