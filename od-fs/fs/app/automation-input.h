/*
 * The automation channel's synthetic input (fs/app/automation.h; od-fs/Docs/Development/Automation
 * channel.md): the sdl commands, SDL events pushed as real ones are (fs/app/synthetic.h), through
 * the shortcuts, routing, focus, navigation and the emulation's input mapping: sdl.key.down,
 * sdl.key.up, sdl.key.press, sdl.text, sdl.mouse.move, sdl.mouse.move_by, sdl.mouse.down,
 * sdl.mouse.up and sdl.mouse.click; and grab, the input grab (fs/app/input.h), and status's grab.
 *
 * Each command is done once the main thread has handled its events (a marker after them,
 * fsapp_automation_call_after_events). A press or a click is held (fsapp_automation_input_hold)
 * and then released, and is done after the release; when the session ends, the holds are over and
 * the keys held down with sdl.key.down are released too. The modifiers of key events are those of
 * the keys the channel holds down. Mouse positions are host window pixels, sent in window
 * coordinates (fsapp_main_convert_to_window_position), and button presses have SDL's click count
 * (fs/app/clicks.h). All of it runs on the main thread, but for the holds' counting of frames.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSAPP_AUTOMATION_INPUT_H
#define FSAPP_AUTOMATION_INPUT_H

#include <SDL3/SDL.h>
#include <stdint.h>

#include "fs/app/automation.h"

#ifdef __cplusplus
extern "C" {
#endif

// How long a press is held by default while a session runs: emulated frames run.
#define FSAPP_AUTOMATION_INPUT_HOLD_FRAMES 2

// How long a press is held without a session: host time, in nanoseconds (50 ms).
#define FSAPP_AUTOMATION_INPUT_HOLD_NS SDL_MS_TO_NS(50)

// Registers the sdl commands with the channel. Call on the main thread at init (also works with
// the channel off).
void fsapp_automation_input_init(void);

// Holds something pressed (a key, later a mouse button), and calls release on the main thread when
// the hold is over: while a session runs, once frames emulated frames have run from the frame now
// (counted while the emulation runs or steps with run, not while it is paused), so that the
// emulation sees the press; without a session, after FSAPP_AUTOMATION_INPUT_HOLD_NS of host time.
// When the session ends, holds that count frames are over at once. Call on the main thread, once
// the main thread has handled the press (from the callback of fsapp_automation_call_after_events
// after it), so that the frames count from when the press took effect; frames is 1 or more.
void fsapp_automation_input_hold(int64_t frames, fsapp_automation_after_events_callback_t release,
                                 void *data);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_AUTOMATION_INPUT_H */
