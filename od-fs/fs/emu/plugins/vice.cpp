#include "fs/emu/plugins/vice.h"

#include <stddef.h>

#include "fs/emu/plugins/vicefs.h"

// A PAL C64's pixel aspect ratio (a pixel's width divided by its height): its 7.88 MHz pixel clock
// against the 7.375 MHz of square pixels on a PAL screen. An NTSC C64's is 0.75 (8.18 MHz against
// 6.136 MHz).
#define FSEMU_VICE_PAL_PIXEL_ASPECT_RATIO (7.375 / 7.882)
#define FSEMU_VICE_NTSC_PIXEL_ASPECT_RATIO (6.136 / 8.182)

static void fsemu_vice_picture_format(double frame_rate, double *pixel_aspect_ratio,
                                      int *rows_per_line)
{
    // REVIEW: PAL or NTSC told apart by the frame rate (50.12 or 59.83 Hz).
    *pixel_aspect_ratio =
        frame_rate < 55.0 ? FSEMU_VICE_PAL_PIXEL_ASPECT_RATIO : FSEMU_VICE_NTSC_PIXEL_ASPECT_RATIO;
    // VICE draws each pixel once (FSEMU has no double size).
    *rows_per_line = 1;
}

const fsemu_emulatorplugin_t fsemu_vice_plugin = {
    "VICE",
    "vice-x64sc",
    "vicefs_run",
    "vicefs_set_joystick",
    "vicefs_set_key",
    "vicefs_reset",
    VICEFS_VERSION,
    // Control port 1 is the plugin's joystick port 0.
    1,
    FSEMU_VICE_ACTION_JOYSTICK,
    FSEMU_VICE_ACTION_KEY,
    // The keys of the matrix, with and without VICEFS_KEY_SHIFTED, and VICEFS_KEY_RESTORE.
    VICEFS_KEY_SHIFTED + 64,
    "x64sc",
    "-soundrate",
    fsemu_vice_picture_format,
};
