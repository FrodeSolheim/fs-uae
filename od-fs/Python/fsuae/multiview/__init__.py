"""MultiView: a viewer for Amiga files, after AmigaOS's MultiView. So far it shows IFF ILBM
pictures (fsuae.multiview.ilbm) and Workbench icons (fsuae.multiview.icon) in a window
(fsuae.multiview.multiviewwindow).

This module and the decoders use no UI, so that they can be imported and tested without fsapp.
"""

import os

from .icon import is_icon, is_png_icon
from .ilbm import is_ilbm

# Enough of a file's first bytes for can_show: a PNG icon's icOn chunk is looked for in them.
START_SIZE = 64 * 1024


def can_show(data: bytes, name: str) -> bool:
    """Whether MultiView can show the data (a file's contents, or its first START_SIZE bytes),
    recognised from its contents, and from the file's name for a PNG image named .info."""
    return is_ilbm(data) or is_icon(data) or is_png_icon(data, name)


def can_open(path: str) -> bool:
    """Whether MultiView can show the file at path, from its contents (not its name). False if it
    cannot be read."""
    try:
        with open(path, "rb") as f:
            start = f.read(START_SIZE)
    except OSError:
        return False
    return can_show(start, os.path.basename(path))
