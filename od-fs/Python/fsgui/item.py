from collections.abc import Sequence
from typing import Any, Self


class Item:
    """A class used to represent items in menus, list views, choice widgets, etc."""

    def __init__(self, text: str, data: Any = None, *, icon: str | None = None) -> None:
        """icon is an SVG image in the images directories, which a segmented choice shows in place
        of the text (the text then names the item, for a tooltip)."""
        self.index: int = 0
        self.text = text
        self.enabled = True
        self.data = data
        self.icon = icon
        # A line between groups of items in a menu, never chosen (Item.separator).
        self.is_separator = False

    @classmethod
    def separator(cls) -> Self:
        item = cls("").set_enabled(False)
        item.is_separator = True
        return item

    # def disable(self) -> None:
    #     self.enabled = False

    def set_enabled(self, enabled: bool = True) -> Self:
        self.enabled = enabled
        return self


def same_items(a: Sequence[Item], b: Sequence[Item]) -> bool:
    """Whether the items show the same: the same texts, data and enabled states, in order."""
    return [(i.text, i.data, i.enabled) for i in a] == [(i.text, i.data, i.enabled) for i in b]
