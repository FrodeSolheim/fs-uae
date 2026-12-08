from typing import Any

from fsgui.decorationwindow import DecorationWindow
from fsgui.types import Size, TColour
from fsgui.window import Window
from fsgui.windowmanager import get_client_size, get_reserved_bottom

from .brandedstyle import BrandedStyle
from .theme import fsuae_theme, surface_background
from .workspacetitlebar import WorkspaceTitleBar


class WorkspaceWindow(Window):
    """A window of FS-UAE's workspace (after the Amiga's Workbench): an fsgui window with FS-UAE's
    title bar and outline. A dialog leaves out the zoom and depth gadgets by setting
    has_zoom_gadget and has_back_gadget to False on its class. A window with a branded look of its
    own sets branded_style on its class: one gradient behind the window and its title bar, in fixed
    colours (BrandedStyle).

    As on the Amiga, a press activates the window without raising it."""

    raise_on_press = False
    has_zoom_gadget = True
    has_back_gadget = True
    branded_style: BrandedStyle | None = None

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.style.background_color = surface_background

    def create_title_bar(self, title: str, size: Size) -> WorkspaceTitleBar:
        return WorkspaceTitleBar(
            self,
            title,
            size,
            zoom=self.has_zoom_gadget,
            back=self.has_back_gadget,
            branded=self.branded_style,
        )

    def outline_colour(self) -> TColour:
        # The outline around the whole window, its title bar included, active or not.
        if self.branded_style is not None:
            return self.branded_style.outline
        return fsuae_theme(self.theme).workspace_outline

    def paint_background(self) -> None:
        style = self.branded_style
        if style is None:
            super().paint_background()
            return
        # One gradient behind the whole window: the title bar draws no background of its own.
        self.create_window_dc().draw_vertical_gradient(
            (0, 0), self.get_window_size(), style.gradient
        )

    def paint_border(self) -> None:
        if self.branded_style is None:
            super().paint_border()
            return
        dc = self.create_window_dc()
        dc.set_pen_colour(self.outline_colour())
        dc.draw_outline((0, 0), self.get_window_size())

    def centre_in_workspace(self) -> None:
        """Centres the window, its title bar and outline included, in the client area above the
        part the dock keeps (set_reserved_bottom)."""
        client_width, client_height = get_client_size()
        width, height = self.get_window_size()
        self.move_window(
            ((client_width - width) / 2, (client_height - get_reserved_bottom() - height) / 2)
        )


class WorkspaceDecorationWindow(DecorationWindow):
    """fsgui's decoration window in the look of FS-UAE's windows, with all three gadgets (close,
    zoom and depth), drawn as on the window it stands for."""

    shows_buttons = True

    def create_title_bar(self, title: str, size: Size) -> WorkspaceTitleBar:
        return WorkspaceTitleBar(self, title, size)

    def outline_colour(self) -> TColour:
        # The outline around the whole window, its title bar included, active or not.
        return fsuae_theme(self.theme).workspace_outline
