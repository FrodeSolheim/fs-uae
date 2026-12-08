"""Opening directories in the platform's file manager."""

import logging
import os
from pathlib import Path

import _fsapp

logger = logging.getLogger(__name__)


def open_directory(path: str) -> None:
    """Opens the directory in the platform's file manager, made first when it does not exist."""
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as e:
        logger.warning("Could not create %s: %s", path, e)
        return
    _fsapp.open_url(Path(path).as_uri())
