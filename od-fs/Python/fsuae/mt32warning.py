"""The MT-32 ROMs warning's actions: importing the ROMs (the ROM manager's MT-32 tab), opening the
ROM folder and the help page."""

import os

import _fsapp

from fsuae.alertservice import AlertAction
from fsuae.filemanager import open_directory
from fsuae.services.pathservice import PathService

WARNING_ID = "mt32-roms"

HELP_URL = "https://github.com/FrodeSolheim/fs-uae/blob/master/od-fs/Docs/MT-32%20emulation.md"


def open_rom_folder() -> None:
    """Opens the ROMs directory's MT-32 folder, made first so that the user can drop the ROMs in."""
    open_directory(os.path.join(PathService.instance().roms_dir, "MT-32"))


def open_help() -> None:
    _fsapp.open_url(HELP_URL)


def import_roms() -> None:
    """Opens the ROM manager on its MT-32 tab."""
    from fsuae.roms.rommanagerwindow import MT32_TAB, ROMManagerWindow

    ROMManagerWindow.open(MT32_TAB)


ACTIONS = (
    AlertAction("import-roms", "Import ROMs…", import_roms),
    AlertAction("open-rom-folder", "Open MT-32 ROM folder", open_rom_folder),
    AlertAction("help", "Help", open_help),
)
