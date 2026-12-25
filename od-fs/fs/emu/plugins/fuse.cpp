#include "fs/emu/plugins/fuse.h"

#include "fs/emu/plugins/fusefs.h"

// A Spectrum's pixel aspect ratio (a pixel's width divided by its height): its 7 MHz pixel clock
// against the 7.375 MHz of square pixels on a PAL screen. The Timex Sinclair 2068's is 6.136 MHz
// (square pixels on an NTSC screen) against 7.056 MHz.
#define FSEMU_FUSE_PAL_PIXEL_ASPECT_RATIO (7.375 / 7.0)
#define FSEMU_FUSE_NTSC_PIXEL_ASPECT_RATIO (6.136 / 7.056)

static void fsemu_fuse_picture_format(double frame_rate, double *pixel_aspect_ratio,
                                      int *rows_per_line)
{
    // REVIEW: PAL or NTSC told apart by the frame rate (about 50 or 59.94 Hz). The 128K
    // Spectrum's pixel clock is 7.09 MHz, not 7 MHz: its pixels are about 1% narrower.
    *pixel_aspect_ratio =
        frame_rate < 55.0 ? FSEMU_FUSE_PAL_PIXEL_ASPECT_RATIO : FSEMU_FUSE_NTSC_PIXEL_ASPECT_RATIO;
    // FSEMU draws each pixel twice in both directions (the Timex machines' high resolution
    // once in width).
    *rows_per_line = 2;
}

const fsemu_emulatorplugin_t fsemu_fuse_plugin = {
    "Fuse",
    "fuse",
    "fusefs_run",
    "fusefs_set_joystick",
    "fusefs_set_key",
    "fusefs_reset",
    FUSEFS_VERSION,
    // The plugin's joystick ports are the module's: 0 is a Sinclair joystick, 1 the Kempston
    // joystick, the one most games read.
    0,
    FSEMU_FUSE_ACTION_JOYSTICK,
    FSEMU_FUSE_ACTION_KEY,
    FUSEFS_KEY_COUNT,
    "fuse",
    "--sound-freq",
    fsemu_fuse_picture_format,
};
