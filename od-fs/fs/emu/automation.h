/*
 * fsemu's automation commands (fs/app/automation.h; od-fs/Docs/Development/Automation channel.md):
 * pause, resume, run (with warp), wait.frame and events, status's paused, frame and fps, the
 * session's events (session-started, session-stopped) and frame events, sessions that start paused
 * (FSUAE_AUTOMATION_START_PAUSED), the frame number in every done while a
 * session runs (fsemu_frame_get_emulated_frame_number), and for screenshot, the screenshots
 * directory and the frame number of the emulated picture shown (fs/app/automation-screenshot.h).
 *
 * The commands are handled on the main thread; the emulation thread tells this module about the
 * session, each frame run and the pause through the hooks below (fs/emu/frame.cpp), and completes
 * the commands that wait for frames.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSEMU_AUTOMATION_H
#define FSEMU_AUTOMATION_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Registers the commands, the status fields and the frame number with the automation channel. Call
// on the main thread once the channel has been set up (fsapp_automation_init), before the main loop
// starts.
void fsemu_automation_init(void);

#ifdef FSEMU_INTERNAL

// The emulation thread's hooks (fs/emu/frame.cpp). Each costs a few atomic reads per frame while no
// command waits for frames.

// The session's first emulated frame is starting, at fps frames per second.
void fsemu_automation_on_session_started(double fps);

// The session has ended: commands that wait for frames are cancelled.
void fsemu_automation_on_session_ended(void);

// At the start of the frame with the frame number, before the pause check: whether a run has run
// its frames, or the session starts paused, so that the emulation pauses at this frame's start.
bool fsemu_automation_should_pause(int64_t frame);

// Whether a run with warp is in progress (fsemu_frame_warping; any thread, an atomic read).
bool fsemu_automation_run_warps(void);

// The emulation is paused at the start of the frame with the frame number (it has not run), and
// resumed again.
void fsemu_automation_on_paused(int64_t frame);
void fsemu_automation_on_resumed(void);

// The frame with the frame number has run (the frame number is now frame + 1).
void fsemu_automation_on_frame_run(int64_t frame);

#endif // FSEMU_INTERNAL

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSEMU_AUTOMATION_H */
