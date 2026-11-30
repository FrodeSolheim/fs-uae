"""Writing files so that a reader never sees one half written."""

import os
import tempfile


def write_file_atomically(path: str, data: bytes) -> None:
    """Writes data to the file at path through a temporary file beside it, which replaces the file
    only once it is written; raises OSError (and leaves no temporary file) when it cannot."""
    directory, name = os.path.split(path)
    fd, temp_path = tempfile.mkstemp(dir=directory or ".", prefix=f".{name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(temp_path, path)
    except BaseException:
        os.remove(temp_path)
        raise
