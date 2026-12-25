#include "fs/emu/plugins/caprice32.h"

#include "fs/emu/plugins/cap32fs.h"

// The CPC's pixel aspect ratio (a pixel's width divided by its height) in FSEMU's picture: its
// pixels are 16 MHz wide (a mode 1 pixel, 8 MHz, is two), against the 14.75 MHz of square pixels
// on a PAL screen with two rows per line. REVIEW: the CPC's own monitor may differ.
#define FSEMU_CAPRICE32_PIXEL_ASPECT_RATIO (14.75 / 16.0)

static void fsemu_caprice32_picture_format(double frame_rate, double *pixel_aspect_ratio,
                                           int *rows_per_line)
{
    (void)frame_rate;
    *pixel_aspect_ratio = FSEMU_CAPRICE32_PIXEL_ASPECT_RATIO;
    // FSEMU draws each line twice.
    *rows_per_line = 2;
}

const fsemu_emulatorplugin_t fsemu_caprice32_plugin = {
    "Caprice32",
    "caprice32",
    "cap32fs_run",
    "cap32fs_set_joystick",
    "cap32fs_set_key",
    "cap32fs_reset",
    CAP32FS_VERSION,
    // The plugin's joystick ports are the module's: 0 is the CPC's joystick 1, 1 its joystick 0,
    // the one most games read.
    0,
    FSEMU_CAPRICE32_ACTION_JOYSTICK,
    FSEMU_CAPRICE32_ACTION_KEY,
    CAP32FS_KEY_COUNT,
    "caprice32",
    "--sound-freq",
    fsemu_caprice32_picture_format,
};
