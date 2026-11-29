from typing import Any

from fsgui.decorationwindow import DecorationWindow
from fsgui.types import Size, TColour
from fsgui.window import Window

from .theme import fsuae_theme, surface_background
from .workspacetitlebar import WorkspaceTitleBar


class WorkspaceWindow(Window):
    """A window of FS-UAE's workspace (after the Amiga's Workbench): an fsgui window with FS-UAE's
    title bar and outline. A dialog leaves out the zoom and depth gadgets by setting
    has_zoom_gadget and has_back_gadget to False on its class.

    As on the Amiga, a press activates the window without raising it."""

    raise_on_press = False
    has_zoom_gadget = True
    has_back_gadget = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.style.background_color = surface_background

    def create_title_bar(self, title: str, size: Size) -> WorkspaceTitleBar:
        return WorkspaceTitleBar(
            self, title, size, zoom=self.has_zoom_gadget, back=self.has_back_gadget
        )

    def outline_colour(self) -> TColour:
        # The outline around the whole window, its title bar included, active or not.
        return fsuae_theme(self.theme).workspace_outline


class WorkspaceDecorationWindow(DecorationWindow):
    """fsgui's decoration window in the look of FS-UAE's windows, with all three gadgets (close,
    zoom and depth), drawn as on the window it stands for."""

    shows_buttons = True

    def create_title_bar(self, title: str, size: Size) -> WorkspaceTitleBar:
        return WorkspaceTitleBar(self, title, size)

    def outline_colour(self) -> TColour:
        # The outline around the whole window, its title bar included, active or not.
        return fsuae_theme(self.theme).workspace_outline
