from typing import Any

from fsapp.api.surface.v1 import Keycode, KeyDown, Keymod
from fsgui.decorationwindow import DecorationWindow
from fsgui.keys import MACOS, SHORTCUT_MODIFIERS
from fsgui.menustrip import Menu, shortcut_item
from fsgui.types import Size, TColour
from fsgui.window import Window
from fsgui.windowmanager import get_client_size, get_reserved_bottom

from .brandedstyle import BrandedStyle
from .theme import fsuae_theme, surface_background
from .workspacetitlebar import WorkspaceTitleBar

# The modifier of the workspace tools' menu shortcuts, as the Amiga's Right Amiga key: Ctrl, for
# now, since Mod (Cmd on macOS, left Alt elsewhere) is
# FS-UAE's own (Mod+Q quits). How the menus show it before the key.
MENU_SHORTCUT_MODIFIER = Keymod.CTRL
MENU_SHORTCUT_PREFIX = "\u2303" if MACOS else "Ctrl+"


def menu_shortcut_key(event: KeyDown) -> str | None:
    """The letter of a menu shortcut ("M" for Ctrl+M), or None when the event is not one: a letter
    pressed (not repeated) with the menu shortcut modifier and no other modifier, Shift neither."""
    if event.repeat:
        return None
    modifiers = event.modifiers & (SHORTCUT_MODIFIERS | Keymod.SHIFT)
    if not modifiers & MENU_SHORTCUT_MODIFIER or modifiers & ~MENU_SHORTCUT_MODIFIER:
        return None
    if not Keycode.A <= event.keycode <= Keycode.Z:
        return None
    return chr(event.keycode).upper()


class WorkspaceWindow(Window):
    """A window of FS-UAE's workspace (after the Amiga's Workbench): an fsgui window with FS-UAE's
    title bar and outline. A dialog leaves out the zoom and depth gadgets by setting
    has_zoom_gadget and has_back_gadget to False on its class. A window with a branded look of its
    own sets branded_style on its class: one gradient behind the window and its title bar, in fixed
    colours (BrandedStyle).

    As on the Amiga, a press activates the window without raising it. A window with a menu strip of
    its own returns it from menus(): the right button shows it instead of the workspace's while the
    window is active (app/menus.py), and its items' shortcuts work while the window has the
    keyboard focus (a subclass's on_key_down calls this class's)."""

    raise_on_press = False
    has_zoom_gadget = True
    has_back_gadget = True
    branded_style: BrandedStyle | None = None

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.style.background_color = surface_background

    def menus(self) -> list[Menu] | None:
        """The window's own menu strip, or None for the workspace's."""
        return None

    def on_key_down(self, event: KeyDown) -> None:
        key = menu_shortcut_key(event)
        menus = self.menus() if key is not None else None
        if key is not None and menus is not None:
            item = shortcut_item(menus, key)
            if item is not None:
                item.action()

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
        # Below the title bar, active or not; a branded window's is around the whole window.
        if self.branded_style is not None:
            return self.branded_style.outline
        return fsuae_theme(self.theme).workspace_window_outline

    def title_bar_outline_colour(self) -> TColour:
        if self.branded_style is not None:
            return self.branded_style.outline
        return fsuae_theme(self.theme).window_outline_colour(self.focused)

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
        if not self.outline:
            return
        dc = self.create_window_dc()
        dc.set_pen_colour(self.outline_colour())
        dc.draw_outline((0, 0), self.get_window_size())

    def centre_in_workspace(self) -> None:
        """Centres the window, its title bar and outline included, in the client area above the
        part the dock keeps (set_reserved_bottom); no further up or left than the client area's
        corner, so that its title bar stays in reach in a small main window."""
        client_width, client_height = get_client_size()
        width, height = self.get_window_size()
        self.move_window(
            (
                max((client_width - width) / 2, 0),
                max((client_height - get_reserved_bottom() - height) / 2, 0),
            )
        )


class WorkspaceDecorationWindow(DecorationWindow):
    """fsgui's decoration window in the look of FS-UAE's windows, with all three gadgets (close,
    zoom and depth), drawn as on the window it stands for."""

    shows_buttons = True

    def create_title_bar(self, title: str, size: Size) -> WorkspaceTitleBar:
        return WorkspaceTitleBar(self, title, size)

    def outline_colour(self) -> TColour:
        # As WorkspaceWindow's.
        return fsuae_theme(self.theme).workspace_window_outline

    def title_bar_outline_colour(self) -> TColour:
        return fsuae_theme(self.theme).window_outline_colour(self.focused)
