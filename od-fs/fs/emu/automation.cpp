/*
 * fsemu's automation commands (see fs/emu/automation.h).
 *
 * The commands that wait for frames (pause, run, wait.frame) keep their pending replies here; the
 * emulation thread completes them from its hooks, at the frame boundary. Their state is guarded by
 * a mutex, which the emulation thread takes once per frame run and at pause and session changes,
 * only while the channel is on; what it reads at every frame start is atomic.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#define FSEMU_INTERNAL
#include "fs/emu/automation.h"

#include <SDL3/SDL.h>

#include <atomic>
#include <vector>

#include "fs/app/automation-screenshot.h"
#include "fs/app/automation.h"
#include "fs/emu/control.h"
#include "fs/emu/frame.h"
#include "fs/emu/mainloop.h"
#include "fs/emu/screenshot.h"
#include "fs/emu/video.h"

namespace
{

// A wait.frame: done once the frame with this number has run.
struct FrameWait {
    int64_t frame;
    fsapp_automation_pending_t *pending;
};

} // namespace

static struct {
    // Whether the channel is on (set at init; the hooks do nothing while it is off).
    bool enabled;
    // Guards what follows, up to the atomics (the main thread and the emulation thread).
    SDL_Mutex *mutex;
    // The session's first frame has started (session-started was sent), and the session has ended
    // (commands that need a session give err from then on).
    bool session_started;
    bool session_ended;
    // The run in progress, or NULL.
    fsapp_automation_pending_t *run;
    // pause commands waiting for the emulation to pause, and resume commands waiting for it to
    // resume.
    std::vector<fsapp_automation_pending_t *> *pause_waiters;
    std::vector<fsapp_automation_pending_t *> *resume_waiters;
    // wait.frame commands, in no order.
    std::vector<FrameWait> *frame_waits;
    // The frame number at whose start the run pauses, or -1 (read at every frame start).
    std::atomic<int64_t> run_end{-1};
    // The frame number the emulation is paused at, or -1 while it is not paused.
    std::atomic<int64_t> paused_frame{-1};
    // Frame events for every n-th frame number, or 0 for none.
    std::atomic<int> frame_events_every{0};
    // Whether the run in progress runs in warp (read by fsemu_frame_warping, on any thread).
    std::atomic<bool> run_warp{false};
    // FSUAE_AUTOMATION_START_PAUSED=1: every session starts paused (set at init); and the pause at
    // the session's start is still to be taken (from the session's start until it is paused).
    bool start_paused;
    std::atomic<bool> pause_at_start{false};
} g_automation;

// Whether a session runs that the commands can work on. With the mutex held (for session_ended).
static bool session_runs(void)
{
    return fsemu_mainloop_is_session_running() && !g_automation.session_ended;
}

static void send_done_with_frame(fsapp_automation_pending_t *pending, int64_t frame)
{
    fsapp_automation_reply_t *reply = fsapp_automation_create_pending_done(pending);
    fsapp_automation_reply_add_integer(reply, "frame", frame);
    fsapp_automation_send_reply(reply);
}

// Cancels the run in progress, if any. With the mutex held.
static void cancel_run(const char *reason)
{
    if (g_automation.run != NULL) {
        fsapp_automation_cancel_pending(g_automation.run, reason);
        g_automation.run = NULL;
    }
    g_automation.run_end = -1;
    g_automation.run_warp = false;
}

// Cancels the pending replies, or gives them done with the frame (frame >= 0). With the mutex held.
static void complete_all(std::vector<fsapp_automation_pending_t *> *waiters, const char *reason,
                         int64_t frame)
{
    for (fsapp_automation_pending_t *pending : *waiters) {
        if (frame >= 0) {
            send_done_with_frame(pending, frame);
        } else {
            fsapp_automation_cancel_pending(pending, reason);
        }
    }
    waiters->clear();
}

// ------------------------------------------------------------------------------------------------
// The commands (main thread).

static void handle_pause(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    SDL_LockMutex(g_automation.mutex);
    if (!session_runs()) {
        fsapp_automation_send_error(request, "no emulation session");
    } else {
        cancel_run("paused");
        // A resume that has not taken effect yet may never do so now.
        complete_all(g_automation.resume_waiters, "paused", -1);
        fsemu_control_set_paused(true);
        int64_t paused_frame = g_automation.paused_frame;
        if (paused_frame >= 0) {
            // Already paused (and the pause just posted keeps it so).
            fsapp_automation_reply_t *reply = fsapp_automation_create_done(request);
            fsapp_automation_reply_add_integer(reply, "frame", paused_frame);
            fsapp_automation_send_reply(reply);
        } else {
            // REVIEW: done comes once the emulation has paused (at the next frame start), so that
            // its frame is the frame number the emulation is paused at, for lockstep clients.
            g_automation.pause_waiters->push_back(fsapp_automation_defer(request));
        }
    }
    SDL_UnlockMutex(g_automation.mutex);
}

static void handle_resume(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    SDL_LockMutex(g_automation.mutex);
    if (!session_runs()) {
        fsapp_automation_send_error(request, "no emulation session");
    } else {
        // REVIEW: resume runs on without an end, so a run in progress is cancelled (the spec only
        // says that pause cancels it).
        cancel_run("resumed");
        // A pause that has not taken effect yet may never do so now.
        complete_all(g_automation.pause_waiters, "resumed", -1);
        fsemu_control_set_paused(false);
        if (g_automation.paused_frame >= 0) {
            // done once the emulation runs again (when it next wakes), as pause's once it has
            // paused, so that a status after it does not say paused.
            g_automation.resume_waiters->push_back(fsapp_automation_defer(request));
        } else {
            fsapp_automation_send_reply(fsapp_automation_create_done(request));
        }
    }
    SDL_UnlockMutex(g_automation.mutex);
}

static const fsapp_automation_field_t g_run_fields[] = {
    {"frames", FSAPP_AUTOMATION_INTEGER, true},
    {"warp", FSAPP_AUTOMATION_BOOLEAN, false},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

static void handle_run(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    int64_t frames = fsapp_automation_request_get_integer(request, "frames", 0);
    bool warp = fsapp_automation_request_get_boolean(request, "warp", false);
    SDL_LockMutex(g_automation.mutex);
    if (!session_runs()) {
        fsapp_automation_send_error(request, "no emulation session");
    } else if (g_automation.run != NULL) {
        fsapp_automation_send_error(request, "a run is in progress");
    } else if (frames < 1) {
        fsapp_automation_send_error(request, "frames must be 1 or more");
    } else {
        // While paused, the frame number is the paused frame's, which has not run: the run runs it
        // and the frames after it. While running, the frame in progress counts as the first.
        // REVIEW: While running, the emulation can start a new frame between this and the
        // emulation thread seeing the run's end, so the run is then a frame shorter.
        g_automation.run = fsapp_automation_defer(request);
        g_automation.run_end = fsemu_frame_get_emulated_frame_number() + frames;
        // The channel's warp, not fsemu's warp actions: the user's warp is left alone (the resume
        // turns it off, as for any resume), and nothing of it is left when the run ends.
        g_automation.run_warp = warp;
        fsemu_control_set_paused(false);
    }
    SDL_UnlockMutex(g_automation.mutex);
}

static const fsapp_automation_field_t g_wait_frame_fields[] = {
    {"frame", FSAPP_AUTOMATION_INTEGER, false},
    {"frames", FSAPP_AUTOMATION_INTEGER, false},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

static void handle_wait_frame(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    bool has_frame = fsapp_automation_request_has_field(request, "frame");
    bool has_frames = fsapp_automation_request_has_field(request, "frames");
    int64_t frame = fsapp_automation_request_get_integer(request, "frame", 0);
    int64_t frames = fsapp_automation_request_get_integer(request, "frames", 0);
    if (has_frame == has_frames) {
        fsapp_automation_send_error(request, "give either frame or frames");
        return;
    }
    if (has_frame && frame < 0) {
        fsapp_automation_send_error(request, "frame must be 0 or more");
        return;
    }
    if (has_frames && frames < 1) {
        fsapp_automation_send_error(request, "frames must be 1 or more");
        return;
    }
    SDL_LockMutex(g_automation.mutex);
    if (!session_runs()) {
        fsapp_automation_send_error(request, "no emulation session");
    } else {
        int64_t now = fsemu_frame_get_emulated_frame_number();
        // frames: that many frames have run after this, counting the one in progress (as run).
        int64_t waited = has_frame ? frame : now + frames - 1;
        if (waited < now) {
            // Already run.
            fsapp_automation_reply_t *reply = fsapp_automation_create_done(request);
            fsapp_automation_reply_add_integer(reply, "frame", now);
            fsapp_automation_send_reply(reply);
        } else {
            g_automation.frame_waits->push_back({waited, fsapp_automation_defer(request)});
        }
    }
    SDL_UnlockMutex(g_automation.mutex);
}

static const fsapp_automation_field_t g_events_fields[] = {
    {"frames", FSAPP_AUTOMATION_BOOLEAN, true},
    {"every", FSAPP_AUTOMATION_INTEGER, false},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

static void handle_events(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    bool frames = fsapp_automation_request_get_boolean(request, "frames", false);
    int64_t every = fsapp_automation_request_get_integer(request, "every", 1);
    if (every < 1 || every > SDL_MAX_SINT32) {
        fsapp_automation_send_error(request, "every must be 1 or more");
        return;
    }
    g_automation.frame_events_every = frames ? (int)every : 0;
    fsapp_automation_send_reply(fsapp_automation_create_done(request));
}

// status's paused, frame and fps; paused is false, and frame and fps null, without a session.
static void add_status_fields(fsapp_automation_reply_t *reply, void *data)
{
    (void)data;
    SDL_LockMutex(g_automation.mutex);
    bool runs = session_runs();
    SDL_UnlockMutex(g_automation.mutex);
    fsapp_automation_reply_add_boolean(reply, "paused", runs && g_automation.paused_frame >= 0);
    if (runs) {
        fsapp_automation_reply_add_integer(reply, "frame", fsemu_frame_get_emulated_frame_number());
        fsapp_automation_reply_add_number(reply, "fps", fsemu_frame_rate_hz());
    } else {
        fsapp_automation_reply_add_null(reply, "frame");
        fsapp_automation_reply_add_null(reply, "fps");
    }
}

// The frame number in every done while a session runs (any thread).
static bool get_frame(int64_t *frame)
{
    if (!fsemu_mainloop_is_session_running()) {
        return false;
    }
    *frame = fsemu_frame_get_emulated_frame_number();
    return true;
}

// The frame number of the emulated picture shown, for screenshot (drawing side): false outside a
// session, -1 while no picture is shown.
static bool get_shown_frame(int64_t *frame)
{
    if (!fsemu_mainloop_is_session_running()) {
        return false;
    }
    *frame = fsemu_video_get_shown_emulated_frame_number();
    return true;
}

void fsemu_automation_init(void)
{
    if (!fsapp_automation_is_enabled() || g_automation.enabled) {
        return;
    }
    g_automation.enabled = true;
    g_automation.mutex = SDL_CreateMutex();
    // Never deleted: for the program's lifetime.
    g_automation.pause_waiters = new std::vector<fsapp_automation_pending_t *>();
    g_automation.resume_waiters = new std::vector<fsapp_automation_pending_t *>();
    g_automation.frame_waits = new std::vector<FrameWait>();
    const char *start_paused = SDL_getenv("FSUAE_AUTOMATION_START_PAUSED");
    g_automation.start_paused = start_paused != NULL && SDL_strcmp(start_paused, "1") == 0;
    if (g_automation.start_paused) {
        SDL_Log("Automation: sessions start paused (FSUAE_AUTOMATION_START_PAUSED=1)");
    }
    fsapp_automation_add_command("pause", NULL, handle_pause, NULL);
    fsapp_automation_add_command("resume", NULL, handle_resume, NULL);
    fsapp_automation_add_command("run", g_run_fields, handle_run, NULL);
    fsapp_automation_add_command("wait.frame", g_wait_frame_fields, handle_wait_frame, NULL);
    fsapp_automation_add_command("events", g_events_fields, handle_events, NULL);
    fsapp_automation_add_status_fields(add_status_fields, NULL);
    fsapp_automation_set_frame_function(get_frame);
    fsapp_automation_screenshot_set_dir_function(fsemu_screenshot_find_dir);
    fsapp_automation_screenshot_set_shown_frame_function(get_shown_frame);
}

// ------------------------------------------------------------------------------------------------
// The emulation thread's hooks.

void fsemu_automation_on_session_started(double fps)
{
    if (!g_automation.enabled) {
        return;
    }
    SDL_LockMutex(g_automation.mutex);
    g_automation.session_started = true;
    // A session after one that has ended (FS-UAE's stop command).
    g_automation.session_ended = false;
    g_automation.pause_at_start = g_automation.start_paused;
    SDL_UnlockMutex(g_automation.mutex);
    fsapp_automation_reply_t *event = fsapp_automation_create_event("session-started");
    fsapp_automation_reply_add_number(event, "fps", fps);
    fsapp_automation_reply_add_boolean(event, "paused", g_automation.start_paused);
    fsapp_automation_send_reply(event);
}

void fsemu_automation_on_session_ended(void)
{
    if (!g_automation.enabled) {
        return;
    }
    SDL_LockMutex(g_automation.mutex);
    bool started = g_automation.session_started && !g_automation.session_ended;
    g_automation.session_ended = true;
    const char *reason = "the session has ended";
    cancel_run(reason);
    complete_all(g_automation.pause_waiters, reason, -1);
    complete_all(g_automation.resume_waiters, reason, -1);
    for (const FrameWait &wait : *g_automation.frame_waits) {
        fsapp_automation_cancel_pending(wait.pending, reason);
    }
    g_automation.frame_waits->clear();
    g_automation.paused_frame = -1;
    SDL_UnlockMutex(g_automation.mutex);
    // Synthetic input held over frames is released.
    fsapp_automation_on_session_ended();
    if (started) {
        fsapp_automation_send_reply(fsapp_automation_create_event("session-stopped"));
    }
}

bool fsemu_automation_should_pause(int64_t frame)
{
    if (g_automation.pause_at_start) {
        return true;
    }
    int64_t end = g_automation.run_end;
    return end >= 0 && frame >= end;
}

void fsemu_automation_on_paused(int64_t frame)
{
    if (!g_automation.enabled) {
        return;
    }
    SDL_LockMutex(g_automation.mutex);
    g_automation.pause_at_start = false;
    g_automation.paused_frame = frame;
    int64_t end = g_automation.run_end;
    if (g_automation.run != NULL && end >= 0 && frame >= end) {
        send_done_with_frame(g_automation.run, frame);
        g_automation.run = NULL;
        g_automation.run_end = -1;
        g_automation.run_warp = false;
    }
    complete_all(g_automation.pause_waiters, NULL, frame);
    SDL_UnlockMutex(g_automation.mutex);
}

bool fsemu_automation_run_warps(void)
{
    return g_automation.run_warp;
}

void fsemu_automation_on_resumed(void)
{
    if (!g_automation.enabled) {
        return;
    }
    SDL_LockMutex(g_automation.mutex);
    g_automation.paused_frame = -1;
    complete_all(g_automation.resume_waiters, NULL, fsemu_frame_get_emulated_frame_number());
    SDL_UnlockMutex(g_automation.mutex);
}

void fsemu_automation_on_frame_run(int64_t frame)
{
    if (!g_automation.enabled) {
        return;
    }
    // Synthetic input held over frames (sdl.key.press).
    fsapp_automation_on_frame_run(frame);
    int every = g_automation.frame_events_every;
    if (every > 0 && frame % every == 0) {
        fsapp_automation_reply_t *event = fsapp_automation_create_droppable_event("frame");
        fsapp_automation_reply_add_integer(event, "frame", frame);
        fsapp_automation_send_reply(event);
    }
    SDL_LockMutex(g_automation.mutex);
    std::vector<FrameWait> &waits = *g_automation.frame_waits;
    for (size_t i = 0; i < waits.size();) {
        if (waits[i].frame <= frame) {
            send_done_with_frame(waits[i].pending, frame + 1);
            waits[i] = waits.back();
            waits.pop_back();
        } else {
            i++;
        }
    }
    SDL_UnlockMutex(g_automation.mutex);
}
