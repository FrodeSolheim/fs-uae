from collections.abc import Sequence

from .button import Button
from .choice import ChoiceMenu, open_menu_at
from .item import Item
from .signal import Signal
from .theme import MenuStyle
from .types import Size
from .widget import Widget


class MenuButton(Button):
    """A button whose press opens a menu of actions: a popup of the button's window, as a choice's
    menu is, taking navigation (up, down, accept) while open and closing without an action on a
    press outside it, Back or Menu. The button emits the chosen item after the menu has closed.

    With menu_style, the menu has that look (MenuStyle), at least its min_width wide; with
    menu_above_gap, it opens above the button with that gap, aligned with its left edge. The menu
    is placed by menu_anchor (the button by default), such as the whole of a split button."""

    def __init__(
        self,
        text: str,
        items: Sequence[Item | str],
        *,
        parent: Widget | None = None,
        size: Size | None = None,
        menu_style: MenuStyle | None = None,
        menu_above_gap: float | None = None,
    ) -> None:
        super().__init__(text, parent=parent, size=size)
        self.menu_style = menu_style
        self.menu_above_gap = menu_above_gap
        self.menu_anchor: Widget = self
        # The arrow's box at the button's right, as wide as a choice's button.
        theme = self.theme
        self.padding = (0, theme.choice_button_width, 0, theme.control_padding)
        self.items = [item if isinstance(item, Item) else Item(item) for item in items]
        for i, item in enumerate(self.items):
            item.index = i
        self.chosen = Signal[Item]()
        self._menu: ChoiceMenu | None = None

    @property
    def menu(self) -> ChoiceMenu | None:
        """The open menu, if open."""
        if self._menu is None or self._menu.is_destroyed():
            return None
        return self._menu

    def is_menu_open(self) -> bool:
        return self.menu is not None

    @property
    def pressed(self) -> bool:
        # Drawn pressed while its menu is open (the menu has the press).
        return self.is_menu_open()

    def on_left_press(self) -> None:
        if not self.enabled or self.is_menu_open():
            return
        # The menu gets the press: a release on an item chooses it.
        self.transfer_mouse_tracking(self.open_menu())

    def on_left_click(self) -> None:
        # The press opens the menu; there is nothing to activate.
        pass

    def open_menu(self) -> ChoiceMenu:
        """Opens the menu below the button (above where there is no room), its first enabled item
        highlighted."""
        first = next((item.index for item in self.items if item.enabled), 0)
        style = self.menu_style
        menu = ChoiceMenu(self.get_window(), self.items, first, self._menu_chosen, style=style)
        menu.on_destroy(self.refresh)
        self._menu = menu
        width = max(
            self.menu_anchor.width,
            max((self._item_width(item) for item in self.items), default=0),
        )
        if style is not None:
            width = max(width, style.min_width)
        menu.set_box_width(width)
        open_menu_at(menu, self.menu_anchor, above_gap=self.menu_above_gap)
        self.refresh()
        return menu

    def _item_width(self, item: Item) -> float:
        # The menu's outline and the item's text margins, as a choice's.
        style = self.menu_style
        if style is None:
            inset = self.theme.text_inset
            return 1 + inset + self.font.measure_text(item.text)[0] + inset + 1
        inset = 1 + style.padding
        text = style.text_left + self.font.measure_text(item.text)[0] + style.text_right
        return 2 * inset + text

    def _menu_chosen(self, index: int) -> None:
        self.chosen.emit(self.items[index])

    def on_paint(self) -> None:
        super().on_paint()
        theme = self.theme
        arrow_width = theme.choice_button_width
        theme.paint_menu_arrow(
            self.create_dc(),
            (self.width - arrow_width, 0),
            (arrow_width, self.height),
            enabled=self.enabled,
        )
