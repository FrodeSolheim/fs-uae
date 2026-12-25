#define FSEMU_INTERNAL
#include "fs/emu/screenshot.h"

#include <time.h>

#include <mutex>
#include <string>

#include "fs/app/bitmap.h"
#include "fs/log.h"
#include "fs/path.h"
#include "fs/app/util.h"
#include "fs/emu/application.h"
#include "fs/emu/config.h"
#include "fs/emu/glib.h"
#include "fs/emu/module.h"
#include "fs/emu/option.h"

int fsemu_screenshot_log_level = SDL_LOG_PRIORITY_INFO;

static struct {
    bool initialized;
    bool capture;
    // int crop[4];
    char *prefix;
    char *time_str;
    int last_counter;
    SDL_Mutex *mutex;
} fsemu_screenshot;

// The application's default directory, screenshots_output_dir (set from the UI thread), and the
// directory screenshots go to, found when the next screenshot is taken (empty until then).
static struct {
    std::mutex mutex;
    std::string default_dir;
    std::string output_dir;
    std::string dir;
} fsemu_screenshot_dir;

static void fsemu_screenshot_lock(void)
{
    fsapp_assert(fsemu_screenshot.initialized);
    SDL_LockMutex(fsemu_screenshot.mutex);
}

static void fsemu_screenshot_unlock(void)
{
    SDL_UnlockMutex(fsemu_screenshot.mutex);
}

void fsemu_screenshot_capture(void)
{
    fsemu_screenshot_log("Scheduling screenshot capture\n");
    fsemu_screenshot_lock();

    fsemu_screenshot.capture = true;
    time_t tm1;
    time(&tm1);
    struct tm *tm2 = localtime(&tm1);
    static char time_buffer[64];
    strftime(time_buffer, 64 - 1, "%y%m%d-%H%M", tm2);
    time_buffer[64 - 1] = '\0';

    if (fsemu_screenshot.time_str) {
        free(fsemu_screenshot.time_str);
    }
    fsemu_screenshot.time_str = strdup(time_buffer);

    fsemu_screenshot_unlock();
}

bool fsemu_screenshot_should_capture(void)
{
    return fsemu_screenshot.capture;
}

void fsemu_screenshot_confirm_captured(void)
{
    fsemu_screenshot.capture = false;
}

/*
int fsemu_screenshot_crop(int *x, int *y, int *w, int *h)
{
    *x = fsemu_screenshot.crop[0];
    *y = fsemu_screenshot.crop[1];
    *w = fsemu_screenshot.crop[2];
    *h = fsemu_screenshot.crop[3];
    return (fsemu_screenshot.crop[2] && fsemu_screenshot.crop[3]);
}

void fsemu_screenshot_set_crop(int x, int y, int w, int h)
{
    fsemu_screenshot.crop[0] = x;
    fsemu_screenshot.crop[1] = y;
    fsemu_screenshot.crop[2] = w;
    fsemu_screenshot.crop[3] = h;
}
*/

static const char *fsemu_screenshot_prefix(void)
{
    fsapp_assert(fsemu_screenshot.initialized);

    if (fsemu_screenshot.prefix == NULL) {
        if (fsapp_util_get_env("FSEMU_SCREENSHOTS_PREFIX")[0]) {
            fsemu_screenshot.prefix = strdup(fsapp_util_get_env("FSEMU_SCREENSHOTS_PREFIX"));
        } else if (fsemu_application_name()) {
            fsemu_screenshot.prefix = strdup(fsemu_application_name());
        } else {
            fsemu_screenshot.prefix = strdup("FS-Emu");
        }
    }
    //     return screenshots_base;
    // }
    // if (fsapp_util_get_env("FSEMU_SCREENSHOTS_prefix")[0]) {
    //     screenshots_base = fsapp_util_get_env("FSEMU_SCREENSHOTS_prefix");
    // } else {
    //     screenshots_base = "screenshot";
    // }

    return fsemu_screenshot.prefix;
}

const char *fsemu_screenshot_path(void)
{
    return fsemu_screenshot_path_for_type("");
}

void fsemu_screenshot_set_default_dir(const char *dir)
{
    std::lock_guard<std::mutex> lock(fsemu_screenshot_dir.mutex);
    std::string default_dir = dir != NULL ? dir : "";
    if (default_dir != fsemu_screenshot_dir.default_dir) {
        fsemu_screenshot_dir.default_dir = default_dir;
        fsemu_screenshot_dir.dir.clear();
    }
}

void fsemu_screenshot_set_output_dir(const char *dir)
{
    std::lock_guard<std::mutex> lock(fsemu_screenshot_dir.mutex);
    std::string output_dir = dir != NULL ? dir : "";
    if (output_dir != fsemu_screenshot_dir.output_dir) {
        fsemu_screenshot_dir.output_dir = output_dir;
        fsemu_screenshot_dir.dir.clear();
    }
}

// The directory screenshots go to, or empty when there is none. The caller holds the mutex.
static std::string fsemu_screenshot_find_dir_locked(void)
{
    if (fsapp_util_get_env("FSEMU_SCREENSHOTS_DIR")[0]) {
        return fsapp_util_get_env("FSEMU_SCREENSHOTS_DIR");
    }
    if (!fsemu_screenshot_dir.output_dir.empty()) {
        return fsemu_screenshot_dir.output_dir;
    }
    if (fsemu_screenshot_dir.default_dir.empty()) {
        fsemu_screenshot_log_error("No screenshots directory\n");
    }
    return fsemu_screenshot_dir.default_dir;
}

char *fsemu_screenshot_find_dir(void)
{
    std::lock_guard<std::mutex> lock(fsemu_screenshot_dir.mutex);
    std::string dir = fsemu_screenshot_find_dir_locked();
    return dir.empty() ? NULL : SDL_strdup(dir.c_str());
}

// The directory to save screenshots in, created when missing, or empty when there is none.
static std::string fsemu_screenshot_get_dir(void)
{
    std::lock_guard<std::mutex> lock(fsemu_screenshot_dir.mutex);
    if (!fsemu_screenshot_dir.dir.empty()) {
        return fsemu_screenshot_dir.dir;
    }
    std::string dir = fsemu_screenshot_find_dir_locked();
    if (dir.empty()) {
        return "";
    }
    fsemu_screenshot_log("Using screenshots directory: %s\n", dir.c_str());
    if (!FS_IsDirectory(dir.c_str()) && !SDL_CreateDirectory(dir.c_str())) {
        // Not kept, so that the next screenshot tries again.
        fsemu_screenshot_log_error("Could not create screenshots directory %s: %s\n", dir.c_str(),
                                   SDL_GetError());
        return "";
    }
    fsemu_screenshot_dir.dir = dir;
    return dir;
}

// FIXME: Deprecated
const char *fsemu_screenshot_path_for_type(const char *type)
{
    int counter = 0;
    static char buffer[FSEMU_PATH_MAX];
    const char *base = fsemu_screenshot_prefix();
    std::string dir_string = fsemu_screenshot_get_dir();
    if (dir_string.empty()) {
        return NULL;
    }
    const char *dir = dir_string.c_str();
    // time_t tm1;
    // time(&tm1);
    // struct tm *tm2 = localtime(&tm1);
    // static char time_buffer[64];
    // strftime(time_buffer, 64 - 1, "%y%m%d%H%M", tm2);
    // time_buffer[64 - 1] = '\0';
    while (true) {
        if (type && type[0]) {
            snprintf(buffer, FSEMU_PATH_MAX - 1, "%s/%s_%s_%s_%02d.png", dir, base, type,
                     fsemu_screenshot.time_str, counter);
        } else {
            snprintf(buffer, FSEMU_PATH_MAX - 1, "%s/%s_%s_%02d.png", dir, base,
                     fsemu_screenshot.time_str, counter);
        }
        buffer[FSEMU_PATH_MAX - 1] = '\0';
        if (SDL_GetPathInfo(buffer, NULL)) {
            counter += 1;
        } else {
            break;
        }
    }
    fsemu_screenshot.last_counter = counter;
    fsemu_screenshot_log("Screenshot: %s\n", buffer);
    return buffer;
}

// FIXME: Move to fsemu-video
static SDL_Surface *fsemu_video_surface_from_frame(fsemu_video_frame_t *frame)
{
    fsapp_assert(frame->depth == 16 || frame->depth == 32);
    // FIXME: Get pitch from frame?
    int pitch = frame->width * frame->depth / 8;
    // FIXME: We should definitively have frame->format!
    SDL_PixelFormat format;
    if (frame->depth == 16) {
        format = SDL_PIXELFORMAT_RGB565;
    } else if (frame->depth == 32) {
#ifdef FSEMU_CPU_BIGENDIAN
        uint32_t set_alpha = 0x000000ff;
#else
        uint32_t set_alpha = 0xff000000;
#endif
        format = SDL_PIXELFORMAT_BGRA32;
        // We're really using RGBx, not RGBA, so make sure to set alpha value
        // to full intensity.
        uint32_t *pixels = (uint32_t *)frame->buffer;
        for (int y = 0; y < frame->height; y++) {
            for (int x = 0; x < frame->width; x++) {
                pixels[x] |= set_alpha;
            }
            pixels += pitch / 4;
        }
    } else {
        fsapp_assert(false);
        // Should not happen, depth should be either 16 or 32
        return NULL;
    }

    fsemu_screenshot_log_debug("width %d height %d depth %d pitch %d format %d\n", frame->width,
                               frame->height, frame->depth, pitch, (int)format);
    SDL_Surface *surface =
        SDL_CreateSurfaceFrom(frame->width, frame->height, format, frame->buffer, pitch);
    return surface;
}

// ----------------------------------------------------------------------

void fsemu_screenshot_capture_video_frame(fsemu_video_frame_t *frame)
{
    fsemu_screenshot_lock();

    // For simplicity (?) we always generate 32-bit PNG screenshots
    SDL_Surface *dst = SDL_CreateSurface(frame->width, frame->height, SDL_PIXELFORMAT_RGBA32);
    // SDL_Surface *dst = SDL_CreateRGBSurfaceWithFormat(
    //      0, frame->width, frame->height, 32, SDL_PIXELFORMAT_RGBX8888);
    SDL_Surface *src = fsemu_video_surface_from_frame(frame);
    SDL_Rect rect = {0, 0, frame->width, frame->height};
    SDL_BlitSurface(src, &rect, dst, &rect);
    if (frame->patch && frame->depth == 32) {
        // The frame's patch over the picture, as uploaded (fs/emu/video.h). XRGB: its alpha is
        // not used, as the frame's is set to full above.
        SDL_Surface *patch =
            SDL_CreateSurfaceFrom(frame->patch_rect.w, frame->patch_rect.h,
                                  SDL_PIXELFORMAT_XRGB8888, frame->patch, frame->patch_stride);
        if (patch) {
            SDL_Rect patch_rect = frame->patch_rect;
            SDL_BlitSurface(patch, NULL, dst, &patch_rect);
            SDL_DestroySurface(patch);
        }
    }

    const char *path = fsemu_screenshot_path_for_type("Full");
    if (path != NULL) {
        fsapp_bitmap_save_png_file_from_rgba_data(path, dst->pixels, frame->width, frame->height);
    }
    SDL_DestroySurface(src);
    SDL_DestroySurface(dst);
    fsemu_screenshot.capture = false;
    free(fsemu_screenshot.time_str);
    fsemu_screenshot.time_str = NULL;
    fsemu_screenshot_unlock();
}

// ----------------------------------------------------------------------

static void fsemu_screenshot_quit(void)
{
}

// ----------------------------------------------------------------------------

void fsemu_screenshot_init(void)
{
    if (FSEMU_MODULE_INIT(screenshot)) {
        return;
    }
    fsemu_application_init();

    fsemu_screenshot.mutex = SDL_CreateMutex();

    const char *prefix = fsemu_option_const_string(FSEMU_OPTION_SCREENSHOTS_OUTPUT_PREFIX);
    if (prefix) {
        fsemu_screenshot.prefix = g_strdup(prefix);
    } else {
        // The program's name (fsemu_application_set_name), which it sets before the video starts.
        fsemu_screenshot.prefix = strdup(fsemu_application_name());
    }
}
