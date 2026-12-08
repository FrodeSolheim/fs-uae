"""The workspace's own volume, after the Amiga's Workbench: the Workspace icon on the backdrop
opens a drawer window with the Utilities drawer, which has the Clock, MultiView and ADF Viewer
tools. The icon is hidden for now (BACKDROP_ICON); the Workspace menu's Utilities opens the
Utilities drawer instead (open_utilities)."""

from collections.abc import Callable

from fsgui.signal import Signal

from .backdropicon import BackdropIcon
from .drawerwindow import DrawerWindow
from .items import WorkspaceItem, drawer, tool, volume

# Whether the Workspace icon is on the backdrop.
BACKDROP_ICON = False
# Where the Utilities drawer's window opens (its top left corner, in the client area's design
# units): below the alpha pill under the title bar (app/alphapill.py), which is in front of it.
UTILITIES_POSITION = (48, 72)


def workspace_volume() -> WorkspaceItem:
    from fsuae.adfviewer.adfviewerwindow import open_file_requester as open_adf_viewer
    from fsuae.misc.clockapp import ClockWindow
    from fsuae.multiview.multiviewwindow import open_file_requester as open_multiview

    return volume(
        "Workspace",
        [
            drawer(
                "Utilities",
                "Utilities",
                [
                    tool("Clock", "Clock", ClockWindow.open),
                    tool("MultiView", "MultiView", open_multiview),
                    tool("ADF Viewer", "ADFViewer", open_adf_viewer),
                ],
            )
        ],
    )


def open_utilities() -> DrawerWindow:
    """Opens the Utilities drawer's window near the client area's top left corner
    (UTILITIES_POSITION), or raises it if it is open."""
    volume = workspace_volume()
    assert volume.contents is not None
    utilities = next(item for item in volume.contents if item.name == "Utilities")
    return DrawerWindow.open(utilities, UTILITIES_POSITION)


def init_fsuae_workspace(
    shown: Callable[[], bool], shown_changed: Signal[[]]
) -> BackdropIcon | None:
    """Puts the Workspace icon on the backdrop (unless BACKDROP_ICON is false), shown while shown()
    is true (the UI is), from when shown_changed is emitted. The drawer windows are UI windows,
    hidden and shown with the UI."""
    if not BACKDROP_ICON:
        return None
    icon = BackdropIcon(workspace_volume())

    def update() -> None:
        visible = shown()
        icon.set_visible(visible)
        if visible:
            # Above the emulator window, which leaving the panel band after a start zoom can put in
            # front of it in the background band.
            icon.raise_()

    shown_changed.connect(update)
    update()
    return icon
