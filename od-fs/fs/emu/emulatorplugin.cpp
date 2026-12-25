#include "fs/emu/emulatorplugin.h"

#include <SDL3/SDL.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>

#include <string>
#include <vector>

#ifndef _WIN32
#include <dlfcn.h>
#endif

#include "fs/emu/audio.h"
#include "fs/emu/audiobuffer.h"
#include "fs/emu/frame.h"
#include "fs/emu/input.h"
#include "fs/emu/quit.h"
#include "fs/emu/video.h"
#include "fs/emu/plugins/cap32fs.h"
#include "fs/emu/plugins/caprice32.h"
#include "fs/emu/plugins/dosbox.h"
#include "fs/emu/plugins/dosboxfs.h"
#include "fs/emu/plugins/fuse.h"
#include "fs/emu/plugins/fusefs.h"
#include "fs/emu/plugins/hatari.h"
#include "fs/emu/plugins/hatarifs.h"
#include "fs/emu/plugins/mame.h"
#include "fs/emu/plugins/mamefs.h"
#include "fs/emu/plugins/mednafen.h"
#include "fs/emu/plugins/mednafenfs.h"
#include "fs/emu/plugins/vice.h"
#include "fs/emu/plugins/vicefs.h"
#include "fs/path.h"

// The host struct of the plugins' interfaces, which have the same layout (checked below), with the
// same joystick bits.
typedef struct fsemu_emulatorplugin_host {
    int version;
    void *user;
    const char *data_dir;
    void (*video_frame)(void *user, const uint32_t *pixels, int width, int height, int pitch);
    bool (*audio_open)(void *user, int frequency, int channels, int buffer_frames);
    void (*audio_write)(void *user, const int16_t *samples, int frames);
    void (*audio_close)(void *user);
    bool (*end_frame)(void *user, double frame_rate, bool warp);
} fsemu_emulatorplugin_host_t;

#define FSEMU_EMULATORPLUGIN_HOST_SAME_LAYOUT(type)                                                \
    static_assert(sizeof(type) == sizeof(fsemu_emulatorplugin_host_t));                            \
    static_assert(offsetof(type, version) == offsetof(fsemu_emulatorplugin_host_t, version));      \
    static_assert(offsetof(type, user) == offsetof(fsemu_emulatorplugin_host_t, user));            \
    static_assert(offsetof(type, data_dir) == offsetof(fsemu_emulatorplugin_host_t, data_dir));    \
    static_assert(offsetof(type, video_frame) ==                                                   \
                  offsetof(fsemu_emulatorplugin_host_t, video_frame));                             \
    static_assert(offsetof(type, audio_open) ==                                                    \
                  offsetof(fsemu_emulatorplugin_host_t, audio_open));                              \
    static_assert(offsetof(type, audio_write) ==                                                   \
                  offsetof(fsemu_emulatorplugin_host_t, audio_write));                             \
    static_assert(offsetof(type, audio_close) ==                                                   \
                  offsetof(fsemu_emulatorplugin_host_t, audio_close));                             \
    static_assert(offsetof(type, end_frame) == offsetof(fsemu_emulatorplugin_host_t, end_frame))
FSEMU_EMULATORPLUGIN_HOST_SAME_LAYOUT(vicefs_host_t);
FSEMU_EMULATORPLUGIN_HOST_SAME_LAYOUT(hatarifs_host_t);
FSEMU_EMULATORPLUGIN_HOST_SAME_LAYOUT(fusefs_host_t);
FSEMU_EMULATORPLUGIN_HOST_SAME_LAYOUT(cap32fs_host_t);
FSEMU_EMULATORPLUGIN_HOST_SAME_LAYOUT(dosboxfs_host_t);
FSEMU_EMULATORPLUGIN_HOST_SAME_LAYOUT(mednafenfs_host_t);
FSEMU_EMULATORPLUGIN_HOST_SAME_LAYOUT(mamefs_host_t);

// The joystick bits: (1 << direction) for the directions of the joystick actions, the same in all
// the interfaces.
static_assert(VICEFS_JOYSTICK_UP == 1 << FSEMU_EMULATORPLUGIN_JOYSTICK_UP);
static_assert(VICEFS_JOYSTICK_DOWN == 1 << FSEMU_EMULATORPLUGIN_JOYSTICK_DOWN);
static_assert(VICEFS_JOYSTICK_LEFT == 1 << FSEMU_EMULATORPLUGIN_JOYSTICK_LEFT);
static_assert(VICEFS_JOYSTICK_RIGHT == 1 << FSEMU_EMULATORPLUGIN_JOYSTICK_RIGHT);
static_assert(VICEFS_JOYSTICK_FIRE == 1 << FSEMU_EMULATORPLUGIN_JOYSTICK_FIRE);
static_assert(VICEFS_JOYSTICK_UP == HATARIFS_JOYSTICK_UP);
static_assert(VICEFS_JOYSTICK_DOWN == HATARIFS_JOYSTICK_DOWN);
static_assert(VICEFS_JOYSTICK_LEFT == HATARIFS_JOYSTICK_LEFT);
static_assert(VICEFS_JOYSTICK_RIGHT == HATARIFS_JOYSTICK_RIGHT);
static_assert(VICEFS_JOYSTICK_FIRE == HATARIFS_JOYSTICK_FIRE);
static_assert(VICEFS_JOYSTICK_UP == FUSEFS_JOYSTICK_UP);
static_assert(VICEFS_JOYSTICK_DOWN == FUSEFS_JOYSTICK_DOWN);
static_assert(VICEFS_JOYSTICK_LEFT == FUSEFS_JOYSTICK_LEFT);
static_assert(VICEFS_JOYSTICK_RIGHT == FUSEFS_JOYSTICK_RIGHT);
static_assert(VICEFS_JOYSTICK_FIRE == FUSEFS_JOYSTICK_FIRE);
static_assert(VICEFS_JOYSTICK_UP == CAP32FS_JOYSTICK_UP);
static_assert(VICEFS_JOYSTICK_DOWN == CAP32FS_JOYSTICK_DOWN);
static_assert(VICEFS_JOYSTICK_LEFT == CAP32FS_JOYSTICK_LEFT);
static_assert(VICEFS_JOYSTICK_RIGHT == CAP32FS_JOYSTICK_RIGHT);
static_assert(VICEFS_JOYSTICK_FIRE == CAP32FS_JOYSTICK_FIRE);
static_assert(VICEFS_JOYSTICK_UP == DOSBOXFS_JOYSTICK_UP);
static_assert(VICEFS_JOYSTICK_DOWN == DOSBOXFS_JOYSTICK_DOWN);
static_assert(VICEFS_JOYSTICK_LEFT == DOSBOXFS_JOYSTICK_LEFT);
static_assert(VICEFS_JOYSTICK_RIGHT == DOSBOXFS_JOYSTICK_RIGHT);
static_assert(VICEFS_JOYSTICK_FIRE == DOSBOXFS_JOYSTICK_FIRE);
static_assert(VICEFS_JOYSTICK_UP == MEDNAFENFS_JOYSTICK_UP);
static_assert(VICEFS_JOYSTICK_DOWN == MEDNAFENFS_JOYSTICK_DOWN);
static_assert(VICEFS_JOYSTICK_LEFT == MEDNAFENFS_JOYSTICK_LEFT);
static_assert(VICEFS_JOYSTICK_RIGHT == MEDNAFENFS_JOYSTICK_RIGHT);
static_assert(VICEFS_JOYSTICK_FIRE == MEDNAFENFS_JOYSTICK_FIRE);
static_assert(VICEFS_JOYSTICK_UP == MAMEFS_JOYSTICK_UP);
static_assert(VICEFS_JOYSTICK_DOWN == MAMEFS_JOYSTICK_DOWN);
static_assert(VICEFS_JOYSTICK_LEFT == MAMEFS_JOYSTICK_LEFT);
static_assert(VICEFS_JOYSTICK_RIGHT == MAMEFS_JOYSTICK_RIGHT);
static_assert(VICEFS_JOYSTICK_FIRE == MAMEFS_JOYSTICK_FIRE);

// The display aspect ratio the plugins' pictures are stretched to, borders included, whatever their
// pixels' shape is (the picture format's pixel aspect ratio is then not used), but for a plugin
// with own_picture_shape; 0 to show the pixels in their own shape.
// REVIEW: For now, the handhelds' pictures too, whose screens are not 4:3.
static constexpr double FSEMU_EMULATORPLUGIN_DISPLAY_ASPECT_RATIO = 4.0 / 3.0;

typedef int (*fsemu_emulatorplugin_run_function_t)(const fsemu_emulatorplugin_host_t *host,
                                                   int argc, char **argv);
typedef void (*fsemu_emulatorplugin_set_joystick_function_t)(int port, unsigned int state);
typedef void (*fsemu_emulatorplugin_set_key_function_t)(int key, bool pressed);
typedef void (*fsemu_emulatorplugin_reset_function_t)(void);
typedef void (*fsemu_emulatorplugin_picture_format_function_t)(double *pixel_aspect_ratio,
                                                               int *rows_per_line);
typedef const char *(*fsemu_emulatorplugin_error_function_t)(void);

static const fsemu_emulatorplugin_t *const fsemu_emulatorplugins[] = {
    &fsemu_vice_plugin,   &fsemu_hatari_plugin,   &fsemu_fuse_plugin, &fsemu_caprice32_plugin,
    &fsemu_dosbox_plugin, &fsemu_mednafen_plugin, &fsemu_mame_plugin,
};

// The run a stop or a reset is requested for (its run id), or 0 for none: written on any thread,
// read and cleared on the emulation thread.
static SDL_AtomicInt fsemu_emulatorplugin_stop_request;
static SDL_AtomicInt fsemu_emulatorplugin_reset_request;

// The run's state, on the emulation thread; reset at the start of each run, and, but for the frame
// and its picture, when the emulator is restarted (the module loaded anew).
static struct {
    // The plugin that runs, and the run's id; NULL and 0 when none runs.
    const fsemu_emulatorplugin_t *plugin;
    int run_id;
    fsemu_emulatorplugin_set_joystick_function_t set_joystick;
    // NULL when the emulator has no keyboard, or the module has no reset.
    fsemu_emulatorplugin_set_key_function_t set_key;
    fsemu_emulatorplugin_reset_function_t reset;
    // NULL when the plugin's own picture_format is used.
    fsemu_emulatorplugin_picture_format_function_t picture_format;
    // Whether an emulated frame has started (fsemu_frame_start): the frames the emulator ends
    // before the first have no frame number to post their pictures with, and there is no frame to
    // end.
    bool frame_started;
    // Whether the emulator has ended a frame since it was started, or restarted.
    bool frame_ended;
    // The last picture (BGRA, opaque), posted at the end of each frame: the emulator hands over a
    // picture only when it has changed.
    std::vector<uint32_t> picture;
    int picture_width;
    int picture_height;
    // Its format, when the module tells it.
    double picture_pixel_aspect_ratio;
    int picture_rows_per_line;
    // The state of the joysticks of the plugin's joystick ports 0 and 1 (the module's joystick
    // bits).
    unsigned int joysticks[2];
    // The sound: the emulator's channels, the audio rate adjustment for the current frame, the
    // resampler's position (in input frames, relative to the start of the next write: -1 is the
    // last frame of the write before), that last frame, and the resampled sound (stereo).
    int audio_channels;
    double audio_rate_adjustment;
    double audio_position;
    int16_t audio_last[2];
    std::vector<int16_t> audio_output;
    // Why the last run failed, when the module tells it.
    std::string error;
} fsemu_emulatorplugin;

const fsemu_emulatorplugin_t *fsemu_emulatorplugin_find(const char *name)
{
    for (const fsemu_emulatorplugin_t *plugin : fsemu_emulatorplugins) {
        if (name != NULL && SDL_strcasecmp(plugin->name, name) == 0) {
            return plugin;
        }
    }
    return NULL;
}

void fsemu_emulatorplugin_request_stop(int run_id)
{
    SDL_SetAtomicInt(&fsemu_emulatorplugin_stop_request, run_id);
}

void fsemu_emulatorplugin_request_reset(int run_id)
{
    SDL_SetAtomicInt(&fsemu_emulatorplugin_reset_request, run_id);
}

// ----------------------------------------------------------------------------
// Video
// ----------------------------------------------------------------------------

static void fsemu_emulatorplugin_free_picture(fsemu_video_frame_t *frame)
{
    free(frame->finalize_data);
}

static void fsemu_emulatorplugin_on_video_frame(void *user, const uint32_t *pixels, int width,
                                                int height, int pitch)
{
    (void)user;
    fsemu_emulatorplugin.picture.resize((size_t)width * height);
    for (int y = 0; y < height; y++) {
        const uint32_t *row = (const uint32_t *)((const uint8_t *)pixels + (size_t)y * pitch);
        uint32_t *to = fsemu_emulatorplugin.picture.data() + (size_t)y * width;
        // XRGB8888 is BGRA in memory on a little-endian host, fsemu's format, with the X byte made
        // opaque.
        for (int x = 0; x < width; x++) {
            to[x] = row[x] | 0xff000000;
        }
    }
    fsemu_emulatorplugin.picture_width = width;
    fsemu_emulatorplugin.picture_height = height;
    if (fsemu_emulatorplugin.picture_format != NULL) {
        fsemu_emulatorplugin.picture_format(&fsemu_emulatorplugin.picture_pixel_aspect_ratio,
                                            &fsemu_emulatorplugin.picture_rows_per_line);
    }
}

// Posts the last picture as the picture of the frame being emulated, whole. fsemu frees the copy
// it is given when it is done with it (or drops it).
static void fsemu_emulatorplugin_post_picture(double frame_rate, bool warp)
{
    if (fsemu_emulatorplugin.picture.empty()) {
        return;
    }
    size_t size = fsemu_emulatorplugin.picture.size() * sizeof(uint32_t);
    void *buffer = malloc(size);
    if (buffer == NULL) {
        return;
    }
    memcpy(buffer, fsemu_emulatorplugin.picture.data(), size);

    fsemu_video_frame_t *frame = fsemu_video_alloc_frame();
    frame->number = fsemu_video_get_posting_frame_number(false);
    frame->layer = 0;
    frame->flags = warp ? FSEMU_FRAME_FLAG_TURBO : 0;
    frame->buffer = (uint8_t *)buffer;
    frame->stride = fsemu_emulatorplugin.picture_width * 4;
    frame->depth = 32;
    frame->width = fsemu_emulatorplugin.picture_width;
    frame->height = fsemu_emulatorplugin.picture_height;
    frame->partial = 0;
    frame->limits.x = 0;
    frame->limits.y = 0;
    frame->limits.w = frame->width;
    frame->limits.h = frame->height;
    double pixel_aspect_ratio = fsemu_emulatorplugin.picture_pixel_aspect_ratio;
    int rows_per_line = fsemu_emulatorplugin.picture_rows_per_line;
    if (fsemu_emulatorplugin.plugin->picture_format != NULL) {
        fsemu_emulatorplugin.plugin->picture_format(frame_rate, &pixel_aspect_ratio,
                                                    &rows_per_line);
    }
    if (FSEMU_EMULATORPLUGIN_DISPLAY_ASPECT_RATIO > 0.0 &&
        !fsemu_emulatorplugin.plugin->own_picture_shape) {
        pixel_aspect_ratio =
            FSEMU_EMULATORPLUGIN_DISPLAY_ASPECT_RATIO * frame->height / frame->width;
    }
    frame->rows_per_line = rows_per_line;
    frame->half_steps = rows_per_line == 2;
    frame->pixel_aspect_ratio = pixel_aspect_ratio;
    frame->frequency = frame_rate;
    frame->finalize = fsemu_emulatorplugin_free_picture;
    frame->finalize_data = buffer;
    fsemu_video_post_frame(frame);
}

// ----------------------------------------------------------------------------
// Audio
// ----------------------------------------------------------------------------

static bool fsemu_emulatorplugin_open_audio(void *user, int frequency, int channels,
                                            int buffer_frames)
{
    (void)user;
    const char *name = fsemu_emulatorplugin.plugin->name;
    SDL_Log("[%s] Sound: %d Hz, %d channels (the emulator's buffer %d frames), fsemu's audio %d Hz",
            name, frequency, channels, buffer_frames, fsemu_audio_frequency());
    if (channels < 1 || channels > 2) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[%s] %d sound channels not supported", name,
                    channels);
        return false;
    }
    if (frequency != fsemu_audio_frequency()) {
        // The emulator is given fsemu's frequency (sound_frequency_option), which it uses unless
        // it cannot.
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "[%s] The sound's frequency is not fsemu's: it plays at the wrong speed", name);
    }
    fsemu_emulatorplugin.audio_channels = channels;
    fsemu_emulatorplugin.audio_position = 0.0;
    fsemu_emulatorplugin.audio_last[0] = 0;
    fsemu_emulatorplugin.audio_last[1] = 0;
    return true;
}

// Resamples the sound by the audio rate adjustment, (1 + adjustment) output frames for each input
// frame, with linear interpolation, and writes it to fsemu's audio ring buffer as stereo.
static void fsemu_emulatorplugin_write_audio(void *user, const int16_t *samples, int frames)
{
    (void)user;
    if (frames <= 0) {
        return;
    }
    int channels = fsemu_emulatorplugin.audio_channels;
    double step = 1.0 / (1.0 + fsemu_emulatorplugin.audio_rate_adjustment);
    std::vector<int16_t> &output = fsemu_emulatorplugin.audio_output;
    output.clear();
    double position = fsemu_emulatorplugin.audio_position;
    while (position < frames - 1) {
        int index = (int)SDL_floor(position);
        double fraction = position - index;
        for (int channel = 0; channel < 2; channel++) {
            int c = channels == 1 ? 0 : channel;
            double s0 = index < 0 ? fsemu_emulatorplugin.audio_last[channel]
                                  : samples[(size_t)index * channels + c];
            double s1 = samples[(size_t)(index + 1) * channels + c];
            output.push_back((int16_t)SDL_lround(s0 + (s1 - s0) * fraction));
        }
        position += step;
    }
    fsemu_emulatorplugin.audio_position = position - frames;
    for (int channel = 0; channel < 2; channel++) {
        int c = channels == 1 ? 0 : channel;
        fsemu_emulatorplugin.audio_last[channel] = samples[(size_t)(frames - 1) * channels + c];
    }
    if (!output.empty()) {
        fsemu_audiobuffer_update(output.data(), (int)(output.size() * sizeof(int16_t)));
    }
}

static void fsemu_emulatorplugin_close_audio(void *user)
{
    (void)user;
    fsemu_emulatorplugin.audio_channels = 0;
}

// ----------------------------------------------------------------------------
// Input
// ----------------------------------------------------------------------------

// Takes the input actions queued since the last frame: the plugin's joystick actions set its
// joysticks, and its key actions press and release its keys. Other actions are dropped.
// REVIEW: Two inputs mapped to one direction (the d-pad and the left stick) are not counted apart:
// releasing either releases the direction, as for UAE.
static void fsemu_emulatorplugin_handle_input(void)
{
    const fsemu_emulatorplugin_t *plugin = fsemu_emulatorplugin.plugin;
    uint16_t action;
    int16_t state;
    unsigned int before[2] = {fsemu_emulatorplugin.joysticks[0], fsemu_emulatorplugin.joysticks[1]};
    int port_actions = plugin->joystick_port_actions != 0 ? plugin->joystick_port_actions : 8;
    while (fsemu_input_has_actions() && fsemu_input_next_action(&action, &state)) {
        if (action >= plugin->joystick_actions &&
            action < plugin->joystick_actions + 2 * port_actions) {
            int port = (action - plugin->joystick_actions) / port_actions;
            int direction = (action - plugin->joystick_actions) % port_actions;
            if (plugin->joystick_port_actions == 0 &&
                direction > FSEMU_EMULATORPLUGIN_JOYSTICK_FIRE) {
                continue;
            }
            unsigned int bit = 1u << direction;
            if (state != 0) {
                fsemu_emulatorplugin.joysticks[port] |= bit;
            } else {
                fsemu_emulatorplugin.joysticks[port] &= ~bit;
            }
        } else if (fsemu_emulatorplugin.set_key != NULL && action >= plugin->key_actions &&
                   action < plugin->key_actions + plugin->key_count) {
            fsemu_emulatorplugin.set_key(action - plugin->key_actions, state != 0);
        }
    }
    for (int port = 0; port < 2; port++) {
        if (fsemu_emulatorplugin.joysticks[port] != before[port]) {
            fsemu_emulatorplugin.set_joystick(plugin->first_joystick_port + port,
                                              fsemu_emulatorplugin.joysticks[port]);
        }
    }
}

// ----------------------------------------------------------------------------
// Frames
// ----------------------------------------------------------------------------

static bool fsemu_emulatorplugin_end_frame(void *user, double frame_rate, bool warp)
{
    (void)user;
    fsemu_emulatorplugin.frame_ended = true;
    if (fsemu_emulatorplugin.frame_started) {
        fsemu_emulatorplugin_post_picture(frame_rate, warp);
        // The emulator's sound for the frame has all been written.
        fsemu_audio_set_pending_bytes(0);
        // Waits for the frame's planned end (not while warping).
        fsemu_frame_end();
    }
    const char *name = fsemu_emulatorplugin.plugin->name;
    if (fsemu_quit_check()) {
        SDL_Log("[%s] Quit requested by the main thread", name);
        return false;
    }
    int run_id = fsemu_emulatorplugin.run_id;
    if (SDL_GetAtomicInt(&fsemu_emulatorplugin_stop_request) == run_id) {
        SDL_Log("[%s] Stop requested", name);
        return false;
    }
    fsemu_emulatorplugin_handle_input();
    if (SDL_CompareAndSwapAtomicInt(&fsemu_emulatorplugin_reset_request, run_id, 0)) {
        if (fsemu_emulatorplugin.reset != NULL) {
            SDL_Log("[%s] Reset", name);
            fsemu_emulatorplugin.reset();
        } else {
            SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[%s] No reset (an older module)", name);
        }
    }
    // The emulator's warp mode (VICE's while autostarting, Hatari's fast forward) is not paced by
    // fsemu either.
    fsemu_frame_set_core_warping(warp);
    // Waits while paused.
    fsemu_frame_start(frame_rate);
    fsemu_emulatorplugin.frame_started = true;
    fsemu_emulatorplugin.audio_rate_adjustment = fsemu_audio_get_rate_adjustment();
    return true;
}

// ----------------------------------------------------------------------------
// Running the emulator
// ----------------------------------------------------------------------------

// The Data folder of the plugin folder the module is in (the one with a Plugin.ini, up to three
// levels above it: Libs/<host triplet>/<module>), or an empty string if there is none (the emulator
// then uses its own, if it has one).
static std::string fsemu_emulatorplugin_find_data_dir(const char *module_path)
{
    std::string dir = module_path;
    for (int level = 0; level < 3; level++) {
        char *parent = FS_GetParentPath(dir.c_str());
        if (parent == NULL || parent[0] == '\0') {
            SDL_free(parent);
            break;
        }
        dir = parent;
        SDL_free(parent);
        char *plugin_ini = FS_JoinPath(dir.c_str(), "Plugin.ini");
        bool is_plugin_folder = plugin_ini != NULL && FS_IsFile(plugin_ini);
        SDL_free(plugin_ini);
        if (is_plugin_folder) {
            char *data_dir = FS_JoinPath(dir.c_str(), "Data");
            std::string result = data_dir != NULL && FS_IsDirectory(data_dir) ? data_dir : "";
            SDL_free(data_dir);
            return result;
        }
    }
    return "";
}

typedef enum fsemu_emulatorplugin_result {
    FSEMU_EMULATORPLUGIN_RESULT_FAILED,
    FSEMU_EMULATORPLUGIN_RESULT_ENDED,
    FSEMU_EMULATORPLUGIN_RESULT_RESTART,
} fsemu_emulatorplugin_result_t;

// Runs the file in the loaded module until it is stopped, FS-UAE quits, or the emulator ends by
// itself or asks to be restarted; failed (logged) if the module is not the plugin's, or the
// emulator could not be started or failed.
static fsemu_emulatorplugin_result_t
fsemu_emulatorplugin_run_module(const fsemu_emulatorplugin_t *plugin, SDL_SharedObject *module,
                                const char *module_path, const char *roms_dir, const char *file,
                                int run_id)
{
    const char *name = plugin->name;
    fsemu_emulatorplugin_run_function_t run =
        (fsemu_emulatorplugin_run_function_t)SDL_LoadFunction(module, plugin->run_function);
    fsemu_emulatorplugin_set_joystick_function_t set_joystick =
        (fsemu_emulatorplugin_set_joystick_function_t)SDL_LoadFunction(
            module, plugin->set_joystick_function);
    if (run == NULL || set_joystick == NULL) {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "[%s] %s is not a %s module: %s", name,
                     module_path, name, SDL_GetError());
        return FSEMU_EMULATORPLUGIN_RESULT_FAILED;
    }
    fsemu_emulatorplugin_set_key_function_t set_key = NULL;
    if (plugin->set_key_function != NULL) {
        set_key = (fsemu_emulatorplugin_set_key_function_t)SDL_LoadFunction(
            module, plugin->set_key_function);
        if (set_key == NULL) {
            SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                        "[%s] %s has no %s (an older module): no keyboard", name, module_path,
                        plugin->set_key_function);
        }
    }
    fsemu_emulatorplugin_reset_function_t reset =
        (fsemu_emulatorplugin_reset_function_t)SDL_LoadFunction(module, plugin->reset_function);
    if (reset == NULL) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[%s] %s has no %s (an older module): no reset",
                    name, module_path, plugin->reset_function);
    }

    fsemu_emulatorplugin_picture_format_function_t picture_format = NULL;
    if (plugin->picture_format_function != NULL) {
        picture_format = (fsemu_emulatorplugin_picture_format_function_t)SDL_LoadFunction(
            module, plugin->picture_format_function);
        if (picture_format == NULL) {
            SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "[%s] %s is not a %s module: %s", name,
                         module_path, name, SDL_GetError());
            return FSEMU_EMULATORPLUGIN_RESULT_FAILED;
        }
    }

    // The state of the emulator that is started, as at the start of the first run. A frame that
    // started before a restart is the restarted emulator's to end.
    fsemu_emulatorplugin.plugin = plugin;
    fsemu_emulatorplugin.run_id = run_id;
    fsemu_emulatorplugin.set_joystick = set_joystick;
    fsemu_emulatorplugin.set_key = set_key;
    fsemu_emulatorplugin.reset = reset;
    fsemu_emulatorplugin.picture_format = picture_format;
    fsemu_emulatorplugin.frame_ended = false;
    fsemu_emulatorplugin.joysticks[0] = 0;
    fsemu_emulatorplugin.joysticks[1] = 0;
    fsemu_emulatorplugin.audio_channels = 0;
    fsemu_emulatorplugin.audio_rate_adjustment = 0.0;

    std::string data_dir = fsemu_emulatorplugin_find_data_dir(module_path);
    SDL_Log("[%s] Data folder: %s", name, data_dir.empty() ? "(none)" : data_dir.c_str());

    fsemu_emulatorplugin_host_t host = {};
    host.version = plugin->interface_version;
    host.user = NULL;
    host.data_dir = data_dir.empty() ? NULL : data_dir.c_str();
    host.video_frame = fsemu_emulatorplugin_on_video_frame;
    host.audio_open = fsemu_emulatorplugin_open_audio;
    host.audio_write = fsemu_emulatorplugin_write_audio;
    host.audio_close = fsemu_emulatorplugin_close_audio;
    host.end_frame = fsemu_emulatorplugin_end_frame;

    // The sound at fsemu's frequency, and the file started.
    std::string frequency = std::to_string(fsemu_audio_frequency());
    std::vector<std::string> arguments = {plugin->program_name, plugin->sound_frequency_option,
                                          frequency};
    if (plugin->roms_dir_option != NULL && roms_dir != NULL) {
        arguments.push_back(plugin->roms_dir_option);
        arguments.push_back(roms_dir);
    }
    arguments.push_back(file);
    std::vector<char *> argv;
    for (std::string &argument : arguments) {
        argv.push_back(argument.data());
    }
    argv.push_back(NULL);

    SDL_Log("[%s] Running %s", name, file);
    int result = run(&host, (int)arguments.size(), argv.data());
    fsemu_emulatorplugin.plugin = NULL;
    fsemu_emulatorplugin.run_id = 0;
    if (result != 0 && result == plugin->restart_result) {
        if (!fsemu_emulatorplugin.frame_ended) {
            // It would do so for ever, as fast as the module can be loaded.
            SDL_LogError(SDL_LOG_CATEGORY_APPLICATION,
                         "[%s] %s restarted before its first frame, stopped", name, name);
            return FSEMU_EMULATORPLUGIN_RESULT_FAILED;
        }
        SDL_Log("[%s] %s has shut down, to be restarted", name, name);
        return FSEMU_EMULATORPLUGIN_RESULT_RESTART;
    }
    if (result != 0) {
        if (plugin->error_function != NULL) {
            fsemu_emulatorplugin_error_function_t error =
                (fsemu_emulatorplugin_error_function_t)SDL_LoadFunction(module,
                                                                        plugin->error_function);
            fsemu_emulatorplugin.error = error != NULL ? error() : "";
        }
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION,
                     "[%s] %s could not be started, or failed (%d)%s%s", name, name, result,
                     fsemu_emulatorplugin.error.empty() ? "" : ": ",
                     fsemu_emulatorplugin.error.c_str());
        return FSEMU_EMULATORPLUGIN_RESULT_FAILED;
    }
    SDL_Log("[%s] %s has shut down", name, name);
    return FSEMU_EMULATORPLUGIN_RESULT_ENDED;
}

// Loads the module, runs the file in it and unloads the module.
static fsemu_emulatorplugin_result_t
fsemu_emulatorplugin_load_and_run(const fsemu_emulatorplugin_t *plugin, const char *module_path,
                                  const char *roms_dir, const char *file, int run_id)
{
    const char *name = plugin->name;
    SDL_Log("[%s] Loading %s", name, module_path);
    // Loaded for each run and unloaded after it, so that each run starts with the module's globals
    // as they are when it is loaded: the emulators keep their state in globals, and run once per
    // load.
    SDL_SharedObject *module = SDL_LoadObject(module_path);
    if (module == NULL) {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "[%s] Could not load %s: %s", name, module_path,
                     SDL_GetError());
        return FSEMU_EMULATORPLUGIN_RESULT_FAILED;
    }
    fsemu_emulatorplugin_result_t result =
        fsemu_emulatorplugin_run_module(plugin, module, module_path, roms_dir, file, run_id);
    SDL_UnloadObject(module);
#ifndef _WIN32
    // Unloading can leave a module loaded (macOS keeps a dylib with Objective-C in it, which is why
    // the plugins' modules are bundles there; nor any library with thread-local variables): it then
    // keeps its globals, and refuses its next run.
    void *still_loaded = dlopen(module_path, RTLD_LAZY | RTLD_NOLOAD);
    if (still_loaded != NULL) {
        dlclose(still_loaded);
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "[%s] %s is still loaded after unloading it: its next run may be refused", name,
                    module_path);
        return result;
    }
#endif
    SDL_Log("[%s] Unloaded %s", name, module_path);
    return result;
}

bool fsemu_emulatorplugin_run(const fsemu_emulatorplugin_t *plugin, const char *module_path,
                              const char *roms_dir, const char *file, int run_id)
{
    SDL_assert(plugin != NULL && module_path != NULL && file != NULL && run_id != 0);
    fsemu_emulatorplugin.frame_started = false;
    fsemu_emulatorplugin.picture.clear();
    fsemu_emulatorplugin.picture_width = 0;
    fsemu_emulatorplugin.picture_height = 0;
    fsemu_emulatorplugin.picture_pixel_aspect_ratio = 1.0;
    fsemu_emulatorplugin.picture_rows_per_line = 1;
    fsemu_emulatorplugin.error.clear();

    // The emulators emulate a frame in one burst (about 1 ms for VICE) and then wait for the rest
    // of it: the wait sleeps instead of busy-waiting, all but its last 5 ms, which keep the core's
    // clock up for the next burst (FSEMU_FRAME_END_WAIT_SPIN_NS in fs/emu/frame.cpp).
    fsemu_frame_set_precise_end_wait(true);
    fsemu_emulatorplugin_result_t result;
    do {
        result = fsemu_emulatorplugin_load_and_run(plugin, module_path, roms_dir, file, run_id);
        // A stop requested while the module is loaded anew is seen at its first frame.
    } while (result == FSEMU_EMULATORPLUGIN_RESULT_RESTART);
    fsemu_frame_set_precise_end_wait(false);

    // A stop or reset requested for this run, done or not, is over with it.
    SDL_CompareAndSwapAtomicInt(&fsemu_emulatorplugin_stop_request, run_id, 0);
    SDL_CompareAndSwapAtomicInt(&fsemu_emulatorplugin_reset_request, run_id, 0);
    return result != FSEMU_EMULATORPLUGIN_RESULT_FAILED;
}

const char *fsemu_emulatorplugin_get_error(void)
{
    return fsemu_emulatorplugin.error.c_str();
}
