/*
 * The automation channel's ui.* commands (fs/app/automation.h): the way from the channel to the UI
 * thread and back, and ui.sync. See od-fs/Docs/Development/Automation channel.md.
 *
 * A ui.* command is registered here, with its fields and an optional capture callback. When the
 * main thread dispatches one of its requests (after every event the requests before it pushed:
 * SDL's queue is in order), the capture callback runs there and may capture what only the host
 * window side has (the surface list, a hit test) as JSON text. The request is then deferred (ok),
 * queued for the UI thread with its arguments and the captured JSON, and the UI thread is woken
 * (a wake reason, so that it runs a UI frame for it).
 *
 * The UI thread takes the queued commands at the start of its next UI frame, before it takes that
 * UI frame's events, so that the events queued before a command (by the main thread, in order) are
 * delivered in the same UI frame or an earlier one; it handles them after fsgui's frame (layout and
 * paint) has run, in fsapp's Python package (fsapp/_automation.py, with the C side in the Python
 * module _fsapp_automation), and the final reply is sent from the UI thread: done with fields,
 * err, or done once the next UI frame's state has been shown in a swap (ui.sync).
 *
 * ui.sync: done once the UI thread has handled everything before it and the UI frame after that
 * has been shown in a swap. UI frames are numbered (fsapp_surface_get_ui_frame), each record
 * carries its UI frame's number to the drawing side, and the drawing side reports the swap that
 * showed it (fsapp_automation_ui_on_record_shown); a UI frame that hands over no record shows the
 * latest record before it (fs/app/uisync.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSAPP_AUTOMATION_UI_H
#define FSAPP_AUTOMATION_UI_H

#include <stdbool.h>
#include <stdint.h>

#include "fs/app/automation.h"

#ifdef __cplusplus
extern "C" {
#endif

// Registers the Python module _fsapp_automation (before Python is initialised) and fsapp's ui.*
// commands (ui.sync, ui.tree and ui.hittest). Called by fsapp_main_init.
void fsapp_automation_ui_init(void);

// A ui.* command's capture callback, on the main thread when its request is dispatched: may set
// *json to JSON text (allocated with SDL_malloc; the channel frees it) with what the UI thread
// needs from the host window side, which the Python handler gets as data (parsed), or leave it
// NULL. Returns true to hand the command to the UI thread; false when it has given the request its
// final reply itself (fsapp_automation_send_error, such as for a bad argument).
typedef bool (*fsapp_automation_ui_capture_t)(fsapp_automation_request_t *request, void *data,
                                              char **json);

// Registers a ui.* command: its name, its fields (as fsapp_automation_add_command; the request's
// fields become the Python handler's arguments) and its capture callback (NULL for none) with its
// data. Its handler is registered on the Python side (fsapp._automation.register_ui_command). Call
// on the main thread, at init.
void fsapp_automation_ui_add_command(const char *command, const fsapp_automation_field_t *fields,
                                     fsapp_automation_ui_capture_t capture, void *data);

// The main thread (the host window side), for capture callbacks: the host window's display scale
// and size and every surface in the stacking order (routing's list, as of the last record applied),
// as JSON text allocated with SDL_malloc: {"scale", "window" (null before the host window exists),
// "surfaces": [{"id", "role", "band", "parent", "rect", "kind", and "visible", "input" and "focus"
// when not at their default}, ...]} back to front (ui.tree's, described on the developer page).
// Ids are the surfaces' addresses, as _fsapp_surface.get_id gives them.
char *fsapp_automation_ui_capture_surfaces(void);

// The UI thread, after each UI frame has handed over its record (or nothing): the ui.sync replies
// waiting for it whose state has been shown already are sent.
void fsapp_automation_ui_on_ui_frame_ended(void);

// The drawing side, after a swap that showed the record handed over by UI frame ui_frame: the
// ui.sync replies waiting for it are sent.
void fsapp_automation_ui_on_record_shown(uint64_t ui_frame, int64_t swap);

// When the main loop has ended (after the drawing side's last swap): the commands still queued for
// the UI thread and the ui.sync replies still waiting are cancelled.
void fsapp_automation_ui_stop(void);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_AUTOMATION_UI_H */
