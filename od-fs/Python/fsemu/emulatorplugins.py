"""Other emulators, loaded as plugins, which run a file in a session of their own, in place of the
emulation core's (od-fs/fs/emu/emulatorplugin.h): C64 files in VICE, Atari ST files in Hatari, ZX
Spectrum files in Fuse, Amstrad CPC files in Caprice32, DOS programs in DOSBox, console games in
Mednafen, and arcade games in MAME.

A first, minimal version: a file given on the command line, or dropped on the window, is started in
the emulator's default machine, as a launch without a configuration (app/launch.py). The input
ports' joystick modes and the keyboard are mapped to the plugin's own actions (fsemu actions, not
the emulation core's), with the same numbers as in C (fs/emu/plugins/vice.h, hatari.h, fuse.h,
caprice32.h, dosbox.h, mednafen.h and mame.h): the joysticks of its first two joystick ports and the
emulator's keys, with the host's keys in their places on the emulated keyboard (or on the
controller's buttons, for Mednafen's consoles and MAME's arcade machines, which have no keyboard).
There is no configuration for it.
"""

from dataclasses import dataclass

import fsemu
from fsemu.cdimages import CD_IMAGE_EXTENSIONS
from fsemu.mameromsets import ROMSET_EXTENSIONS, is_romset, is_single_game
from fsemu.mednafenfiles import (
    CONSOLE_EXTENSIONS,
    SHARED_EXTENSIONS,
    Console,
    is_console_file,
)

# The directions of a plugin's joystick actions: joystick_actions + port * the plugin's
# joystick_port_actions + direction (FSEMU_EMULATORPLUGIN_JOYSTICK_*).
JOYSTICK_UP = 0
JOYSTICK_DOWN = 1
JOYSTICK_LEFT = 2
JOYSTICK_RIGHT = 3
JOYSTICK_FIRE = 4

# The triggers of an input port's joystick mode and their directions: the keyboard's cursor keys
# and right Ctrl or Alt (fire), and a gamepad's d-pad, left stick and buttons, as for the Amiga's
# joysticks (app.map_ports), without its second button. A plugin whose keyboard has a use for those
# keys leaves them out (joystick_triggers).
JOYSTICK_TRIGGERS: tuple[tuple[int, int], ...] = (
    (fsemu.INPUTDEVICE_KEY_UP, JOYSTICK_UP),
    (fsemu.INPUTDEVICE_KEY_RIGHT, JOYSTICK_RIGHT),
    (fsemu.INPUTDEVICE_KEY_DOWN, JOYSTICK_DOWN),
    (fsemu.INPUTDEVICE_KEY_LEFT, JOYSTICK_LEFT),
    (fsemu.INPUTDEVICE_KEY_RCTRL, JOYSTICK_FIRE),
    (fsemu.INPUTDEVICE_KEY_RALT, JOYSTICK_FIRE),
    (fsemu.INPUTDEVICE_BUTTON_DPAD_LEFT, JOYSTICK_LEFT),
    (fsemu.INPUTDEVICE_BUTTON_DPAD_RIGHT, JOYSTICK_RIGHT),
    (fsemu.INPUTDEVICE_BUTTON_DPAD_UP, JOYSTICK_UP),
    (fsemu.INPUTDEVICE_BUTTON_DPAD_DOWN, JOYSTICK_DOWN),
    (fsemu.INPUTDEVICE_LEFTXNEG, JOYSTICK_LEFT),
    (fsemu.INPUTDEVICE_LEFTXPOS, JOYSTICK_RIGHT),
    (fsemu.INPUTDEVICE_LEFTYNEG, JOYSTICK_UP),
    (fsemu.INPUTDEVICE_LEFTYPOS, JOYSTICK_DOWN),
    (fsemu.INPUTDEVICE_BUTTON_SOUTH, JOYSTICK_FIRE),
    (fsemu.INPUTDEVICE_BUTTON_WEST, JOYSTICK_UP),
)

# The keyboard's among them.
JOYSTICK_KEYS = (
    fsemu.INPUTDEVICE_KEY_UP,
    fsemu.INPUTDEVICE_KEY_RIGHT,
    fsemu.INPUTDEVICE_KEY_DOWN,
    fsemu.INPUTDEVICE_KEY_LEFT,
    fsemu.INPUTDEVICE_KEY_RCTRL,
    fsemu.INPUTDEVICE_KEY_RALT,
)


@dataclass(frozen=True)
class EmulatorPlugin:
    """An emulator plugin, the files it runs (by their extensions) and its actions."""

    # The name the emulation thread knows the plugin by (fsemu_emulatorplugin_find).
    name: str
    # The emulator's name, as the user sees it.
    title: str
    # What the files are, as the user sees it ("C64 files").
    files: str
    file_extensions: tuple[str, ...]
    # The first of the plugin's joystick actions (above).
    joystick_actions: int
    # The keyboard while the emulator runs: host keys (fsemu.INPUTDEVICE_KEY_*) and the plugin's
    # key actions they are mapped to. The other host keys do nothing.
    # For Mednafen, the mapping of a console without one of its own (keyboard_mapping_for); for
    # MAME, the players' controls.
    keyboard_mapping: tuple[tuple[int, int], ...]
    # Whether the keyboard can be a joystick (JOYSTICK_KEYS), where these keys are then not the
    # emulated keyboard's.
    keyboard_joystick: bool = True
    # How many actions each joystick port has, and the other triggers of its joystick, for an
    # emulator whose controllers have more than a joystick's directions and fire (the plugin's own
    # numbers): in place of JOYSTICK_TRIGGERS.
    joystick_port_actions: int = 8
    gamepad_triggers: tuple[tuple[int, int], ...] | None = None

    def joystick_action(self, port: int, direction: int) -> int:
        """The action of a direction (JOYSTICK_*) of the joystick in the plugin's joystick port
        0 or 1."""
        return self.joystick_actions + port * self.joystick_port_actions + direction

    def keyboard_mapping_for(self, console: Console | None) -> tuple[tuple[int, int], ...]:
        """The keyboard while the emulator runs a game for the console (Mednafen's; None for the
        other plugins)."""
        if console is None:
            return self.keyboard_mapping
        return MEDNAFEN_CONSOLE_KEYBOARD_MAPPINGS[console]

    @property
    def joystick_triggers(self) -> tuple[tuple[int, int], ...]:
        """The triggers of the plugin's joysticks, and their directions."""
        if self.gamepad_triggers is not None:
            return self.gamepad_triggers
        if self.keyboard_joystick:
            return JOYSTICK_TRIGGERS
        return tuple(item for item in JOYSTICK_TRIGGERS if item[0] not in JOYSTICK_KEYS)


# ------------------------------------------------------------------------------------------------
# VICE
# ------------------------------------------------------------------------------------------------

# VICE's actions (FSEMU_VICE_ACTION_*): the joysticks in control ports 1 and 2 (the plugin's
# joystick ports 0 and 1), and the C64's keys: VICE_ACTION_KEY + row * 8 + column in the keyboard
# matrix, or'ed with VICE_KEY_SHIFTED for a key pressed with SHIFT, and VICE_ACTION_KEY +
# VICE_KEY_RESTORE (vicefs.h, VICEFS_KEY_*).
VICE_ACTION_JOYSTICK = 0x1000
VICE_ACTION_KEY = 0x1100
VICE_KEY_RESTORE = 0x40
VICE_KEY_SHIFTED = 0x80


def _vice_key(row: int, column: int, shifted: bool = False) -> int:
    return VICE_ACTION_KEY + row * 8 + column + (VICE_KEY_SHIFTED if shifted else 0)


# The host's keys in their places on the C64's keyboard, as VICE's positional keymap for a US
# keyboard has them (data/C64/gtk3_pos.vkm in VICE): the keys right of 0 and P, L and the comma are
# the C64's (+ - on minus and equals, @ * on the brackets, : ; on the semicolon and the quote), the
# C64's ← is left of 1 (grave), £ on End, CLR/HOME on Home, = on Page Down, ↑ on backslash, CTRL on
# Tab, C= on left Ctrl, RUN/STOP on Escape, and RESTORE on Page Up. The host's cursor left and up,
# F2, F4, F6, F8 and Insert are the C64's keys with SHIFT.
# REVIEW: Shift Lock is left out (VICE has Caps Lock lock left SHIFT).
VICE_KEYBOARD_MAPPING: tuple[tuple[int, int], ...] = (
    (fsemu.INPUTDEVICE_KEY_BACKSPACE, _vice_key(0, 0)),
    (fsemu.INPUTDEVICE_KEY_DELETE, _vice_key(0, 0)),
    (fsemu.INPUTDEVICE_KEY_INSERT, _vice_key(0, 0, shifted=True)),
    (fsemu.INPUTDEVICE_KEY_RETURN, _vice_key(0, 1)),
    (fsemu.INPUTDEVICE_KEY_KP_ENTER, _vice_key(0, 1)),
    (fsemu.INPUTDEVICE_KEY_RIGHT, _vice_key(0, 2)),
    (fsemu.INPUTDEVICE_KEY_LEFT, _vice_key(0, 2, shifted=True)),
    (fsemu.INPUTDEVICE_KEY_F7, _vice_key(0, 3)),
    (fsemu.INPUTDEVICE_KEY_F8, _vice_key(0, 3, shifted=True)),
    (fsemu.INPUTDEVICE_KEY_F1, _vice_key(0, 4)),
    (fsemu.INPUTDEVICE_KEY_F2, _vice_key(0, 4, shifted=True)),
    (fsemu.INPUTDEVICE_KEY_F3, _vice_key(0, 5)),
    (fsemu.INPUTDEVICE_KEY_F4, _vice_key(0, 5, shifted=True)),
    (fsemu.INPUTDEVICE_KEY_F5, _vice_key(0, 6)),
    (fsemu.INPUTDEVICE_KEY_F6, _vice_key(0, 6, shifted=True)),
    (fsemu.INPUTDEVICE_KEY_DOWN, _vice_key(0, 7)),
    (fsemu.INPUTDEVICE_KEY_UP, _vice_key(0, 7, shifted=True)),
    (fsemu.INPUTDEVICE_KEY_3, _vice_key(1, 0)),
    (fsemu.INPUTDEVICE_KEY_W, _vice_key(1, 1)),
    (fsemu.INPUTDEVICE_KEY_A, _vice_key(1, 2)),
    (fsemu.INPUTDEVICE_KEY_4, _vice_key(1, 3)),
    (fsemu.INPUTDEVICE_KEY_Z, _vice_key(1, 4)),
    (fsemu.INPUTDEVICE_KEY_S, _vice_key(1, 5)),
    (fsemu.INPUTDEVICE_KEY_E, _vice_key(1, 6)),
    (fsemu.INPUTDEVICE_KEY_LSHIFT, _vice_key(1, 7)),
    (fsemu.INPUTDEVICE_KEY_5, _vice_key(2, 0)),
    (fsemu.INPUTDEVICE_KEY_R, _vice_key(2, 1)),
    (fsemu.INPUTDEVICE_KEY_D, _vice_key(2, 2)),
    (fsemu.INPUTDEVICE_KEY_6, _vice_key(2, 3)),
    (fsemu.INPUTDEVICE_KEY_C, _vice_key(2, 4)),
    (fsemu.INPUTDEVICE_KEY_F, _vice_key(2, 5)),
    (fsemu.INPUTDEVICE_KEY_T, _vice_key(2, 6)),
    (fsemu.INPUTDEVICE_KEY_X, _vice_key(2, 7)),
    (fsemu.INPUTDEVICE_KEY_7, _vice_key(3, 0)),
    (fsemu.INPUTDEVICE_KEY_Y, _vice_key(3, 1)),
    (fsemu.INPUTDEVICE_KEY_G, _vice_key(3, 2)),
    (fsemu.INPUTDEVICE_KEY_8, _vice_key(3, 3)),
    (fsemu.INPUTDEVICE_KEY_B, _vice_key(3, 4)),
    (fsemu.INPUTDEVICE_KEY_H, _vice_key(3, 5)),
    (fsemu.INPUTDEVICE_KEY_U, _vice_key(3, 6)),
    (fsemu.INPUTDEVICE_KEY_V, _vice_key(3, 7)),
    (fsemu.INPUTDEVICE_KEY_9, _vice_key(4, 0)),
    (fsemu.INPUTDEVICE_KEY_I, _vice_key(4, 1)),
    (fsemu.INPUTDEVICE_KEY_J, _vice_key(4, 2)),
    (fsemu.INPUTDEVICE_KEY_0, _vice_key(4, 3)),
    (fsemu.INPUTDEVICE_KEY_M, _vice_key(4, 4)),
    (fsemu.INPUTDEVICE_KEY_K, _vice_key(4, 5)),
    (fsemu.INPUTDEVICE_KEY_O, _vice_key(4, 6)),
    (fsemu.INPUTDEVICE_KEY_N, _vice_key(4, 7)),
    (fsemu.INPUTDEVICE_KEY_MINUS, _vice_key(5, 0)),
    (fsemu.INPUTDEVICE_KEY_P, _vice_key(5, 1)),
    (fsemu.INPUTDEVICE_KEY_L, _vice_key(5, 2)),
    (fsemu.INPUTDEVICE_KEY_EQUALS, _vice_key(5, 3)),
    (fsemu.INPUTDEVICE_KEY_PERIOD, _vice_key(5, 4)),
    (fsemu.INPUTDEVICE_KEY_SEMICOLON, _vice_key(5, 5)),
    (fsemu.INPUTDEVICE_KEY_LEFTBRACKET, _vice_key(5, 6)),
    (fsemu.INPUTDEVICE_KEY_COMMA, _vice_key(5, 7)),
    (fsemu.INPUTDEVICE_KEY_END, _vice_key(6, 0)),
    (fsemu.INPUTDEVICE_KEY_RIGHTBRACKET, _vice_key(6, 1)),
    (fsemu.INPUTDEVICE_KEY_APOSTROPHE, _vice_key(6, 2)),
    (fsemu.INPUTDEVICE_KEY_HOME, _vice_key(6, 3)),
    (fsemu.INPUTDEVICE_KEY_RSHIFT, _vice_key(6, 4)),
    (fsemu.INPUTDEVICE_KEY_PAGEDOWN, _vice_key(6, 5)),
    (fsemu.INPUTDEVICE_KEY_BACKSLASH, _vice_key(6, 6)),
    (fsemu.INPUTDEVICE_KEY_SLASH, _vice_key(6, 7)),
    (fsemu.INPUTDEVICE_KEY_1, _vice_key(7, 0)),
    (fsemu.INPUTDEVICE_KEY_GRAVE, _vice_key(7, 1)),
    (fsemu.INPUTDEVICE_KEY_TAB, _vice_key(7, 2)),
    (fsemu.INPUTDEVICE_KEY_2, _vice_key(7, 3)),
    (fsemu.INPUTDEVICE_KEY_SPACE, _vice_key(7, 4)),
    (fsemu.INPUTDEVICE_KEY_LCTRL, _vice_key(7, 5)),
    (fsemu.INPUTDEVICE_KEY_Q, _vice_key(7, 6)),
    (fsemu.INPUTDEVICE_KEY_ESCAPE, _vice_key(7, 7)),
    (fsemu.INPUTDEVICE_KEY_PAGEUP, VICE_ACTION_KEY + VICE_KEY_RESTORE),
)

# VICE autostarts programs, tape images, disk images and cartridges.
VICE = EmulatorPlugin(
    "vice",
    "VICE",
    "C64 files",
    (".prg", ".p00", ".t64", ".tap", ".d64", ".d71", ".d81", ".g64", ".crt"),
    VICE_ACTION_JOYSTICK,
    VICE_KEYBOARD_MAPPING,
)

# ------------------------------------------------------------------------------------------------
# Hatari
# ------------------------------------------------------------------------------------------------

# Hatari's actions (FSEMU_HATARI_ACTION_*): the joysticks in the ST's joystick ports 0 and 1, and
# the ST's keys: HATARI_ACTION_KEY + the key's scancode, as the ST's keyboard processor reports it.
HATARI_ACTION_JOYSTICK = 0x1200
HATARI_ACTION_KEY = 0x1300


def _hatari_keys(*keys: tuple[int, int]) -> tuple[tuple[int, int], ...]:
    return tuple((host_key, HATARI_ACTION_KEY + scancode) for host_key, scancode in keys)


# The host's keys on the ST's keys, as Hatari maps a PC keyboard by scancode (Keymap_PcToStScanCode
# in Hatari's src/keymap.c): backslash is the ST's ` ~ (0x29), the key left of 1 its \ | (0x2b),
# Home Clr/Home, and the keypad's keys the ST's. F11 and F12 are FS-UAE's (Hatari has Help and Undo
# there): Help is on End and Print Screen, and Undo on Page Down, Scroll Lock and Pause; the
# keypad's ( on Page Up and the keypad's =, and its ) on Num Lock.
# REVIEW: Help on End and Undo on Page Down, where Hatari has the ST's \ (0x2b) and the keypad's ).
HATARI_KEYBOARD_MAPPING = _hatari_keys(
    (fsemu.INPUTDEVICE_KEY_ESCAPE, 0x01),
    (fsemu.INPUTDEVICE_KEY_1, 0x02),
    (fsemu.INPUTDEVICE_KEY_2, 0x03),
    (fsemu.INPUTDEVICE_KEY_3, 0x04),
    (fsemu.INPUTDEVICE_KEY_4, 0x05),
    (fsemu.INPUTDEVICE_KEY_5, 0x06),
    (fsemu.INPUTDEVICE_KEY_6, 0x07),
    (fsemu.INPUTDEVICE_KEY_7, 0x08),
    (fsemu.INPUTDEVICE_KEY_8, 0x09),
    (fsemu.INPUTDEVICE_KEY_9, 0x0A),
    (fsemu.INPUTDEVICE_KEY_0, 0x0B),
    (fsemu.INPUTDEVICE_KEY_MINUS, 0x0C),
    (fsemu.INPUTDEVICE_KEY_EQUALS, 0x0D),
    (fsemu.INPUTDEVICE_KEY_BACKSPACE, 0x0E),
    (fsemu.INPUTDEVICE_KEY_TAB, 0x0F),
    (fsemu.INPUTDEVICE_KEY_Q, 0x10),
    (fsemu.INPUTDEVICE_KEY_W, 0x11),
    (fsemu.INPUTDEVICE_KEY_E, 0x12),
    (fsemu.INPUTDEVICE_KEY_R, 0x13),
    (fsemu.INPUTDEVICE_KEY_T, 0x14),
    (fsemu.INPUTDEVICE_KEY_Y, 0x15),
    (fsemu.INPUTDEVICE_KEY_U, 0x16),
    (fsemu.INPUTDEVICE_KEY_I, 0x17),
    (fsemu.INPUTDEVICE_KEY_O, 0x18),
    (fsemu.INPUTDEVICE_KEY_P, 0x19),
    (fsemu.INPUTDEVICE_KEY_LEFTBRACKET, 0x1A),
    (fsemu.INPUTDEVICE_KEY_RIGHTBRACKET, 0x1B),
    (fsemu.INPUTDEVICE_KEY_RETURN, 0x1C),
    (fsemu.INPUTDEVICE_KEY_LCTRL, 0x1D),
    (fsemu.INPUTDEVICE_KEY_A, 0x1E),
    (fsemu.INPUTDEVICE_KEY_S, 0x1F),
    (fsemu.INPUTDEVICE_KEY_D, 0x20),
    (fsemu.INPUTDEVICE_KEY_F, 0x21),
    (fsemu.INPUTDEVICE_KEY_G, 0x22),
    (fsemu.INPUTDEVICE_KEY_H, 0x23),
    (fsemu.INPUTDEVICE_KEY_J, 0x24),
    (fsemu.INPUTDEVICE_KEY_K, 0x25),
    (fsemu.INPUTDEVICE_KEY_L, 0x26),
    (fsemu.INPUTDEVICE_KEY_SEMICOLON, 0x27),
    (fsemu.INPUTDEVICE_KEY_APOSTROPHE, 0x28),
    (fsemu.INPUTDEVICE_KEY_BACKSLASH, 0x29),
    (fsemu.INPUTDEVICE_KEY_LSHIFT, 0x2A),
    (fsemu.INPUTDEVICE_KEY_GRAVE, 0x2B),
    (fsemu.INPUTDEVICE_KEY_NONUSHASH, 0x2B),
    (fsemu.INPUTDEVICE_KEY_Z, 0x2C),
    (fsemu.INPUTDEVICE_KEY_X, 0x2D),
    (fsemu.INPUTDEVICE_KEY_C, 0x2E),
    (fsemu.INPUTDEVICE_KEY_V, 0x2F),
    (fsemu.INPUTDEVICE_KEY_B, 0x30),
    (fsemu.INPUTDEVICE_KEY_N, 0x31),
    (fsemu.INPUTDEVICE_KEY_M, 0x32),
    (fsemu.INPUTDEVICE_KEY_COMMA, 0x33),
    (fsemu.INPUTDEVICE_KEY_PERIOD, 0x34),
    (fsemu.INPUTDEVICE_KEY_SLASH, 0x35),
    (fsemu.INPUTDEVICE_KEY_RSHIFT, 0x36),
    (fsemu.INPUTDEVICE_KEY_LALT, 0x38),
    (fsemu.INPUTDEVICE_KEY_SPACE, 0x39),
    (fsemu.INPUTDEVICE_KEY_CAPSLOCK, 0x3A),
    (fsemu.INPUTDEVICE_KEY_F1, 0x3B),
    (fsemu.INPUTDEVICE_KEY_F2, 0x3C),
    (fsemu.INPUTDEVICE_KEY_F3, 0x3D),
    (fsemu.INPUTDEVICE_KEY_F4, 0x3E),
    (fsemu.INPUTDEVICE_KEY_F5, 0x3F),
    (fsemu.INPUTDEVICE_KEY_F6, 0x40),
    (fsemu.INPUTDEVICE_KEY_F7, 0x41),
    (fsemu.INPUTDEVICE_KEY_F8, 0x42),
    (fsemu.INPUTDEVICE_KEY_F9, 0x43),
    (fsemu.INPUTDEVICE_KEY_F10, 0x44),
    (fsemu.INPUTDEVICE_KEY_HOME, 0x47),
    (fsemu.INPUTDEVICE_KEY_UP, 0x48),
    (fsemu.INPUTDEVICE_KEY_KP_MINUS, 0x4A),
    (fsemu.INPUTDEVICE_KEY_LEFT, 0x4B),
    (fsemu.INPUTDEVICE_KEY_RIGHT, 0x4D),
    (fsemu.INPUTDEVICE_KEY_KP_PLUS, 0x4E),
    (fsemu.INPUTDEVICE_KEY_DOWN, 0x50),
    (fsemu.INPUTDEVICE_KEY_INSERT, 0x52),
    (fsemu.INPUTDEVICE_KEY_DELETE, 0x53),
    (fsemu.INPUTDEVICE_KEY_NONUSBACKSLASH, 0x60),
    (fsemu.INPUTDEVICE_KEY_PAGEDOWN, 0x61),
    (fsemu.INPUTDEVICE_KEY_SCROLLLOCK, 0x61),
    (fsemu.INPUTDEVICE_KEY_PAUSE, 0x61),
    (fsemu.INPUTDEVICE_KEY_END, 0x62),
    (fsemu.INPUTDEVICE_KEY_PRINTSCREEN, 0x62),
    (fsemu.INPUTDEVICE_KEY_PAGEUP, 0x63),
    (fsemu.INPUTDEVICE_KEY_KPEQUALS, 0x63),
    (fsemu.INPUTDEVICE_KEY_NUMLOCKCLEAR, 0x64),
    (fsemu.INPUTDEVICE_KEY_KP_DIVIDE, 0x65),
    (fsemu.INPUTDEVICE_KEY_KP_MULTIPLY, 0x66),
    (fsemu.INPUTDEVICE_KEY_KP_7, 0x67),
    (fsemu.INPUTDEVICE_KEY_KP_8, 0x68),
    (fsemu.INPUTDEVICE_KEY_KP_9, 0x69),
    (fsemu.INPUTDEVICE_KEY_KP_4, 0x6A),
    (fsemu.INPUTDEVICE_KEY_KP_5, 0x6B),
    (fsemu.INPUTDEVICE_KEY_KP_6, 0x6C),
    (fsemu.INPUTDEVICE_KEY_KP_1, 0x6D),
    (fsemu.INPUTDEVICE_KEY_KP_2, 0x6E),
    (fsemu.INPUTDEVICE_KEY_KP_3, 0x6F),
    (fsemu.INPUTDEVICE_KEY_KP_0, 0x70),
    (fsemu.INPUTDEVICE_KEY_KP_PERIOD, 0x71),
    (fsemu.INPUTDEVICE_KEY_KP_ENTER, 0x72),
)

# Hatari boots from floppy images in drive A. Not .ipf (the Amiga's) or .prg (VICE's).
HATARI = EmulatorPlugin(
    "hatari",
    "Hatari",
    "Atari ST files",
    (".st", ".msa", ".dim", ".stx"),
    HATARI_ACTION_JOYSTICK,
    HATARI_KEYBOARD_MAPPING,
)

# ------------------------------------------------------------------------------------------------
# Fuse
# ------------------------------------------------------------------------------------------------

# Fuse's actions (FSEMU_FUSE_ACTION_*): the joysticks of the plugin's joystick ports 0 (a Sinclair
# joystick, on keys 6 to 0) and 1 (a Kempston joystick, the one most games read), and the host's
# keys as Fuse's input layer names them: FUSE_ACTION_KEY + a key (FUSEFS_KEY_* in fusefs.h, Fuse's
# input_key values, with the modifiers from FUSE_KEY_MODIFIERS).
FUSE_ACTION_JOYSTICK = 0x1400
FUSE_ACTION_KEY = 0x1500
FUSE_KEY_MODIFIERS = 0x180


def _fuse_keys(*keys: tuple[int, int]) -> tuple[tuple[int, int], ...]:
    return tuple((host_key, FUSE_ACTION_KEY + key) for host_key, key in keys)


# The host's keys, for Fuse to map to the Spectrum's keys as its own UIs map a PC keyboard
# (keyboard.c's spectrum_keys_table): the digits, letters, Enter and Space on the Spectrum's, either
# Shift on CAPS SHIFT, left Ctrl and Alt on SYMBOL SHIFT, Backspace on DELETE (CAPS SHIFT and 0),
# Escape on EDIT (CAPS SHIFT and 1), Caps Lock on CAPS LOCK (CAPS SHIFT and 2), Tab on extended mode
# (CAPS SHIFT and SYMBOL SHIFT), and the punctuation keys on the Spectrum's symbols with SYMBOL
# SHIFT (- = ; ' , . / and the # of a UK keyboard). Fuse's other keys are not the Spectrum's.
FUSE_KEYBOARD_MAPPING = _fuse_keys(
    (fsemu.INPUTDEVICE_KEY_ESCAPE, 0x1B),
    (fsemu.INPUTDEVICE_KEY_1, 0x31),
    (fsemu.INPUTDEVICE_KEY_2, 0x32),
    (fsemu.INPUTDEVICE_KEY_3, 0x33),
    (fsemu.INPUTDEVICE_KEY_4, 0x34),
    (fsemu.INPUTDEVICE_KEY_5, 0x35),
    (fsemu.INPUTDEVICE_KEY_6, 0x36),
    (fsemu.INPUTDEVICE_KEY_7, 0x37),
    (fsemu.INPUTDEVICE_KEY_8, 0x38),
    (fsemu.INPUTDEVICE_KEY_9, 0x39),
    (fsemu.INPUTDEVICE_KEY_0, 0x30),
    (fsemu.INPUTDEVICE_KEY_MINUS, 0x2D),
    (fsemu.INPUTDEVICE_KEY_EQUALS, 0x3D),
    (fsemu.INPUTDEVICE_KEY_BACKSPACE, 0x7F),
    (fsemu.INPUTDEVICE_KEY_TAB, 0x09),
    (fsemu.INPUTDEVICE_KEY_Q, 0x71),
    (fsemu.INPUTDEVICE_KEY_W, 0x77),
    (fsemu.INPUTDEVICE_KEY_E, 0x65),
    (fsemu.INPUTDEVICE_KEY_R, 0x72),
    (fsemu.INPUTDEVICE_KEY_T, 0x74),
    (fsemu.INPUTDEVICE_KEY_Y, 0x79),
    (fsemu.INPUTDEVICE_KEY_U, 0x75),
    (fsemu.INPUTDEVICE_KEY_I, 0x69),
    (fsemu.INPUTDEVICE_KEY_O, 0x6F),
    (fsemu.INPUTDEVICE_KEY_P, 0x70),
    (fsemu.INPUTDEVICE_KEY_CAPSLOCK, 0x10A),
    (fsemu.INPUTDEVICE_KEY_A, 0x61),
    (fsemu.INPUTDEVICE_KEY_S, 0x73),
    (fsemu.INPUTDEVICE_KEY_D, 0x64),
    (fsemu.INPUTDEVICE_KEY_F, 0x66),
    (fsemu.INPUTDEVICE_KEY_G, 0x67),
    (fsemu.INPUTDEVICE_KEY_H, 0x68),
    (fsemu.INPUTDEVICE_KEY_J, 0x6A),
    (fsemu.INPUTDEVICE_KEY_K, 0x6B),
    (fsemu.INPUTDEVICE_KEY_L, 0x6C),
    (fsemu.INPUTDEVICE_KEY_SEMICOLON, 0x3B),
    (fsemu.INPUTDEVICE_KEY_APOSTROPHE, 0x27),
    (fsemu.INPUTDEVICE_KEY_NONUSHASH, 0x23),
    (fsemu.INPUTDEVICE_KEY_RETURN, 0x0D),
    (fsemu.INPUTDEVICE_KEY_LSHIFT, FUSE_KEY_MODIFIERS + 0),
    (fsemu.INPUTDEVICE_KEY_Z, 0x7A),
    (fsemu.INPUTDEVICE_KEY_X, 0x78),
    (fsemu.INPUTDEVICE_KEY_C, 0x63),
    (fsemu.INPUTDEVICE_KEY_V, 0x76),
    (fsemu.INPUTDEVICE_KEY_B, 0x62),
    (fsemu.INPUTDEVICE_KEY_N, 0x6E),
    (fsemu.INPUTDEVICE_KEY_M, 0x6D),
    (fsemu.INPUTDEVICE_KEY_COMMA, 0x2C),
    (fsemu.INPUTDEVICE_KEY_PERIOD, 0x2E),
    (fsemu.INPUTDEVICE_KEY_SLASH, 0x2F),
    (fsemu.INPUTDEVICE_KEY_RSHIFT, FUSE_KEY_MODIFIERS + 1),
    (fsemu.INPUTDEVICE_KEY_LCTRL, FUSE_KEY_MODIFIERS + 2),
    (fsemu.INPUTDEVICE_KEY_RCTRL, FUSE_KEY_MODIFIERS + 3),
    (fsemu.INPUTDEVICE_KEY_LALT, FUSE_KEY_MODIFIERS + 4),
    (fsemu.INPUTDEVICE_KEY_RALT, FUSE_KEY_MODIFIERS + 5),
    (fsemu.INPUTDEVICE_KEY_SPACE, 0x20),
    (fsemu.INPUTDEVICE_KEY_UP, 0x100),
    (fsemu.INPUTDEVICE_KEY_DOWN, 0x101),
    (fsemu.INPUTDEVICE_KEY_LEFT, 0x102),
    (fsemu.INPUTDEVICE_KEY_RIGHT, 0x103),
    (fsemu.INPUTDEVICE_KEY_KP_ENTER, 0x8D),
)

# Fuse opens tapes, snapshots and disk images (+3 and Beta 128), choosing a machine for a file
# that needs one. .tap is also a C64 tape (VICE's), and .dsk and .sna are also the Amstrad CPC's
# (Caprice32's): emulator_plugin_for_file tells them apart.
FUSE = EmulatorPlugin(
    "fuse",
    "Fuse",
    "ZX Spectrum files",
    (".tzx", ".tap", ".pzx", ".csw", ".z80", ".sna", ".szx", ".rzx", ".dsk", ".trd", ".scl"),
    FUSE_ACTION_JOYSTICK,
    FUSE_KEYBOARD_MAPPING,
)

# ------------------------------------------------------------------------------------------------
# Caprice32
# ------------------------------------------------------------------------------------------------

# Caprice32's actions (FSEMU_CAPRICE32_ACTION_*): the joysticks of the plugin's joystick ports 0
# (the CPC's joystick 1) and 1 (its joystick 0, the one most games read), and the CPC's keys:
# CAPRICE32_ACTION_KEY + line * 8 + bit in the keyboard matrix (cap32fs.h, CAP32FS_KEY).
CAPRICE32_ACTION_JOYSTICK = 0x1700
CAPRICE32_ACTION_KEY = 0x1800


def _cpc_key(line: int, bit: int) -> int:
    return CAPRICE32_ACTION_KEY + line * 8 + bit


# The host's keys in their places on the CPC's keyboard: the keys right of 0 are the CPC's - = and
# ^ £, right of P its @ | and [ {, right of L its : *, ; + and ] } (on backslash, or the key left of
# Return), and left of Z (or left of 1) its \ `. Backspace is DEL, Delete CLR, left Alt and right
# Alt COPY, either Ctrl CONTROL, the cursor keys the CPC's, F1 to F9 and F10 the keypad's f1 to f9
# and f0 (as the keypad's 1 to 9 and 0 are), the keypad's period its f. and its Enter ENTER.
CAPRICE32_KEYBOARD_MAPPING: tuple[tuple[int, int], ...] = (
    (fsemu.INPUTDEVICE_KEY_UP, _cpc_key(0, 0)),
    (fsemu.INPUTDEVICE_KEY_RIGHT, _cpc_key(0, 1)),
    (fsemu.INPUTDEVICE_KEY_DOWN, _cpc_key(0, 2)),
    (fsemu.INPUTDEVICE_KEY_F9, _cpc_key(0, 3)),
    (fsemu.INPUTDEVICE_KEY_KP_9, _cpc_key(0, 3)),
    (fsemu.INPUTDEVICE_KEY_F6, _cpc_key(0, 4)),
    (fsemu.INPUTDEVICE_KEY_KP_6, _cpc_key(0, 4)),
    (fsemu.INPUTDEVICE_KEY_F3, _cpc_key(0, 5)),
    (fsemu.INPUTDEVICE_KEY_KP_3, _cpc_key(0, 5)),
    (fsemu.INPUTDEVICE_KEY_KP_ENTER, _cpc_key(0, 6)),
    (fsemu.INPUTDEVICE_KEY_KP_PERIOD, _cpc_key(0, 7)),
    (fsemu.INPUTDEVICE_KEY_LEFT, _cpc_key(1, 0)),
    (fsemu.INPUTDEVICE_KEY_LALT, _cpc_key(1, 1)),
    (fsemu.INPUTDEVICE_KEY_RALT, _cpc_key(1, 1)),
    (fsemu.INPUTDEVICE_KEY_F7, _cpc_key(1, 2)),
    (fsemu.INPUTDEVICE_KEY_KP_7, _cpc_key(1, 2)),
    (fsemu.INPUTDEVICE_KEY_F8, _cpc_key(1, 3)),
    (fsemu.INPUTDEVICE_KEY_KP_8, _cpc_key(1, 3)),
    (fsemu.INPUTDEVICE_KEY_F5, _cpc_key(1, 4)),
    (fsemu.INPUTDEVICE_KEY_KP_5, _cpc_key(1, 4)),
    (fsemu.INPUTDEVICE_KEY_F1, _cpc_key(1, 5)),
    (fsemu.INPUTDEVICE_KEY_KP_1, _cpc_key(1, 5)),
    (fsemu.INPUTDEVICE_KEY_F2, _cpc_key(1, 6)),
    (fsemu.INPUTDEVICE_KEY_KP_2, _cpc_key(1, 6)),
    (fsemu.INPUTDEVICE_KEY_F10, _cpc_key(1, 7)),
    (fsemu.INPUTDEVICE_KEY_KP_0, _cpc_key(1, 7)),
    (fsemu.INPUTDEVICE_KEY_DELETE, _cpc_key(2, 0)),
    (fsemu.INPUTDEVICE_KEY_RIGHTBRACKET, _cpc_key(2, 1)),
    (fsemu.INPUTDEVICE_KEY_RETURN, _cpc_key(2, 2)),
    (fsemu.INPUTDEVICE_KEY_BACKSLASH, _cpc_key(2, 3)),
    (fsemu.INPUTDEVICE_KEY_NONUSHASH, _cpc_key(2, 3)),
    (fsemu.INPUTDEVICE_KEY_F4, _cpc_key(2, 4)),
    (fsemu.INPUTDEVICE_KEY_KP_4, _cpc_key(2, 4)),
    (fsemu.INPUTDEVICE_KEY_LSHIFT, _cpc_key(2, 5)),
    (fsemu.INPUTDEVICE_KEY_RSHIFT, _cpc_key(2, 5)),
    (fsemu.INPUTDEVICE_KEY_NONUSBACKSLASH, _cpc_key(2, 6)),
    (fsemu.INPUTDEVICE_KEY_GRAVE, _cpc_key(2, 6)),
    (fsemu.INPUTDEVICE_KEY_LCTRL, _cpc_key(2, 7)),
    (fsemu.INPUTDEVICE_KEY_RCTRL, _cpc_key(2, 7)),
    (fsemu.INPUTDEVICE_KEY_EQUALS, _cpc_key(3, 0)),
    (fsemu.INPUTDEVICE_KEY_MINUS, _cpc_key(3, 1)),
    (fsemu.INPUTDEVICE_KEY_LEFTBRACKET, _cpc_key(3, 2)),
    (fsemu.INPUTDEVICE_KEY_P, _cpc_key(3, 3)),
    (fsemu.INPUTDEVICE_KEY_APOSTROPHE, _cpc_key(3, 4)),
    (fsemu.INPUTDEVICE_KEY_SEMICOLON, _cpc_key(3, 5)),
    (fsemu.INPUTDEVICE_KEY_SLASH, _cpc_key(3, 6)),
    (fsemu.INPUTDEVICE_KEY_PERIOD, _cpc_key(3, 7)),
    (fsemu.INPUTDEVICE_KEY_0, _cpc_key(4, 0)),
    (fsemu.INPUTDEVICE_KEY_9, _cpc_key(4, 1)),
    (fsemu.INPUTDEVICE_KEY_O, _cpc_key(4, 2)),
    (fsemu.INPUTDEVICE_KEY_I, _cpc_key(4, 3)),
    (fsemu.INPUTDEVICE_KEY_L, _cpc_key(4, 4)),
    (fsemu.INPUTDEVICE_KEY_K, _cpc_key(4, 5)),
    (fsemu.INPUTDEVICE_KEY_M, _cpc_key(4, 6)),
    (fsemu.INPUTDEVICE_KEY_COMMA, _cpc_key(4, 7)),
    (fsemu.INPUTDEVICE_KEY_8, _cpc_key(5, 0)),
    (fsemu.INPUTDEVICE_KEY_7, _cpc_key(5, 1)),
    (fsemu.INPUTDEVICE_KEY_U, _cpc_key(5, 2)),
    (fsemu.INPUTDEVICE_KEY_Y, _cpc_key(5, 3)),
    (fsemu.INPUTDEVICE_KEY_H, _cpc_key(5, 4)),
    (fsemu.INPUTDEVICE_KEY_J, _cpc_key(5, 5)),
    (fsemu.INPUTDEVICE_KEY_N, _cpc_key(5, 6)),
    (fsemu.INPUTDEVICE_KEY_SPACE, _cpc_key(5, 7)),
    (fsemu.INPUTDEVICE_KEY_6, _cpc_key(6, 0)),
    (fsemu.INPUTDEVICE_KEY_5, _cpc_key(6, 1)),
    (fsemu.INPUTDEVICE_KEY_R, _cpc_key(6, 2)),
    (fsemu.INPUTDEVICE_KEY_T, _cpc_key(6, 3)),
    (fsemu.INPUTDEVICE_KEY_G, _cpc_key(6, 4)),
    (fsemu.INPUTDEVICE_KEY_F, _cpc_key(6, 5)),
    (fsemu.INPUTDEVICE_KEY_B, _cpc_key(6, 6)),
    (fsemu.INPUTDEVICE_KEY_V, _cpc_key(6, 7)),
    (fsemu.INPUTDEVICE_KEY_4, _cpc_key(7, 0)),
    (fsemu.INPUTDEVICE_KEY_3, _cpc_key(7, 1)),
    (fsemu.INPUTDEVICE_KEY_E, _cpc_key(7, 2)),
    (fsemu.INPUTDEVICE_KEY_W, _cpc_key(7, 3)),
    (fsemu.INPUTDEVICE_KEY_S, _cpc_key(7, 4)),
    (fsemu.INPUTDEVICE_KEY_D, _cpc_key(7, 5)),
    (fsemu.INPUTDEVICE_KEY_C, _cpc_key(7, 6)),
    (fsemu.INPUTDEVICE_KEY_X, _cpc_key(7, 7)),
    (fsemu.INPUTDEVICE_KEY_1, _cpc_key(8, 0)),
    (fsemu.INPUTDEVICE_KEY_2, _cpc_key(8, 1)),
    (fsemu.INPUTDEVICE_KEY_ESCAPE, _cpc_key(8, 2)),
    (fsemu.INPUTDEVICE_KEY_Q, _cpc_key(8, 3)),
    (fsemu.INPUTDEVICE_KEY_TAB, _cpc_key(8, 4)),
    (fsemu.INPUTDEVICE_KEY_A, _cpc_key(8, 5)),
    (fsemu.INPUTDEVICE_KEY_CAPSLOCK, _cpc_key(8, 6)),
    (fsemu.INPUTDEVICE_KEY_Z, _cpc_key(8, 7)),
    (fsemu.INPUTDEVICE_KEY_BACKSPACE, _cpc_key(9, 7)),
)

# Caprice32 starts disk images (a CPC disk's program; Fuse's +3 disks are .dsk too), tapes,
# snapshots (Fuse's .sna too) and cartridges, on the model the file needs. Not .ipf (the Amiga's).
CAPRICE32 = EmulatorPlugin(
    "caprice32",
    "Caprice32",
    "Amstrad CPC files",
    (".dsk", ".cdt", ".voc", ".sna", ".cpr"),
    CAPRICE32_ACTION_JOYSTICK,
    CAPRICE32_KEYBOARD_MAPPING,
)

# ------------------------------------------------------------------------------------------------
# DOSBox
# ------------------------------------------------------------------------------------------------

# DOSBox's actions (FSEMU_DOSBOX_ACTION_*): the joysticks of the plugin's joystick ports 0 (the PC's
# joystick B) and 1 (its joystick A, the one most games read), and the PC's keys:
# DOSBOX_ACTION_KEY + the key's make code in scancode set 1, plus DOSBOX_KEY_EXTENDED for the keys
# whose code has the prefix 0xe0 (dosboxfs.h, DOSBOXFS_KEY_*).
DOSBOX_ACTION_JOYSTICK = 0x1900
DOSBOX_ACTION_KEY = 0x1A00
DOSBOX_KEY_EXTENDED = 0x80


def _dosbox_keys(*keys: tuple[int, int]) -> tuple[tuple[int, int], ...]:
    return tuple((host_key, DOSBOX_ACTION_KEY + key) for host_key, key in keys)


# The host's keys are the PC's, in their places on a US keyboard (a batch file can choose another
# layout, with DOS's KEYB). F11 and F12 are FS-UAE's.
DOSBOX_KEYBOARD_MAPPING = _dosbox_keys(
    (fsemu.INPUTDEVICE_KEY_ESCAPE, 0x01),
    (fsemu.INPUTDEVICE_KEY_1, 0x02),
    (fsemu.INPUTDEVICE_KEY_2, 0x03),
    (fsemu.INPUTDEVICE_KEY_3, 0x04),
    (fsemu.INPUTDEVICE_KEY_4, 0x05),
    (fsemu.INPUTDEVICE_KEY_5, 0x06),
    (fsemu.INPUTDEVICE_KEY_6, 0x07),
    (fsemu.INPUTDEVICE_KEY_7, 0x08),
    (fsemu.INPUTDEVICE_KEY_8, 0x09),
    (fsemu.INPUTDEVICE_KEY_9, 0x0A),
    (fsemu.INPUTDEVICE_KEY_0, 0x0B),
    (fsemu.INPUTDEVICE_KEY_MINUS, 0x0C),
    (fsemu.INPUTDEVICE_KEY_EQUALS, 0x0D),
    (fsemu.INPUTDEVICE_KEY_BACKSPACE, 0x0E),
    (fsemu.INPUTDEVICE_KEY_TAB, 0x0F),
    (fsemu.INPUTDEVICE_KEY_Q, 0x10),
    (fsemu.INPUTDEVICE_KEY_W, 0x11),
    (fsemu.INPUTDEVICE_KEY_E, 0x12),
    (fsemu.INPUTDEVICE_KEY_R, 0x13),
    (fsemu.INPUTDEVICE_KEY_T, 0x14),
    (fsemu.INPUTDEVICE_KEY_Y, 0x15),
    (fsemu.INPUTDEVICE_KEY_U, 0x16),
    (fsemu.INPUTDEVICE_KEY_I, 0x17),
    (fsemu.INPUTDEVICE_KEY_O, 0x18),
    (fsemu.INPUTDEVICE_KEY_P, 0x19),
    (fsemu.INPUTDEVICE_KEY_LEFTBRACKET, 0x1A),
    (fsemu.INPUTDEVICE_KEY_RIGHTBRACKET, 0x1B),
    (fsemu.INPUTDEVICE_KEY_RETURN, 0x1C),
    (fsemu.INPUTDEVICE_KEY_LCTRL, 0x1D),
    (fsemu.INPUTDEVICE_KEY_A, 0x1E),
    (fsemu.INPUTDEVICE_KEY_S, 0x1F),
    (fsemu.INPUTDEVICE_KEY_D, 0x20),
    (fsemu.INPUTDEVICE_KEY_F, 0x21),
    (fsemu.INPUTDEVICE_KEY_G, 0x22),
    (fsemu.INPUTDEVICE_KEY_H, 0x23),
    (fsemu.INPUTDEVICE_KEY_J, 0x24),
    (fsemu.INPUTDEVICE_KEY_K, 0x25),
    (fsemu.INPUTDEVICE_KEY_L, 0x26),
    (fsemu.INPUTDEVICE_KEY_SEMICOLON, 0x27),
    (fsemu.INPUTDEVICE_KEY_APOSTROPHE, 0x28),
    (fsemu.INPUTDEVICE_KEY_GRAVE, 0x29),
    (fsemu.INPUTDEVICE_KEY_LSHIFT, 0x2A),
    (fsemu.INPUTDEVICE_KEY_BACKSLASH, 0x2B),
    (fsemu.INPUTDEVICE_KEY_NONUSHASH, 0x2B),
    (fsemu.INPUTDEVICE_KEY_Z, 0x2C),
    (fsemu.INPUTDEVICE_KEY_X, 0x2D),
    (fsemu.INPUTDEVICE_KEY_C, 0x2E),
    (fsemu.INPUTDEVICE_KEY_V, 0x2F),
    (fsemu.INPUTDEVICE_KEY_B, 0x30),
    (fsemu.INPUTDEVICE_KEY_N, 0x31),
    (fsemu.INPUTDEVICE_KEY_M, 0x32),
    (fsemu.INPUTDEVICE_KEY_COMMA, 0x33),
    (fsemu.INPUTDEVICE_KEY_PERIOD, 0x34),
    (fsemu.INPUTDEVICE_KEY_SLASH, 0x35),
    (fsemu.INPUTDEVICE_KEY_RSHIFT, 0x36),
    (fsemu.INPUTDEVICE_KEY_KP_MULTIPLY, 0x37),
    (fsemu.INPUTDEVICE_KEY_LALT, 0x38),
    (fsemu.INPUTDEVICE_KEY_SPACE, 0x39),
    (fsemu.INPUTDEVICE_KEY_CAPSLOCK, 0x3A),
    (fsemu.INPUTDEVICE_KEY_F1, 0x3B),
    (fsemu.INPUTDEVICE_KEY_F2, 0x3C),
    (fsemu.INPUTDEVICE_KEY_F3, 0x3D),
    (fsemu.INPUTDEVICE_KEY_F4, 0x3E),
    (fsemu.INPUTDEVICE_KEY_F5, 0x3F),
    (fsemu.INPUTDEVICE_KEY_F6, 0x40),
    (fsemu.INPUTDEVICE_KEY_F7, 0x41),
    (fsemu.INPUTDEVICE_KEY_F8, 0x42),
    (fsemu.INPUTDEVICE_KEY_F9, 0x43),
    (fsemu.INPUTDEVICE_KEY_F10, 0x44),
    (fsemu.INPUTDEVICE_KEY_NUMLOCKCLEAR, 0x45),
    (fsemu.INPUTDEVICE_KEY_SCROLLLOCK, 0x46),
    (fsemu.INPUTDEVICE_KEY_KP_7, 0x47),
    (fsemu.INPUTDEVICE_KEY_KP_8, 0x48),
    (fsemu.INPUTDEVICE_KEY_KP_9, 0x49),
    (fsemu.INPUTDEVICE_KEY_KP_MINUS, 0x4A),
    (fsemu.INPUTDEVICE_KEY_KP_4, 0x4B),
    (fsemu.INPUTDEVICE_KEY_KP_5, 0x4C),
    (fsemu.INPUTDEVICE_KEY_KP_6, 0x4D),
    (fsemu.INPUTDEVICE_KEY_KP_PLUS, 0x4E),
    (fsemu.INPUTDEVICE_KEY_KP_1, 0x4F),
    (fsemu.INPUTDEVICE_KEY_KP_2, 0x50),
    (fsemu.INPUTDEVICE_KEY_KP_3, 0x51),
    (fsemu.INPUTDEVICE_KEY_KP_0, 0x52),
    (fsemu.INPUTDEVICE_KEY_KP_PERIOD, 0x53),
    (fsemu.INPUTDEVICE_KEY_NONUSBACKSLASH, 0x56),
    (fsemu.INPUTDEVICE_KEY_KP_ENTER, DOSBOX_KEY_EXTENDED + 0x1C),
    (fsemu.INPUTDEVICE_KEY_RCTRL, DOSBOX_KEY_EXTENDED + 0x1D),
    (fsemu.INPUTDEVICE_KEY_KP_DIVIDE, DOSBOX_KEY_EXTENDED + 0x35),
    (fsemu.INPUTDEVICE_KEY_PRINTSCREEN, DOSBOX_KEY_EXTENDED + 0x37),
    (fsemu.INPUTDEVICE_KEY_RALT, DOSBOX_KEY_EXTENDED + 0x38),
    (fsemu.INPUTDEVICE_KEY_PAUSE, DOSBOX_KEY_EXTENDED + 0x45),
    (fsemu.INPUTDEVICE_KEY_HOME, DOSBOX_KEY_EXTENDED + 0x47),
    (fsemu.INPUTDEVICE_KEY_UP, DOSBOX_KEY_EXTENDED + 0x48),
    (fsemu.INPUTDEVICE_KEY_PAGEUP, DOSBOX_KEY_EXTENDED + 0x49),
    (fsemu.INPUTDEVICE_KEY_LEFT, DOSBOX_KEY_EXTENDED + 0x4B),
    (fsemu.INPUTDEVICE_KEY_RIGHT, DOSBOX_KEY_EXTENDED + 0x4D),
    (fsemu.INPUTDEVICE_KEY_END, DOSBOX_KEY_EXTENDED + 0x4F),
    (fsemu.INPUTDEVICE_KEY_DOWN, DOSBOX_KEY_EXTENDED + 0x50),
    (fsemu.INPUTDEVICE_KEY_PAGEDOWN, DOSBOX_KEY_EXTENDED + 0x51),
    (fsemu.INPUTDEVICE_KEY_INSERT, DOSBOX_KEY_EXTENDED + 0x52),
    (fsemu.INPUTDEVICE_KEY_DELETE, DOSBOX_KEY_EXTENDED + 0x53),
)

# DOSBox runs a batch file or a program, with the folder it is in as drive C. Most DOS games are
# played with the keyboard, the cursor keys and right Ctrl and Alt among them, so these keys are the
# PC's, and only a gamepad is its joystick.
DOSBOX = EmulatorPlugin(
    "dosbox",
    "DOSBox",
    "DOS programs",
    (".bat", ".com", ".exe"),
    DOSBOX_ACTION_JOYSTICK,
    DOSBOX_KEYBOARD_MAPPING,
    keyboard_joystick=False,
)

# ------------------------------------------------------------------------------------------------
# Mednafen
# ------------------------------------------------------------------------------------------------

# Mednafen's actions (FSEMU_MEDNAFEN_ACTION_JOYSTICK): the buttons of the consoles' controllers, for
# the plugin's joystick ports 0 (the second controller) and 1 (the first). The buttons are a
# gamepad's, by their places (MEDNAFENFS_JOYSTICK_* in mednafenfs.h: 1 << button), and the plugin
# knows which of the console's buttons each is.
MEDNAFEN_ACTION_JOYSTICK = 0x1B00
MEDNAFEN_PORT_ACTIONS = 32
MEDNAFEN_SOUTH = JOYSTICK_FIRE
MEDNAFEN_EAST = 5
MEDNAFEN_WEST = 6
MEDNAFEN_NORTH = 7
MEDNAFEN_LEFT_SHOULDER = 8
MEDNAFEN_RIGHT_SHOULDER = 9
MEDNAFEN_LEFT_TRIGGER = 10
MEDNAFEN_RIGHT_TRIGGER = 11
MEDNAFEN_SELECT = 12
MEDNAFEN_START = 13
# The second directional pad (the Virtual Boy's, and the WonderSwan's second set of buttons)
MEDNAFEN_UP2 = 14
MEDNAFEN_DOWN2 = 15
MEDNAFEN_LEFT2 = 16
MEDNAFEN_RIGHT2 = 17

MEDNAFEN_GAMEPAD_TRIGGERS: tuple[tuple[int, int], ...] = (
    (fsemu.INPUTDEVICE_BUTTON_DPAD_UP, JOYSTICK_UP),
    (fsemu.INPUTDEVICE_BUTTON_DPAD_DOWN, JOYSTICK_DOWN),
    (fsemu.INPUTDEVICE_BUTTON_DPAD_LEFT, JOYSTICK_LEFT),
    (fsemu.INPUTDEVICE_BUTTON_DPAD_RIGHT, JOYSTICK_RIGHT),
    (fsemu.INPUTDEVICE_LEFTYNEG, JOYSTICK_UP),
    (fsemu.INPUTDEVICE_LEFTYPOS, JOYSTICK_DOWN),
    (fsemu.INPUTDEVICE_LEFTXNEG, JOYSTICK_LEFT),
    (fsemu.INPUTDEVICE_LEFTXPOS, JOYSTICK_RIGHT),
    (fsemu.INPUTDEVICE_BUTTON_SOUTH, MEDNAFEN_SOUTH),
    (fsemu.INPUTDEVICE_BUTTON_EAST, MEDNAFEN_EAST),
    (fsemu.INPUTDEVICE_BUTTON_WEST, MEDNAFEN_WEST),
    (fsemu.INPUTDEVICE_BUTTON_NORTH, MEDNAFEN_NORTH),
    (fsemu.INPUTDEVICE_BUTTON_LEFT_SHOULDER, MEDNAFEN_LEFT_SHOULDER),
    (fsemu.INPUTDEVICE_BUTTON_RIGHT_SHOULDER, MEDNAFEN_RIGHT_SHOULDER),
    (fsemu.INPUTDEVICE_LEFTTRIGGER, MEDNAFEN_LEFT_TRIGGER),
    (fsemu.INPUTDEVICE_RIGHTTRIGGER, MEDNAFEN_RIGHT_TRIGGER),
    (fsemu.INPUTDEVICE_BUTTON_BACK, MEDNAFEN_SELECT),
    (fsemu.INPUTDEVICE_BUTTON_START, MEDNAFEN_START),
    (fsemu.INPUTDEVICE_RIGHTYNEG, MEDNAFEN_UP2),
    (fsemu.INPUTDEVICE_RIGHTYPOS, MEDNAFEN_DOWN2),
    (fsemu.INPUTDEVICE_RIGHTXNEG, MEDNAFEN_LEFT2),
    (fsemu.INPUTDEVICE_RIGHTXPOS, MEDNAFEN_RIGHT2),
)


def _first_controller(*keys: tuple[int, int]) -> tuple[tuple[int, int], ...]:
    first = MEDNAFEN_ACTION_JOYSTICK + MEDNAFEN_PORT_ACTIONS
    return tuple((host_key, first + button) for host_key, button in keys)


# The keyboard is the first controller, also while a gamepad is: the cursor keys, the buttons on Z X
# C and A S D (_mednafen_buttons), the triggers on 1 2, and I J K L for the second directional pad.
# REVIEW: The choice of keys. Z is Y on a German keyboard, and so on: the keys are by their places.
_MEDNAFEN_COMMON_KEYS = (
    (fsemu.INPUTDEVICE_KEY_UP, JOYSTICK_UP),
    (fsemu.INPUTDEVICE_KEY_DOWN, JOYSTICK_DOWN),
    (fsemu.INPUTDEVICE_KEY_LEFT, JOYSTICK_LEFT),
    (fsemu.INPUTDEVICE_KEY_RIGHT, JOYSTICK_RIGHT),
    (fsemu.INPUTDEVICE_KEY_1, MEDNAFEN_LEFT_TRIGGER),
    (fsemu.INPUTDEVICE_KEY_2, MEDNAFEN_RIGHT_TRIGGER),
    (fsemu.INPUTDEVICE_KEY_BACKSPACE, MEDNAFEN_SELECT),
    (fsemu.INPUTDEVICE_KEY_RSHIFT, MEDNAFEN_SELECT),
    (fsemu.INPUTDEVICE_KEY_RETURN, MEDNAFEN_START),
    (fsemu.INPUTDEVICE_KEY_I, MEDNAFEN_UP2),
    (fsemu.INPUTDEVICE_KEY_K, MEDNAFEN_DOWN2),
    (fsemu.INPUTDEVICE_KEY_J, MEDNAFEN_LEFT2),
    (fsemu.INPUTDEVICE_KEY_L, MEDNAFEN_RIGHT2),
)


def _mednafen_buttons(
    *, c: int, x: int, z: int, d: int, s: int, a: int
) -> tuple[tuple[int, int], ...]:
    """The keyboard mapping with these buttons on the six keys, C the main one."""
    return _first_controller(
        *_MEDNAFEN_COMMON_KEYS,
        (fsemu.INPUTDEVICE_KEY_C, c),
        (fsemu.INPUTDEVICE_KEY_X, x),
        (fsemu.INPUTDEVICE_KEY_Z, z),
        (fsemu.INPUTDEVICE_KEY_D, d),
        (fsemu.INPUTDEVICE_KEY_S, s),
        (fsemu.INPUTDEVICE_KEY_A, a),
    )


# The layouts are FS-UAE Launcher's (its default_keyboard.conf); the consoles it does not have
# follow the ones with the same buttons. Which of a console's buttons each place on the gamepad is:
# ButtonMap in the plugin's mednafenfs.cpp.

# Four buttons and two shoulder buttons: the SNES's B A Y X, L and R, and the PlayStation's cross,
# circle, square and triangle, L1 and R1, on C D X S, A and Z.
MEDNAFEN_KEYBOARD_MAPPING = _mednafen_buttons(
    c=MEDNAFEN_SOUTH,
    d=MEDNAFEN_EAST,
    x=MEDNAFEN_WEST,
    s=MEDNAFEN_NORTH,
    a=MEDNAFEN_LEFT_SHOULDER,
    z=MEDNAFEN_RIGHT_SHOULDER,
)
# Two buttons with the main one to the right: A (the Game Gear's 2) on C and B (1) on X. The
# shoulder buttons (the Lynx's option buttons) are on A and Z; the console has none of the others.
_MEDNAFEN_MAIN_RIGHT = _mednafen_buttons(
    c=MEDNAFEN_EAST,
    x=MEDNAFEN_SOUTH,
    d=MEDNAFEN_WEST,
    s=MEDNAFEN_NORTH,
    a=MEDNAFEN_LEFT_SHOULDER,
    z=MEDNAFEN_RIGHT_SHOULDER,
)
# Two buttons with the main one to the left: 1 (the Neo Geo Pocket's A) on C and 2 (B) on X.
_MEDNAFEN_MAIN_LEFT = _mednafen_buttons(
    c=MEDNAFEN_SOUTH,
    x=MEDNAFEN_EAST,
    d=MEDNAFEN_WEST,
    s=MEDNAFEN_NORTH,
    a=MEDNAFEN_LEFT_SHOULDER,
    z=MEDNAFEN_RIGHT_SHOULDER,
)
# Sega's two rows of three: A B C on C X Z, and X Y Z on D S A.
_MEDNAFEN_SEGA_SIX = _mednafen_buttons(
    c=MEDNAFEN_WEST,
    x=MEDNAFEN_SOUTH,
    z=MEDNAFEN_EAST,
    d=MEDNAFEN_LEFT_SHOULDER,
    s=MEDNAFEN_NORTH,
    a=MEDNAFEN_RIGHT_SHOULDER,
)
# NEC's: I II III on C X Z, and IV V VI on D S A.
_MEDNAFEN_NEC_SIX = _mednafen_buttons(
    c=MEDNAFEN_EAST,
    x=MEDNAFEN_SOUTH,
    z=MEDNAFEN_WEST,
    d=MEDNAFEN_NORTH,
    s=MEDNAFEN_LEFT_SHOULDER,
    a=MEDNAFEN_RIGHT_SHOULDER,
)

MEDNAFEN_CONSOLE_KEYBOARD_MAPPINGS = {
    Console.NES: _MEDNAFEN_MAIN_RIGHT,
    Console.SNES: MEDNAFEN_KEYBOARD_MAPPING,
    Console.GAME_BOY: _MEDNAFEN_MAIN_RIGHT,
    Console.GAME_BOY_ADVANCE: _MEDNAFEN_MAIN_RIGHT,
    Console.VIRTUAL_BOY: _MEDNAFEN_MAIN_RIGHT,
    Console.MEGA_DRIVE: _MEDNAFEN_SEGA_SIX,
    Console.MASTER_SYSTEM: _MEDNAFEN_MAIN_LEFT,
    Console.GAME_GEAR: _MEDNAFEN_MAIN_RIGHT,
    Console.SATURN: _MEDNAFEN_SEGA_SIX,
    Console.PC_ENGINE: _MEDNAFEN_NEC_SIX,
    Console.PC_FX: _MEDNAFEN_NEC_SIX,
    Console.NEO_GEO_POCKET: _MEDNAFEN_MAIN_LEFT,
    Console.WONDERSWAN: _MEDNAFEN_MAIN_RIGHT,
    Console.LYNX: _MEDNAFEN_MAIN_RIGHT,
    Console.PLAYSTATION: MEDNAFEN_KEYBOARD_MAPPING,
}


# Mednafen runs the games of many consoles: cartridges, and discs (fsemu.mednafenfiles). The shared
# extensions are last, for lists of what can be opened: emulator_plugin_for_file tells which of
# those files are the consoles'.
MEDNAFEN = EmulatorPlugin(
    "mednafen",
    "Mednafen",
    "Console games",
    CONSOLE_EXTENSIONS + CD_IMAGE_EXTENSIONS + SHARED_EXTENSIONS,
    MEDNAFEN_ACTION_JOYSTICK,
    MEDNAFEN_KEYBOARD_MAPPING,
    keyboard_joystick=False,
    joystick_port_actions=MEDNAFEN_PORT_ACTIONS,
    gamepad_triggers=MEDNAFEN_GAMEPAD_TRIGGERS,
)

# ------------------------------------------------------------------------------------------------
# MAME
# ------------------------------------------------------------------------------------------------

# MAME's actions (FSEMU_MAME_ACTION_JOYSTICK): the players' controls on an arcade machine, for the
# plugin's joystick ports 0 (player 2) and 1 (player 1): MAMEFS_JOYSTICK_* in mamefs.h is
# 1 << control. Button 1 is JOYSTICK_FIRE, and the other buttons follow.
MAME_ACTION_JOYSTICK = 0x1C00
MAME_PORT_ACTIONS = 32
MAME_BUTTON1 = JOYSTICK_FIRE
MAME_BUTTON2 = 5
MAME_BUTTON3 = 6
MAME_BUTTON4 = 7
MAME_BUTTON5 = 8
MAME_BUTTON6 = 9
MAME_BUTTON7 = 10
MAME_BUTTON8 = 11
MAME_COIN = 12
MAME_START = 13
# The second joystick, of the games with two
MAME_UP2 = 14
MAME_DOWN2 = 15
MAME_LEFT2 = 16
MAME_RIGHT2 = 17
# Inside the cabinet: the button for a free credit, and the switch for the machine's test mode
MAME_SERVICE = 18
MAME_TEST = 19

# The buttons, and the keys below, are as FS-UAE Launcher has them for arcade games
# (universal_gamepad.conf and default_keyboard.conf).
MAME_GAMEPAD_TRIGGERS: tuple[tuple[int, int], ...] = (
    (fsemu.INPUTDEVICE_BUTTON_DPAD_UP, JOYSTICK_UP),
    (fsemu.INPUTDEVICE_BUTTON_DPAD_DOWN, JOYSTICK_DOWN),
    (fsemu.INPUTDEVICE_BUTTON_DPAD_LEFT, JOYSTICK_LEFT),
    (fsemu.INPUTDEVICE_BUTTON_DPAD_RIGHT, JOYSTICK_RIGHT),
    (fsemu.INPUTDEVICE_LEFTYNEG, JOYSTICK_UP),
    (fsemu.INPUTDEVICE_LEFTYPOS, JOYSTICK_DOWN),
    (fsemu.INPUTDEVICE_LEFTXNEG, JOYSTICK_LEFT),
    (fsemu.INPUTDEVICE_LEFTXPOS, JOYSTICK_RIGHT),
    (fsemu.INPUTDEVICE_BUTTON_SOUTH, MAME_BUTTON1),
    (fsemu.INPUTDEVICE_BUTTON_WEST, MAME_BUTTON2),
    (fsemu.INPUTDEVICE_BUTTON_EAST, MAME_BUTTON3),
    (fsemu.INPUTDEVICE_BUTTON_NORTH, MAME_BUTTON4),
    (fsemu.INPUTDEVICE_BUTTON_LEFT_SHOULDER, MAME_BUTTON5),
    (fsemu.INPUTDEVICE_BUTTON_RIGHT_SHOULDER, MAME_BUTTON6),
    (fsemu.INPUTDEVICE_LEFTTRIGGER, MAME_BUTTON7),
    (fsemu.INPUTDEVICE_RIGHTTRIGGER, MAME_BUTTON8),
    (fsemu.INPUTDEVICE_BUTTON_BACK, MAME_COIN),
    (fsemu.INPUTDEVICE_BUTTON_START, MAME_START),
    (fsemu.INPUTDEVICE_RIGHTYNEG, MAME_UP2),
    (fsemu.INPUTDEVICE_RIGHTYPOS, MAME_DOWN2),
    (fsemu.INPUTDEVICE_RIGHTXNEG, MAME_LEFT2),
    (fsemu.INPUTDEVICE_RIGHTXPOS, MAME_RIGHT2),
)


def _mame_keys(player: int, *keys: tuple[int, int]) -> tuple[tuple[int, int], ...]:
    first = MAME_ACTION_JOYSTICK + (2 - player) * MAME_PORT_ACTIONS
    return tuple((host_key, first + control) for host_key, control in keys)


# The keyboard is player 1's controls, also while a gamepad is: the cursor keys, buttons 1 to 6 on
# C X Z D S A, 7 and 8 on left Shift and Ctrl, Space for a coin, Return for start, and I J K L for
# the second joystick. The coin slots and start buttons of both players are also where MAME has
# them, so that one at the keyboard can start a game for two: 5 and 6, and 1 and 2; and so are the
# service button, on 9, and the test switch, on F2.
MAME_KEYBOARD_MAPPING = _mame_keys(
    1,
    (fsemu.INPUTDEVICE_KEY_UP, JOYSTICK_UP),
    (fsemu.INPUTDEVICE_KEY_DOWN, JOYSTICK_DOWN),
    (fsemu.INPUTDEVICE_KEY_LEFT, JOYSTICK_LEFT),
    (fsemu.INPUTDEVICE_KEY_RIGHT, JOYSTICK_RIGHT),
    (fsemu.INPUTDEVICE_KEY_C, MAME_BUTTON1),
    (fsemu.INPUTDEVICE_KEY_X, MAME_BUTTON2),
    (fsemu.INPUTDEVICE_KEY_Z, MAME_BUTTON3),
    (fsemu.INPUTDEVICE_KEY_D, MAME_BUTTON4),
    (fsemu.INPUTDEVICE_KEY_S, MAME_BUTTON5),
    (fsemu.INPUTDEVICE_KEY_A, MAME_BUTTON6),
    (fsemu.INPUTDEVICE_KEY_LSHIFT, MAME_BUTTON7),
    (fsemu.INPUTDEVICE_KEY_LCTRL, MAME_BUTTON8),
    (fsemu.INPUTDEVICE_KEY_SPACE, MAME_COIN),
    (fsemu.INPUTDEVICE_KEY_5, MAME_COIN),
    (fsemu.INPUTDEVICE_KEY_RETURN, MAME_START),
    (fsemu.INPUTDEVICE_KEY_1, MAME_START),
    (fsemu.INPUTDEVICE_KEY_I, MAME_UP2),
    (fsemu.INPUTDEVICE_KEY_K, MAME_DOWN2),
    (fsemu.INPUTDEVICE_KEY_J, MAME_LEFT2),
    (fsemu.INPUTDEVICE_KEY_L, MAME_RIGHT2),
    (fsemu.INPUTDEVICE_KEY_9, MAME_SERVICE),
    (fsemu.INPUTDEVICE_KEY_F2, MAME_TEST),
) + _mame_keys(
    2,
    (fsemu.INPUTDEVICE_KEY_6, MAME_COIN),
    (fsemu.INPUTDEVICE_KEY_2, MAME_START),
)

# MAME runs romsets, which are known by their names (fsemu.mameromsets).
MAME = EmulatorPlugin(
    "mame",
    "MAME",
    "Arcade games",
    ROMSET_EXTENSIONS,
    MAME_ACTION_JOYSTICK,
    MAME_KEYBOARD_MAPPING,
    keyboard_joystick=False,
    joystick_port_actions=MAME_PORT_ACTIONS,
    gamepad_triggers=MAME_GAMEPAD_TRIGGERS,
)

EMULATOR_PLUGINS = (VICE, HATARI, FUSE, CAPRICE32, DOSBOX, MEDNAFEN, MAME)


def _read_start(path: str, size: int) -> bytes:
    """The file's first bytes (fewer if it is shorter), or none if it cannot be read."""
    try:
        with open(path, "rb") as f:
            return f.read(size)
    except OSError:
        return b""


def _is_c64_tape(path: str) -> bool:
    """Whether a .tap file is a C64 (or C16) tape, which starts with C64-TAPE-RAW (C16-TAPE-RAW),
    rather than a ZX Spectrum tape. A file that cannot be read is not."""
    return _read_start(path, 12) in (b"C64-TAPE-RAW", b"C16-TAPE-RAW")


def _is_spectrum_disk(path: str) -> bool:
    """Whether a .dsk file is a ZX Spectrum +3 disk rather than an Amstrad CPC disk. Both are the
    same format (CPCEMU's, or its extended form): a +3 disk's sectors are numbered from 1, a CPC
    disk's from 0x41 (the system format) or 0xc1 (the data format), as the first sector of the first
    track's information (at 0x100) has it. A file that cannot be read, or has no first track, is
    the CPC's."""
    data = _read_start(path, 0x100 + 0x18 + 8)
    if len(data) < 0x100 + 0x18 + 8 or data[0x100 : 0x100 + 10] != b"Track-Info":
        return False
    return 1 <= data[0x100 + 0x18 + 2] <= 9


def _is_cpc_snapshot(path: str) -> bool:
    """Whether a .sna file is an Amstrad CPC snapshot, which starts with MV - SNA, rather than a ZX
    Spectrum one. A file that cannot be read is not."""
    return _read_start(path, 8) == b"MV - SNA"


def emulator_plugin_for_file(path: str) -> EmulatorPlugin | None:
    """The emulator plugin that runs the file, by its extension, or None. A .tap file is VICE's or
    Fuse's, and a .dsk or .sna file Fuse's or Caprice32's, by its contents. So are the files with
    the extensions Mednafen shares (fsemu.mednafenfiles): an .exe or .st file that is a console's is
    Mednafen's, and not DOSBox's or Hatari's, and a CD image, .bin, .md or .zip file that is not a
    console's is no plugin's (an Amiga disc, for example). A .zip or .7z file with the name of one
    of MAME's romsets is MAME's, unless it has a console's game and nothing else."""
    lower_path = path.lower()
    if is_romset(path) and not (is_console_file(path) and is_single_game(path)):
        return MAME
    if lower_path.endswith(MEDNAFEN.file_extensions) and is_console_file(path):
        return MEDNAFEN
    if lower_path.endswith(".tap"):
        return VICE if _is_c64_tape(path) else FUSE
    if lower_path.endswith(".dsk"):
        return FUSE if _is_spectrum_disk(path) else CAPRICE32
    if lower_path.endswith(".sna"):
        return CAPRICE32 if _is_cpc_snapshot(path) else FUSE
    for plugin in EMULATOR_PLUGINS:
        if plugin not in (MEDNAFEN, MAME) and lower_path.endswith(plugin.file_extensions):
            return plugin
    return None
