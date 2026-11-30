import logging
from collections.abc import Callable
from typing import Any, Sequence, Union

from fsapp.surfaceapi.v1 import Navigation, NavigationEvent, Role

from .borderlesswindow import BorderlessWindow
from .font import Font
from .item import Item
from .signal import Signal
from .theme import FlatStyle, MenuStyle
from .types import Position, Size
from .widget import Widget
from .window import Window
from .windowmanager import get_client_size

logger = logging.getLogger(__name__)


class Choice(Widget):
    def __init__(
        self,
        items: Sequence[Union["Item", str]],
        *,
        font: Font | None = None,
        parent: Widget | None = None,
        size: Size | None = None,
        wrap: bool = False,
        controlled: bool = False,
        style: FlatStyle | None = None,
        name: str | None = None,
    ) -> None:
        """With a style, the choice has the flat look (FlatStyle) instead of the button images."""
        super().__init__(font=font, parent=parent, size=size, name=name)
        self._flat = style

        # A controlled choice shows only what the program sets; an uncontrolled one shows the user's
        # choice before emitting it.
        self._controlled = controlled
        # Every choice the user makes from the menu, the shown item's included; not the program's.
        self.selected = Signal[int]()

        self.index: int = 0
        self.items: list[Item] = []
        self._menu: ChoiceMenu | None = None
        self.set_items(items)

        # FIXME: Why incorrect place?
        # Button("Heisann").move((0, 0))
        # Label("Heisann og hoppsann").move((0, 0))
        # abel("Heisann og hoppsann").move((0, 0))

        # FIXME: Do we need to call this? Will on_resize be called at least once?
        # self._maybe_call_on_resize (storing last size?)
        # self._maybe_call_on_resize
        # -> self._on_resize (fsgui internal)
        # -> self._on_resize_function/callback (?)
        # -> self.on_resize

        # _on_resize_function overrides on_resize or the other way round?
        self.on_resize()

    def set_items(self, items: Sequence[Item | str]) -> None:
        """Replaces the items, still showing the shown item (the same Item, or else one with its
        data; else the first), and closes the menu if it is open; emits nothing."""
        new_items = [item if isinstance(item, Item) else Item(item) for item in items]
        for i, item in enumerate(new_items):
            item.index = i
        index = 0
        if self.index < len(self.items):
            shown = self.items[self.index]
            matches = [item.index for item in new_items if item is shown]
            # Items can share data (None for plain text), so the shown index comes first.
            if self.index < len(new_items) and new_items[self.index].data == shown.data:
                matches.append(self.index)
            matches += [item.index for item in new_items if item.data == shown.data]
            if matches:
                index = matches[0]
        self.items = new_items
        self.index = index
        if self._menu is not None:
            if not self._menu.is_destroyed():
                self._menu.close()
            self._menu = None
        self.refresh()

    def describe_text(self) -> str:
        # The shown item's text.
        return self.items[self.index].text if self.index < len(self.items) else ""

    def describe_value(self) -> int:
        return self.index

    # FIXME: Same as ListView?
    def add_item(self, item: Item | str) -> None:
        self.set_items([*self.items, item])

    def remove_item_by_index(self, index: int) -> None:
        self.set_items(self.items[:index] + self.items[index + 1 :])

    # FIXME: Same as ListView?
    def remove_item_by_data(self, data: Any) -> None:
        for i, item in enumerate(self.items):
            if item.data == data:
                self.remove_item_by_index(i)
                break
        else:
            logger.warning("remove_item_by_data - item not found")

    @property
    def button_size(self) -> Size:
        theme = self.theme
        return theme.choice_button_width, theme.control_height

    def calculate_min_height(self, width: float) -> float:
        return self._flat.height if self._flat is not None else self.theme.control_height

    def calculate_min_width(self) -> float:
        # FIXME: This should be handled by Widget?
        if self._min_width is not None:
            return self._min_width

        # The outline, the text's margins and the button.
        if self._flat is not None:
            space = self._flat.text_left + self._flat.text_right
        else:
            space = 1 + 2 * self.theme.text_inset + self.theme.choice_button_width
        min_width = 0.0
        for item in self.items:
            tw, _th = self.font.measure_text(item.text)
            min_width = max(min_width, space + tw)
        return min_width

    def item_data(self, index: int) -> Any:
        return self.items[index].data

    def find_index_by_data(self, data: Any) -> int | None:
        for item in self.items:
            if item.data == data:
                return item.index
        return None

    def on_left_press(self) -> None:
        if not self.enabled:
            return
        self._open_dropdown()

    def on_paint(self) -> None:
        if self._flat is not None:
            self._paint_flat(self._flat)
            return
        dc = self.create_dc()
        theme = self.theme
        enabled = self.enabled

        button_pos = (self.width - self.button_size[0], 0)

        # FIXME: Pressed state

        # A bit inefficient to draw the box behind the button. Oh well.
        theme.paint_box(dc, (0, 0), self.size, enabled=enabled)
        theme.paint_button(dc, button_pos, self.button_size, enabled=enabled, pressed=self.pressed)
        theme.paint_menu_arrow(dc, button_pos, self.button_size, enabled=enabled)

        dc.set_pen_colour(theme.field_outline_colour(enabled))
        # Overriding button corner
        button_x, button_y, _, button_height = dc.rect_to_view_pixels(button_pos, self.button_size)
        unit = dc.design_line_to_pixels(1)
        dc.set_fill_colour(dc.pen_colour)
        pixels = dc.pixel_view
        pixels.draw_filled_rectangle((button_x, button_y), (unit, unit))
        pixels.draw_filled_rectangle((button_x, button_y + button_height - unit), (unit, unit))
        # dc.draw_line((button_pos), (button_pos[0], 0))

        # FIXME: can self.index be none?
        if len(self.items) > 0 and self.index is not None:
            text = self.items[self.index].text
        else:
            text = ""
        dc.set_text_colour(theme.field_text_colour(enabled))
        inset = theme.text_inset
        text_width = self.width - 2 * inset - self.button_size[0]
        dc.draw_text_centred(text, (inset, 0), (text_width, self.height), elide=True)

    def _paint_flat(self, style: FlatStyle) -> None:
        dc = self.create_dc()
        theme = self.theme
        theme.paint_flat_box(dc, self.size, style, enabled=self.enabled)
        colour = theme.flat_text_colour(style, self.enabled)
        button_x = self.width - style.button_width
        theme.paint_chevron(dc, (button_x, 0), (style.button_width, self.height), colour)
        text = self.items[self.index].text if self.items else ""
        dc.set_text_colour(colour)
        text_width = self.width - style.text_left - style.text_right
        dc.draw_text_centred(text, (style.text_left, 0), (text_width, self.height), elide=True)

    def _open_dropdown(self) -> None:
        def on_chosen(index: int) -> None:
            if not self._controlled:
                self.set_index(index)
            self.selected.emit(index)

        dropdown = ChoiceMenu(self.get_window(), self.items, self.index, on_chosen)
        self._menu = dropdown
        dropdown.set_width(self.width)
        open_menu_at(dropdown, self)
        self.transfer_mouse_tracking(dropdown)

    def set_index(self, index: int) -> None:
        """Shows the item; emits nothing."""
        if index == self.index:
            return
        self.index = index
        self.refresh()


def open_menu_at(menu: "ChoiceMenu", widget: Widget, *, above_gap: float | None = None) -> None:
    """Shows the menu below the widget, or above it where there is no room below, their outlines
    overlapping. With above_gap, above it with that gap between them. A styled menu's box is placed
    so, its shadow around it."""
    x, y = widget.get_absolute_position()
    top, _, bottom, left = menu.shadow_margins
    box_height = menu.height - top - bottom
    if above_gap is not None:
        box_y = y - above_gap - box_height
    else:
        box_y = y + widget.height - 1
        if box_y + box_height > get_client_size()[1]:
            box_y = y - box_height + 1
    menu.move((x - left, box_y - top))
    menu.show()


class ChoiceMenu(BorderlessWindow):
    """A choice's menu: a popup of the choice's window, so that fsapp makes it the key target while
    it is open and tells it of a press outside it (OutsideClick), which closes it. An item chosen
    closes the menu, then on_chosen is called with its index.

    With a style (MenuStyle), the menu has that look, and its window is translucent and larger than
    its box by the shadow's margins (shadow_margins); a press on the shadow is a press on the menu,
    which closes it on release."""

    def __init__(
        self,
        parent: Window,
        items: list[Item],
        index: int,
        on_chosen: Callable[[int], None],
        *,
        style: MenuStyle | None = None,
    ) -> None:
        size = 200, 100
        super().__init__(size=size, role=Role.POPUP, parent=parent)

        self.set_focusable(False)

        self.items = items  # .copy()

        self.index = index

        self._on_chosen: Callable[[int], None] | None = on_chosen
        self._temp_index = self.index

        # self.style.background_color = Colour.RED

        # FIXME: Free surfaces and textures

        self._menu_style = style
        # How far the window reaches beyond the menu's box (top, right, bottom, left).
        self.shadow_margins: tuple[float, float, float, float] = (0, 0, 0, 0)
        if style is None:
            self.item_height = self.theme.item_height
            # FIXME: Could use padding
            # self.border_width = 1
            self.padding = (1, 1, 1, 1)
        else:
            self.item_height = style.item_height
            if style.shadow is not None:
                self.shadow_margins = style.shadow.margins()
                self.get_surface().set_translucent(True)
            inset = 1 + style.padding
            top, right, bottom, left = self.shadow_margins
            self.padding = (top + inset, right + inset, bottom + inset, left + inset)

        # FIXME: Maybe set width based on largest item
        # width = 320 + self.padding[1] + self.padding[3]
        width = 1
        height = self.item_height * len(self.items) + self.padding[0] + self.padding[2]
        self.resize((width, height))

        # ...?
        self.enable_mouse_motion_events()

        # Do not close on release the first time unless having hovered over an
        # item. This is to avoid closing the menu immediately after having
        # opened in (on mouse press).
        self._close_on_release = False

    def get_index_at_position(self, position: Position) -> int | None:
        x, y = position
        if x < self.padding[3] or x >= self.width - self.padding[1]:
            return None
        if y < self.padding[0] or y >= self.height - self.padding[2]:
            return None
        return int(
            ((y - self.padding[0]) / (self.height - self.padding[0] - self.padding[2]))
            * len(self.items)
        )

    def on_left_press(self) -> None:
        # A press on the open menu itself (not the one that opened it, handed over by the choice).
        self._close_on_release = True

    def on_left_release(self) -> None:
        index = self.get_index_at_position(self.get_mouse_position())
        if index is not None:
            if self.items[index].enabled:
                self._choose(index)
        if self._close_on_release and not self.is_destroyed():
            self.close()

    def on_mouse_motion(self):
        index = self.get_index_at_position(self.get_mouse_position())
        if index is not None:
            self._close_on_release = True
            if index != self._temp_index:
                if self.items[index].enabled:
                    self.set_temp_index(index)

    def on_outside_click(self) -> None:
        self.close()

    def on_navigation(self, event: NavigationEvent) -> None:
        match event.value:
            case Navigation.UP:
                self._move_temp_index(-1)
            case Navigation.DOWN:
                self._move_temp_index(1)
            case Navigation.ACCEPT:
                if self.items[self._temp_index].enabled:
                    self._choose(self._temp_index)
                else:
                    self.close()
            # Menu leaves the menu too (the top may move the focus elsewhere).
            case Navigation.BACK | Navigation.MENU:
                self.close()
            case _:
                pass

    def _choose(self, index: int) -> None:
        """The user has chosen the item (enabled): closes the menu, then calls on_chosen."""
        on_chosen = self._on_chosen
        self.index = index
        self.close()
        if on_chosen is not None:
            on_chosen(index)

    def _move_temp_index(self, step: int) -> None:
        """Highlights the next enabled item up (step -1) or down (step 1), if there is one."""
        index = self._temp_index + step
        while 0 <= index < len(self.items):
            if self.items[index].enabled:
                self.set_temp_index(index)
                return
            index += step

    def _on_destroy(self) -> None:
        super()._on_destroy()
        self._on_chosen = None

    def set_box_width(self, width: float) -> None:
        """Sets the width of the menu's box (its window's, less the shadow's margins)."""
        _, right, _, left = self.shadow_margins
        self.set_width(left + width + right)

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = self.theme
        if self._menu_style is not None:
            top, right, bottom, left = self.shadow_margins
            box = (left, top, self.width - left - right, self.height - top - bottom)
            theme.paint_styled_menu(dc, self.items, box, self._menu_style, self._temp_index)
            return
        theme.paint_items(dc, self.items, self.size, self.padding, self._temp_index)

    def set_index(self, index: int) -> None:
        if index == self.index:
            return
        self.index = index

    # FIXME: Rename "temp_index" to "something_index"
    def set_temp_index(self, index: int) -> None:
        if index == self._temp_index:
            return
        self._temp_index = index
        self.refresh()


# class ChoiceButton(CustomButton):
#     def __init__(self) -> None:
#         super().__init__()

#     # # FIXME: Should not be necessary with explicit size
#     # def calculate_min_height(self, width: int) -> int:
#     #     return 28

#     # # FIXME: Should not be necessary with explicit size
#     # def calculate_min_width(self) -> int:
#     #     return 28

#     def on_paint(self) -> None:
#         dc = self.create_dc()

#         # FIXME: FROM THEME
#         dc.set_pen_colour(Colour.GREY_AA)
#         dc.set_fill_colour(Colour.GREY_EE)

#         dc.draw_filled_rectangle_with_outline((0, 0), self.size)
#         dc.draw_filled_rectangle_with_outline((0, 0), (28, 28))
