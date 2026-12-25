import logging
from collections.abc import Callable
from typing import Any, Sequence, Union

from fsapp.api.surface.v1 import Keycode, KeyDown, Navigation, NavigationEvent, Role

from .borderlesswindow import BorderlessWindow
from .font import Font
from .item import Item
from .scrollarea import THUMB_MARGIN, THUMB_MIN_HEIGHT, paint_thumb
from .signal import Signal
from .theme import CONTROL_RADIUS, BoxShadow, FlatStyle, MenuStyle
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
        self.enable_hover_state()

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

    def accepts_focus(self) -> bool:
        return self.enabled

    def focus_ring_rect(self) -> tuple[Position, Size, float] | None:
        radius = self._flat.radius if self._flat is not None else CONTROL_RADIUS
        return (0, 0), self.size, radius

    def on_key_press(self, event: KeyDown) -> bool:
        """With focus: Space, Return or the up and down arrows open the menu."""
        if event.keycode not in (
            Keycode.SPACE,
            Keycode.RETURN,
            Keycode.KP_ENTER,
            Keycode.UP,
            Keycode.DOWN,
        ):
            return False
        if self.enabled and (self._menu is None or self._menu.is_destroyed()):
            self._open_dropdown()
        return True

    def on_paint(self) -> None:
        if self._flat is not None:
            self._paint_flat(self._flat)
            return
        dc = self.create_dc()
        theme = self.theme
        enabled = self.enabled

        button_pos = (self.width - self.button_size[0], 0)

        # FIXME: Pressed state

        # The field's box, and the arrow's part at its right after a divider (a line of the
        # outline's colour between the outline's top and bottom).
        theme.paint_box(dc, (0, 0), self.size, enabled=enabled)
        button_x, button_y, _, button_height = dc.rect_to_view_pixels(button_pos, self.button_size)
        unit = dc.design_line_to_pixels(1)
        dc.set_fill_colour(theme.field_outline_colour(enabled))
        dc.pixel_view.draw_filled_rectangle(
            (button_x, button_y + unit), (unit, button_height - 2 * unit)
        )
        theme.paint_menu_arrow(dc, button_pos, self.button_size, enabled=enabled)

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
        # Pressed while its menu is open.
        pressed = self._menu is not None and not self._menu.is_destroyed()
        theme.paint_flat_box(
            dc,
            self.size,
            style,
            enabled=self.enabled,
            pressed=pressed,
            hover=self.is_mouse_hovering(),
        )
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
        dropdown.on_destroy(self.refresh)
        self.refresh()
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
    """Shows the menu below the widget, their outlines overlapping. A menu that scrolls shows fewer
    items where the room below ends, and goes above the widget when the room below has fewer than
    MIN_VISIBLE_ITEMS and there is more room above; another menu goes above where it does not fit
    below. With above_gap, above it with that gap between them."""
    x, y = widget.get_absolute_position()
    if above_gap is not None:
        menu_y = y - above_gap - menu.height
    else:
        menu_y = y + widget.height - 1
        room_below = get_client_size()[1] - menu_y
        room_above = y + 1
        if menu.height > room_below:
            if not menu.scrolls:
                menu_y = y - menu.height + 1
            elif menu.items_fitting(room_below) < MIN_VISIBLE_ITEMS and room_above > room_below:
                menu.fit_height(room_above)
                menu_y = y - menu.height + 1
            else:
                menu.fit_height(room_below)
    menu.move((x, menu_y))
    menu.show()


# A choice's menu shows at most this many items at once, and scrolls the others into view.
MAX_VISIBLE_ITEMS = 12
# A menu goes above its choice when fewer than this many items fit below it.
MIN_VISIBLE_ITEMS = 4
# Items a notch of the wheel scrolls.
WHEEL_ITEMS = 3
# The scroll bar: the width that takes presses at the menu's right edge (inside the padding), and
# its thumb, as a scroll area's.
SCROLL_BAR_WIDTH = 12


class ChoiceMenu(BorderlessWindow):
    """A choice's menu: a popup of the choice's window, so that fsapp makes it the key target while
    it is open and tells it of a press outside it (OutsideClick), which closes it. An item chosen
    closes the menu, then on_chosen is called with its index.

    Without a style, it shows at most MAX_VISIBLE_ITEMS items (fewer where open_menu_at fits it to
    the room it has), and scrolls the others into view: by the wheel, by its scroll bar at the right
    edge (dragged, or pressed above or below the thumb for a page), and by navigation, which keeps
    the highlighted item in view. It opens with the chosen item in view.

    With a style (MenuStyle), the menu has that look, shows every item, and casts the style's
    shadow (drawn by fsapp around the window, which is the menu's box); a press on the shadow is
    outside the menu."""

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

        self._menu_style = style
        if style is None:
            self.item_height = self.theme.item_height
            self.padding = (1, 1, 1, 1)
        else:
            self.item_height = style.item_height
            inset = 1 + style.padding
            self.padding = (inset, inset, inset, inset)
        # Whether the menu shows fewer items than it has, scrolled (a styled menu shows them all).
        self.scrolls = style is None
        # The first item shown, and how many are shown.
        self._first = 0
        self._count = min(len(self.items), MAX_VISIBLE_ITEMS) if self.scrolls else len(self.items)
        # The wheel's turn not yet scrolled (a fraction of an item).
        self._wheel_rest = 0.0
        # While the scroll bar's thumb is dragged: where it was pressed, from the thumb's top.
        self._thumb_grab: float | None = None
        # Whether the pointer is over the scroll bar (the thumb is then active).
        self._bar_hover = False

        width = 1
        self.resize((width, self._height_for(self._count)))
        self._scroll_into_view(self.index, centre=True)

        self.enable_mouse_motion_events()

        # Do not close on release the first time unless having hovered over an
        # item. This is to avoid closing the menu immediately after having
        # opened in (on mouse press).
        self._close_on_release = False

    def _height_for(self, count: int) -> float:
        return self.item_height * count + self.padding[0] + self.padding[2]

    def items_fitting(self, height: float) -> int:
        """How many items a menu of this height shows (at most all of them)."""
        room = height - self.padding[0] - self.padding[2]
        return max(min(int(room // self.item_height), len(self.items)), 1)

    def fit_height(self, height: float) -> None:
        """Shows as many items as fit in the height (at most MAX_VISIBLE_ITEMS, at least one), the
        chosen item in view. A styled menu does not scroll, and keeps its height."""
        if not self.scrolls:
            return
        self._count = min(self.items_fitting(height), MAX_VISIBLE_ITEMS)
        self.resize((self.width, self._height_for(self._count)))
        self._scroll_into_view(self.index, centre=True)

    def visible_items(self) -> tuple[int, int]:
        """The first item shown, and how many are shown."""
        return self._first, self._count

    def has_scroll_bar(self) -> bool:
        return self._count < len(self.items)

    def _max_first(self) -> int:
        return len(self.items) - self._count

    def _scroll_to(self, first: int) -> None:
        first = min(max(first, 0), self._max_first())
        if first != self._first:
            self._first = first
            self.refresh()

    def _scroll_into_view(self, index: int, *, centre: bool = False) -> None:
        if centre and not self._first <= index < self._first + self._count:
            self._scroll_to(index - (self._count - 1) // 2)
        elif index < self._first:
            self._scroll_to(index)
        elif index >= self._first + self._count:
            self._scroll_to(index - self._count + 1)

    def _in_scroll_bar(self, x: float) -> bool:
        return self.has_scroll_bar() and x >= self.width - self.padding[1] - SCROLL_BAR_WIDTH

    def _thumb(self) -> tuple[float, float]:
        """The scroll bar's thumb: its top and height, as a scroll area's."""
        track = self.height - 2 * THUMB_MARGIN
        height = max(track * self._count / len(self.items), THUMB_MIN_HEIGHT)
        max_first = self._max_first()
        top = THUMB_MARGIN + (track - height) * (self._first / max_first if max_first else 0)
        return top, height

    def get_index_at_position(self, position: Position) -> int | None:
        x, y = position
        if x < self.padding[3] or x >= self.width - self.padding[1] or self._in_scroll_bar(x):
            return None
        if y < self.padding[0] or y >= self.height - self.padding[2]:
            return None
        row = int((y - self.padding[0]) // self.item_height)
        return self._first + min(row, self._count - 1)

    def on_wheel(self, dx: float, dy: float) -> bool:
        if not self.has_scroll_bar():
            return False
        self._wheel_rest -= dy * WHEEL_ITEMS
        steps = int(self._wheel_rest)
        self._wheel_rest -= steps
        self._scroll_to(self._first + steps)
        return True

    def on_left_press(self) -> None:
        # A press on the open menu itself (not the one that opened it, handed over by the choice).
        x, y = self.get_mouse_position()
        if self._in_scroll_bar(x):
            top, height = self._thumb()
            if top <= y < top + height:
                self._thumb_grab = y - top
                self.refresh()
            else:
                page = self._count if y >= top else -self._count
                self._scroll_to(self._first + page)
            return
        self._close_on_release = True

    def on_left_release(self) -> None:
        if self._thumb_grab is not None:
            self._thumb_grab = None
            self.refresh()
            return
        x, y = self.get_mouse_position()
        if self._in_scroll_bar(x):
            return
        index = self.get_index_at_position((x, y))
        if index is not None:
            if self.items[index].enabled:
                self._choose(index)
        if self._close_on_release and not self.is_destroyed():
            self.close()

    def on_mouse_motion(self):
        bar_hover = self._in_scroll_bar(self.get_mouse_position()[0])
        if bar_hover != self._bar_hover:
            self._bar_hover = bar_hover
            self.refresh()
        if self._thumb_grab is not None:
            self._drag_thumb(self.get_mouse_position()[1])
            return
        index = self.get_index_at_position(self.get_mouse_position())
        if index is not None:
            self._close_on_release = True
            if index != self._temp_index:
                if self.items[index].enabled:
                    self.set_temp_index(index)

    def _drag_thumb(self, y: float) -> None:
        assert self._thumb_grab is not None
        _, height = self._thumb()
        room = self.height - 2 * THUMB_MARGIN - height
        fraction = (y - self._thumb_grab - THUMB_MARGIN) / room if room > 0 else 0
        self._scroll_to(round(min(max(fraction, 0), 1) * self._max_first()))

    def on_outside_click(self) -> None:
        self.close()

    def on_navigation(self, event: NavigationEvent) -> None:
        page = max(self._count - 1, 1)
        match event.value:
            case Navigation.UP:
                self._move_temp_index(-1)
            case Navigation.DOWN:
                self._move_temp_index(1)
            case Navigation.PAGE_BACK:
                self._highlight_from(self._temp_index - page, 1)
            case Navigation.PAGE_FORWARD:
                self._highlight_from(self._temp_index + page, -1)
            case Navigation.FIRST:
                self._highlight_from(0, 1)
            case Navigation.LAST:
                self._highlight_from(len(self.items) - 1, -1)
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

    def _highlight_from(self, index: int, step: int) -> None:
        """Highlights the enabled item nearest the index (kept within the items) in the direction
        of step (1 down, -1 up), else the nearest the other way."""
        index = min(max(index, 0), len(self.items) - 1)
        for direction in (step, -step):
            i = index
            while 0 <= i < len(self.items):
                if self.items[i].enabled:
                    self.set_temp_index(i)
                    return
                i += direction

    def _on_destroy(self) -> None:
        super()._on_destroy()
        self._on_chosen = None

    def get_shadow(self) -> BoxShadow | None:
        """A styled menu's shadow (its style's), else none."""
        return None if self._menu_style is None else self._menu_style.shadow

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = self.theme
        if self._menu_style is not None:
            theme.paint_styled_menu(dc, self.items, self._menu_style, self._temp_index)
            return
        shown = self.items[self._first : self._first + self._count]
        row = self._temp_index - self._first
        highlighted = row if 0 <= row < self._count else None
        theme.paint_items(dc, shown, self.size, self.padding, highlighted)
        if self.has_scroll_bar():
            top, height = self._thumb()
            # The scroll bar is inside the menu's padding (its outline).
            top_padding, right_padding, bottom_padding, _ = self.padding
            paint_thumb(
                dc,
                theme,
                self.width - right_padding,
                self.height - top_padding - bottom_padding,
                top,
                height,
                hover=self._bar_hover,
                pressed=self._thumb_grab is not None,
                area_top=top_padding,
            )

    def set_index(self, index: int) -> None:
        if index == self.index:
            return
        self.index = index

    # FIXME: Rename "temp_index" to "something_index"
    def set_temp_index(self, index: int) -> None:
        if index == self._temp_index:
            return
        self._temp_index = index
        self._scroll_into_view(index)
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
