"""The report of a file that FS-UAE was given to play (dropped on its window, or chosen in Open) and
cannot."""

import logging
import os

from fsemu.cdimages import CD_IMAGE_EXTENSIONS, Disc, identify_cd_image

from fsuae.alertservice import Alert, Scope, Severity
from fsuae.gui.errorrequester import ErrorReports
from fsuae.playable import playable_names

logger = logging.getLogger(__name__)

_AMIGA_MODELS = {Disc.CD32: "CD32", Disc.CDTV: "CDTV"}


def is_cd_image(path: str) -> bool:
    return path.lower().endswith(CD_IMAGE_EXTENSIONS)


def cd_image_problem(path: str) -> str:
    """Why a CD image that no emulator plugin runs (fsemu.emulatorplugins) is not played, and what
    to do with it, for the user."""
    disc = identify_cd_image(path)
    if disc in _AMIGA_MODELS:
        # FS-UAE runs it, but makes no configuration for it yet, as it does for floppy images.
        return (
            f"This is a disc for the Amiga {_AMIGA_MODELS[disc]}. Choose that model in a "
            "configuration, and put the disc in its CD-ROM drive."
        )
    if disc is Disc.AMIGA:
        return "This is an Amiga disc, but not one that a CD32 or CDTV starts."
    if disc is Disc.MEGA_CD:
        return "This is a disc for the Mega CD, which FS-UAE cannot run."
    return "FS-UAE does not recognise the machine this disc is for."


def report_unplayable(path: str) -> None:
    """Reports the file as one that cannot be played (ErrorReports: a requester in the
    workspace)."""
    logger.info("Not a file FS-UAE can play: %s", path)
    name = os.path.basename(path)
    if is_cd_image(path):
        message = cd_image_problem(path)
    else:
        message = f"FS-UAE can play {playable_names()} dropped on its window."
    ErrorReports.instance().report(
        Alert(
            f"drop:{path}",
            Severity.WARNING,
            f"Cannot play {name}",
            message,
            Scope.GENERAL,
            path=path,
        )
    )
