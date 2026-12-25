#include "fs/emu/plugins/hatari.h"

#include "fs/emu/plugins/hatarifs.h"

// An ST's pixel aspect ratio (a pixel's width divided by its height) in low resolution, and in
// medium resolution with each line drawn twice (as Hatari draws both): its 8.02 MHz pixel clock
// (8.01 MHz for an NTSC ST) against the 7.375 MHz of square pixels on a PAL screen (6.136 MHz on an
// NTSC screen). Monochrome high resolution's pixels are about square on the SM124.
#define FSEMU_HATARI_PAL_PIXEL_ASPECT_RATIO (7.375 / 8.0212)
#define FSEMU_HATARI_NTSC_PIXEL_ASPECT_RATIO (6.136 / 8.0106)
#define FSEMU_HATARI_MONO_PIXEL_ASPECT_RATIO 1.0

static void fsemu_hatari_picture_format(double frame_rate, double *pixel_aspect_ratio,
                                        int *rows_per_line)
{
    // REVIEW: PAL, NTSC or monochrome told apart by the frame rate (50.05, 60.04 or 71.4 Hz). Only
    // the ST's resolutions are handled, not the TT's or the Falcon's.
    if (frame_rate < 55.0) {
        *pixel_aspect_ratio = FSEMU_HATARI_PAL_PIXEL_ASPECT_RATIO;
        *rows_per_line = 2;
    } else if (frame_rate < 65.0) {
        *pixel_aspect_ratio = FSEMU_HATARI_NTSC_PIXEL_ASPECT_RATIO;
        *rows_per_line = 2;
    } else {
        *pixel_aspect_ratio = FSEMU_HATARI_MONO_PIXEL_ASPECT_RATIO;
        *rows_per_line = 1;
    }
}

const fsemu_emulatorplugin_t fsemu_hatari_plugin = {
    "Hatari",
    "hatari",
    "hatarifs_run",
    "hatarifs_set_joystick",
    "hatarifs_set_key",
    "hatarifs_reset",
    HATARIFS_VERSION,
    // The ST's joystick port 0 is the plugin's joystick port 0.
    0,
    FSEMU_HATARI_ACTION_JOYSTICK,
    FSEMU_HATARI_ACTION_KEY,
    // The scancodes.
    0x80,
    "hatari",
    "--sound",
    fsemu_hatari_picture_format,
};
