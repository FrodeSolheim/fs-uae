/*
 * The automation channel's screenshot command (see fs/app/automation-screenshot.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/app/automation-screenshot.h"

#include <SDL3/SDL.h>

#include <atomic>
#include <string>
#include <vector>

#include "fs/path.h"
#include "fs/app/automation.h"
#include "fs/app/bitmap.h"
#include "fs/app/frame.h"

namespace
{

// A screenshot queued until the drawing side takes it: its number, the absolute path to write and
// its pending reply.
struct Screenshot {
    int64_t number;
    std::string path;
    fsapp_automation_pending_t *pending;
};

} // namespace

static struct {
    // Under the mutex: the screenshots queued.
    SDL_Mutex *mutex;
    std::vector<Screenshot> *queue;
    // The number of screenshots requested so far (main thread writes, any thread reads).
    std::atomic<int64_t> requested;
    // Set at init (main thread), read on the main thread and the drawing side.
    std::atomic<fsapp_automation_screenshot_dir_function_t> dir_function;
    std::atomic<fsapp_automation_screenshot_shown_frame_function_t> shown_frame_function;
    // Main thread: the last generated name without its number and .png, and its number.
    std::string last_base;
    int last_number;
} g_screenshot;

static const fsapp_automation_field_t g_screenshot_fields[] = {
    {"path", FSAPP_AUTOMATION_STRING, false},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

// The directory for a screenshot without a path: the screenshots directory (created when missing),
// or the working directory without one. Returns false, with SDL's error set, when it cannot be
// made.
static bool find_screenshots_dir(std::string *dir)
{
    fsapp_automation_screenshot_dir_function_t function = g_screenshot.dir_function;
    char *found = function != NULL ? function() : NULL;
    if (found == NULL) {
        char *current = SDL_GetCurrentDirectory();
        if (current == NULL) {
            return false;
        }
        *dir = current;
        SDL_free(current);
        return true;
    }
    *dir = found;
    SDL_free(found);
    // REVIEW: Created as fsemu's own screenshots are (fsemu_screenshot_get_dir), parents too.
    if (!FS_IsDirectory(dir->c_str()) && !SDL_CreateDirectory(dir->c_str())) {
        return false;
    }
    return true;
}

// A generated path for a screenshot without a path (main thread): FS-UAE <date> <time>.png in the
// directory, with a number before .png (2, 3, ...) when a file has the name already, or an earlier
// screenshot in the same second got it (it may not have been written yet).
static char *generate_path(const std::string &dir)
{
    SDL_Time now;
    SDL_DateTime time;
    if (!SDL_GetCurrentTime(&now) || !SDL_TimeToDateTime(now, &time, true)) {
        return NULL;
    }
    char base[64];
    SDL_snprintf(base, sizeof(base), "FS-UAE %04d-%02d-%02d %02d.%02d.%02d", time.year, time.month,
                 time.day, time.hour, time.minute, time.second);
    int number = 1;
    if (g_screenshot.last_base == base) {
        number = g_screenshot.last_number + 1;
    }
    while (true) {
        char name[80];
        if (number == 1) {
            SDL_snprintf(name, sizeof(name), "%s.png", base);
        } else {
            SDL_snprintf(name, sizeof(name), "%s %d.png", base, number);
        }
        char *path = FS_JoinPath(dir.c_str(), name);
        if (path == NULL || !SDL_GetPathInfo(path, NULL)) {
            g_screenshot.last_base = base;
            g_screenshot.last_number = number;
            return path;
        }
        SDL_free(path);
        number++;
    }
}

static void handle_screenshot(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    const char *path = fsapp_automation_request_get_string(request, "path", NULL);
    char *absolute;
    if (path == NULL) {
        std::string dir;
        if (!find_screenshots_dir(&dir)) {
            fsapp_automation_send_error(request, "no screenshots directory: %s", SDL_GetError());
            return;
        }
        absolute = generate_path(dir);
    } else if (path[0] == '\0') {
        fsapp_automation_send_error(request, "path must not be empty");
        return;
    } else {
        // Relative to the working directory now, whatever happens to it before the file is
        // written.
        absolute = FS_GetAbsolutePath(path);
    }
    if (absolute == NULL) {
        fsapp_automation_send_error(request, "invalid path: %s", SDL_GetError());
        return;
    }
    Screenshot screenshot;
    screenshot.path = absolute;
    SDL_free(absolute);
    screenshot.pending = fsapp_automation_defer(request);
    SDL_LockMutex(g_screenshot.mutex);
    screenshot.number = g_screenshot.requested + 1;
    g_screenshot.queue->push_back(screenshot);
    g_screenshot.requested = screenshot.number;
    SDL_UnlockMutex(g_screenshot.mutex);
    // A frame is drawn and swapped for it, also while idle.
    fsapp_frame_request();
}

void fsapp_automation_screenshot_set_dir_function(
    fsapp_automation_screenshot_dir_function_t function)
{
    g_screenshot.dir_function = function;
}

void fsapp_automation_screenshot_set_shown_frame_function(
    fsapp_automation_screenshot_shown_frame_function_t function)
{
    g_screenshot.shown_frame_function = function;
}

int64_t fsapp_automation_screenshot_get_requested(void)
{
    return g_screenshot.requested;
}

void fsapp_automation_screenshot_on_swap(int64_t requested, int64_t swap, const uint8_t *rgba,
                                         int width, int height)
{
    std::vector<Screenshot> taken;
    SDL_LockMutex(g_screenshot.mutex);
    std::vector<Screenshot> &queue = *g_screenshot.queue;
    size_t count = 0;
    while (count < queue.size() && queue[count].number <= requested) {
        count++;
    }
    taken.assign(queue.begin(), queue.begin() + count);
    queue.erase(queue.begin(), queue.begin() + count);
    SDL_UnlockMutex(g_screenshot.mutex);
    if (taken.empty()) {
        return;
    }
    int64_t frame = -1;
    fsapp_automation_screenshot_shown_frame_function_t shown_frame =
        g_screenshot.shown_frame_function;
    bool in_session = shown_frame != NULL && shown_frame(&frame);
    for (const Screenshot &screenshot : taken) {
        // The writer does not change the pixels.
        int error = fsapp_bitmap_save_png_file_from_rgba_data(screenshot.path.c_str(), (void *)rgba,
                                                              width, height);
        if (error != 0) {
            SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] Could not write screenshot %s (%d)",
                        screenshot.path.c_str(), error);
            fsapp_automation_send_pending_error(screenshot.pending, "could not write %s",
                                                screenshot.path.c_str());
            continue;
        }
        SDL_Log("[AUTO] Screenshot: %dx%d -> %s (swap %lld)", width, height,
                screenshot.path.c_str(), (long long)swap);
        fsapp_automation_reply_t *reply = fsapp_automation_create_pending_done(screenshot.pending);
        fsapp_automation_reply_add_string(reply, "path", screenshot.path.c_str());
        fsapp_automation_reply_add_integer(reply, "swap", swap);
        if (in_session) {
            // REVIEW: In a session while the emulation surface shows no picture, frame is null
            // rather than absent, since the channel would otherwise add the frame number now.
            if (frame >= 0) {
                fsapp_automation_reply_add_integer(reply, "frame", frame);
            } else {
                fsapp_automation_reply_add_null(reply, "frame");
            }
        }
        fsapp_automation_send_reply(reply);
    }
}

void fsapp_automation_screenshot_stop(void)
{
    if (g_screenshot.mutex == NULL) {
        return;
    }
    std::vector<Screenshot> queued;
    SDL_LockMutex(g_screenshot.mutex);
    queued.swap(*g_screenshot.queue);
    SDL_UnlockMutex(g_screenshot.mutex);
    for (const Screenshot &screenshot : queued) {
        fsapp_automation_cancel_pending(screenshot.pending, FSAPP_AUTOMATION_QUIT_REASON);
    }
}

void fsapp_automation_screenshot_init(void)
{
    if (g_screenshot.mutex != NULL) {
        return;
    }
    g_screenshot.mutex = SDL_CreateMutex();
    // Never deleted: for the program's lifetime.
    g_screenshot.queue = new std::vector<Screenshot>();
    fsapp_automation_add_command("screenshot", g_screenshot_fields, handle_screenshot, NULL);
}
