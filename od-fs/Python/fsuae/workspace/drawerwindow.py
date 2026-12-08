"""A drawer window: a volume's or drawer's contents as icons, as the Workbench shows them. Opening a
drawer that is open raises its window instead of opening another."""

import logging
from typing import ClassVar, Self

from fsapp.surfaceapi.v1 import Keycode, KeyDown
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.spacer import Spacer
from fsgui.types import Position
from fsgui.windowmanager import get_client_size

from fsuae.gui.workspacewindow import WorkspaceWindow

from .icon import WorkspaceIcon
from .items import WorkspaceItem

logger = logging.getLogger(__name__)

# In design units.
MARGIN = 12
ICON_GAP = 8
MIN_WIDTH = 240
# How far a drawer window opens from the window it was opened from.
CASCADE = (32, 32)


def open_item(icon: WorkspaceIcon) -> None:
    """Opens the icon's item: a drawer in its window, near the icon's, or a tool."""
    item = icon.item
    if item.action is not None:
        logger.info("Workspace: running %s", item.path)
        item.action()
        return
    window = icon.get_window()
    x, y = window.get_window_position()
    if isinstance(window, DrawerWindow):
        DrawerWindow.open(item, (x + CASCADE[0], y + CASCADE[1]))
    else:
        # From the backdrop: beside the icon, to its right.
        DrawerWindow.open(item, (x + icon.width + MARGIN, y))


class DrawerWindow(WorkspaceWindow):
    """The contents of a volume or drawer, in a row of icons."""

    # The open drawer windows, by the drawer's path.
    _open: ClassVar[dict[str, "DrawerWindow"]] = {}

    @classmethod
    def find(cls, item: WorkspaceItem) -> "DrawerWindow | None":
        return cls._open.get(item.path)

    @classmethod
    def open(cls, item: WorkspaceItem, near: Position) -> Self:
        """Opens the drawer's window with its top left corner at near, inside the client area, or
        raises it if it is open."""
        window = cls._open.get(item.path)
        if window is None:
            window = cls(item)
            window.move_window(window._inside_client_area(near))
            logger.info("Workspace: opened %s", item.path)
        window.show()
        return window  # type: ignore[return-value]

    def __init__(self, item: WorkspaceItem) -> None:
        assert item.contents is not None
        super().__init__(item.name, padding=0)
        self.item = item
        self.icons: list[WorkspaceIcon] = []
        VerticalLayout()
        Spacer(height=MARGIN)
        with HorizontalLayout(gap=ICON_GAP):
            Spacer(width=MARGIN - ICON_GAP)
            for child in item.contents:
                self.icons.append(WorkspaceIcon(child, open_item))
            Spacer(width=MARGIN - ICON_GAP)
        Spacer(height=MARGIN)
        self.resize_to_fit_content(MIN_WIDTH)
        DrawerWindow._open[item.path] = self
        self.on_destroy(self._forget)

    def _forget(self) -> None:
        if DrawerWindow._open.get(self.item.path) is self:
            del DrawerWindow._open[self.item.path]

    def _inside_client_area(self, position: Position) -> Position:
        client_width, client_height = get_client_size()
        width, height = self.get_window_size()
        x = max(0, min(position[0], client_width - width))
        y = max(0, min(position[1], client_height - height))
        return (x, y)

    def on_key_down(self, event: KeyDown) -> None:
        """Left and right select the icon beside the selected one (the first when none is), Return
        opens the selected one."""
        selected = next((i for i, icon in enumerate(self.icons) if icon.selected), None)
        if event.keycode in (Keycode.RETURN, Keycode.KP_ENTER):
            if selected is not None:
                self.icons[selected].open()
        elif event.keycode in (Keycode.LEFT, Keycode.RIGHT) and self.icons:
            step = -1 if event.keycode == Keycode.LEFT else 1
            index = 0 if selected is None else max(0, min(selected + step, len(self.icons) - 1))
            self.icons[index].select()
        else:
            super().on_key_down(event)
