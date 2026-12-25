from typing import TYPE_CHECKING

from app.mainwindow import BackgroundDots, MainWindow
from fsgui.scale import get_scale, to_pixels
from fsgui.signal import Signal
from fsgui.theme import get_default_theme
from fsgui.types import PointerPosition
from fsgui.windowmanager import WindowManager, get_client_origin

from fsuae import prerelease, version
from fsuae.emulatorwindow import EmulatorWindow
from fsuae.gui.theme import fsuae_theme

if TYPE_CHECKING:
    from app.uiwindows import UIWindows


class FSUAEMainWindow(MainWindow):
    def _set_client_background(self) -> None:
        theme = fsuae_theme(get_default_theme())
        self.set_background_colour(theme.client_background)
        self.set_background_dots(
            BackgroundDots(
                theme.client_dots_spacing,
                theme.client_dots_min_radius,
                theme.client_dots_max_radius,
                theme.client_dots,
            )
        )

    def __init__(
        self,
        size: tuple[int, int],
        *,
        fullscreen: bool = False,
        native_decorations: bool = False,
    ):
        """size is the client size (inside the border and the title bar) in design units: the
        window is created that size times the display scale (fsuae/windowsize.py). With
        native_decorations, the desktop's title bar and borders instead of FS-UAE's
        (fsuae/windowdecorations.py)."""
        width, height = size

        # UAE_RECT FULL
        # width, height = 756, 576

        print("FS-UAE desired window client size", width, height)

        # Before MainWindow, which can enter fullscreen.
        self.__ui: "UIWindows | None" = None
        # How much of the emulator display's top the title bar covers, in pixels (title_bar_cover).
        self.__title_bar_cover = 0
        self.title_bar_cover_changed = Signal[[]]()
        super().__init__(
            "FS-UAE",
            (width, height),
            fullscreen=fullscreen,
            native_decorations=native_decorations,
            version=version,
            prerelease=prerelease,
        )
        # self.set_background_colour(Colour.GREY_11)
        # self.set_background_colour(Colour.RED)

        # We want this color to be distinct from dark Amiga grey colors, so it should not be near
        # 0x00, 0x11 or 0x22, (etc). 0x1C seems to be nice middle-ground that's obviously not
        # supposed to be black, makes black stand out, and does not blend in Amiga backgrounds.
        # grey_level = 0x1C
        # Something like 0x19 is also fine, but 0x1C seems to better on a wider range of monitors.
        # grey_level = 0x19
        # For now a light blue-grey (the theme's client background), the same behind the front
        # end, the start zoom and after a session; again when the default theme changes.
        self._set_client_background()
        WindowManager.get().default_theme_changed.connect(self._set_client_background)

        self.emulator_window = EmulatorWindow()
        self.emulator_window.show()

        # FIXME: Maybe automatically call on_resize after Window creation just
        # before being shown for the first time? If so, we can remove this...
        self.on_resize()

        # The fullscreen title bar is checked when the mouse moves, when the UI is shown or hidden
        # (follow_ui), on entering and leaving fullscreen (on_fullscreen) and on resizes.
        WindowManager.get().mouse_moved.connect(self.__on_mouse_moved)
        self.__update_fullscreen_title_bar()

    def follow_ui(self, ui: "UIWindows") -> None:
        """Shows the fullscreen title bar while the UI is shown."""
        self.__ui = ui
        ui.shown_changed.connect(self.__update_fullscreen_title_bar)
        ui.title_bar_slide_changed.connect(self.__update_fullscreen_title_bar)
        self.__update_fullscreen_title_bar()

    def __on_mouse_moved(self, mouse_pos: PointerPosition) -> None:
        self.__update_fullscreen_title_bar()

    def __update_fullscreen_title_bar(self) -> None:
        """In fullscreen, shows the title bar (in its space above the client area) while the mouse
        is at the top edge (or over the title bar) or the UI is shown, slides it up with the start
        zoom while the UI is to hide when the zoom ends, and hides it otherwise."""
        if self.fullscreen:
            # The mouse position is in the client area, which starts below the title bar.
            top = self.__reserved_top()
            mouse_y = WindowManager.get().get_mouse_position()[1] + top
            slide = self.__ui.title_bar_slide() if self.__ui is not None else None
            ui_is_open = self.__ui is not None and self.__ui.is_shown() and slide is None

            # REVIEW: The top edge is its first design unit (it was the first pixel row).
            if 0 <= mouse_y < 1 or ui_is_open:
                # At x 0: windowed, it overlaps the side borders, which fullscreen has not.
                self.title_bar.set_position((0, -top))
                self.title_bar.set_width(self.width)
                self.title_bar.set_visible(True)
            elif slide is not None:
                self.title_bar.set_position((0, -top - slide * self.title_bar.height))
                self.title_bar.set_width(self.width)
                self.title_bar.set_visible(slide < 1.0)
            elif self.title_bar.visible and 0 <= mouse_y < top:
                # We want to continue showing the title bar as long as the mouse cursor is
                # hovering above it.
                pass
            else:
                self.title_bar.set_visible(False)
        self.__update_title_bar_cover()

    def title_bar_cover(self) -> int:
        """The height in pixels at the top of the emulator display that the title bar covers: in
        fullscreen while it is shown (over the display, which then fills the screen), else 0
        (windowed, it is above the client area and the display). The alerts stay below it
        (fsuae/gui/notificationservice.py)."""
        return self.__title_bar_cover

    def __update_title_bar_cover(self) -> None:
        cover = 0
        if self.fullscreen and self.title_bar.visible:
            # The title bar and the emulator window are both placed in the client area's design
            # units; the emulator window's top is the reserved space above the client area.
            scale = get_scale()
            bottom = self.title_bar.get_position()[1] + self.title_bar.height
            cover = max(0, to_pixels(bottom, scale) - to_pixels(-self.__reserved_top(), scale))
        if cover != self.__title_bar_cover:
            self.__title_bar_cover = cover
            self.title_bar_cover_changed.emit()

    # MainWindow does not get destroyed as such, currently...
    # def on_destroy(self) -> None:
    #     WindowManager.get().mouse_moved.disconnect(self.__on_mouse_moved)
    #     super().on_destroy()

    def on_fullscreen(self) -> None:
        super().on_fullscreen()
        self.__update_fullscreen_title_bar()

    def __reserved_top(self) -> float:
        """The title bar's space above the client area in fullscreen, in design units, else 0."""
        if not self.fullscreen:
            return 0
        return get_client_origin()[1]

    def on_resize(self) -> None:
        # The emulator window fills the client area, and in fullscreen also the title bar's space
        # above it (the whole screen); fsemu fits the picture in the emulation surface.
        top = self.__reserved_top()
        ww, wh = self.width, self.height + top
        print("Emulator window at", (0, -top), "size", (ww, wh))
        self.emulator_window.move((0, -top))
        self.emulator_window.resize((ww, wh))
        # The host window's size can come after the fullscreen state.
        self.__update_fullscreen_title_bar()

        # main_window_size = self.get_size()
        # self.shortcuts_window.move(
        #     (0, main_window_size[1] - self.shortcuts_window.height)
        # )
        # self.shortcuts_window.set_width(main_window_size[0])
