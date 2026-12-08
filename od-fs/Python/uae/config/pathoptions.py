"""The path options: the UAE options whose values are, or contain, file paths that the emulation
core resolves against the session's base directory, and FS-UAE's search paths (fs.*_path). It
follows the core's options (the audit in the plan Configuration paths.md); win32.* and amiberry.*
options are not read and are not path options.

On Linux and macOS, `\\` in the path of a path option in a .uae file separates folders: loading a
.uae file makes it a `/` (with_slashes), in a hard drive option only in its path field. Saving a
configuration to a file with another base directory writes the relative paths of its path options
again against the new one (rebased_options), also the paths that the backslash rule leaves alone: a
hard file's filesystem handler and geometry file, the uaehfN path sub-options (uaehfN_root and the
like) and the load files of ROM and RAM boards (file= in their _options).
"""

import ntpath
import posixpath
import re
import sys
from collections.abc import Callable, Mapping
from types import ModuleType
from typing import NamedTuple

from uae.config.basemodels import Option

# Options whose whole value is a path.
_VALUE_KEYS = frozenset(
    {
        "kickstart_rom_file",
        "kickstart_ext_rom_file",
        "kickstart_ext_rom_file2",
        "cart_file",
        "picassoiv_rom_file",
        "flash_file",
        "rtc_file",
        "trainerfile",
        "statefile",
        "statefile_quit",
        "statefile_path",
        "statefile_save",
        "genlock_image",
        "genlock_video",
        "filesys_inject_icons_drawer",
        "filesys_inject_icons_project",
        "filesys_inject_icons_tool",
        "serial_port",
        "config_all_path",
        "config_hardware_path",
        "config_host_path",
        "fs.rom_path",
        "fs.floppy_path",
        "fs.cd_path",
        "fs.hardfile_path",
    }
)
# floppyN, diskimageN (the swap list), cdimageN (the path, then an optional ",<options>" with no
# backslashes), and expansion boards' ROMs (<board>_rom_file, <board>-<n>_rom_file).
_VALUE_PATTERN = re.compile(r"floppy[0-3]|diskimage\d+|cdimage\d+|[a-z0-9_-]+_rom_file")


# Hard drive options whose path is one field of the value; the other fields (names, geometry, the
# filesystem handler, the controller) are left as they are.
_UAEHF_PATTERN = re.compile(r"uaehf\d+")


def host_is_windows() -> bool:
    return sys.platform == "win32"


def _host_path() -> ModuleType:
    """The host's path rules (os.path), chosen by host_is_windows."""
    return ntpath if host_is_windows() else posixpath


def _name_end(value: str, start: int) -> int | None:
    """Where the colon after the name at start is (a quoted name ends at its closing quote), or
    None when there is none."""
    if value.startswith('"', start):
        closing = value.find('"', start + 1)
        if closing < 0 or not value.startswith(":", closing + 1):
            return None
        return closing + 1
    colon = value.find(":", start)
    return colon if colon >= 0 else None


def _mount_path_span(value: str, start: int, names: int) -> tuple[int, int] | None:
    """The path's span in "<access>,<names...>:<path>,..." from start, as the core's
    cfgfile_parse_mount_prefix reads filesystem2 (two names, device and volume), hardfile2 and
    uaehfN (one name, the device): the path ends at the first comma outside quotes."""
    comma = value.find(",", start)
    if comma < 0:
        return None
    i = comma + 1
    for _ in range(names):
        colon = _name_end(value, i)
        if colon is None:
            return None
        i = colon + 1
    end = i
    while end < len(value) and value[end] != ",":
        if value[end] == '"':
            closing = value.find('"', end + 1)
            if closing < 0:
                return None
            end = closing
        end += 1
    return i, end


def path_span(key: str, value: str) -> tuple[int, int] | None:
    """Where the path is in a path option's value (start, end), or None when the option is not a
    path option or its value has no path where the core reads it."""
    if key in _VALUE_KEYS or _VALUE_PATTERN.fullmatch(key):
        return 0, len(value)
    if key == "filesystem2":
        return _mount_path_span(value, 0, 2)
    if key == "hardfile2":
        return _mount_path_span(value, 0, 1)
    if _UAEHF_PATTERN.fullmatch(key):
        # <type>,<as filesystem2 for dir, else as hardfile2>
        kind, separator, _ = value.partition(",")
        if not separator:
            return None
        return _mount_path_span(value, len(kind) + 1, 2 if kind.strip().lower() == "dir" else 1)
    if key == "filesystem":
        # <access>,<volume>:<path>
        comma = value.find(",")
        colon = value.find(":", comma + 1) if comma >= 0 else -1
        return (colon + 1, len(value)) if colon >= 0 else None
    if key == "hardfile":
        # <access>,<sectors>,<surfaces>,<reserved>,<blocksize>,<path>
        parts = value.split(",", 5)
        return (len(value) - len(parts[5]), len(value)) if len(parts) == 6 else None
    return None


class _Span(NamedTuple):
    """A path's place in a value, value[start:end], with its quotes when it is quoted. escaped: the
    path is escaped as the core's cfgfile_escape writes it (the core reads it with
    cfgfile_unescape)."""

    start: int
    end: int
    escaped: bool = False


def _changed_paths(
    options: list[Option],
    spans: Callable[[str, str], list[_Span]],
    change: Callable[[str, _Span], str],
) -> list[Option]:
    """The options with each path that spans(key, value) finds in a value replaced by
    change(path, span)."""
    result: list[Option] = []
    for key, value in options:
        for span in reversed(spans(key, value)):
            path = change(value[span.start : span.end], span)
            value = value[: span.start] + path + value[span.end :]
        result.append((key, value))
    return result


def _slash_spans(key: str, value: str) -> list[_Span]:
    span = path_span(key, value)
    return [] if span is None else [_Span(*span)]


def with_slashes(options: list[Option]) -> list[Option]:
    """The options of a .uae file with `\\` made `/` in the paths of the path options, unless on
    Windows, where `\\` is a folder separator already."""
    if host_is_windows():
        return options
    return _changed_paths(options, _slash_spans, lambda path, _: path.replace("\\", "/"))


# A prefix that says what the path is relative to, or that it is no file path: an FS-UAE or WinUAE
# prefix ($BASE/, ~, %VARIABLE%), a built-in value (:AROS, :ENABLED), a drive letter or a scheme
# (C:, tcp:).
_NOT_RELATIVE = re.compile(r"[$~%:/\\]|[A-Za-z][A-Za-z0-9+.-]*:")

# Path options whose values are not rebased: the serial port is mostly a device (COM1, tcp:).
_NOT_REBASED = frozenset({"serial_port"})

_CDIMAGE_PATTERN = re.compile(r"cdimage\d+")


def is_relative(path: str) -> bool:
    """Whether path is relative to the configuration's base directory: not empty, not absolute,
    and with no prefix."""
    return bool(path) and not _NOT_RELATIVE.match(path) and not _host_path().isabs(path)


def rebased_path(path: str, old_base: str, new_base: str) -> str:
    """The path, relative to old_base, written for new_base: `./<relative>` with `/` when the file
    is under new_base, else absolute (also on another drive); a folder's trailing separator is
    kept. Absolute and prefixed paths are returned as they are."""
    if not is_relative(path):
        return path
    host = _host_path()
    full: str = host.normpath(host.join(old_base, path))
    try:
        relative: str = host.relpath(full, host.normpath(new_base))
    except ValueError:
        # On Windows, a file on another drive than new_base.
        relative = host.pardir
    if relative == host.pardir or relative.startswith(host.pardir + host.sep):
        result, separator = full, host.sep
    elif relative == host.curdir:
        result, separator = ".", "/"
    else:
        result, separator = "./" + relative.replace(host.sep, "/"), "/"
    return result + separator if path.endswith(("/", "\\")) else result


def _cd_path_end(value: str) -> int:
    """Where a cdimageN value's path ends, as the core reads it: at the closing quote of a quoted
    path, else at the last comma unless the last dot is after it (a comma in the file's name)."""
    if value.startswith('"'):
        closing = value.find('"', 1)
        return closing + 1 if closing > 0 else len(value)
    comma = value.rfind(",")
    if comma < 0 or value.rfind(".") > comma:
        return len(value)
    return comma


# The uaehfN sub-options that are paths (whole values).
_UAEHF_PATH_PATTERN = re.compile(r"uaehf\d+_(root|filesys|geometry)")
# Options with a load file among their comma-separated name=value pairs (file=<escaped path>): ROM
# boards and RAM boards (cfgfile_readromboard, cfgfile_readramboard).
_LOAD_FILE_PATTERN = re.compile(
    r"(romboard|chipmem|bogomem|fastmem|mem25bit|a3000mem|mbresmem|z3mem|megachipmem)\d*_options"
)


def _fields(value: str, start: int) -> list[_Span]:
    """The comma-separated fields of value from start. A quoted field is escaped: it ends at its
    closing quote, and in it a backslash escapes the next character (cfgfile_unescape)."""
    fields: list[_Span] = []
    i = start
    while True:
        end = i
        if value.startswith('"', end):
            end += 1
            while end < len(value) and value[end] != '"':
                end += 2 if value[end] == "\\" else 1
            end = min(end + 1, len(value))
        end = len(value) if (comma := value.find(",", end)) < 0 else comma
        fields.append(_Span(i, end, value.startswith('"', i)))
        if end == len(value):
            return fields
        i = end + 1


def _hard_file_spans(value: str, path_end: int) -> list[_Span]:
    """The paths after a hardfile2 (or uaehfN hdf) path, as cfgfile_parse_newfilesys reads them:
    after <sectors>,<surfaces>,<reserved>,<blocksize>,<bootpri> the filesystem handler, then after
    <controller>,<highcyl>,<cylinders/heads/sectors> the geometry file (always quoted)."""
    fields = _fields(value, path_end + 1) if value.startswith(",", path_end) else []
    spans = fields[5:6]
    if len(fields) > 9 and fields[9].escaped:
        spans.append(fields[9])
    return spans


def _load_file_spans(value: str) -> list[_Span]:
    """The file= path among a board's options, as cfgfile_option_get finds it (split at every
    comma) and cfgfile_unescape reads it (quoted or not)."""
    i = 0
    for field in value.split(","):
        name, separator, _ = field.partition("=")
        if separator and name.lower() == "file":
            return [_Span(i + len(name) + 1, i + len(field), escaped=True)]
        i += len(field) + 1
    return []


def _rebase_spans(key: str, value: str) -> list[_Span]:
    """The paths that saving rebases: the path of every path option (as path_span finds it, a
    cdimageN path without its options, the serial port left out), and paths the backslash rule
    leaves alone: a hard file's filesystem handler and geometry file, the uaehfN path sub-options
    and the boards' load files."""
    if key in _NOT_REBASED:
        return []
    if _CDIMAGE_PATTERN.fullmatch(key):
        return [] if value.lower() == "autodetect" else [_Span(0, _cd_path_end(value))]
    if _UAEHF_PATH_PATTERN.fullmatch(key):
        return [_Span(0, len(value))]
    if _LOAD_FILE_PATTERN.fullmatch(key):
        return _load_file_spans(value)
    span = path_span(key, value)
    if span is None:
        return []
    spans = [_Span(*span)]
    is_dir = _UAEHF_PATTERN.fullmatch(key) and value.partition(",")[0].strip().lower() == "dir"
    if key == "hardfile2" or (_UAEHF_PATTERN.fullmatch(key) and not is_dir):
        spans += _hard_file_spans(value, span[1])
    return spans


def _unescaped(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


def _escaped(text: str) -> str:
    return re.sub(r"([\\\"'])", r"\\\1", text)


def _rebased_span(text: str, span: _Span, old_base: str, new_base: str) -> str:
    """The path text (quoted or not) rebased (rebased_path), quoted and escaped as it was."""
    quoted = len(text) >= 2 and text.startswith('"') and text.endswith('"')
    path = text[1:-1] if quoted else text
    if span.escaped:
        path = _unescaped(path)
    rebased = rebased_path(path, old_base, new_base)
    if rebased == path:
        return text
    if span.escaped:
        rebased = _escaped(rebased)
    return f'"{rebased}"' if quoted else rebased


def rebased_options(options: list[Option], old_base: str, new_base: str) -> list[Option]:
    """The options with their relative paths (_rebase_spans), relative to old_base, written for
    new_base (rebased_path). A quoted path keeps its quotes."""
    return _changed_paths(
        options, _rebase_spans, lambda text, span: _rebased_span(text, span, old_base, new_base)
    )


# FS-UAE settings that are paths relative to the configuration's base directory.
_PATH_SETTINGS = frozenset({"hard_drive_0"})


def rebased_settings(settings: Mapping[str, str], old_base: str, new_base: str) -> dict[str, str]:
    """FS-UAE's settings with their relative paths (the WHDLoad archive, hard_drive_0), relative to
    old_base, written for new_base (rebased_path)."""
    return {
        k: rebased_path(v, old_base, new_base) if k in _PATH_SETTINGS else v
        for k, v in settings.items()
    }
