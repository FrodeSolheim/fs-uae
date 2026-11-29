"""MultiView: a viewer for Amiga files, after AmigaOS's MultiView. So far it shows IFF ILBM
pictures (fsuae.multiview.ilbm) in a window (fsuae.multiview.multiviewwindow).

This module and the decoders use no UI, so that they can be imported and tested without fsapp.
"""

from .ilbm import is_ilbm


def can_open(path: str) -> bool:
    """Whether MultiView can show the file at path, from its contents (not its name). False if it
    cannot be read."""
    try:
        with open(path, "rb") as f:
            start = f.read(12)
    except OSError:
        return False
    return is_ilbm(start)
