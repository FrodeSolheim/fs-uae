"""Keyboard modifiers as fsgui's widgets and windows read them: the modifiers that make a key a
shortcut, and the command modifier (Ctrl, or Cmd on macOS)."""

import sys

from fsapp.api.surface.v1 import Keycode, KeyDown, Keymod

MACOS = sys.platform == "darwin"

# Keys with these held are shortcuts, not keys for a window's or a widget's own use (Tab moving
# focus, a letter typed).
SHORTCUT_MODIFIERS = Keymod.CTRL | Keymod.ALT | Keymod.GUI


def command_modifier(macos: bool = MACOS) -> Keymod:
    """The modifier of command shortcuts such as Ctrl+C and Ctrl+O (Cmd+C and Cmd+O on macOS)."""
    return Keymod.GUI if macos else Keymod.CTRL


def has_shortcut_modifiers(event: KeyDown) -> bool:
    return bool(event.modifiers & SHORTCUT_MODIFIERS)


def is_command(event: KeyDown, keycode: Keycode) -> bool:
    """Whether the event is the key with the command modifier and no other modifier (Shift
    neither)."""
    modifiers = event.modifiers & (SHORTCUT_MODIFIERS | Keymod.SHIFT)
    return event.keycode == keycode and bool(modifiers) and not modifiers & ~command_modifier()
