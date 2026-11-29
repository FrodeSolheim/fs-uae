"""FS-UAE's look: FSUAETheme adds the roles of the top's own widgets (the configuration window's
sidebar, bars and cards, the workspace windows and their title bar, the host window's chrome, the
dock, the session window and notifications) to fsgui's generic Theme, whose roles it keeps. FS-UAE
makes it the default theme at start (fsuae/init.py).

The top's widgets get it with fsuae_theme(widget.theme). Colours given to a widget to keep (a
background, a label's text colour) are the role functions below, so that they follow a theme set
while the widget is shown (fsgui's ThemeColour)."""

import logging
import os

from fsapp.eventservice import Event, EventService
from fsapp.systemtheme import (
    SYSTEM_THEME_CHANGED_EVENT,
    SystemTheme,
    get_system_theme,
    to_system_theme,
)
from fsgui.theme import DarkTheme, Theme, get_default_theme, set_default_theme
from fsgui.types import Colour, TColour
from fsuae.services.settingsservice import SettingsService


class FSUAETheme(Theme):
    # --- Text ---

    # Text on FS-UAE's own surfaces (names, values, labels), quieter text (descriptions, states,
    # captions) and the quietest (an arrow between a port and its device).
    primary_text: TColour = (0x1C, 0x22, 0x30, 0xFF)
    secondary_text: TColour = (0x4A, 0x52, 0x63, 0xFF)
    tertiary_text: TColour = (0x8A, 0x90, 0x9C, 0xFF)

    # --- Surfaces ---

    # A workspace window's body and the dock; the configuration window's sidebar and bottom bar; a
    # card, the machine bar and a dock tile.
    surface_background: TColour = (0xF4, 0xF5, 0xF7, 0xFF)
    panel_background: TColour = (0xEB, 0xED, 0xF0, 0xFF)
    card_background: TColour = Colour.WHITE
    # Lines between areas and around cards and tiles, and stronger ones (the dock's border, the
    # host window title bar's separator).
    divider: TColour = (0xD3, 0xD7, 0xDE, 0xFF)
    strong_divider: TColour = (0x9A, 0xA0, 0xAA, 0xFF)
    # An item, tile or button under the pointer, and pressed.
    hover: TColour = (0xD5, 0xDA, 0xE2, 0xFF)
    pressed: TColour = (0xC3, 0xC9, 0xD3, 0xFF)
    # The accent as a fill (the chosen sidebar item, the Start button), under the pointer, pressed
    # and disabled, and text and glyphs on it (and on the disabled fill).
    accent: TColour = (0x3F, 0x67, 0xAD, 0xFF)
    accent_hover: TColour = (0x36, 0x59, 0x97, 0xFF)
    accent_pressed: TColour = (0x2E, 0x4D, 0x83, 0xFF)
    accent_disabled: TColour = (0x8A, 0x90, 0x9C, 0xFF)
    accent_text: TColour = Colour.WHITE
    accent_disabled_text: TColour = Colour.WHITE
    # The accent as text, glyphs and lines on FS-UAE's own backgrounds (a focus ring, what a file
    # dragged over a card does): lighter than the fill in the dark scheme, to read on dark greys.
    accent_foreground: TColour = (0x3F, 0x67, 0xAD, 0xFF)
    # A card that a dragged file can be dropped on.
    drop_highlight: TColour = (0xE8, 0xEE, 0xF8, 0xFF)
    # Shadows (RGB; the alpha is the shadow's own).
    shadow: tuple[int, int, int] = (0x14, 0x1C, 0x2D)

    # --- Workspace windows ---

    # The outline around a workspace window, the title bar's text and glyphs while the window is
    # focused and not (the bar is fsgui's title_bar_colour), and the gadgets' background (a colour
    # at an alpha from 0 to 1, blended onto the bar).
    workspace_outline: TColour = (0x7D, 0x85, 0x94, 0xFF)
    title_bar_focused_text: TColour = Colour.WHITE
    title_bar_unfocused_text: TColour = (0x4A, 0x52, 0x63, 0xFF)
    gadget_focused: tuple[tuple[int, int, int], float] = ((0xFF, 0xFF, 0xFF), 0.16)
    gadget_unfocused: tuple[tuple[int, int, int], float] = ((0x1C, 0x22, 0x30), 0.08)

    # --- The host window's chrome ---

    # The title bar and borders, the outline around them (where the platform draws none), the
    # version's text, and the close button under the pointer, pressed, and its glyph then. The
    # client area's background behind the front end, the start zoom and after a session.
    chrome_background: TColour = (0xF4, 0xF5, 0xF7, 0xFF)
    chrome_outline: TColour = (0x90, 0x90, 0x90, 0xFF)
    chrome_version_text: TColour = (0x3A, 0x42, 0x52, 0xFF)
    danger: TColour = (0xD0, 0x47, 0x3B, 0xFF)
    danger_pressed: TColour = (0xB3, 0x3A, 0x30, 0xFF)
    danger_text: TColour = Colour.WHITE
    client_background: TColour = (0xB8, 0xBC, 0xC4, 0xFF)

    # --- The session window and notifications ---

    session_background: TColour = (0xF4, 0xF4, 0xF4, 0xFF)
    session_outline: TColour = (0x90, 0x90, 0x90, 0xFF)
    session_highlight: TColour = (0x33, 0x77, 0xDD, 0xFF)
    notification_background: TColour = (0x50, 0x50, 0x50, 0xFF)
    notification_text: TColour = Colour.WHITE
    notification_secondary_text: TColour = (0xCC, 0xCC, 0xCC, 0xFF)


class FSUAEDarkTheme(FSUAETheme, DarkTheme):
    """FS-UAE's look in the dark colour scheme: fsgui's DarkTheme for the generic roles, and the
    top's roles in the same dark greys with a blue cast."""

    primary_text: TColour = (0xE3, 0xE6, 0xEB, 0xFF)
    secondary_text: TColour = (0xA3, 0xAA, 0xB6, 0xFF)
    tertiary_text: TColour = (0x7A, 0x81, 0x8D, 0xFF)

    surface_background: TColour = (0x1E, 0x21, 0x27, 0xFF)
    panel_background: TColour = (0x18, 0x1B, 0x20, 0xFF)
    card_background: TColour = (0x2A, 0x2E, 0x36, 0xFF)
    divider: TColour = (0x36, 0x3B, 0x45, 0xFF)
    strong_divider: TColour = (0x4B, 0x52, 0x60, 0xFF)
    hover: TColour = (0x34, 0x3A, 0x45, 0xFF)
    pressed: TColour = (0x3E, 0x45, 0x52, 0xFF)
    accent: TColour = (0x3F, 0x67, 0xAD, 0xFF)
    accent_hover: TColour = (0x4A, 0x74, 0xBD, 0xFF)
    accent_pressed: TColour = (0x35, 0x5A, 0x9C, 0xFF)
    accent_disabled: TColour = (0x3A, 0x40, 0x4C, 0xFF)
    accent_text: TColour = Colour.WHITE
    accent_disabled_text: TColour = (0x8C, 0x93, 0x9F, 0xFF)
    accent_foreground: TColour = (0x7F, 0xA6, 0xE8, 0xFF)
    drop_highlight: TColour = (0x25, 0x30, 0x44, 0xFF)
    shadow: tuple[int, int, int] = (0x00, 0x00, 0x00)

    workspace_outline: TColour = (0x0E, 0x10, 0x14, 0xFF)
    title_bar_focused_text: TColour = Colour.WHITE
    title_bar_unfocused_text: TColour = (0xA3, 0xAA, 0xB6, 0xFF)
    gadget_focused: tuple[tuple[int, int, int], float] = ((0xFF, 0xFF, 0xFF), 0.16)
    gadget_unfocused: tuple[tuple[int, int, int], float] = ((0xFF, 0xFF, 0xFF), 0.08)

    chrome_background: TColour = (0x23, 0x26, 0x2D, 0xFF)
    chrome_outline: TColour = (0x0E, 0x10, 0x14, 0xFF)
    chrome_version_text: TColour = (0xA3, 0xAA, 0xB6, 0xFF)
    danger: TColour = (0xC4, 0x3E, 0x33, 0xFF)
    danger_pressed: TColour = (0xA6, 0x33, 0x2A, 0xFF)
    danger_text: TColour = Colour.WHITE
    client_background: TColour = (0x2E, 0x32, 0x3A, 0xFF)

    session_background: TColour = (0x23, 0x26, 0x2D, 0xFF)
    session_outline: TColour = (0x4B, 0x52, 0x60, 0xFF)
    session_highlight: TColour = (0x5A, 0x8F, 0xE6, 0xFF)
    notification_background: TColour = (0x3A, 0x3F, 0x49, 0xFF)
    notification_text: TColour = Colour.WHITE
    notification_secondary_text: TColour = (0xC8, 0xCD, 0xD5, 0xFF)


logger = logging.getLogger(__name__)


# The appearances: the system's colour scheme, or light or dark whatever the system's is.
APPEARANCES = ("system", "light", "dark")
# The global setting (fsuae/services/settingsservice.py) that chooses the appearance, set on the
# settings window's Appearance page: light or dark ("" for system, the default).
APPEARANCE_SETTING = "appearance"
# The environment variable that chooses the appearance instead of the setting (for tests and
# headless runs).
APPEARANCE_VARIABLE = "FSUAE_APPEARANCE"

# The global settings, once FS-UAE has them (follow_settings).
_settings: SettingsService | None = None


def get_appearance_variable() -> str:
    """The appearance FSUAE_APPEARANCE chooses (system, light or dark), or "" when it is not set
    (or is none of them, which is logged)."""
    value = os.environ.get(APPEARANCE_VARIABLE, "").lower()
    if value and value not in APPEARANCES:
        logger.warning("%s=%s: not system, light or dark; ignored", APPEARANCE_VARIABLE, value)
        return ""
    return value


def get_appearance() -> str:
    """The appearance: FSUAE_APPEARANCE's when it is set, else the setting's (system when it is not
    set, or is not light or dark)."""
    variable = get_appearance_variable()
    if variable:
        return variable
    value = _settings.get(APPEARANCE_SETTING) if _settings is not None else ""
    return value if value in ("light", "dark") else "system"


def theme_for(appearance: str, system_theme: SystemTheme) -> FSUAETheme:
    """The FS-UAE theme for the appearance, with the system's theme for the system appearance (an
    unknown system theme counts as light)."""
    if appearance == "system":
        dark = system_theme == SystemTheme.DARK
    else:
        dark = appearance == "dark"
    return FSUAEDarkTheme() if dark else FSUAETheme()


def theme_from_environment() -> FSUAETheme:
    """The FS-UAE theme for the appearance and the system's theme now."""
    return theme_for(get_appearance(), get_system_theme())


def apply_appearance(system_theme: SystemTheme | None = None) -> None:
    """Sets the FS-UAE theme for the appearance and the system's theme (now's, by default) as the
    default theme when its scheme differs from the default theme's, which restyles the open
    windows."""
    if system_theme is None:
        system_theme = get_system_theme()
    theme = theme_for(get_appearance(), system_theme)
    if type(theme) is not type(get_default_theme()):
        logger.info(
            "Appearance %s, system theme %s: theme %s",
            get_appearance(),
            system_theme.name,
            type(theme).__name__,
        )
        set_default_theme(theme)


def follow_system_theme() -> None:
    """Sets the theme for the appearance and the system's theme now as the default theme, and
    again when the system's theme changes (fsapp's app event). Called once at start
    (fsuae/init.py), before the first window; the setting is followed from when FS-UAE has its
    settings (follow_settings)."""
    set_default_theme(theme_from_environment())
    logger.info("Theme: %s", type(get_default_theme()).__name__)

    def on_system_theme_changed(event: Event) -> None:
        apply_appearance(to_system_theme(event.get("intdata", 0)))

    EventService.instance().add_listener(SYSTEM_THEME_CHANGED_EVENT, on_system_theme_changed)


def follow_settings(settings: SettingsService) -> None:
    """Follows the appearance setting from now on: sets the theme for it at once (before the first
    UI frame, when called at start), and again when it changes. Called once, when FS-UAE has its
    settings (app/app_init.py)."""
    global _settings
    _settings = settings

    def on_changed(key: str) -> None:
        if key == APPEARANCE_SETTING:
            apply_appearance()

    settings.changed.connect(on_changed)
    apply_appearance()


# The FS-UAE theme of a widget whose theme is another (fsgui's generic one, before FS-UAE set its
# own at start, as in tests).
_fallback = FSUAETheme()


def fsuae_theme(theme: Theme) -> FSUAETheme:
    """The theme as an FS-UAE theme, for the top's roles: the theme itself, or the FS-UAE theme
    when it is another."""
    return theme if isinstance(theme, FSUAETheme) else _fallback


# The roles given to widgets to keep (Style.background_color, Label's text colour). Each is one
# function, so that setting it again is no change.


def primary_text(theme: Theme) -> TColour:
    return fsuae_theme(theme).primary_text


def secondary_text(theme: Theme) -> TColour:
    return fsuae_theme(theme).secondary_text


def tertiary_text(theme: Theme) -> TColour:
    return fsuae_theme(theme).tertiary_text


def accent_foreground(theme: Theme) -> TColour:
    return fsuae_theme(theme).accent_foreground


def divider(theme: Theme) -> TColour:
    return fsuae_theme(theme).divider


def surface_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).surface_background


def panel_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).panel_background


def card_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).card_background


def chrome_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).chrome_background


def session_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).session_background


def notification_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).notification_background


def notification_text(theme: Theme) -> TColour:
    return fsuae_theme(theme).notification_text


def notification_secondary_text(theme: Theme) -> TColour:
    return fsuae_theme(theme).notification_secondary_text
