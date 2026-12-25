"""The workspace's drawers that show folders on the computer (Ram Disk, Shared and their folders): a
folder's files and folders as workspace items, as Workbench's Show All Files shows a drawer, with
the hidden ones left out and each file's icon by its kind; opening a file in the workspace's tool
for it; and the Ram Disk and Shared folders themselves, made when their drawers first open, the
Ram Disk's emptied when FS-UAE starts."""

import logging
import os
import shutil
import stat
import sys
from collections.abc import Callable

from .items import WorkspaceItem

logger = logging.getLogger(__name__)

# The Ram Disk's folder, in the cache folder (whose files FS-UAE may delete), and Shared's, in the
# data folder (found whatever its case, as the data folder's other folders are).
RAM_DISK_FOLDER = "Ram Disk"
SHARED_FOLDER = "Shared"

# A file's icon (Workspace/<icon>.svg) by its name's extension. Playable files and configurations
# (fsuae/playable.py) have the game icon, as a drop on the window plays them.
FILE_ICONS: dict[str, tuple[str, ...]] = {
    "FilePicture": (".iff", ".ilbm", ".lbm", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"),
    "FileText": (".txt", ".md", ".readme", ".doc", ".guide", ".nfo", ".asc", ".log"),
    "FileDisk": (".adf", ".adz", ".dms", ".ipf", ".hdf", ".hdz"),
    "FileSound": (".mod", ".med", ".wav", ".mp3", ".ogg", ".flac", ".8svx", ".aiff", ".aif"),
    "FileGame": (".lha", ".lzh", ".rp9", ".uae", ".fs-uae"),
    "FileArchive": (".zip", ".lzx", ".7z", ".rar", ".tar", ".gz", ".xz"),
}

# Opens a file that the workspace's own tools do not (a game, a floppy image to play, a
# configuration, a file an emulator plugin runs) as a drop on the window does; returns whether it
# opened it. Set by the app (set_drop_opener), which owns the drop's handling.
_drop_opener: Callable[[str], bool] | None = None


def set_drop_opener(opener: Callable[[str], bool] | None) -> None:
    global _drop_opener
    _drop_opener = opener


def file_icon(name: str) -> str:
    """The icon of a file with the name: by its extension, "File" for any other; a file named
    ReadMe (or Read Me, any case) with no extension is a text."""
    lower = name.lower()
    for icon, extensions in FILE_ICONS.items():
        if lower.endswith(extensions):
            return icon
    if lower.replace(" ", "") == "readme":
        return "FileText"
    return "File"


def is_hidden(entry: os.DirEntry[str]) -> bool:
    """Whether the folder's entry is hidden: its name starts with a dot, or the system marks it
    hidden (the hidden attribute on Windows, the hidden flag on macOS)."""
    if entry.name.startswith("."):
        return True
    try:
        info = entry.stat(follow_symlinks=False)
    except OSError:
        return False
    if sys.platform == "win32":
        return bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_HIDDEN)
    return bool(getattr(info, "st_flags", 0) & getattr(stat, "UF_HIDDEN", 0))


def sort_key(name: str) -> str:
    return name.casefold()


def list_folder(path: str) -> list[WorkspaceItem]:
    """The folder's files and folders as items, folders first, each by name (case ignored), as
    Workbench's View By Name sorts: a folder as a drawer showing it, a file as a tool that opens it
    (open_file). Hidden entries are left out, and so is an Amiga icon (Name.info) beside its file
    or folder. A folder that cannot be read has no items."""
    try:
        entries = [entry for entry in os.scandir(path) if not is_hidden(entry)]
    except OSError as e:
        logger.warning("Workspace: cannot read %s: %s", path, e)
        return []
    names = {entry.name.casefold() for entry in entries}
    folders: list[WorkspaceItem] = []
    files: list[WorkspaceItem] = []
    for entry in entries:
        name = entry.name
        if name.lower().endswith(".info") and name[:-5].casefold() in names:
            continue
        try:
            is_folder = entry.is_dir()
        except OSError:
            continue
        if is_folder:
            folders.append(WorkspaceItem(name, "Drawer", folder=entry.path))
        else:
            files.append(WorkspaceItem(name, file_icon(name), action=_opener(entry.path)))
    folders.sort(key=lambda item: sort_key(item.name))
    files.sort(key=lambda item: sort_key(item.name))
    return folders + files


def _opener(path: str) -> Callable[[], None]:
    """A file item's action: opens the file (open_file)."""

    def action() -> None:
        open_file(path)

    return action


def open_file(path: str) -> bool:
    """Opens the file in the workspace's tool for it: MultiView for what it can show (a picture, a
    text, an icon), the ADF Viewer for an ADF, and what a drop on the window opens (a game, other
    floppy images, a configuration, a file an emulator plugin runs) as the drop does. Any other
    file is left as it is for now; returns whether it was opened."""
    from fsuae.multiview import can_open as multiview_can_open

    if multiview_can_open(path):
        from fsuae.multiview.multiviewwindow import open_file as open_in_multiview

        logger.info("Workspace: %s opens in MultiView", path)
        open_in_multiview(path)
        return True
    if path.lower().endswith(".adf"):
        from fsuae.adfviewer.adfviewerwindow import open_file as open_in_adf_viewer
        from fsuae.gui.errorrequester import ErrorReports

        logger.info("Workspace: %s opens in the ADF Viewer", path)
        open_in_adf_viewer(path, ErrorReports.instance().report)
        return True
    if _drop_opener is not None and _drop_opener(path):
        logger.info("Workspace: %s opened as a drop", path)
        return True
    logger.info("Workspace: no tool opens %s", path)
    return False


def find_folder(parent: str, name: str) -> str:
    """The path of the folder name in parent, whatever its case if one is there, else with the name
    as given."""
    try:
        for entry in os.scandir(parent):
            if entry.name.casefold() == name.casefold() and entry.is_dir():
                return entry.path
    except OSError:
        pass
    return os.path.join(parent, name)


def make_folder(path: str) -> None:
    """Makes the folder (and its parents) if it is missing."""
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as e:
        logger.warning("Workspace: cannot make %s: %s", path, e)


def shared_folder(data_dir: str) -> str:
    """Shared's folder in the data folder (whatever its case if it is there), made when its drawer
    first opens, as the data folder's other folders that are made when first used; returns its
    path."""
    return find_folder(data_dir, SHARED_FOLDER)


def prepare_ram_disk_folder(cache_dir: str) -> str:
    """The Ram Disk's folder in the cache folder, emptied if it is there, as the Amiga's RAM disk
    is by a reset (it is made when its drawer first opens); returns its path. Only what is inside
    it is deleted, and links in it are removed, not followed; a Ram Disk that is itself a link is
    removed. Only one FS-UAE runs at a time (the single-instance lock), so none is using it."""
    path = os.path.join(cache_dir, RAM_DISK_FOLDER)
    try:
        if os.path.islink(path):
            os.unlink(path)
        if not os.path.isdir(path):
            return path
        for entry in os.scandir(path):
            if entry.is_dir(follow_symlinks=False):
                shutil.rmtree(entry.path)
            else:
                os.unlink(entry.path)
    except OSError as e:
        logger.warning("Workspace: cannot prepare %s: %s", path, e)
    return path
