#include "fs/emu/plugins/dosbox.h"

#include <stddef.h>

#include "fs/emu/plugins/dosboxfs.h"

const fsemu_emulatorplugin_t fsemu_dosbox_plugin = {
    "DOSBox",
    "dosbox",
    "dosboxfs_run",
    "dosboxfs_set_joystick",
    "dosboxfs_set_key",
    "dosboxfs_reset",
    DOSBOXFS_VERSION,
    // The plugin's joystick ports are the module's: 0 is the PC's joystick B, 1 its joystick A,
    // the one most games read.
    0,
    FSEMU_DOSBOX_ACTION_JOYSTICK,
    FSEMU_DOSBOX_ACTION_KEY,
    DOSBOXFS_KEY_COUNT,
    "dosbox",
    "--sound-freq",
    // The video modes differ in their pixels' shape, so the module tells it.
    NULL,
    "dosboxfs_picture_format",
    DOSBOXFS_RESTART,
};
