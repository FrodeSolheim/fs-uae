#include "fs/emu/plugins/mame.h"

#include <stddef.h>

#include "fs/emu/plugins/mamefs.h"

const fsemu_emulatorplugin_t fsemu_mame_plugin = {
    "MAME",
    "mame",
    "mamefs_run",
    "mamefs_set_joystick",
    // The machines have no keyboard.
    NULL,
    "mamefs_reset",
    MAMEFS_VERSION,
    // The plugin's joystick ports are the module's: 0 is player 2's controls, 1 player 1's.
    0,
    FSEMU_MAME_ACTION_JOYSTICK,
    0,
    0,
    "mame",
    "--sound-freq",
    // The machines differ, so the module tells it.
    NULL,
    "mamefs_picture_format",
    0,
    FSEMU_MAME_PORT_ACTIONS,
    "--roms-dir",
    // Many of the machines' screens stand on their side (3:4).
    true,
    "mamefs_error",
};
