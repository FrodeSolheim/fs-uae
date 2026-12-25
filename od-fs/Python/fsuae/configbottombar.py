"""The configuration window's bottom bar: the Save split button at the left (Save, and a menu with
Save as… and Revert to saved), a line of text after it (why settings are greyed out while the
configuration runs), and Start at the right. Only fsgui is used here; the window does what the
buttons ask for.

fsgui has no tooltips and no pointer cursors yet: the buttons keep their tooltip (as IconButton
does) for when it has."""

from collections.abc import Callable

from fsgui.button import BaseButton
from fsgui.font import Font
from fsgui.item import Item
from fsgui.label import Label
from fsgui.layout import HorizontalLayout
from fsgui.menubutton import MenuButton
from fsgui.path import Path
from fsgui.theme import CONTROL_RADIUS, FlatStyle, MenuStyle
from fsgui.widget import Widget

from fsuae.gui.theme import fsuae_theme, secondary_text, window_background

# Top, right, bottom and left; the top line is inside the top padding.
PADDING = (12, 16, 12, 16)
BUTTON_HEIGHT = 36
BUTTON_PADDING = 16
BUTTON_RADIUS = CONTROL_RADIUS


SAVE_FONT = Font("UI", 13, Font.SEMI_BOLD)
SAVE_STYLE = FlatStyle(height=BUTTON_HEIGHT, radius=BUTTON_RADIUS, gradient=True)
MENU_PART_WIDTH = 32
MENU_GAP = 4
MENU_STYLE = MenuStyle()

START_FONT = Font("UI", 13, Font.BOLD)
START_MIN_WIDTH = 96
# The play triangle's view box, and the gap between it and the text.
PLAY_SIZE = (12, 14)
PLAY_GAP = 8

# The space between Save and the line of text after it (and between that line and Start).
REASON_GAP = 16

START_TOOLTIP = "Start the Amiga"
START_BLOCKED_TOOLTIP = "Fix the problem above to start"
START_RUNNING_TOOLTIP = "The configuration is running"


class SaveButton(BaseButton):
    """The split button's Save part: no outline on its right, where the menu part's is."""

    def __init__(self) -> None:
        super().__init__(name="save")
        self.font = SAVE_FONT
        self.text = "Save"

    def calculate_min_width(self) -> float:
        return BUTTON_PADDING + self.font.measure_text(self.text)[0] + BUTTON_PADDING

    def calculate_min_height(self, width: float) -> float:
        return BUTTON_HEIGHT

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = self.theme
        theme.paint_flat_box(
            dc,
            self.size,
            SAVE_STYLE,
            enabled=self.enabled,
            corners=(True, False, False, True),
            sides=(True, False, True, True),
            pressed=self.enabled and self.is_mouse_pressed() and self.is_mouse_hovering(),
            hover=self.is_mouse_hovering(),
        )
        dc.set_text_colour(theme.flat_text_colour(SAVE_STYLE, self.enabled))
        dc.draw_text_centred(self.text, (0, 0), self.size, horizontally=True)


class SaveMenuButton(MenuButton):
    """The split button's menu part: a chevron, opening the menu above the split button."""

    def __init__(self, items: list[Item]) -> None:
        super().__init__("", items, menu_style=MENU_STYLE, menu_above_gap=MENU_GAP)
        self.tooltip = "More ways to save"

    def calculate_min_width(self) -> float:
        return MENU_PART_WIDTH

    def calculate_min_height(self, width: float) -> float:
        return BUTTON_HEIGHT

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = self.theme
        theme.paint_flat_box(
            dc,
            self.size,
            SAVE_STYLE,
            enabled=self.enabled,
            corners=(False, True, True, False),
            pressed=self.enabled and self.pressed,
            hover=self.is_mouse_hovering(),
        )
        colour = theme.flat_text_colour(SAVE_STYLE, self.enabled)
        theme.paint_chevron(dc, (0, 0), self.size, colour)


class StartButton(BaseButton):
    """The window's default button. Disabled while the configuration runs or has a blocking
    problem."""

    def __init__(self) -> None:
        super().__init__(name="start")
        self.font = START_FONT
        self.text = "Start"
        self.tooltip = START_TOOLTIP

    def set_state(self, *, running: bool, blocked: bool) -> None:
        self.set_enabled(not running and not blocked)
        if running:
            self.tooltip = START_RUNNING_TOOLTIP
        else:
            self.tooltip = START_BLOCKED_TOOLTIP if blocked else START_TOOLTIP

    def _content_width(self) -> float:
        return PLAY_SIZE[0] + PLAY_GAP + self.font.measure_text(self.text)[0]

    def calculate_min_width(self) -> float:
        return max(START_MIN_WIDTH, BUTTON_PADDING + self._content_width() + BUTTON_PADDING)

    def calculate_min_height(self, width: float) -> float:
        return BUTTON_HEIGHT

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        width, height = self.size
        if self.enabled:
            theme.paint_flat_box(
                dc,
                self.size,
                SAVE_STYLE,
                enabled=True,
                pressed=self.is_mouse_pressed() and self.is_mouse_hovering(),
                hover=self.is_mouse_hovering(),
            )
            foreground = theme.flat_text_colour(SAVE_STYLE, True)
        else:
            # Running or blocked: flat, as it was when Start was in the accent colour.
            dc.set_fill_colour(theme.accent_disabled)
            dc.fill_path(Path().rounded_rectangle(0, 0, width, height, (BUTTON_RADIUS,) * 4))
            foreground = theme.accent_disabled_text
        x = (width - self._content_width()) / 2
        y = (height - PLAY_SIZE[1]) / 2
        x, y = dc.snap_to_pixels((x, y))
        dc.set_fill_colour(foreground)
        dc.fill_path(
            Path().move_to(x + 1, y + 1).line_to(x + 11, y + 7).line_to(x + 1, y + 13).close()
        )
        dc.set_text_colour(foreground)
        text_x = x + PLAY_SIZE[0] + PLAY_GAP
        dc.draw_text_centred(self.text, (text_x, 0), (width - text_x, height))


class BottomBar(Widget):
    """Save, its menu and Start, from edge to edge along the window's bottom."""

    def __init__(
        self,
        *,
        save: Callable[[], None],
        save_as: Callable[[], None],
        revert: Callable[[], None],
        start: Callable[[], None],
    ) -> None:
        super().__init__(padding=PADDING)
        self.style.background_color = window_background
        self.save_as_item = Item("Save as…", data=save_as)
        self.revert_item = Item("Revert to saved", data=revert)
        with HorizontalLayout():
            self.save_button = SaveButton().on_activate(save)
            self.save_menu_button = SaveMenuButton([self.save_as_item, self.revert_item])
            # Takes the space between Save and Start also while its text is hidden.
            reason_area = Widget(padding=(0, REASON_GAP, 0, REASON_GAP)).expand()
            with reason_area, HorizontalLayout():
                # One line, cut short with an ellipsis when it does not fit.
                self.reason_label = Label(elide=True, text_color=secondary_text).expand()
                self.reason_label.set_hidden(True)
            self.start_button = StartButton().on_activate(start)
        self.save_menu_button.menu_anchor = self.save_button
        self.save_menu_button.chosen.connect(lambda item: item.data())
        # Temporarily disabled.
        self.save_button.set_enabled(False)
        self.save_menu_button.set_enabled(False)

    def set_modified(self, modified: bool) -> None:
        """Revert to saved is offered only when there are unsaved changes."""
        self.revert_item.set_enabled(modified)

    def calculate_min_height(self, width: float) -> float:
        top, right, bottom, left = self.padding
        assert self.layout is not None
        return top + self.layout.calculate_min_height(width - left - right) + bottom

    def calculate_min_width(self) -> float:
        top, right, bottom, left = self.padding
        assert self.layout is not None
        return left + self.layout.calculate_min_width() + right

    def on_paint(self) -> None:
        super().on_paint()
        dc = self.create_dc()
        dc.set_pen_colour(fsuae_theme(self.theme).bottom_bar_divider)
        dc.draw_outline((0, 0), self.size, right=False, bottom=False, left=False)
