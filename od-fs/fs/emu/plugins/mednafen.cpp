#include "fs/emu/plugins/mednafen.h"

#include <stddef.h>

#include "fs/emu/plugins/mednafenfs.h"

const fsemu_emulatorplugin_t fsemu_mednafen_plugin = {
    "Mednafen",
    "mednafen",
    "mednafenfs_run",
    "mednafenfs_set_joystick",
    // The consoles have no keyboard.
    NULL,
    "mednafenfs_reset",
    MEDNAFENFS_VERSION,
    // The plugin's joystick ports are the module's: 0 is the console's second controller, 1 its
    // first.
    0,
    FSEMU_MEDNAFEN_ACTION_JOYSTICK,
    0,
    0,
    "mednafen",
    "--sound-freq",
    // The consoles differ, so the module tells it.
    NULL,
    "mednafenfs_picture_format",
    0,
    FSEMU_MEDNAFEN_PORT_ACTIONS,
    "--firmware-dir",
};
