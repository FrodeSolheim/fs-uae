#include "fs/uae/bridge.h"

#include <SDL3/SDL.h>
#include <stdlib.h>
#include <uae/uae.h>

#include "fs/emu/audio.h"
#include "fs/uae/events.h"
#include "fs/uae/init.h"
#include "libuae.h"

static void fsuae_bridge_gui_message(const char *message)
{
    SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "GUI message: %s", message);
}

static void fsuae_bridge_write_log(const char *message)
{
    SDL_Log("[UAE] %s", message);
}

void fsuae_bridge_configure_libuae(void)
{
    // Register libuae callbacks
    libuae_cb_free = free;
    libuae_cb_gui_message = fsuae_bridge_gui_message;
    libuae_cb_write_log = fsuae_bridge_write_log;

    amiga_init();

    // The core finds ROMs by name here (MT-32, flash and board ROMs); Kickstarts reach it from the
    // Kickstart scan (add_rom) of the ROM search list and Amiga Forever's ROM folder.
    const char *roms_dir = fsuae_init_get_known_dir(FSUAE_DIRECTORIES_ROMS_DIR);
    amiga_set_rom_dir(roms_dir != NULL ? roms_dir : "");

    // libuae_set_plugin_dir();

    amiga_set_audio_buffer_size(128);
    amiga_set_audio_frequency(fsemu_audio_frequency());
    // amiga_set_audio_callback(audio_callback_function);
    // amiga_set_cd_audio_callback(audio_callback_function);

    // amiga_set_video_format(AMIGA_VIDEO_FORMAT_RGBA);

    // FIXME: Check if this is the most efficient format?
    amiga_set_video_format(AMIGA_VIDEO_FORMAT_BGRA);

    amiga_set_event_function(fsuae_events_on_line);
}
