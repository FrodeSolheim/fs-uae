import logging

from .button import CustomButton
from .image import Image
from .theme import is_dark
from .types import Size
from .widget import Widget
from .window import Window
from .windowmanager import WindowManager

logger = logging.getLogger(__name__)


class WindowTitleBar(Widget):
    """A decorated window's title bar: the title, and the minimize, maximize and close buttons on
    the right. Dragging the bar moves the window, and a double click zooms it (Window.zoom).

    A window class can have a title bar of its own (Window.create_title_bar): a subclass that makes
    its own buttons (create_buttons, buttons), lays them out (on_resize) and paints (on_paint, and
    set_active for its colours), and keeps the dragging and the double click, or does something
    else on a double click (on_double_click)."""

    def __init__(self, parent: Window, title: str, size: Size):
        super().__init__(parent=parent, size=size)

        # The theme's colour of an unfocused window's title bar until set_active.
        self.style.background_color = self.theme.title_bar_colour(False)
        self._title = title

        self._dragging = False
        self._start_drag_mouse_position = (0, 0)
        self._start_drag_window_position = (0, 0)

        self.create_buttons()
        self.on_resize()

    def create_buttons(self) -> None:
        self.minimize_button = WindowMinimizeButton(self)
        self.maximize_button = WindowMaximizeButton(self)
        self.close_button = WindowCloseButton(self)

    def buttons(self) -> list[Widget]:
        """The title bar's buttons (hidden together by a window that is only decorations)."""
        return [self.minimize_button, self.maximize_button, self.close_button]

    def set_active(self, active: bool) -> None:
        """Takes the colours of an active (focused) or inactive window (also again when the theme
        changes, Window.restyle)."""
        self.style.background_color = self.theme.title_bar_colour(active)

    def on_left_press(self):
        if WindowManager.get().get_click_count() == 2:
            self._dragging = False
            self.on_double_click()
            return
        self._dragging = True
        self._start_drag_mouse_position = WindowManager.get().get_mouse_position()
        self._start_drag_window_position = self.get_window().get_position()

    def on_double_click(self) -> None:
        """A double click on the bar: zooms the window."""
        self.get_window().zoom()

    def on_left_release(self):
        self._dragging = False

    def on_mouse_motion(self):
        if not self._dragging:
            return
        mouse_position = WindowManager.get().get_mouse_position()
        dx = mouse_position[0] - self._start_drag_mouse_position[0]
        dy = mouse_position[1] - self._start_drag_mouse_position[1]
        self.get_window().set_position(
            (
                self._start_drag_window_position[0] + dx,
                self._start_drag_window_position[1] + dy,
            )
        )

    def set_title(self, title: str) -> None:
        self._title = title
        self.refresh()

    def on_paint(self):
        dc = self.create_dc()

        theme = self.theme
        background = self.get_background_colour()
        assert background is not None
        dc.set_fill_colour(background)
        dc.draw_filled_rectangle((0, 0), self.get_size())

        title_x = theme.title_inset

        dc.set_font(dc.get_bold_ui_font())
        dc.set_text_colour(theme.text_on(background))
        dc.draw_text_centred(self._title, (title_x, 0), (self.width - title_x, self.height))

    def on_resize(self):
        width, height = self.get_size()
        # From the right: close, maximize and minimize, each as wide as the bar is high.
        x = width
        for button in reversed(self.buttons()):
            button.set_size((height, height))
            if not button.is_hidden():
                x -= height
                button.set_position((x, 0))


class WindowTitleBarButton(CustomButton):
    def __init__(self, parent: Widget, icon_data_name: str):
        super().__init__(parent=parent)

        # The title bar sizes the button (on_resize).

        # FIXME: REMOVE PATH
        path = f"Window/{icon_data_name}.png"
        self.icon = Image.from_resource(path)
        # For a dark title bar.
        self.light_icon = self.icon.tint(0xFF, 0xFF, 0xFF)

    def on_paint(self):
        dc = self.create_dc()

        size = self.get_size()
        parent = self.parent
        bar = parent.get_background_colour() if isinstance(parent, Widget) else None
        dark = bar is not None and is_dark(bar)
        if self.is_mouse_hovering() and bar is not None:
            pressed = self.is_mouse_pressed()
            dc.set_fill_colour(self.theme.title_button_background(bar, pressed))
            dc.draw_filled_rectangle((0, 0), size)
        icon = self.light_icon if dark else self.icon
        iw, ih = icon.width, icon.height
        dc.draw_image_scaled(icon, ((size[0] - iw) // 2, (size[1] - ih) // 2))


class WindowMenuButton(WindowTitleBarButton):
    def __init__(self, parent: Widget):
        super().__init__(parent, "menu")

    def _on_activate(self):
        logger.warning("FIXME: Not implemented: menu")


class WindowMinimizeButton(WindowTitleBarButton):
    def __init__(self, parent: Widget):
        super().__init__(parent, "minimize")

    def _on_activate(self):
        logger.warning("FIXME: Not implemented: minimize")


class WindowMaximizeButton(WindowTitleBarButton):
    def __init__(self, parent: Widget):
        super().__init__(parent, "maximize")

    def _on_activate(self):
        super()._on_activate()
        self.get_window().zoom()


class WindowCloseButton(WindowTitleBarButton):
    def __init__(self, parent: Widget):
        super().__init__(parent, "close")

    def _on_activate(self):
        # FIXME: window.request_close (?)
        self.get_window().close()
