"""Menu strips, after AmigaOS's Intuition: menus (Menu) of items (MenuItem) that run an action, in
groups between separators (MENU_SEPARATOR), shown while the right button is held. An item can be
checked (a check mark before its text, as Intuition's CHECKIT items: a toggle, or one of a group of
mutually exclusive items, which the items' actions and checked states make so) and show a shortcut,
and an item can open a submenu (Submenu) of items of its own beside it. The window manager
hands such a press to its menu opener (WindowManager.menu_opener), and a MenuTracking it returns
gets the press's motion and release instead of the widgets: a release on an enabled item closes the
menus and runs the item's action, a release anywhere else only closes them.

How the menus are shown is a view's (MenuView). MenuBarView shows the titles in a bar, as the Amiga
does in the screen's title bar, and the menu of the title last under the pointer below its title,
where it stays while the pointer is elsewhere. A view that opens the menus at the pointer can take
its place without changing the menus or the tracking."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from fsapp.api.surface.v1 import Band

from .borderlesswindow import BorderlessWindow
from .font import Font
from .item import Item
from .theme import (
    BoxShadow,
    MenuStyle,
    Theme,
    ThemeColour,
    menu_check_column,
    menu_rows,
    resolve_colour,
)
from .types import Position, TColour
from .window import Window
from .windowmanager import get_client_size

# A rectangle in design units in the client area: x, y, width, height.
Rect = tuple[float, float, float, float]


class MenuItem:
    """An item in a menu: its text, the action that choosing it runs, and whether it can be chosen
    (a bool, or a function asked each time the menus are shown). checked, when given, makes it an
    item that can be checked, and says whether it is (a bool or a function, asked as enabled is):
    the action changes what checked reports (a toggle flips its state; one of mutually exclusive
    items chooses itself). shortcut is the shortcut's key as the menu shows it after the view's
    prefix ("M" for Ctrl+M); the window whose menus these are acts on the key (shortcut_item)."""

    def __init__(
        self,
        text: str,
        action: Callable[[], object],
        *,
        enabled: bool | Callable[[], bool] = True,
        checked: bool | Callable[[], bool] | None = None,
        shortcut: str = "",
    ) -> None:
        self.text = text
        self.action = action
        self._enabled = enabled
        self._checked = checked
        self.shortcut = shortcut

    def is_enabled(self) -> bool:
        return self._enabled() if callable(self._enabled) else self._enabled

    def is_checked(self) -> bool | None:
        """Whether the item is checked, or None for an item that cannot be checked."""
        return self._checked() if callable(self._checked) else self._checked


class Submenu:
    """An item in a menu that opens a menu of its own items beside it while the pointer is on it,
    as Intuition's subitems: its text, its items (no further submenus) and whether it can be
    opened (a bool, or a function asked each time the menus are shown)."""

    def __init__(
        self,
        text: str,
        items: Sequence["MenuItem | MenuSeparator"],
        *,
        enabled: bool | Callable[[], bool] = True,
    ) -> None:
        self.text = text
        self.items = list(items)
        self._enabled = enabled

    def is_enabled(self) -> bool:
        return self._enabled() if callable(self._enabled) else self._enabled


class MenuSeparator:
    """A line between groups of items in a menu (MENU_SEPARATOR)."""


MENU_SEPARATOR = MenuSeparator()


class Menu:
    """A menu in a menu strip: its title and its items."""

    def __init__(self, title: str, items: Sequence[MenuItem | Submenu | MenuSeparator]) -> None:
        self.title = title
        self.items = list(items)


def shortcut_item(menus: Sequence[Menu], key: str) -> MenuItem | None:
    """The enabled item, in the menus or their submenus, whose shortcut is key (case ignored), if
    its submenu is enabled too."""
    key = key.upper()
    for menu in menus:
        for item in menu.items:
            if isinstance(item, Submenu):
                if not item.is_enabled():
                    continue
                found = shortcut_item([Menu("", item.items)], key)
                if found is not None:
                    return found
            elif isinstance(item, MenuItem) and item.shortcut.upper() == key:
                return item if item.is_enabled() else None
    return None


def _shown_item(item: MenuItem | Submenu | MenuSeparator) -> Item:
    """The item as a menu shows it, with its states as they are now."""
    if isinstance(item, MenuSeparator):
        return Item.separator()
    shown = Item(item.text).set_enabled(item.is_enabled())
    if isinstance(item, Submenu):
        shown.subitems = [_shown_item(subitem) for subitem in item.items]
    else:
        shown.checked = item.is_checked()
        shown.shortcut = item.shortcut
    return shown


class MenuView(Protocol):
    """Shows the menus while they are tracked: given the pointer's positions in the client area (in
    design units), it highlights what is under the pointer and says which item is there."""

    def open(
        self, menus: Sequence[Menu], items: Sequence[Sequence[Item]], pointer: Position
    ) -> None:
        """Shows the menus, the pointer at the press; items has each menu's items as they are shown
        (their enabled states taken when the menus open)."""

    def track(self, pointer: Position) -> None:
        """The pointer has moved."""

    def item_at(self, pointer: Position) -> tuple[int, ...] | None:
        """The enabled item under the pointer, or None: the menu's and the item's index, and the
        subitem's index when it is in a submenu."""

    def close(self) -> None:
        """Hides the menus."""


class MenuTracking:
    """The menus shown while the right button is held (WindowManager.menu_opener returns one): the
    view follows the pointer, and the release chooses the item under it, if any. The items' enabled
    states are taken when the menus open."""

    def __init__(self, menus: Sequence[Menu], view: MenuView, pointer: Position) -> None:
        self.menus = list(menus)
        self._view = view
        self._items = [[_shown_item(item) for item in menu.items] for menu in self.menus]
        self._open = True
        view.open(self.menus, self._items, pointer)

    def motion(self, pointer: Position) -> None:
        if self._open:
            self._view.track(pointer)

    def release(self, pointer: Position) -> None:
        """The right button released: closes the menus, then runs the action of the enabled item
        under the pointer, if any."""
        if not self._open:
            return
        hit = self._view.item_at(pointer)
        self.cancel()
        if hit is None:
            return
        item: MenuItem | Submenu | MenuSeparator = self.menus[hit[0]].items[hit[1]]
        shown = self._items[hit[0]][hit[1]]
        if len(hit) > 2 and isinstance(item, Submenu) and shown.subitems is not None:
            item = item.items[hit[2]]
            shown = shown.subitems[hit[2]]
        if shown.enabled and isinstance(item, MenuItem):
            item.action()

    def cancel(self) -> None:
        """Closes the menus without choosing an item."""
        if self._open:
            self._open = False
            self._view.close()


def selection(theme: Theme) -> TColour:
    return theme.selection


def selection_text(theme: Theme) -> TColour:
    return theme.selection_text


@dataclass(frozen=True)
class MenuBarStyle:
    """A menu bar's look: its background and its titles' colour (by default the theme's menu
    colours, such as to look as the title bar it covers), and the space beside each title. The open
    menu's title is filled with the theme's selection colour, as the menus' highlighted items
    are."""

    background: ThemeColour | None = None
    text: ThemeColour | None = None
    title_padding: float = 12


BAR_STYLE = MenuBarStyle()
# The bar's titles and the menus' items: the UI font, Medium.
MENU_FONT = Font(weight=Font.MEDIUM)
# The menus below the bar: their items fill the box inside its outline, the highlighted one with
# the selection colour.
MENU_STYLE = MenuStyle(
    item_height=28,
    padding=0,
    text_left=12,
    text_right=24,
    min_width=120,
    highlight=selection,
    highlight_text=selection_text,
)


class MenuBarView:
    """Shows the menus' titles in a bar at bar_rect() (the client area's top edge, or where the top
    has a title bar), from its left edge, and the menu of the title last under the pointer below
    its title. An enabled item with a submenu opens it beside the menu while the pointer is on the
    item, and it stays open while the pointer is in it or outside both. prepare is called with each
    window the view creates (the bar and the menus), before it is shown, such as to put it in
    another band than the panel band. Shortcuts are shown after shortcut_prefix ("Ctrl+")."""

    def __init__(
        self,
        bar_rect: Callable[[], Rect],
        *,
        prepare: Callable[[Window], None] | None = None,
        bar_style: MenuBarStyle = BAR_STYLE,
        style: MenuStyle = MENU_STYLE,
        shortcut_prefix: str = "",
    ) -> None:
        self._bar_rect = bar_rect
        self._prepare = prepare
        self.bar_style = bar_style
        self.style = style
        self.shortcut_prefix = shortcut_prefix
        self.bar: MenuBarWindow | None = None
        self.menu: MenuWindow | None = None
        # The open submenu, and the index of its item in the menu.
        self.submenu: MenuWindow | None = None
        self.submenu_index: int | None = None
        self._menus: list[Menu] = []
        self._items: list[list[Item]] = []
        # The index of the menu shown below the bar.
        self.menu_index: int | None = None

    def open(
        self, menus: Sequence[Menu], items: Sequence[Sequence[Item]], pointer: Position
    ) -> None:
        self._menus = list(menus)
        self._items = [list(menu_items) for menu_items in items]
        rect = self._bar_rect()
        self.bar = MenuBarWindow([menu.title for menu in self._menus], rect, self.bar_style)
        self._show(self.bar)
        self.track(pointer)

    def track(self, pointer: Position) -> None:
        bar = self.bar
        if bar is None:
            return
        title = bar.title_at(self._relative(bar, pointer))
        if title is not None and title != self.menu_index:
            self._open_menu(title)
        menu = self.menu
        if menu is None:
            return
        submenu = self.submenu
        if submenu is not None:
            sub_index = submenu.item_at(self._relative(submenu, pointer))
            if sub_index is not None:
                submenu.set_highlighted(sub_index)
                return
        index = menu.item_at(self._relative(menu, pointer))
        if index is None:
            if submenu is not None:
                # Outside both: the submenu stays, its item still highlighted in the menu, so
                # that the pointer can cross a gap or a corner to it.
                submenu.set_highlighted(None)
            else:
                menu.set_highlighted(None)
            return
        menu.set_highlighted(index)
        item = menu.items[index]
        if item.subitems is not None and item.enabled:
            if index != self.submenu_index:
                self._open_submenu(index)
        else:
            self._close_submenu()

    def item_at(self, pointer: Position) -> tuple[int, ...] | None:
        menu = self.menu
        if menu is None or self.menu_index is None:
            return None
        submenu = self.submenu
        if submenu is not None and self.submenu_index is not None:
            sub_index = submenu.item_at(self._relative(submenu, pointer))
            if sub_index is not None:
                if not submenu.items[sub_index].enabled:
                    return None
                return self.menu_index, self.submenu_index, sub_index
        index = menu.item_at(self._relative(menu, pointer))
        if index is None or not self._items[self.menu_index][index].enabled:
            return None
        return self.menu_index, index

    def close(self) -> None:
        self._close_menu()
        if self.bar is not None:
            self.bar.destroy()
            self.bar = None

    def _open_menu(self, index: int) -> None:
        self._close_menu()
        bar = self.bar
        assert bar is not None
        self.menu_index = index
        bar.set_highlighted(index)
        title_x, _ = bar.title_spans[index]
        bar_x, bar_y = bar.get_window_position()
        menu = MenuWindow(self._items[index], self.style, self.shortcut_prefix)
        # Below the title, inside the client area's right edge where it fits.
        menu_x = max(0, min(bar_x + title_x, get_client_size()[0] - menu.width))
        menu.move((menu_x, bar_y + bar.height))
        self.menu = menu
        self._show(menu)

    def _open_submenu(self, index: int) -> None:
        """Opens the submenu of the menu's item at index beside the menu, its first item level with
        the item: at the menu's right edge, or at its left where it does not fit there."""
        self._close_submenu()
        menu = self.menu
        assert menu is not None
        subitems = menu.items[index].subitems
        assert subitems is not None
        submenu = MenuWindow(subitems, self.style, self.shortcut_prefix)
        menu_x, menu_y = menu.get_window_position()
        row_top, _ = menu_rows(menu.items, self.style)[index]
        x = menu_x + menu.width
        if x + submenu.width > get_client_size()[0]:
            x = max(0, menu_x - submenu.width)
        submenu.move((x, menu_y + row_top))
        self.submenu = submenu
        self.submenu_index = index
        self._show(submenu)

    def _close_submenu(self) -> None:
        if self.submenu is not None:
            self.submenu.destroy()
            self.submenu = None
        self.submenu_index = None

    def _close_menu(self) -> None:
        self._close_submenu()
        if self.menu is not None:
            self.menu.destroy()
            self.menu = None
        self.menu_index = None
        if self.bar is not None:
            self.bar.set_highlighted(None)

    def _show(self, window: Window) -> None:
        window.set_focusable(False)
        if self._prepare is not None:
            self._prepare(window)
        window.show()

    @staticmethod
    def _relative(window: Window, pointer: Position) -> Position:
        x, y = window.get_window_position()
        return (pointer[0] - x, pointer[1] - y)


class MenuBarWindow(BorderlessWindow):
    """The bar of a MenuBarView: the menus' titles from the left edge, the open menu's highlighted.
    It takes no pointer input of its own: the tracking hands it the pointer."""

    def __init__(self, titles: Sequence[str], rect: Rect, style: MenuBarStyle) -> None:
        x, y, width, height = rect
        super().__init__(size=(width, height), band=Band.PANEL)
        self.font = MENU_FONT
        self.move((x, y))
        self.bar_style = style
        self.titles = list(titles)
        self.highlighted: int | None = None
        # Each title's left edge and width, its padding included.
        self.title_spans: list[tuple[float, float]] = []
        left = 0.0
        for title in self.titles:
            title_width = self.font.measure_text(title)[0] + 2 * style.title_padding
            self.title_spans.append((left, title_width))
            left += title_width

    def title_at(self, position: Position) -> int | None:
        """The index of the title at position, relative to the bar."""
        if not 0 <= position[1] < self.height:
            return None
        for index, (left, width) in enumerate(self.title_spans):
            if left <= position[0] < left + width:
                return index
        return None

    def set_highlighted(self, index: int | None) -> None:
        if index != self.highlighted:
            self.highlighted = index
            self.refresh()

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = self.theme
        style = self.bar_style
        dc.set_fill_colour(resolve_colour(style.background or theme.menu_background, theme))
        dc.draw_filled_rectangle((0, 0), self.size)
        text = resolve_colour(style.text or theme.menu_text, theme)
        for index, (title, (left, width)) in enumerate(
            zip(self.titles, self.title_spans, strict=True)
        ):
            dc.set_text_colour(text)
            if index == self.highlighted:
                dc.set_fill_colour(theme.selection)
                dc.draw_filled_rectangle((left, 0), (width, self.height))
                dc.set_text_colour(theme.selection_text)
            dc.draw_text_centred(title, (left, 0), (width, self.height), horizontally=True)


class MenuWindow(BorderlessWindow):
    """A menu of a MenuBarView, below its title: the items in the style's box (MenuStyle), the
    highlighted one filled, the window being the box, which casts the style's shadow. It takes no
    pointer input of its own: the tracking hands it the pointer."""

    def __init__(self, items: Sequence[Item], style: MenuStyle, shortcut_prefix: str = "") -> None:
        super().__init__(band=Band.PANEL)
        self.font = MENU_FONT
        self.items = list(items)
        self.menu_style = style
        self.shortcut_prefix = shortcut_prefix
        self.highlighted: int | None = None
        inset = 1 + style.padding
        text_width = max((self.font.measure_text(item.text)[0] for item in self.items), default=0)
        # What an item has at its right: its shortcut, or a submenu's arrow.
        right_width = max(
            (
                style.arrow_width
                if item.subitems is not None
                else self.font.measure_text(shortcut_prefix + item.shortcut)[0]
                for item in self.items
                if item.subitems is not None or item.shortcut
            ),
            default=0,
        )
        if right_width:
            right_width += style.shortcut_gap
        box_width = max(
            style.min_width,
            2 * inset
            + style.text_left
            + menu_check_column(self.items, style)
            + text_width
            + right_width
            + style.text_right,
        )
        box_height = 2 * inset + sum(height for _, height in menu_rows(self.items, style))
        self.resize((box_width, box_height))

    def get_shadow(self) -> BoxShadow | None:
        return self.menu_style.shadow

    def item_at(self, position: Position) -> int | None:
        """The index of the item at position, relative to the window (enabled or not)."""
        inset = 1 + self.menu_style.padding
        if not inset <= position[0] < self.width - inset:
            return None
        offset = position[1] - inset
        for index, (top, height) in enumerate(menu_rows(self.items, self.menu_style)):
            if top <= offset < top + height:
                return index
        return None

    def set_highlighted(self, index: int | None) -> None:
        if index != self.highlighted:
            self.highlighted = index
            self.refresh()

    def on_paint(self) -> None:
        dc = self.create_dc()
        self.theme.paint_styled_menu(
            dc,
            self.items,
            self.menu_style,
            self.highlighted,
            shortcut_prefix=self.shortcut_prefix,
        )
