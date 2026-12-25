"""The workspace's volumes, after the Amiga's Workbench: Ram Disk (RAM:), Workspace5.0 (SYS:, named
after FS-UAE's version) with the Utilities drawer (the Clock, MultiView and ADF Viewer tools), and
Shared, as icons on the backdrop while the Workspace menu's Backdrop > Show icons is on (the setting
workspace_icons, off by default). Ram Disk shows a folder in the cache folder, emptied when FS-UAE
starts, and Shared the data folder's Shared folder, each made when its drawer first opens
(fsuae/workspace/folders.py)."""

import re
from collections.abc import Callable

from fsgui.signal import Signal

import fsuae
from fsuae.services.settingsservice import SettingsService

from .backdropicon import BackdropIcon
from .folders import prepare_ram_disk_folder, shared_folder
from .items import WorkspaceItem, drawer, tool, volume

# The settings of the Workspace menu's Backdrop > Show icons (on: "1"; not set: off) and Backdrop >
# Show drop panel (off: "0"; not set: on).
ICONS_SETTING = "workspace_icons"
DROP_PANEL_SETTING = "workspace_drop_panel"
# The setting of the Workspace menu's Show dock (off: "0"; not set: on), which the dock follows
# (app/maindock.py).
DOCK_SETTING = "workspace_dock"


def icons_shown(settings: SettingsService) -> bool:
    return settings.get(ICONS_SETTING) == "1"


def set_icons_shown(settings: SettingsService, shown: bool) -> None:
    settings.set(ICONS_SETTING, "1" if shown else "")


def drop_panel_shown(settings: SettingsService) -> bool:
    return settings.get(DROP_PANEL_SETTING) != "0"


def set_drop_panel_shown(settings: SettingsService, shown: bool) -> None:
    settings.set(DROP_PANEL_SETTING, "" if shown else "0")


def dock_shown(settings: SettingsService) -> bool:
    return settings.get(DOCK_SETTING) != "0"


def set_dock_shown(settings: SettingsService, shown: bool) -> None:
    settings.set(DOCK_SETTING, "" if shown else "0")


def workspace_volume_name(version: str | None = None) -> str:
    """The Workspace volume's name, after FS-UAE's major and minor version, as Workbench's boot disk
    was "Workbench3.1": Workspace5.0 for 5.0.x, Workspace5.1 for 5.1's development builds and
    releases."""
    match = re.match(r"(\d+)\.(\d+)", fsuae.version if version is None else version)
    return f"Workspace{match.group(1)}.{match.group(2)}" if match else "Workspace"


def workspace_volume() -> WorkspaceItem:
    from fsuae.adfviewer.adfviewerwindow import open_file_requester as open_adf_viewer
    from fsuae.clock import open_clock
    from fsuae.multiview.multiviewwindow import open_file_requester as open_multiview

    return volume(
        workspace_volume_name(),
        [
            drawer(
                "Utilities",
                "Utilities",
                [
                    tool("Clock", "Clock", open_clock),
                    tool("MultiView", "MultiView", open_multiview, asks_first=True),
                    tool("ADF Viewer", "ADFViewer", open_adf_viewer, asks_first=True),
                ],
            )
        ],
        device="SYS",
    )


def ram_disk_volume(folder: str) -> WorkspaceItem:
    """The Ram Disk (RAM:), as the Amiga's RAM disk is labelled, showing the folder."""
    return WorkspaceItem("Ram Disk", "RamDisk", folder=folder, device="RAM", make_folder=True)


def shared_volume(folder: str) -> WorkspaceItem:
    """Shared (Shared:), showing the folder (the data folder's Shared folder)."""
    return WorkspaceItem("Shared", "Shared", folder=folder, device="Shared", make_folder=True)


def backdrop_volumes(ram_disk_folder: str, shared_folder: str) -> list[WorkspaceItem]:
    """The volumes on the backdrop, top to bottom."""
    return [
        ram_disk_volume(ram_disk_folder),
        workspace_volume(),
        shared_volume(shared_folder),
    ]


def utilities() -> WorkspaceItem:
    """The Utilities drawer."""
    volume = workspace_volume()
    assert volume.contents is not None
    return next(item for item in volume.contents if item.name == "Utilities")


def init_fsuae_workspace(
    shown: Callable[[], bool],
    shown_changed: Signal[[]],
    settings: SettingsService,
    data_dir: str,
    cache_dir: str,
) -> list[BackdropIcon]:
    """Empties the Ram Disk's folder in the cache folder, if it is there, and puts the volumes'
    icons on the backdrop (Shared showing its folder in the data folder), shown while shown() is
    true (the UI is) and Show icons is on, from when shown_changed is emitted or the setting
    changes. The drawer windows are UI windows, hidden and shown with the UI."""
    volumes = backdrop_volumes(prepare_ram_disk_folder(cache_dir), shared_folder(data_dir))
    icons = [BackdropIcon(item, index) for index, item in enumerate(volumes)]

    def update() -> None:
        visible = shown() and icons_shown(settings)
        for icon in icons:
            icon.set_visible(visible)
            if visible:
                # Above the emulator window, which leaving the panel band after a start zoom can
                # put in front of it in the background band.
                icon.raise_()

    def setting_changed(key: str) -> None:
        if key == ICONS_SETTING:
            update()

    shown_changed.connect(update)
    settings.changed.connect(setting_changed)
    update()
    return icons
