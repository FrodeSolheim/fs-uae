import os

import _fsapp
from fsapp.surfaceapi._handover import CHROME_BAND, set_band
from fsapp.surfaceapi.v1 import Band
from fsgui.borderlesswindow import BorderlessWindow
from fsgui.button import CustomButton
from fsgui.font import Font
from fsgui.image import Image
from fsgui.resources import get_images_dirs
from fsgui.scale import get_scale
from fsgui.types import Size, TColour
from fsgui.widget import Widget
from fsuae.gui.theme import FSUAETheme, chrome_background, fsuae_theme

# The height of the main window's title bar, in design units: fsapp's, so that the host window's
# hit test matches it. The bar is the theme's chrome background (also the main window border's
# inside), with no line between it and the client area.
TITLE_BAR_HEIGHT: int = _fsapp.TITLE_BAR_HEIGHT

NAME_FONT = Font("Inter/Inter", 14, Font.BOLD)
NAME_X = 16
VERSION_FONT = Font("JetBrainsMono/JetBrainsMono", 12)
# The least space between the version and the name or the buttons; with less, it is hidden.
VERSION_GAP = 16

ICON_SIZE = 12

# FIXME: Must send rectangles to fsapp for which the titlebar hit test should be
# ignored - so basically for all interactive child widgets.


class MainWindowTitleBar(BorderlessWindow):
    """The host window's title bar: the app's name at the left, the version centred on the window
    and the window buttons at the right, TITLE_BAR_HEIGHT high (as the border places it)."""

    def __init__(self, title: str, size: Size, version: str = "") -> None:
        # A panel to fsgui (not one of the UI's windows), in front of everything else to fsapp.
        super().__init__("", size=size, band=Band.PANEL)
        set_band(self.get_surface(), CHROME_BAND)
        # The host window's title bar, not a window of its own: a click on it leaves the keys where
        # they are.
        self.set_focusable(False)
        self.style.background_color = chrome_background

        self.minimize_button = MinimizeButton(self)
        self.maximize_button = MaximizeButton(self)
        self.close_button = CloseButton(self)

        self._title = title
        self._version = version

        self.on_resize()

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        width = self.width

        dc.set_fill_colour(theme.chrome_background)
        dc.draw_filled_rectangle((0, 0), self.size)

        dc.set_font(NAME_FONT)
        dc.set_text_colour(theme.primary_text)
        name_width, _ = dc.measure_text(self._title)
        dc.draw_text_centred(self._title, (NAME_X, 0), (width - NAME_X, TITLE_BAR_HEIGHT))

        if self._version:
            dc.set_font(VERSION_FONT)
            dc.set_text_colour(theme.chrome_version_text)
            version_width, _ = dc.measure_text(self._version)
            left = (width - version_width) / 2
            buttons_left = self.minimize_button.get_position()[0]
            if (
                left >= NAME_X + name_width + VERSION_GAP
                and left + version_width <= buttons_left - VERSION_GAP
            ):
                dc.draw_text_centred(
                    self._version, (0, 0), (width, TITLE_BAR_HEIGHT), horizontally=True
                )

    def on_resize(self) -> None:
        width = self.width
        side = TITLE_BAR_HEIGHT
        for index, button in enumerate(
            (self.minimize_button, self.maximize_button, self.close_button)
        ):
            button.set_size((side, side))
            button.set_position((width - side * (3 - index), 0))


class MainTitleBarButton(CustomButton):
    """A window button: an icon (an SVG image drawn with strokes, ICON_SIZE square) on the title
    bar, with a background while hovered or pressed. tooltip says what it does, for a tooltip to
    show (fsgui has no tooltips yet)."""

    def __init__(self, parent: Widget, icon_name: str, tooltip: str) -> None:
        super().__init__(parent=parent)
        self.tooltip = tooltip
        self._icon_path = _find_image(f"Window/titlebar-{icon_name}.svg")
        # The rendered icon, per pixel size and colour.
        self._icons: dict[tuple[int, TColour], Image] = {}
        # The title bar sizes the button (on_resize).

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        icon_colour = theme.primary_text
        if self.is_mouse_hovering():
            hover, pressed, hover_icon = self.hover_colours(theme)
            dc.set_fill_colour(pressed if self.is_mouse_pressed() else hover)
            dc.draw_filled_rectangle((0, 0), self.size)
            icon_colour = hover_icon
        scale = get_scale()
        icon = self._icon(round(ICON_SIZE * scale), icon_colour)
        dc.draw_image(
            icon, ((self.width - icon.width / scale) / 2, (self.height - icon.height / scale) / 2)
        )

    def hover_colours(self, theme: FSUAETheme) -> tuple[TColour, TColour, TColour]:
        """The background under the pointer, and pressed, and the icon's colour then."""
        return theme.hover, theme.pressed, theme.primary_text

    def _icon(self, pixels: int, colour: TColour) -> Image:
        key = (pixels, colour)
        icon = self._icons.get(key)
        if icon is None:
            icon = Image.from_svg(self._icon_path, (pixels, pixels)).tint(*colour)
            self._icons[key] = icon
        return icon


class MinimizeButton(MainTitleBarButton):
    def __init__(self, parent: Widget):
        super().__init__(parent, "minimize", "Minimize")

    def _on_activate(self):
        _fsapp.minimize_window()


class MaximizeButton(MainTitleBarButton):
    def __init__(self, parent: Widget):
        super().__init__(parent, "maximize", "Maximize")

    def _on_activate(self) -> None:
        from app.mainwindow import MainWindow

        main_window = MainWindow.get()
        if main_window.fullscreen:
            _fsapp.set_fullscreen(False)
        elif main_window.is_maximized():
            _fsapp.restore_window()
        else:
            _fsapp.maximize_window()


class CloseButton(MainTitleBarButton):
    def __init__(self, parent: Widget):
        super().__init__(parent, "close", "Quit FS-UAE")

    def hover_colours(self, theme: FSUAETheme) -> tuple[TColour, TColour, TColour]:
        return theme.danger, theme.danger_pressed, theme.danger_text

    def _on_activate(self) -> None:
        _fsapp.close_window()


def _find_image(name: str) -> str:
    for images_dir in get_images_dirs():
        path = os.path.join(images_dir, name)
        if os.path.exists(path):
            return path
    raise FileNotFoundError(name)
