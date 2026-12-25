"""The data directory in the default data directory's Paths.ini, as the Settings window's Folders
page reads and changes it. The file is read as the native resolver reads it
(fs/uae/directories.c): UTF-8, "#" comments, [paths] with base_dir, cache_dir and logs_dir, each at
most once and not empty; other keys and sections are kept as they are. Changing base_dir rewrites
only its line, and a file that is not valid is never written over."""

import os
import tempfile
from dataclasses import dataclass

from fsuae.cleanpath import clean_path

PATHS_INI_NAME = "Paths.ini"
PATHS_SECTION = "paths"
BASE_DIR_KEY = "base_dir"
# The keys FS-UAE reads from [paths]; the others are for other versions and products.
READ_KEYS = (BASE_DIR_KEY, "cache_dir", "logs_dir")
BOM = "\ufeff"
HEADER = (
    "# Where FS-UAE keeps your files: base_dir is the data folder. FS-UAE reads\n"
    "# this file when it starts; cache_dir and logs_dir can move those folders.\n"
    "\n"
)


class PathsIniError(Exception):
    """Paths.ini is not valid (or cannot be read): the file, the line (from 1, or 0) and the
    problem."""

    def __init__(self, path: str, line: int, message: str) -> None:
        self.path = path
        self.line = line
        self.message = message
        where = f"{path}, line {line}" if line else path
        super().__init__(f"{where}: {message}")


@dataclass
class _Line:
    text: str
    # The section the line is in (a header is in its own section), "" before the first.
    section: str
    # The key of a key = value line, else "".
    key: str = ""
    is_header: bool = False


def _strip(text: str) -> str:
    return text.strip(" \t\r\n")


def _parse(path: str, data: bytes) -> list[_Line]:
    """The file's lines (split at "\\n", so "\\r" stays at a line's end), as the resolver reads
    them; PathsIniError when it would not start with them."""
    try:
        text = data.decode("UTF-8")
    except UnicodeDecodeError as e:
        at = data.count(b"\n", 0, e.start) + 1
        raise PathsIniError(path, at, "it is not UTF-8 text") from e
    if "\0" in text:
        raise PathsIniError(path, text.count("\n", 0, text.index("\0")) + 1, "it has a NUL byte")
    lines: list[_Line] = []
    section = ""
    seen: set[str] = set()
    for number, raw in enumerate(text.split("\n"), 1):
        line = _strip(raw.removeprefix(BOM) if number == 1 else raw)
        if not line or line.startswith("#"):
            lines.append(_Line(raw, section))
        elif line.startswith("[") and line.endswith("]"):
            section = _strip(line[1:-1])
            lines.append(_Line(raw, section, is_header=True))
        else:
            key, equals, value = line.partition("=")
            key = _strip(key)
            if line.startswith("[") or not equals or not key:
                raise PathsIniError(
                    path, number, "the line is not a section header, key = value or a comment"
                )
            if section == PATHS_SECTION and key in READ_KEYS:
                if key in seen:
                    raise PathsIniError(path, number, f"{key} is there twice")
                if not _strip(value):
                    raise PathsIniError(path, number, f"{key} has no value")
                seen.add(key)
            lines.append(_Line(raw, section, key=key))
    return lines


def _read(path: str) -> list[_Line] | None:
    """The file's lines, or None when there is no file."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return None
    except OSError as e:
        raise PathsIniError(path, 0, f"could not read it: {e.strerror or e}") from e
    return _parse(path, data)


def _base_dir_index(lines: list[_Line]) -> int | None:
    for index, line in enumerate(lines):
        if line.section == PATHS_SECTION and line.key == BASE_DIR_KEY:
            return index
    return None


def read_base_dir(path: str) -> str:
    """base_dir as Paths.ini at path gives it, or "" when the file or the key is not there."""
    lines = _read(path)
    if lines is None:
        return ""
    index = _base_dir_index(lines)
    if index is None:
        return ""
    return _strip(_strip(lines[index].text).partition("=")[2])


def _write(path: str, text: str) -> None:
    """Writes the file whole, by a temporary file moved into place."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix="Paths.ini.", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode("UTF-8"))
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


def set_base_dir(path: str, base_dir: str) -> None:
    """Sets base_dir in Paths.ini at path: replaces its line, or adds one to [paths] (and [paths]
    to the file), keeping everything else. Creates the file, with a comment header, and its folder
    when they are not there. PathsIniError when the file is not valid; OSError when it cannot be
    written."""
    lines = _read(path)
    entry = f"{BASE_DIR_KEY} = {base_dir}"
    if lines is None:
        _write(path, f"{HEADER}[{PATHS_SECTION}]\n{entry}\n")
        return
    texts = [line.text for line in lines]
    index = _base_dir_index(lines)
    header = next((i for i, line in enumerate(lines) if _is_paths_header(line)), None)
    if index is not None:
        texts[index] = entry + _line_end(texts[index])
    elif header is not None:
        texts.insert(header + 1, entry + _line_end(texts[header]))
    else:
        text = "\n".join(texts)
        if text and not text.endswith("\n"):
            text += "\n"
        if _strip(text):
            text += "\n"
        _write(path, f"{text}[{PATHS_SECTION}]\n{entry}\n")
        return
    _write(path, "\n".join(texts))


def _is_paths_header(line: _Line) -> bool:
    return line.is_header and line.section == PATHS_SECTION


def _line_end(text: str) -> str:
    """The "\\r" of a line in a file with Windows line ends."""
    return "\r" if text.endswith("\r") else ""


def remove_base_dir(path: str) -> None:
    """Removes base_dir from Paths.ini at path, so that the default data directory is the data
    directory again, keeping everything else; deletes the file when only comments and an empty
    [paths] are left. Nothing changes when there is no base_dir. PathsIniError when the file is not
    valid; OSError when it cannot be written."""
    lines = _read(path)
    index = None if lines is None else _base_dir_index(lines)
    if lines is None or index is None:
        return
    del lines[index]
    if all(not line.key and (not line.is_header or _is_paths_header(line)) for line in lines):
        os.remove(path)
        return
    _write(path, "\n".join(line.text for line in lines))


def paths_ini_file(default_data_dir: str) -> str:
    """The default data directory's Paths.ini."""
    return os.path.join(default_data_dir, PATHS_INI_NAME)


def next_base_dir(default_data_dir: str) -> str:
    """The data directory the next start uses with the default data directory's Paths.ini as it is
    now (when no data directory is chosen for the run): base_dir as the resolver makes it absolute
    (~ is the home directory, a relative path is in the default data directory), else the default
    data directory, cleaned up as FS-UAE 5 cleans up the resolver's paths (clean_path), so that it
    is the folder the next start shows and uses. PathsIniError when Paths.ini is not valid."""
    value = read_base_dir(paths_ini_file(default_data_dir)) or "."
    if value == "~" or value.startswith("~" + os.sep) or value.startswith("~/"):
        path = os.path.join(os.path.expanduser("~"), value[2:])
    else:
        path = os.path.join(default_data_dir, value) if value != "." else default_data_dir
    return clean_path(_strip_trailing_separators(path))


def _strip_trailing_separators(path: str) -> str:
    stripped = path.rstrip("/" + os.sep)
    drive, rest = os.path.splitdrive(path)
    if not stripped or stripped == drive:
        return drive + (rest[:1] or "")
    return stripped
