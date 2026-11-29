import logging
from typing import Any

from .item import Item
from .types import Position, Size
from .widget import Widget

logger = logging.getLogger(__name__)

# FIXME: ListView and Choice are maybe WidgetWithItems and can use common methods to manage
# the list of items?


class ListView(Widget):
    def __init__(
        self,
        *,
        parent: Widget | None = None,
        size: Size | None = None,
    ):
        super().__init__(parent=parent, size=size)

        # Add padding to account for the drawn border
        self.padding = (1, 1, 1, 1)

        self.index: int | None = 0
        self.items: list[Item] = []

    # FIXME: Same as Choice
    def add_item(self, item: Item | str) -> None:
        if not isinstance(item, Item):
            item = Item(item)
        item.index = len(self.items)
        self.items.append(item)
        self.refresh()

    # FIXME: Same as Choice
    def remove_item_by_data(self, data: Any) -> None:
        for i, item in enumerate(self.items):
            if item.data == data:
                del self.items[i]
                self.refresh()
                break
        else:
            logger.warning("remove_item_by_data - item not found")

    @property
    def item_height(self) -> float:
        return self.theme.item_height

    def on_erase(self):
        pass

    def on_paint(self):
        dc = self.create_dc()
        self.theme.paint_items(dc, self.items, self.size, self.padding, self.index)

    def get_index_at_position(self, position: Position) -> int | None:
        x, y = position
        if x < self.padding[3] or x >= self.width - self.padding[1]:
            return None
        if y < self.padding[0] or y >= self.height - self.padding[2]:
            return None
        index = (int)((y - self.padding[0]) / self.item_height)
        if index >= len(self.items):
            return None
        return index

    def on_left_press(self) -> None:
        index = self.get_index_at_position(self.get_mouse_position())
        if index is not None:
            if self.items[index].enabled:
                self.index = index
                self.refresh()
                # self._on_select()

    def on_mouse_motion(self):
        index = self.get_index_at_position(self.get_mouse_position())
        if index is not None:
            if self.items[index].enabled:
                self.index = index
                self.refresh()
