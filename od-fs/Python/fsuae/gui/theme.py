"""FS-UAE's look: FSUAETheme adds the roles of the top's own widgets (the configuration window's
sidebar, bars and cards, the workspace windows and their title bar, the host window's chrome, the
dock, the session window and the alerts) to fsgui's generic Theme, whose roles it keeps. FS-UAE
makes it the default theme at start (fsuae/init.py).

The top's widgets get it with fsuae_theme(widget.theme). Colours given to a widget to keep (a
background, a label's text colour) are the role functions below, so that they follow a theme set
while the widget is shown (fsgui's ThemeColour)."""

import logging
import os
from collections.abc import Mapping
from types import MappingProxyType

from fsapp.eventservice import Event, EventService
from fsapp.systemtheme import (
    SYSTEM_THEME_CHANGED_EVENT,
    SystemTheme,
    get_system_theme,
    to_system_theme,
)
from fsgui.theme import (
    BoxShadow,
    DarkTheme,
    Theme,
    get_default_theme,
    mixed,
    set_default_theme,
)
from fsgui.types import Colour, TColour
from fsuae.services.settingsservice import SettingsService

# A gadget's background: a colour (RGB) blended onto the title bar at an alpha from 0 to 1,
# normally, under the pointer and pressed.
Gadget = tuple[tuple[int, int, int], tuple[float, float, float]]


class FSUAETheme(Theme):
    # --- Text ---

    # Text on FS-UAE's own surfaces (names, values, labels; also dark strokes), quieter text
    # (descriptions, states, captions, section labels) and the quietest (an arrow between a port
    # and its device).
    primary_text: TColour = (0x26, 0x26, 0x26, 0xFF)
    secondary_text: TColour = (0x56, 0x56, 0x56, 0xFF)
    tertiary_text: TColour = (0x93, 0x93, 0x93, 0xFF)
    # What is done or fine (the check mark of something already downloaded).
    success: TColour = (0x2E, 0x7D, 0x32, 0xFF)

    # --- Surfaces ---

    # A workspace window's body; a panel (the Alerts panel's strip, the lines between the ROM
    # manager's rows); a card and the machine bar. The configuration window's sidebar and bottom
    # bar are fsgui's window_background.
    surface_background: TColour = (0xF4, 0xF4, 0xF4, 0xFF)
    # The pages beside a sidebar: the configuration, settings and ROM manager windows' bodies.
    content_background: TColour = (0xEC, 0xEC, 0xEC, 0xFF)
    panel_background: TColour = (0xED, 0xED, 0xED, 0xFF)
    card_background: TColour = (0xF8, 0xF8, 0xF8, 0xFF)
    # Lines between areas and around cards and tiles, and stronger ones (the dock's border, the
    # host window title bar's separator).
    divider: TColour = (0xD8, 0xD8, 0xD8, 0xFF)
    strong_divider: TColour = (0xA0, 0xA0, 0xA0, 0xFF)
    # The line above the configuration window's bottom bar.
    bottom_bar_divider: TColour = (0xD0, 0xD0, 0xD0, 0xFF)
    # The dashed outline of an empty card that a file can be dropped on (an empty drive).
    drop_target_outline: TColour = (0xB3, 0xB3, 0xB3, 0xFF)
    # An item, tile or button under the pointer, and pressed.
    hover: TColour = (0xDC, 0xDC, 0xDC, 0xFF)
    pressed: TColour = (0xCA, 0xCA, 0xCA, 0xFF)
    # The accent (fsgui's Theme.accent) as a fill (the chosen sidebar item), the disabled fill
    # (Start while it is blocked), and text and glyphs on them. The accent as text, glyphs and
    # lines on FS-UAE's own backgrounds (a link, a focus ring, what a file dragged over a card
    # does) is fsgui's accent_foreground, lighter than the fill in the dark scheme, to read on
    # dark greys.
    accent_disabled: TColour = (0x93, 0x93, 0x93, 0xFF)
    accent_text: TColour = Colour.WHITE
    accent_disabled_text: TColour = Colour.WHITE
    # Quieter text on the accent fill (a status under a chosen sidebar item's label).
    accent_quiet_text: TColour = (0xF3, 0xE6, 0xF4, 0xFF)
    # Shadows (RGB; the alpha is the shadow's own).
    shadow: tuple[int, int, int] = (0x00, 0x00, 0x00)

    # --- Workspace windows ---

    # The outline around a workspace window below its title bar (not too dark, as it casts a
    # shadow too), and around an unfocused window's title bar (around a focused one's it is
    # fsgui's window_outline_focused, the accent darkened). The outline around the workspace's
    # panels and the dock's tiles. The title bar's text and glyphs while the window is
    # focused and not (the bar is fsgui's title_bar_colour), and the gadgets' background (a colour
    # at an alpha from 0 to 1, blended onto the bar), with its alpha normally, under the pointer
    # and pressed.
    workspace_window_outline: TColour = (0xA0, 0xA0, 0xA0, 0xFF)
    window_outline_unfocused: TColour = (0xA0, 0xA0, 0xA0, 0xFF)
    workspace_outline: TColour = (0x88, 0x88, 0x88, 0xFF)
    title_bar_focused_text: TColour = Colour.WHITE
    title_bar_unfocused_text: TColour = (0x56, 0x56, 0x56, 0xFF)
    gadget_focused: Gadget = ((0xFF, 0xFF, 0xFF), (0.16, 0.24, 0.32))
    gadget_unfocused: Gadget = ((0x26, 0x26, 0x26), (0.08, 0.16, 0.24))

    # --- The host window's chrome ---

    # The borders, the title bar (and the menu bar over it), the outline around them (where the
    # platform draws none), the version's text, and the close button under the pointer, pressed,
    # and its glyph then. The client area's background behind the front end, the start zoom and
    # after a session.
    chrome_background: TColour = (0xF4, 0xF4, 0xF4, 0xFF)
    chrome_title_bar: TColour = (0xF4, 0xF4, 0xF4, 0xFF)
    chrome_outline: TColour = (0x90, 0x90, 0x90, 0xFF)
    chrome_version_text: TColour = (0x46, 0x46, 0x46, 0xFF)
    # The pill after the app's name in the title bar that shows the development stage (ALPHA), and
    # its text.
    chrome_prerelease_pill: TColour = (0xF0, 0xC4, 0x3C, 0xFF)
    chrome_prerelease_text: TColour = (0x3D, 0x2C, 0x00, 0xFF)
    # Notices: the hint pills (fsuae/gui/hintpill.py), the alpha pill below the title bar
    # (app/alphapill.py) and the Kickstart hint above the dock, and the ROMs tile while it shows
    # (app/kickstarthint.py). The background, outline, warning sign (and close button's X) and text,
    # and a close button's background under the pointer and pressed, also a dock tile's in the
    # warning state (app/dock.py).
    notice_background: TColour = (0xFF, 0xF4, 0xD6, 0xFF)
    notice_outline: TColour = (0xD9, 0xA2, 0x1B, 0xFF)
    notice_icon: TColour = (0x8A, 0x5A, 0x00, 0xFF)
    notice_text: TColour = (0x3D, 0x2C, 0x00, 0xFF)
    notice_close_hover: TColour = (0xF7, 0xE1, 0xA6, 0xFF)
    notice_close_pressed: TColour = (0xF0, 0xCF, 0x7A, 0xFF)
    danger: TColour = (0xD0, 0x47, 0x3B, 0xFF)
    danger_pressed: TColour = (0xB3, 0x3A, 0x30, 0xFF)
    danger_text: TColour = Colour.WHITE
    client_background: TColour = (0xBC, 0xBC, 0xBC, 0xFF)
    # The dots on the client area's background (app/mainwindow.py's BackgroundDots), in design
    # units: a grid this far apart from the client area's top left corner, the dots growing from
    # the smallest radius there to the largest in the bottom right corner above the dock, quickly
    # through the middle and then levelling off.
    client_dots_spacing: float = 8
    client_dots_min_radius: float = 0.7
    client_dots_max_radius: float = 1.45
    # Black at 7 %.
    client_dots: TColour = (0x00, 0x00, 0x00, 0x12)

    # --- The dock ---

    # The dock's background (also a disabled tile's), and a tile's: at rest, its outline, under the
    # pointer (lighter: the tiles are raised), pressed or held (darker), and its outline while
    # pressed (a held tile has the workspace's outline).
    dock_background: TColour = (0xE4, 0xE4, 0xE4, 0xFF)
    dock_tile: TColour = (0xF0, 0xF0, 0xF0, 0xFF)
    dock_tile_outline: TColour = (0xD0, 0xD0, 0xD0, 0xFF)
    dock_tile_hover: TColour = (0xF8, 0xF8, 0xF8, 0xFF)
    dock_tile_pressed: TColour = (0xD0, 0xD0, 0xD0, 0xFF)
    dock_tile_pressed_outline: TColour = (0xB8, 0xB8, 0xB8, 0xFF)
    # The divider before the Alerts tile, a groove: its shadow line, then its highlight line.
    dock_groove: tuple[TColour, TColour] = ((0xC8, 0xC8, 0xC8, 0xFF), (0xF2, 0xF2, 0xF2, 0xFF))

    # --- The session window ---

    session_background: TColour = (0xF4, 0xF4, 0xF4, 0xFF)
    session_outline: TColour = (0x90, 0x90, 0x90, 0xFF)
    session_highlight: TColour = (0x33, 0x77, 0xDD, 0xFF)

    # --- Alerts in the workspace (the Alerts panel and window, the dock's dot) ---

    alert_body_text: TColour = (0x46, 0x46, 0x46, 0xFF)
    # An alert card's background, outline and icon, by severity.
    info_card: tuple[TColour, TColour, TColour] = (
        (0xEE, 0xF2, 0xFA, 0xFF),
        (0x8E, 0xA6, 0xD6, 0xFF),
        (0x2C, 0x4F, 0x97, 0xFF),
    )
    warning_card: tuple[TColour, TColour, TColour] = (
        (0xFF, 0xF4, 0xD6, 0xFF),
        (0xD9, 0xA2, 0x1B, 0xFF),
        (0x8A, 0x5A, 0x00, 0xFF),
    )
    # REVIEW: Stand-ins: no error alert is designed yet.
    error_card: tuple[TColour, TColour, TColour] = (
        (0xFD, 0xEC, 0xEA, 0xFF),
        (0xD0, 0x47, 0x3B, 0xFF),
        (0xA3, 0x2A, 0x20, 0xFF),
    )
    alerts_dot: TColour = (0xF0, 0xBD, 0x1E, 0xFF)
    alerts_dot_outline: TColour = (0x26, 0x26, 0x26, 0xFF)

    # --- The Clock (fsuae/clock) ---

    # The analogue face, its rim, its marks, the hour and minute hands, and the second hand (in
    # the accent's place: a red as on the original's second hand, which the screen's pens gave).
    clock_face: TColour = (0xFF, 0xFF, 0xFF, 0xFF)
    clock_rim: TColour = (0x26, 0x26, 0x26, 0xFF)
    clock_marks: TColour = (0x26, 0x26, 0x26, 0xFF)
    clock_hands: TColour = (0x1A, 0x1E, 0x27, 0xFF)
    clock_second_hand: TColour = (0xD0, 0x3A, 0x2F, 0xFF)

    # --- The ROM manager ---

    # Body text and values (the ROM manager's explanations).
    body_text: TColour = (0x46, 0x46, 0x46, 0xFF)
    # A ROM's status pill (background, text): found, missing and needed by an open configuration,
    # and missing (not needed).
    rom_found: tuple[TColour, TColour] = ((0xDC, 0xF2, 0xE3, 0xFF), (0x1D, 0x6B, 0x38, 0xFF))
    rom_missing: tuple[TColour, TColour] = ((0xFF, 0xF4, 0xD6, 0xFF), (0x8A, 0x5A, 0x00, 0xFF))
    rom_optional: tuple[TColour, TColour] = ((0xE9, 0xE9, 0xE9, 0xFF), (0x46, 0x46, 0x46, 0xFF))
    # The row of a ROM an open configuration needs and that is missing.
    rom_needed_missing_row: TColour = (0xFF, 0xFA, 0xF0, 0xFF)
    # A sidebar status line that calls for attention (a needed ROM missing).
    attention_text: TColour = (0x8A, 0x5A, 0x00, 0xFF)
    # A scanned folder's icon in the sidebar (the warning card's outline), and Amiga Forever's
    # folder's, found automatically (the floppy drives' category colour).
    rom_folder_icon: TColour = (0xD9, 0xA2, 0x1B, 0xFF)
    rom_amiga_forever_icon: TColour = (0x3F, 0x6F, 0xC4, 0xFF)

    # --- The configuration window's sidebar ---

    # A category under the pointer, on the sidebar's window_background.
    sidebar_hover: TColour = (0xD3, 0xD3, 0xD3, 0xFF)
    # A category's icon (by its id), stroked in the colour and filled with it at 20 % (the icon's
    # own fill opacity); the chosen category's in accent_text. A category not here (the settings
    # window's) is in primary_text.
    category_colours: Mapping[str, TColour] = MappingProxyType(
        {
            "summary": (0x7A, 0x44, 0x83, 0xFF),
            "floppies": (0x3F, 0x6F, 0xC4, 0xFF),
            "cpu": (0x2F, 0x9E, 0x55, 0xFF),
            "chipset": (0x8A, 0x4F, 0xB0, 0xFF),
            "hd": (0xC2, 0x7A, 0x14, 0xFF),
            "audio": (0xD9, 0x48, 0x3B, 0xFF),
            "expansions": (0x1F, 0x8F, 0x8A, 0xFF),
            "other": (0x6B, 0x6B, 0x6B, 0xFF),
        }
    )

    # --- The Settings window's boxes (fsuae/gui/settingsbox.py, themecards.py, switches.py) ---

    # A box of settings is card_background in this outline, its rows apart by the divider.
    settings_box_outline: TColour = (0xD0, 0xD0, 0xD0, 0xFF)
    settings_row_divider: TColour = (0xE2, 0xE2, 0xE2, 0xFF)
    # A theme card: its background and outline, the outline under the pointer (the chosen card's is
    # the accent), and its preview's outline.
    option_card_background: TColour = Colour.WHITE
    option_card_outline: TColour = (0xC8, 0xC8, 0xC8, 0xFF)
    option_card_hover_outline: TColour = (0x8A, 0x5A, 0x91, 0xFF)
    option_preview_outline: TColour = (0xB8, 0xB8, 0xB8, 0xFF)
    # A radio indicator not chosen: its inside and its ring.
    radio_background: TColour = Colour.WHITE
    radio_outline: TColour = (0x9A, 0x9A, 0x9A, 0xFF)
    # A two-way switch: its track, the chosen option on it, and the other option's text.
    switch_track: TColour = (0xDC, 0xDC, 0xDC, 0xFF)
    switch_selected: TColour = Colour.WHITE
    switch_unselected_text: TColour = (0x4A, 0x4A, 0x4A, 0xFF)
    # A toggle switch's track while off (the accent while on), and its knob.
    toggle_off_track: TColour = (0xBD, 0xBD, 0xBD, 0xFF)
    toggle_knob: TColour = Colour.WHITE
    # A slider's track to the right of its thumb (to the left it is the accent; the thumb is too).
    slider_track: TColour = (0xD0, 0xD0, 0xD0, 0xFF)
    # A tag after a setting's label ("Next start"): its background (its text is
    # accent_foreground).
    tag_background: TColour = (0xEF, 0xE3, 0xF1, 0xFF)

    # --- Colours from the accent ---

    @property
    def drop_highlight(self) -> TColour:
        """A card that a dragged file can be dropped on: a tint of the accent."""
        return mixed(self.card_background, self.accent, 0.11)


class FSUAEDarkTheme(FSUAETheme, DarkTheme):
    """FS-UAE's look in the dark colour scheme: fsgui's DarkTheme for the generic roles, and the
    top's roles in the same dark greys with a faint cool cast."""

    primary_text: TColour = (0xE5, 0xE6, 0xE9, 0xFF)
    secondary_text: TColour = (0xA8, 0xAB, 0xB1, 0xFF)
    tertiary_text: TColour = (0x7F, 0x82, 0x88, 0xFF)
    success: TColour = (0x66, 0xBB, 0x6A, 0xFF)

    surface_background: TColour = (0x20, 0x22, 0x25, 0xFF)
    content_background: TColour = (0x20, 0x22, 0x25, 0xFF)
    panel_background: TColour = (0x1A, 0x1C, 0x1E, 0xFF)
    card_background: TColour = (0x2D, 0x2F, 0x33, 0xFF)
    divider: TColour = (0x3A, 0x3C, 0x41, 0xFF)
    strong_divider: TColour = (0x50, 0x54, 0x5B, 0xFF)
    bottom_bar_divider: TColour = (0x3A, 0x3C, 0x41, 0xFF)
    # REVIEW: A stand-in: only the light theme's drop target outline is designed.
    drop_target_outline: TColour = (0x5A, 0x5E, 0x65, 0xFF)
    hover: TColour = (0x38, 0x3B, 0x41, 0xFF)
    pressed: TColour = (0x43, 0x46, 0x4D, 0xFF)
    accent_disabled: TColour = (0x3E, 0x42, 0x48, 0xFF)
    accent_text: TColour = Colour.WHITE
    accent_disabled_text: TColour = (0x91, 0x94, 0x9A, 0xFF)
    accent_quiet_text: TColour = (0xF3, 0xE6, 0xF4, 0xFF)
    shadow: tuple[int, int, int] = (0x00, 0x00, 0x00)
    # Black and heavier than the light theme's, to show on the dark backgrounds.
    # REVIEW: A first value, judged in one grab; tune on screen.
    window_shadow: BoxShadow | None = BoxShadow(colour=(0x00, 0x00, 0x00), alpha=0.5)

    workspace_window_outline: TColour = (0x10, 0x10, 0x12, 0xFF)
    window_outline_unfocused: TColour = (0x10, 0x10, 0x12, 0xFF)
    workspace_outline: TColour = (0x10, 0x10, 0x12, 0xFF)
    title_bar_focused_text: TColour = Colour.WHITE
    title_bar_unfocused_text: TColour = (0xA8, 0xAB, 0xB1, 0xFF)
    gadget_focused: Gadget = ((0xFF, 0xFF, 0xFF), (0.16, 0.24, 0.32))
    gadget_unfocused: Gadget = ((0xFF, 0xFF, 0xFF), (0.08, 0.16, 0.24))

    chrome_background: TColour = (0x26, 0x27, 0x2A, 0xFF)
    chrome_title_bar: TColour = (0x26, 0x27, 0x2A, 0xFF)
    chrome_outline: TColour = (0x10, 0x10, 0x12, 0xFF)
    chrome_version_text: TColour = (0xA8, 0xAB, 0xB1, 0xFF)
    # REVIEW: The light theme's: amber stands out on the dark title bar too.
    chrome_prerelease_pill: TColour = (0xF0, 0xC4, 0x3C, 0xFF)
    chrome_prerelease_text: TColour = (0x3D, 0x2C, 0x00, 0xFF)
    # REVIEW: The light theme's: pale warning notices on the dark workspace too.
    notice_background: TColour = (0xFF, 0xF4, 0xD6, 0xFF)
    notice_outline: TColour = (0xD9, 0xA2, 0x1B, 0xFF)
    notice_icon: TColour = (0x8A, 0x5A, 0x00, 0xFF)
    notice_text: TColour = (0x3D, 0x2C, 0x00, 0xFF)
    notice_close_hover: TColour = (0xF7, 0xE1, 0xA6, 0xFF)
    notice_close_pressed: TColour = (0xF0, 0xCF, 0x7A, 0xFF)
    danger: TColour = (0xC4, 0x3E, 0x33, 0xFF)
    danger_pressed: TColour = (0xA6, 0x33, 0x2A, 0xFF)
    danger_text: TColour = Colour.WHITE
    client_background: TColour = (0x31, 0x33, 0x37, 0xFF)
    # REVIEW: The light theme's dots, not designed for the dark background.
    client_dots: TColour = (0x00, 0x00, 0x00, 0x12)

    dock_background: TColour = (0x20, 0x22, 0x25, 0xFF)
    dock_tile: TColour = (0x2D, 0x2F, 0x33, 0xFF)
    dock_tile_outline: TColour = (0x42, 0x45, 0x4B, 0xFF)
    dock_tile_hover: TColour = (0x38, 0x3B, 0x41, 0xFF)
    dock_tile_pressed: TColour = (0x43, 0x46, 0x4D, 0xFF)
    dock_tile_pressed_outline: TColour = (0x55, 0x59, 0x5F, 0xFF)
    dock_groove: tuple[TColour, TColour] = ((0x14, 0x15, 0x17, 0xFF), (0x2E, 0x30, 0x34, 0xFF))

    session_background: TColour = (0x26, 0x27, 0x2A, 0xFF)
    session_outline: TColour = (0x50, 0x54, 0x5B, 0xFF)
    session_highlight: TColour = (0x5A, 0x8F, 0xE6, 0xFF)

    # REVIEW: The alerts' dark colours are stand-ins: only the light ones are designed.
    alert_body_text: TColour = (0xCB, 0xCE, 0xD2, 0xFF)
    info_card: tuple[TColour, TColour, TColour] = (
        (0x22, 0x2C, 0x3E, 0xFF),
        (0x4A, 0x62, 0x94, 0xFF),
        (0x8F, 0xB0, 0xEC, 0xFF),
    )
    warning_card: tuple[TColour, TColour, TColour] = (
        (0x3A, 0x31, 0x1A, 0xFF),
        (0x8A, 0x6A, 0x1E, 0xFF),
        (0xF0, 0xBD, 0x1E, 0xFF),
    )
    error_card: tuple[TColour, TColour, TColour] = (
        (0x3E, 0x24, 0x24, 0xFF),
        (0x9A, 0x3E, 0x36, 0xFF),
        (0xF0, 0x8A, 0x80, 0xFF),
    )
    alerts_dot: TColour = (0xF0, 0xBD, 0x1E, 0xFF)
    alerts_dot_outline: TColour = (0x10, 0x10, 0x12, 0xFF)

    clock_face: TColour = (0x2A, 0x2C, 0x31, 0xFF)
    clock_rim: TColour = (0x8A, 0x8D, 0x93, 0xFF)
    clock_marks: TColour = (0xB8, 0xBB, 0xC0, 0xFF)
    clock_hands: TColour = (0xE6, 0xE7, 0xEA, 0xFF)
    clock_second_hand: TColour = (0xF0, 0x6A, 0x5E, 0xFF)

    # REVIEW: Stand-ins: only the ROM manager's light colours are designed.
    body_text: TColour = (0xCB, 0xCE, 0xD2, 0xFF)
    rom_found: tuple[TColour, TColour] = ((0x1E, 0x3A, 0x28, 0xFF), (0x8F, 0xD8, 0xA8, 0xFF))
    rom_missing: tuple[TColour, TColour] = ((0x3A, 0x31, 0x1A, 0xFF), (0xF0, 0xBD, 0x1E, 0xFF))
    rom_optional: tuple[TColour, TColour] = ((0x38, 0x3B, 0x41, 0xFF), (0xCB, 0xCE, 0xD2, 0xFF))
    rom_needed_missing_row: TColour = (0x33, 0x2D, 0x22, 0xFF)
    attention_text: TColour = (0xF0, 0xBD, 0x1E, 0xFF)
    # The dark warning card's icon colour, and the floppy drives' category colour lightened.
    rom_folder_icon: TColour = (0xF0, 0xBD, 0x1E, 0xFF)
    rom_amiga_forever_icon: TColour = (0x6E, 0x96, 0xDC, 0xFF)

    sidebar_hover: TColour = (0x38, 0x3B, 0x41, 0xFF)

    settings_box_outline: TColour = (0x42, 0x45, 0x4B, 0xFF)
    settings_row_divider: TColour = (0x3A, 0x3C, 0x41, 0xFF)
    option_card_background: TColour = (0x38, 0x3B, 0x41, 0xFF)
    option_card_outline: TColour = (0x50, 0x54, 0x5B, 0xFF)
    option_card_hover_outline: TColour = (0xB0, 0x7A, 0xBA, 0xFF)
    option_preview_outline: TColour = (0x5A, 0x5E, 0x65, 0xFF)
    radio_background: TColour = (0x20, 0x22, 0x25, 0xFF)
    radio_outline: TColour = (0x7F, 0x82, 0x88, 0xFF)
    switch_track: TColour = (0x1A, 0x1C, 0x1E, 0xFF)
    switch_selected: TColour = (0x45, 0x48, 0x4F, 0xFF)
    switch_unselected_text: TColour = (0xA8, 0xAB, 0xB1, 0xFF)
    toggle_off_track: TColour = (0x50, 0x54, 0x5B, 0xFF)
    toggle_knob: TColour = (0xE5, 0xE6, 0xE9, 0xFF)
    slider_track: TColour = (0x50, 0x54, 0x5B, 0xFF)
    tag_background: TColour = (0x4A, 0x2D, 0x50, 0xFF)

    @property
    def drop_highlight(self) -> TColour:
        return mixed(self.surface_background, self.accent, 0.21)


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


def success(theme: Theme) -> TColour:
    return fsuae_theme(theme).success


def body_text(theme: Theme) -> TColour:
    return fsuae_theme(theme).body_text


def accent_foreground(theme: Theme) -> TColour:
    return fsuae_theme(theme).accent_foreground


def divider(theme: Theme) -> TColour:
    return fsuae_theme(theme).divider


def surface_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).surface_background


def dock_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).dock_background


def content_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).content_background


def panel_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).panel_background


def window_background(theme: Theme) -> TColour:
    return theme.window_background


def flat_outline(theme: Theme) -> TColour:
    return theme.flat_outline


def card_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).card_background


def chrome_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).chrome_background


def chrome_title_bar(theme: Theme) -> TColour:
    return fsuae_theme(theme).chrome_title_bar


def session_background(theme: Theme) -> TColour:
    return fsuae_theme(theme).session_background
