"""A drawer window: a volume's or drawer's contents as icons, as the Workbench shows them, in rows
that wrap to the window's width (IconGrid), scrolled when they do not fit. Opening a drawer that is
open raises its window instead of opening another. A drawer that shows a folder reads it again
when its window becomes active, and on Window > Update (update_contents)."""

import logging
import math
from typing import ClassVar, Self

from fsapp.api.surface.v1 import Keycode, KeyDown
from fsgui.layout import VerticalLayout
from fsgui.scrollarea import ScrollArea
from fsgui.types import Position
from fsgui.widget import Widget
from fsgui.windowmanager import get_client_size, get_reserved_bottom

from fsuae.gui.workspacewindow import WorkspaceWindow

from .folders import make_folder
from .icon import ICON_SIZE, WorkspaceIcon
from .items import WorkspaceItem

logger = logging.getLogger(__name__)

# In design units.
MARGIN = 12
ICON_GAP = 8
MIN_WIDTH = 240
# A drawer window opens with up to this many icons in a row, and this many rows (more scroll).
OPENING_COLUMNS = 6
OPENING_ROWS = 4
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


def grid_size(count: int, columns: int) -> tuple[float, float]:
    """The size of a grid of count icons in rows of columns, with its margins (an empty grid is as
    high as a row)."""
    rows = max(1, math.ceil(count / columns))
    width = 2 * MARGIN + columns * ICON_SIZE[0] + (columns - 1) * ICON_GAP
    height = 2 * MARGIN + rows * ICON_SIZE[1] + (rows - 1) * ICON_GAP
    return width, height


def grid_columns(width: float) -> int:
    """How many icons a row of a grid width wide has (at least one)."""
    return max(1, int((width - 2 * MARGIN + ICON_GAP) // (ICON_SIZE[0] + ICON_GAP)))


class IconGrid(Widget):
    """Icons in rows that wrap to its width, left to right and top to bottom, inside MARGIN, as a
    drawer window's contents (the scroll area's content)."""

    def icons(self) -> list[WorkspaceIcon]:
        return [child for child in self._children if isinstance(child, WorkspaceIcon)]

    def columns(self) -> int:
        return grid_columns(self.width)

    def calculate_min_width(self) -> float:
        return grid_size(0, 1)[0]

    def calculate_min_height(self, width: float) -> float:
        return grid_size(len(self.icons()), grid_columns(width))[1]

    def layout_children(self) -> None:
        columns = self.columns()
        for index, icon in enumerate(self.icons()):
            row, column = divmod(index, columns)
            icon.move(
                (
                    MARGIN + column * (ICON_SIZE[0] + ICON_GAP),
                    MARGIN + row * (ICON_SIZE[1] + ICON_GAP),
                )
            )
            icon.set_size_internal(ICON_SIZE)


class DrawerWindow(WorkspaceWindow):
    """The contents of a volume or drawer, as icons in rows (IconGrid) in a scroll area."""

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
        assert item.is_drawer
        if item.folder is not None and item.make_folder:
            make_folder(item.folder)
        super().__init__(item.name, padding=0)
        self.item = item
        self.icons: list[WorkspaceIcon] = []
        # The names shown, to tell whether a folder read again has changed.
        self._names: list[str] = []
        VerticalLayout()
        self.scroll = ScrollArea().expand().fill()
        self.grid: IconGrid | None = None
        self._show_items(item.read_contents())
        self.set_size(self.opening_size())
        DrawerWindow._open[item.path] = self
        self.on_destroy(self._forget)

    def _show_items(self, contents: list[WorkspaceItem]) -> None:
        """Shows the items as the grid's icons, the one selected before (by name) selected again."""
        selected = next((icon.item.name for icon in self.icons if icon.selected), None)
        if self.grid is not None:
            self.grid.destroy()
        with self.scroll:
            self.grid = IconGrid()
        with self.grid:
            self.icons = [WorkspaceIcon(child, open_item) for child in contents]
        self._names = [child.name for child in contents]
        self.scroll.layout_children()
        self.scroll.refresh()
        for icon in self.icons:
            if icon.item.name == selected:
                icon.select()

    def opening_size(self) -> tuple[float, float]:
        """The window's size as it opens: up to OPENING_COLUMNS icons in a row and OPENING_ROWS
        rows, at least MIN_WIDTH wide, and no larger than the client area above the dock."""
        count = len(self.icons)
        columns = min(max(count, 1), OPENING_COLUMNS)
        width, _ = grid_size(count, columns)
        _, height = grid_size(min(count, columns * OPENING_ROWS), columns)
        client_width, client_height = get_client_size()
        _, title_height = self.get_window_size()
        title_height -= self.get_size()[1]
        return (
            min(max(width, MIN_WIDTH), client_width),
            min(height, max(client_height - get_reserved_bottom() - title_height, ICON_SIZE[1])),
        )

    def update_contents(self) -> None:
        """Reads a folder's drawer again, and shows what has changed (Window > Update); a drawer of
        FS-UAE's own does not change."""
        if self.item.folder is None:
            return
        contents = self.item.read_contents()
        if [child.name for child in contents] != self._names:
            self._show_items(contents)

    def on_focus(self) -> None:
        super().on_focus()
        self.update_contents()

    def _forget(self) -> None:
        if DrawerWindow._open.get(self.item.path) is self:
            del DrawerWindow._open[self.item.path]

    def _inside_client_area(self, position: Position) -> Position:
        client_width, client_height = get_client_size()
        width, height = self.get_window_size()
        x = max(0, min(position[0], client_width - width))
        y = max(0, min(position[1], client_height - height))
        return (x, y)

    def _select(self, index: int) -> None:
        icon = self.icons[index]
        icon.select()
        assert self.grid is not None
        _, grid_y = self.grid.get_position()
        _, icon_y = icon.get_position()
        self.scroll.scroll_to_show(grid_y + icon_y - MARGIN, ICON_SIZE[1] + 2 * MARGIN)

    def on_key_down(self, event: KeyDown) -> None:
        """The arrow keys select the icon beside, above or below the selected one (the first when
        none is), Return opens the selected one."""
        selected = next((i for i, icon in enumerate(self.icons) if icon.selected), None)
        steps = {Keycode.LEFT: -1, Keycode.RIGHT: 1}
        if self.grid is not None:
            columns = self.grid.columns()
            steps.update({Keycode.UP: -columns, Keycode.DOWN: columns})
        if event.keycode in (Keycode.RETURN, Keycode.KP_ENTER):
            if selected is not None:
                self.icons[selected].open()
        elif event.keycode in steps and self.icons:
            step = steps[Keycode(event.keycode)]
            if selected is None:
                index = 0
            else:
                index = selected + step
                if not 0 <= index < len(self.icons):
                    index = selected
            self._select(index)
        else:
            super().on_key_down(event)
