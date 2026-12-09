/*
 * The automation channel: an outside program (a test, a script, an AI agent) drives FS-UAE through
 * requests on stdin and replies on stdout, one JSON object per line (JSON Lines). See
 * od-fs/Docs/Development/Automation channel.md for the protocol and the commands.
 *
 * FSUAE_AUTOMATION=stdio turns it on (any other value is logged as unknown, and it stays off; off,
 * nothing reads stdin and nothing else changes). A reader thread reads stdin line by line, parses
 * each request and hands it to the main thread, which dispatches the requests in the order
 * received, each to the callback its command was registered with (fsapp_automation_add_command).
 * Replies go to stdout through the log writer, as channel lines (fs/log.h), in order with the log
 * lines; which log lines go to stdout is set by FSUAE_AUTOMATION_LOG and the log command.
 *
 * The channel is in fsapp so that every module above it can add commands (a module uses only the
 * modules below it): fsapp has
 * status, sync, log and quit, and the modules above register theirs, and status fields, at init.
 *
 * Every request gets exactly one final reply: done (with the command's results as fields), err
 * (with an error text) or cancelled. A command that completes while its callback runs replies
 * there (fsapp_automation_create_done, fsapp_automation_send_error). One that completes later
 * defers its reply (fsapp_automation_defer, which sends ok) and gives the final reply from any
 * thread through the pending reply it got; until then it is pending (status's pending, and the
 * end of stdin waits for it).
 *
 * End of stdin: once stdin is closed and nothing is pending, FS-UAE quits as the quit command
 * does (as closing the host window does).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSAPP_AUTOMATION_H
#define FSAPP_AUTOMATION_H

#include <SDL3/SDL.h>
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// ------------------------------------------------------------------------------------------------
// Lifetime (fsapp and the program's main).

// Reads FSUAE_AUTOMATION and FSUAE_AUTOMATION_LOG and, with the channel on, sets which log lines go
// to stdout, and registers fsapp's commands. Call on the main thread once the log writer runs,
// before the modules register their commands.
void fsapp_automation_init(void);

// Whether the channel is on (FSUAE_AUTOMATION=stdio). Any thread, after fsapp_automation_init.
bool fsapp_automation_is_enabled(void);

// Starts reading stdin, with the channel on. Called by the main loop when it starts
// (fsapp_mainthread_run), so that requests are dispatched from then on.
void fsapp_automation_start(void);

// Stops dispatching: requests read after this, and those read but not yet dispatched, are
// cancelled (reason FSAPP_AUTOMATION_QUIT_REASON). Called when the main loop has ended. The reader
// thread stays blocked in its read until the process exits.
void fsapp_automation_stop(void);

// The commands still pending are cancelled (reason FSAPP_AUTOMATION_QUIT_REASON), so that every
// request has its final reply; a final reply a command gives after this is not sent. Call at quit,
// after the threads that give final replies have ended, before the log stops (FS_QuitLog).
void fsapp_automation_quit(void);

// The reason of the requests cancelled because FS-UAE quits.
#define FSAPP_AUTOMATION_QUIT_REASON "FS-UAE quits"

// The main thread's event handling: takes the channel's own events (requests and markers, which go
// nowhere else) and returns true for them; false for every other event. Called first for every
// event (fs/app/mainthread.cpp's handle_event).
bool fsapp_automation_handle_event(const SDL_Event *event);

// ------------------------------------------------------------------------------------------------
// Commands, for fsapp and the modules above it.

// The types of a command's fields.
typedef enum fsapp_automation_type {
    FSAPP_AUTOMATION_STRING,
    // A JSON number with no fraction (at most 2^53 either way).
    FSAPP_AUTOMATION_INTEGER,
    FSAPP_AUTOMATION_NUMBER,
    FSAPP_AUTOMATION_BOOLEAN,
} fsapp_automation_type_t;

// A field a command takes (its arguments, besides id and cmd).
typedef struct fsapp_automation_field {
    const char *name;
    fsapp_automation_type_t type;
    bool required;
} fsapp_automation_field_t;

// A request being dispatched: valid only while its command's callback runs.
typedef struct fsapp_automation_request fsapp_automation_request_t;

// A command's callback, called on the main thread for each of its requests, in order. It must give
// the request its final reply before it returns, or defer it (fsapp_automation_defer); a callback
// that does neither gets an err sent for it (and a logged error).
typedef void (*fsapp_automation_command_callback_t)(fsapp_automation_request_t *request,
                                                    void *data);

// Registers a command: its name (the request's cmd, such as "run" or "sdl.key.press"; a family's
// commands are registered one by one, and may share a callback, which tells them apart with
// fsapp_automation_request_get_command), the fields it takes (an array ended by an entry with a
// NULL name; NULL for none), and its callback with its data. The requests are checked against the
// fields before the callback is called: an unknown field, a field of the wrong type or a required
// field missing gives an err, as an unknown command does. The fields array must stay valid (a
// static array). A command registered again replaces the earlier one. Call on the main thread (at
// init, before the main loop starts, is best); also works with the channel off.
void fsapp_automation_add_command(const char *command, const fsapp_automation_field_t *fields,
                                  fsapp_automation_command_callback_t callback, void *data);

// The request's command, and the id its replies carry (the client's id, or "L<line>").
const char *fsapp_automation_request_get_command(const fsapp_automation_request_t *request);
const char *fsapp_automation_request_get_id(const fsapp_automation_request_t *request);

// Whether the request has the field, and the field's value (checked against the command's fields,
// so its type is right), or default_value when the request does not have it.
bool fsapp_automation_request_has_field(const fsapp_automation_request_t *request,
                                        const char *name);
const char *fsapp_automation_request_get_string(const fsapp_automation_request_t *request,
                                                const char *name, const char *default_value);
int64_t fsapp_automation_request_get_integer(const fsapp_automation_request_t *request,
                                             const char *name, int64_t default_value);
double fsapp_automation_request_get_number(const fsapp_automation_request_t *request,
                                           const char *name, double default_value);
bool fsapp_automation_request_get_boolean(const fsapp_automation_request_t *request,
                                          const char *name, bool default_value);

// ------------------------------------------------------------------------------------------------
// Replies and events.

// A reply or event being made: create it, add its fields, and send it (which frees it). Every
// function that takes one also takes NULL and then does nothing, so that callers need not check
// whether the channel is on (the event functions return NULL while it is off).
typedef struct fsapp_automation_reply fsapp_automation_reply_t;

// A deferred reply: the final reply of a command that completes after its callback has returned.
typedef struct fsapp_automation_pending fsapp_automation_pending_t;

// Creates the request's done reply, in its command's callback.
fsapp_automation_reply_t *fsapp_automation_create_done(fsapp_automation_request_t *request);

// Sends the request's err reply with the error text (printf-style), in its command's callback.
void fsapp_automation_send_error(fsapp_automation_request_t *request, const char *format, ...)
    SDL_PRINTF_VARARG_FUNC(2);

// Defers the request's final reply, in its command's callback: sends ok, and counts the command
// as pending until the final reply is sent through the returned pending reply, from any thread.
fsapp_automation_pending_t *fsapp_automation_defer(fsapp_automation_request_t *request);

// The final reply of a deferred command, from any thread; each uses up the pending reply (frees
// it once sent), so call exactly one of them, once. done: create it, add fields, send it.
// cancelled: dropped before taking effect (such as when the session ends), with a reason for
// people.
fsapp_automation_reply_t *fsapp_automation_create_pending_done(fsapp_automation_pending_t *pending);
void fsapp_automation_send_pending_error(fsapp_automation_pending_t *pending, const char *format,
                                         ...) SDL_PRINTF_VARARG_FUNC(2);
void fsapp_automation_cancel_pending(fsapp_automation_pending_t *pending, const char *reason);

// Creates an event ({"type": "event", "event": <event>, ...}), from any thread; NULL while the
// channel is off. A droppable event (such as a frame event) is dropped and counted (status's
// dropped_events) when too many are waiting to be written; others are never dropped.
fsapp_automation_reply_t *fsapp_automation_create_event(const char *event);
fsapp_automation_reply_t *fsapp_automation_create_droppable_event(const char *event);

// Adds a field to a reply or event. add_json adds JSON text as it is (it must be valid JSON, such
// as a UI tree), add_integers an array of integers (such as [width, height]).
void fsapp_automation_reply_add_string(fsapp_automation_reply_t *reply, const char *name,
                                       const char *value);
void fsapp_automation_reply_add_integer(fsapp_automation_reply_t *reply, const char *name,
                                        int64_t value);
void fsapp_automation_reply_add_number(fsapp_automation_reply_t *reply, const char *name,
                                       double value);
void fsapp_automation_reply_add_boolean(fsapp_automation_reply_t *reply, const char *name,
                                        bool value);
void fsapp_automation_reply_add_null(fsapp_automation_reply_t *reply, const char *name);
void fsapp_automation_reply_add_integers(fsapp_automation_reply_t *reply, const char *name,
                                         const int64_t *values, int count);
void fsapp_automation_reply_add_json(fsapp_automation_reply_t *reply, const char *name,
                                     const char *json);

// Sends the reply or event (as one line on stdout, after the log lines logged before it) and frees
// it. Any thread.
void fsapp_automation_send_reply(fsapp_automation_reply_t *reply);

// ------------------------------------------------------------------------------------------------
// Helpers for commands.

typedef void (*fsapp_automation_after_events_callback_t)(void *data);

// Calls the callback on the main thread once it has handled every event pushed before this call
// (SDL's queue is in order): a marker event is pushed after them. The sync command uses it, and so
// can a command that pushes input events and is done once the main thread has handled them. Any
// thread, with the channel started.
void fsapp_automation_call_after_events(fsapp_automation_after_events_callback_t callback,
                                        void *data);

// Adds fields to every status reply: the callback is called on the main thread with the done reply
// being made, and adds its fields (fsapp_automation_reply_add_*). The callbacks are called in the
// order they were added, before fsapp's own fields. Call on the main thread, at init.
typedef void (*fsapp_automation_status_callback_t)(fsapp_automation_reply_t *reply, void *data);
void fsapp_automation_add_status_fields(fsapp_automation_status_callback_t callback, void *data);

// The number of pending commands (deferred and not yet given their final reply). Any thread.
int fsapp_automation_get_pending_count(void);

// ------------------------------------------------------------------------------------------------
// The frame number.

// Gives the frame number (GLOSSARY.md) and returns true while an emulation session runs; returns
// false otherwise. Called from any thread.
typedef bool (*fsapp_automation_frame_function_t)(int64_t *frame);

// Sets the function that gives the frame number (fsemu's), so that every done reply sent while a
// session runs has frame (the frame number when it is sent) without fsapp calling up: a done that
// already has frame (a command that knows better) keeps its own. Call on the main thread, at init.
void fsapp_automation_set_frame_function(fsapp_automation_frame_function_t function);

// The frame number now, through that function: true while a session runs, else false (also without
// a function). Any thread.
bool fsapp_automation_get_frame(int64_t *frame);

// The emulation's progress, for commands that count emulated frames (the holds of synthetic input,
// fs/app/automation-input.h): fsemu tells the channel, from the emulation thread, that the frame
// with the frame number has run (the frame number is now frame + 1), and that the session has
// ended. Any thread; cheap while nothing counts frames.
void fsapp_automation_on_frame_run(int64_t frame);
void fsapp_automation_on_session_ended(void);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_AUTOMATION_H */
