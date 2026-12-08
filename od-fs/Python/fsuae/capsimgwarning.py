"""The CAPSImg plugin warning's actions (the session sends it when an IPF floppy image is inserted
and the plugin could not be used): opening the plugins folder and the help page."""

import _fsapp

from fsuae.alertservice import AlertAction
from fsuae.filemanager import open_directory
from fsuae.services.pathservice import PathService

WARNING_ID = "capsimg-plugin"

HELP_URL = "https://github.com/FrodeSolheim/fs-uae/blob/master/od-fs/Docs/Plugins.md"


def open_plugins_folder() -> None:
    """Opens the plugins folder, made first so that the user can extract the plugin into it."""
    open_directory(PathService.instance().plugins_dir)


def open_help() -> None:
    _fsapp.open_url(HELP_URL)


ACTIONS = (
    AlertAction("open-plugins-folder", "Open Plugins folder", open_plugins_folder),
    AlertAction("help", "Help", open_help),
)
