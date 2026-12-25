import os

import _fsapp
from fsapp import fsapp
from fsapp.api.surface._handover import CHROME_BAND, set_band
from fsapp.api.surface.v1 import Band
from fsgui.borderlesswindow import BorderlessWindow
from fsgui.button import CustomButton
from fsgui.drawingcontext import DrawingContext
from fsgui.font import Font
from fsgui.image import Image
from fsgui.path import Path
from fsgui.resources import get_images_dirs
from fsgui.scale import get_scale, scaled, to_pixels
from fsgui.types import Size, TColour
from fsgui.widget import Widget
from fsuae.gui.theme import FSUAETheme, chrome_title_bar, fsuae_theme

# The height of the main window's title bar, in design units: fsapp's, so that the host window's
# hit test matches it. The bar is the theme's chrome_title_bar, with no line between it and the
# client area.
TITLE_BAR_HEIGHT: int = _fsapp.TITLE_BAR_HEIGHT

NAME_FONT = Font("Inter/Inter", 14, Font.BOLD, hinting=False)
# The app's icon at the left, centred in the bar, with the name after it.
APP_ICON_PATH = ("Icons", "FS-UAE", "24.svg")
APP_ICON_X = 8
APP_ICON_SIZE = 24
APP_ICON_GAP = 8
NAME_X = APP_ICON_X + APP_ICON_SIZE + APP_ICON_GAP
# Without the icon, the name has a margin of its own from the left edge.
NAME_X_WITHOUT_LOGO = 16
VERSION_FONT = Font("JetBrainsMono/JetBrainsMono", 13)
# The least space between the version and the name or the buttons; with less, it is hidden.
VERSION_GAP = 16

# The pill after the name that shows the development stage (prerelease, such as "alpha") in
# capitals: the gap after the name, the padding (top and bottom, left and right) and the corners'
# radius.
PILL_FONT = Font("Inter/Inter", 11, Font.EXTRA_BOLD, letter_spacing=0.08)
PILL_GAP = 9
PILL_PADDING = (2, 7)
PILL_RADIUS = 3

ICON_SIZE = 12

# FIXME: Must send rectangles to fsapp for which the titlebar hit test should be
# ignored - so basically for all interactive child widgets.


class MainWindowTitleBar(BorderlessWindow):
    """The host window's title bar: the app's name at the left, with the prerelease stage (such as
    "alpha") in a pill after it, the version centred on the window and the window buttons at the
    right, TITLE_BAR_HEIGHT high (as the border places it). The pill is part of the title bar, not
    a widget of its own: neither clickable nor focusable, and the bar can be dragged by it."""

    def __init__(self, title: str, size: Size, version: str = "", prerelease: str = "") -> None:
        # A panel to fsgui (not one of the UI's windows), in front of everything else to fsapp.
        super().__init__("", size=size, band=Band.PANEL)
        set_band(self.get_surface(), CHROME_BAND)
        # The host window's title bar, not a window of its own: a click on it leaves the keys where
        # they are.
        self.set_focusable(False)
        self.style.background_color = chrome_title_bar

        self.minimize_button = MinimizeButton(self)
        self.maximize_button = MaximizeButton(self)
        self.close_button = CloseButton(self)

        self._title = title
        self._version = version
        self._prerelease = prerelease
        # For a tooltip over the pill and for screen readers to show (fsgui has neither tooltips
        # nor accessibility yet).
        self.prerelease_tooltip = (
            f"Early {prerelease} build \u2013 unfinished" if prerelease else ""
        )
        self.accessible_name = f"{title}, {prerelease} build" if prerelease else title
        # Whether the app's icon (the logo) and the version are shown (the settings titlebar_logo
        # and titlebar_version, fsuae/windowdecorations.py).
        self._shows_logo = True
        self._shows_version = True
        self._app_icon_path = os.path.join(fsapp.resources_dir, *APP_ICON_PATH)
        # The rendered icon, per pixel size.
        self._app_icons: dict[int, Image] = {}

        self.on_resize()

    @property
    def title(self) -> str:
        return self._title

    def set_title(self, title: str) -> None:
        """Shows another name at the left (the prerelease pill moves with it)."""
        if title != self._title:
            self._title = title
            self.accessible_name = (
                f"{title}, {self._prerelease} build" if self._prerelease else title
            )
            self.refresh()

    @property
    def shows_logo(self) -> bool:
        return self._shows_logo

    @property
    def shows_version(self) -> bool:
        return self._shows_version

    def set_shows_logo(self, shows: bool) -> None:
        """Shows the app's icon at the left, or not; without it, the name (and the prerelease
        pill after it) moves left, NAME_X_WITHOUT_LOGO from the edge."""
        if shows != self._shows_logo:
            self._shows_logo = shows
            self.refresh()

    def set_shows_version(self, shows: bool) -> None:
        """Shows the version (when there is room for it), or not."""
        if shows != self._shows_version:
            self._shows_version = shows
            self.refresh()

    @property
    def _name_x(self) -> int:
        """Where the name starts, in design units."""
        return NAME_X if self._shows_logo else NAME_X_WITHOUT_LOGO

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        width = self.width

        dc.set_fill_colour(theme.chrome_title_bar)
        dc.draw_filled_rectangle((0, 0), self.size)

        if self._shows_logo:
            self._paint_app_icon(dc)
        name_x = self._name_x
        dc.set_font(NAME_FONT)
        dc.set_text_colour(theme.primary_text)
        name_width, _ = dc.measure_text(self._title)
        dc.draw_text_centred(self._title, (name_x, 0), (width - name_x, TITLE_BAR_HEIGHT))
        title_right = name_x + name_width
        if self._prerelease:
            title_right = self._paint_prerelease_pill(dc, theme)

        if self._version and self._shows_version:
            dc.set_font(VERSION_FONT)
            dc.set_text_colour(theme.chrome_version_text)
            version_width, _ = dc.measure_text(self._version)
            left = (width - version_width) / 2
            buttons_left = self.minimize_button.get_position()[0]
            if (
                left >= title_right + VERSION_GAP
                and left + version_width <= buttons_left - VERSION_GAP
            ):
                dc.draw_text_centred(
                    self._version, (0, 0), (width, TITLE_BAR_HEIGHT), horizontally=True
                )

    def _paint_app_icon(self, dc: DrawingContext) -> None:
        """Draws the icon in pixels, centred in the bar (a pixel left over goes below it)."""
        pixels = round(APP_ICON_SIZE * get_scale())
        icon = self._app_icons.get(pixels)
        if icon is None:
            icon = Image.from_svg(self._app_icon_path, (pixels, pixels))
            self._app_icons[pixels] = icon
        x, _, _, bar_height = dc.rect_to_view_pixels((APP_ICON_X, 0), (0, TITLE_BAR_HEIGHT))
        dc.pixel_view.draw_image(icon, (x, (bar_height - pixels) // 2))

    def prerelease_pill_rect(self) -> tuple[float, float, float, float] | None:
        """The pill's rectangle in the bar's design units (x, y, width, height), or None without a
        stage."""
        if not self._prerelease:
            return None
        scale = get_scale()
        x, y, width, height = self._prerelease_pill_pixels(
            to_pixels(self._name_x, scale), to_pixels(TITLE_BAR_HEIGHT, scale)
        )
        return (x / scale, y / scale, width / scale, height / scale)

    def _prerelease_pill_pixels(self, name_x: int, bar_height: int) -> tuple[int, int, int, int]:
        """The pill's rectangle in pixels, with the name at name_x in a bar bar_height high: after
        the name, around its capitals where draw_text_centred puts them in the bar, as it would
        centre them in itself."""
        name_right = name_x + NAME_FONT.font.measure(self._title)[0]
        text_width, line_height = PILL_FONT.font.measure(self._prerelease.upper())
        padding_y, padding_x = scaled(PILL_PADDING[0]), scaled(PILL_PADDING[1])
        pill_height = line_height + 2 * padding_y
        cap_height, _ = PILL_FONT.font.vertical_metrics()
        cap_top = (bar_height - cap_height) // 2
        pill_y = cap_top - (pill_height - cap_height) // 2
        return (name_right + scaled(PILL_GAP), pill_y, text_width + 2 * padding_x, pill_height)

    def _paint_prerelease_pill(self, dc: DrawingContext, theme: FSUAETheme) -> float:
        """Draws the pill after the name, in pixels so that its edges and text sit on whole
        pixels, its capitals centred as the name's are (draw_text_centred), so that the two line
        up at any scale. Returns its right edge in design units."""
        pixels = dc.pixel_view
        name_x, _, _, bar_height = dc.rect_to_view_pixels((self._name_x, 0), (0, TITLE_BAR_HEIGHT))
        pill_x, pill_y, pill_width, pill_height = self._prerelease_pill_pixels(name_x, bar_height)
        padding_x = scaled(PILL_PADDING[1])
        pixels.set_fill_colour(theme.chrome_prerelease_pill)
        pixels.fill_path(
            Path().rounded_rectangle(
                pill_x, pill_y, pill_width, pill_height, (scaled(PILL_RADIUS),) * 4
            )
        )
        pixels.set_font(PILL_FONT)
        pixels.set_text_colour(theme.chrome_prerelease_text)
        pixels.draw_text_centred(
            self._prerelease.upper(),
            (pill_x + padding_x, 0),
            (pill_width - 2 * padding_x, bar_height),
        )
        return (pill_x + pill_width) / get_scale()

    def describe_text(self) -> str:
        return self.accessible_name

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
        super().__init__(parent, "minimize", "Minimise")

    def _on_activate(self):
        _fsapp.minimize_window()


class MaximizeButton(MainTitleBarButton):
    def __init__(self, parent: Widget):
        super().__init__(parent, "maximize", "Maximise")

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
