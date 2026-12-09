/*
 * The automation channel's screenshot command (fs/app/automation.h): the composited window at the
 * next swap, written as PNG, with the swap and the frame number of the emulated frame it shows. See
 * od-fs/Docs/Development/Automation channel.md.
 *
 * The main thread handles the request: it finds the path (the request's, made absolute against the
 * working directory, or a generated name in the screenshots directory), defers the reply (ok),
 * queues the screenshot and requests a frame (so that it completes while idle). Each screenshot
 * requested gets a number; the host window side puts the number of the latest one in the snapshot
 * it writes (fsapp_snapshot_t's screenshots), and the drawing side, before the swap of a frame
 * drawn from a snapshot with screenshots it has not taken yet, reads the back buffer as the GL grab
 * does and hands it here, where the queued screenshots up to that number are written and replied
 * to (done, or err when the file cannot be written). Going through the snapshot means that the
 * screenshot shows a frame whose host window side ran after the request was handled.
 *
 * The modules above fsapp give what fsapp cannot know itself, without fsapp calling up: the
 * screenshots directory (fsemu's) and the frame number of the emulated picture shown.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSAPP_AUTOMATION_SCREENSHOT_H
#define FSAPP_AUTOMATION_SCREENSHOT_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Registers the screenshot command. Called by fsapp_main_init, on the main thread.
void fsapp_automation_screenshot_init(void);

// Gives the directory that screenshots without a path go to (allocated with SDL_malloc; the
// channel frees it), or NULL when there is none. Called on the main thread.
typedef char *(*fsapp_automation_screenshot_dir_function_t)(void);

// Sets the function that gives the screenshots directory (fsemu's: FSEMU_SCREENSHOTS_DIR, else
// Settings.ini's screenshots_output_dir, else the default); without one, or when it gives NULL,
// screenshots without a path go to the working directory. Call on the main thread, at init.
void fsapp_automation_screenshot_set_dir_function(
    fsapp_automation_screenshot_dir_function_t function);

// Gives the frame number of the emulated frame whose picture the frame being drawn shows. Returns
// false outside an emulation session; true in one, with *frame the frame number, or -1 while the
// emulation surface shows no picture. Called on the drawing side, just before a swap.
typedef bool (*fsapp_automation_screenshot_shown_frame_function_t)(int64_t *frame);

// Sets the function that gives the frame number shown (fsemu's). Call on the main thread, at init.
void fsapp_automation_screenshot_set_shown_frame_function(
    fsapp_automation_screenshot_shown_frame_function_t function);

// The number of screenshots requested so far (0 when none), for the snapshot the host window side
// writes. Any thread.
int64_t fsapp_automation_screenshot_get_requested(void);

// The drawing side, before the swap with the swap number: the back buffer as RGBA rows from the
// top (width x height pixels), for the screenshots queued up to the number requested (the
// snapshot's), which are written and replied to.
void fsapp_automation_screenshot_on_swap(int64_t requested, int64_t swap, const uint8_t *rgba,
                                         int width, int height);

// When the main loop has ended (after the drawing side's last swap): the screenshots still queued
// are cancelled.
void fsapp_automation_screenshot_stop(void);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_AUTOMATION_SCREENSHOT_H */
