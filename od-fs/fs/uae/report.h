/*
 * The configuration report's slot: the emulation thread sends the report of the options the session
 * runs with, with the launch whose configuration the session runs with, when it differs from the
 * last one sent, and the UI thread takes the newest. The session's events (outcomes of requests,
 * changes made in the session and warnings, each with its launch) go into the slot with the report
 * made at the same frame boundary, in session order; a frame with events sends its report even when
 * its text is unchanged. A newer report replaces the report in the slot, never the events. Outside
 * a frame (a session's stopped event), events go into the slot without a report.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSUAE_REPORT_H
#define FSUAE_REPORT_H

#include <SDL3/SDL.h>
#include <stddef.h>

#include "fs/app/pyobject.h"

#ifdef __cplusplus
extern "C" {
#endif

// The app event (no payload) that a report put into the empty slot pushes to wake the UI thread;
// _fsuae_main.REPORT_EVENT in Python.
#define FSUAE_REPORT_EVENT "FSUAE_REPORT_SENT"

typedef enum {
    // Equal to the last report sent, of the same launch, with no events: not sent.
    FSUAE_REPORT_UNCHANGED,
    // Put into the empty slot, which woke the UI thread.
    FSUAE_REPORT_WOKE_UI_THREAD,
    // Replaced a report that the UI thread had not taken.
    FSUAE_REPORT_REPLACED,
} fsuae_report_sent_t;

// The kinds of outcome, named as Python's uae.config.session.OutcomeKind.
typedef enum {
    // The request's value is in effect.
    FSUAE_REPORT_OUTCOME_APPLIED,
    // Not done, with a reason; the value is what the session has now.
    FSUAE_REPORT_OUTCOME_REJECTED,
    // Dropped for a newer request before it took effect.
    FSUAE_REPORT_OUTCOME_SUPERSEDED,
    // The command was handled (provisional operations only).
    FSUAE_REPORT_OUTCOME_PROCESSED,
} fsuae_report_outcome_kind_t;

// Adds an outcome of a launch's request for a key to the events, with the value the session has for
// the key now. A NULL value is the key's value in changed_prefs as the report writes it once the
// frame boundary's commands have been handled, filled in then (fsuae_report_fill_values), so that a
// boundary formats the preferences at most once. Emulation thread only.
void fsuae_report_add_outcome(int launch, int request, const char *key,
                              fsuae_report_outcome_kind_t kind, const char *value);

// Adds a rejected outcome, with the value as fsuae_report_add_outcome takes it and the reason
// (printf-style). Emulation thread only.
void fsuae_report_add_rejection(int launch, int request, const char *key, const char *value,
                                SDL_PRINTF_FORMAT_STRING const char *reason_format, ...)
    SDL_PRINTF_VARARG_FUNC(5);

// Adds a change made in the session that no request made to the events: the key's new value and
// what made it. Emulation thread only.
void fsuae_report_add_change(int launch, const char *key, const char *value, const char *cause);

// Adds a session warning to the events: something the user should know and act on while the session
// goes on, with an id (such as "mt32-roms") and the session's title and body, in English, and the
// path it is about ("" for none). The body is one or two plain sentences without paths. A warning
// with an id already added for the launch is not added again. Emulation thread only.
void fsuae_report_add_warning(int launch, const char *id, const char *title, const char *body,
                              const char *path);

// Adds the session's failed event: an emulator plugin's session could not be started, or stopped
// with an error, and why, as a text for the user ("" when it is not known). Before the stopped
// event. Emulation thread only.
void fsuae_report_add_failed(int launch, const char *reason);

// Adds the session's stopped event: the launch's session has stopped on the stop command, and its
// shutdown is complete. Sent outside a frame, with fsuae_report_send_events. Emulation thread only.
void fsuae_report_add_stopped(int launch);

// Whether an outcome added with a NULL value waits for its value. Emulation thread only.
bool fsuae_report_has_values_to_fill(void);

// Fills in the values of the outcomes added with a NULL value from the text of preferences in the
// report's form (a key's last line; "" for a key it does not have). Emulation thread only.
void fsuae_report_fill_values(const char *preferences);

// The number of events added since the last report sent. Emulation thread only.
size_t fsuae_report_get_pending_event_count(void);

// Sends a report (length bytes) of the launch, with the events added since the last report sent,
// unless it is equal to the last one sent, of the same launch, and there are no events: a launch's
// first report is sent even when its text is the last launch's. Emulation thread only.
fsuae_report_sent_t fsuae_report_send(int launch, const char *report, size_t length);

// Sends the events added since the last report sent without a report (outside a frame, where no
// report is made), after the events in the slot; they wake the UI thread as a report does when the
// slot was empty. Emulation thread only.
void fsuae_report_send_events(void);

// take_report_and_events() -> (report, events): the newest report not taken as (launch, text), or
// None, and the events not taken, in session order, each ("outcome", launch, request, key, kind,
// value, reason), ("change", launch, key, value, cause), ("warning", launch, id, title,
// body, path), ("failed", launch, reason) or ("stopped", launch), the kind being "applied",
// "rejected", "superseded" or "processed". Empties the slot.
PyObject *fsuae_report_python_take(PyObject *self, PyObject *args);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSUAE_REPORT_H */
