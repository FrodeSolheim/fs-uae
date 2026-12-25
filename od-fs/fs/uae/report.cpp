/*
 * The configuration report's slot (see fs/uae/report.h).
 *
 * The emulation thread keeps the last report it sent and compares each new one with it, so that an
 * equal report costs a comparison only. A changed report, or one of another launch, is copied once,
 * with its launch, into a report that the last report sent and the slot share; it is never changed.
 * The events of a frame are kept on the emulation thread until the frame's report is sent, and then
 * moved to the end of the slot's events; each is logged when it is added, or, after an outcome that
 * waits for its value, when the values are filled in. The ids of the warnings added for the launch
 * are kept, so that each is added once per launch. The slot holds one report and the events not
 * taken behind a mutex; the UI thread takes both when woken, and a report sent before then replaces
 * the report. Events sent outside a frame go into the slot without a report.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include <Python.h>

#include "fs/uae/report.h"

#include <SDL3/SDL.h>

#include <memory>
#include <set>
#include <string>
#include <vector>

#include "fs/trace.h"
#include "fs/app/events.h"
#include "fs/emu/frame.h"

namespace
{

// A report's text and the launch it is of.
struct launch_report {
    int launch;
    std::string text;
};

// Shared by the last report sent and the slot.
typedef std::shared_ptr<const launch_report> shared_launch_report;

enum session_event_type {
    SESSION_EVENT_OUTCOME,
    SESSION_EVENT_CHANGE,
    SESSION_EVENT_WARNING,
    SESSION_EVENT_FAILED,
    SESSION_EVENT_STOPPED,
};

// An outcome of a request, a change made in the session, a warning, the session's failed event or
// its stopped event; each sets only its own fields.
struct session_event {
    session_event_type type;
    int launch;
    // An outcome's and a change's.
    std::string key = {};
    std::string value = {};
    // An outcome's.
    int request = 0;
    fsuae_report_outcome_kind_t kind = FSUAE_REPORT_OUTCOME_APPLIED;
    // An outcome's value that fsuae_report_fill_values fills in.
    bool value_to_fill = false;
    std::string reason = {};
    // A change's.
    std::string cause = {};
    // A warning's; a failed event has only a body.
    std::string id = {};
    std::string title = {};
    std::string body = {};
    std::string path = {};
};

} // namespace

static struct {
    // Emulation thread only.
    shared_launch_report last_sent;
    std::vector<session_event> pending;
    // The pending events from this one on are not logged yet: the first waits for its value.
    size_t first_unlogged;
    // The launch the warnings were last added for, and their ids.
    int warned_launch;
    std::set<std::string> warned_ids;
    // The slot, behind the mutex: the report not taken yet, or null, and the events not taken.
    shared_launch_report slot;
    std::vector<session_event> events;
} fsuae_report;

static SDL_Mutex *fsuae_report_get_mutex(void)
{
    static SDL_Mutex *mutex = SDL_CreateMutex();
    return mutex;
}

static const char *fsuae_report_outcome_name(fsuae_report_outcome_kind_t kind)
{
    switch (kind) {
    case FSUAE_REPORT_OUTCOME_APPLIED:
        return "applied";
    case FSUAE_REPORT_OUTCOME_REJECTED:
        return "rejected";
    case FSUAE_REPORT_OUTCOME_SUPERSEDED:
        return "superseded";
    case FSUAE_REPORT_OUTCOME_PROCESSED:
        return "processed";
    }
    return "unknown";
}

static void fsuae_report_log_event(const session_event &event)
{
    const char *value = event.value.c_str();
    if (event.type == SESSION_EVENT_STOPPED) {
        SDL_Log("Session event: frame %d, launch %d, session stopped", fsemu_frame_get_number(),
                event.launch);
        return;
    }
    if (event.type == SESSION_EVENT_FAILED) {
        SDL_Log("Session event: frame %d, launch %d, session failed: %s", fsemu_frame_get_number(),
                event.launch, event.body.c_str());
        return;
    }
    if (event.type == SESSION_EVENT_WARNING) {
        SDL_Log("Session event: frame %d, launch %d, warning %s: %s: %s", fsemu_frame_get_number(),
                event.launch, event.id.c_str(), event.title.c_str(), event.body.c_str());
        return;
    }
    if (event.type == SESSION_EVENT_CHANGE) {
        SDL_Log("Session event: frame %d, launch %d, change made in the session (%s): %s = \"%s\"",
                fsemu_frame_get_number(), event.launch, event.cause.c_str(), event.key.c_str(),
                value);
        return;
    }
    const char *reason = event.reason.c_str();
    SDL_Log("Session event: frame %d, launch %d, outcome of request %d: %s %s, value \"%s\"%s%s",
            fsemu_frame_get_number(), event.launch, event.request, event.key.c_str(),
            fsuae_report_outcome_name(event.kind), value, reason[0] ? ", reason: " : "", reason);
}

// Logs the pending events up to the first that waits for its value, so that the log has them in
// session order.
static void fsuae_report_log_ready_events(void)
{
    std::vector<session_event> &pending = fsuae_report.pending;
    size_t &first = fsuae_report.first_unlogged;
    while (first < pending.size() && !pending[first].value_to_fill) {
        fsuae_report_log_event(pending[first]);
        first++;
    }
}

static void fsuae_report_add_event(session_event &&event)
{
    fsuae_report.pending.push_back(std::move(event));
    fsuae_report_log_ready_events();
}

void fsuae_report_add_outcome(int launch, int request, const char *key,
                              fsuae_report_outcome_kind_t kind, const char *value)
{
    fsuae_report_add_event(session_event{.type = SESSION_EVENT_OUTCOME,
                                         .launch = launch,
                                         .key = key,
                                         .value = value ? value : "",
                                         .request = request,
                                         .kind = kind,
                                         .value_to_fill = value == NULL});
}

void fsuae_report_add_rejection(int launch, int request, const char *key, const char *value,
                                const char *reason_format, ...)
{
    char *reason = NULL;
    va_list args;
    va_start(args, reason_format);
    if (SDL_vasprintf(&reason, reason_format, args) < 0) {
        reason = NULL;
    }
    va_end(args);
    fsuae_report_add_event(session_event{.type = SESSION_EVENT_OUTCOME,
                                         .launch = launch,
                                         .key = key,
                                         .value = value ? value : "",
                                         .request = request,
                                         .kind = FSUAE_REPORT_OUTCOME_REJECTED,
                                         .value_to_fill = value == NULL,
                                         .reason = reason ? reason : reason_format});
    SDL_free(reason);
}

void fsuae_report_add_change(int launch, const char *key, const char *value, const char *cause)
{
    fsuae_report_add_event(session_event{.type = SESSION_EVENT_CHANGE,
                                         .launch = launch,
                                         .key = key,
                                         .value = value ? value : "",
                                         .cause = cause ? cause : ""});
}

void fsuae_report_add_warning(int launch, const char *id, const char *title, const char *body,
                              const char *path)
{
    if (launch != fsuae_report.warned_launch) {
        fsuae_report.warned_launch = launch;
        fsuae_report.warned_ids.clear();
    }
    if (!fsuae_report.warned_ids.insert(id).second) {
        return;
    }
    fsuae_report_add_event(session_event{.type = SESSION_EVENT_WARNING,
                                         .launch = launch,
                                         .id = id,
                                         .title = title ? title : "",
                                         .body = body ? body : "",
                                         .path = path ? path : ""});
}

void fsuae_report_add_failed(int launch, const char *reason)
{
    fsuae_report_add_event(
        session_event{.type = SESSION_EVENT_FAILED, .launch = launch, .body = reason});
}

void fsuae_report_add_stopped(int launch)
{
    fsuae_report_add_event(session_event{.type = SESSION_EVENT_STOPPED, .launch = launch});
}

bool fsuae_report_has_values_to_fill(void)
{
    return fsuae_report.first_unlogged < fsuae_report.pending.size();
}

// The key's last value in preferences in the report's form, or "".
static std::string fsuae_report_find_value(const char *preferences, const std::string &key)
{
    std::string value;
    for (const char *line = preferences; *line;) {
        const char *end = SDL_strchr(line, '\n');
        if (end == NULL) {
            end = line + SDL_strlen(line);
        }
        if ((size_t)(end - line) > key.size() && SDL_strncmp(line, key.c_str(), key.size()) == 0 &&
            line[key.size()] == '=') {
            value.assign(line + key.size() + 1, end);
        }
        line = *end ? end + 1 : end;
    }
    return value;
}

void fsuae_report_fill_values(const char *preferences)
{
    std::vector<session_event> &pending = fsuae_report.pending;
    for (size_t i = fsuae_report.first_unlogged; i < pending.size(); i++) {
        if (pending[i].value_to_fill) {
            pending[i].value = fsuae_report_find_value(preferences, pending[i].key);
            pending[i].value_to_fill = false;
        }
    }
    fsuae_report_log_ready_events();
}

size_t fsuae_report_get_pending_event_count(void)
{
    return fsuae_report.pending.size();
}

// What the slot held before fsuae_report_move_to_slot.
struct slot_before_move {
    bool had_report;
    bool had_events;
};

// Moves the pending events into the slot, after the events there (an outcome still waiting for its
// value gets an empty one), with the last report sent when with_report. Emulation thread only.
static slot_before_move fsuae_report_move_to_slot(bool with_report)
{
    if (fsuae_report_has_values_to_fill()) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "Outcomes sent before their values were filled in");
        fsuae_report_fill_values("");
    }
    fsuae_report.first_unlogged = 0;

    SDL_Mutex *mutex = fsuae_report_get_mutex();
    SDL_LockMutex(mutex);
    slot_before_move before = {fsuae_report.slot != nullptr, !fsuae_report.events.empty()};
    if (with_report) {
        fsuae_report.slot = fsuae_report.last_sent;
    }
    if (fsuae_report.events.empty()) {
        fsuae_report.events.swap(fsuae_report.pending);
    } else {
        for (session_event &event : fsuae_report.pending) {
            fsuae_report.events.push_back(std::move(event));
        }
    }
    SDL_UnlockMutex(mutex);
    fsuae_report.pending.clear();
    return before;
}

fsuae_report_sent_t fsuae_report_send(int launch, const char *report, size_t length)
{
    const shared_launch_report &last_sent = fsuae_report.last_sent;
    bool unchanged = last_sent && last_sent->launch == launch && last_sent->text.size() == length &&
                     SDL_memcmp(last_sent->text.data(), report, length) == 0;
    if (unchanged && fsuae_report.pending.empty()) {
        return FSUAE_REPORT_UNCHANGED;
    }
    if (!unchanged) {
        fsuae_report.last_sent = std::make_shared<const launch_report>(
            launch_report{launch, std::string(report, length)});
    }
    // The slot's events are taken with its report. A slot with events and no report (sent outside
    // a frame) has woken the UI thread already; waking it again is harmless (its take finds this
    // report with them, or an empty slot).
    if (fsuae_report_move_to_slot(true).had_report) {
        return FSUAE_REPORT_REPLACED;
    }
    fsapp_events_push(FSUAE_REPORT_EVENT, NULL, NULL, 0, 0, 0.0f, 0.0f);
    return FSUAE_REPORT_WOKE_UI_THREAD;
}

void fsuae_report_send_events(void)
{
    if (fsuae_report.pending.empty()) {
        return;
    }
    slot_before_move before = fsuae_report_move_to_slot(false);
    if (!before.had_report && !before.had_events) {
        fsapp_events_push(FSUAE_REPORT_EVENT, NULL, NULL, 0, 0, 0.0f, 0.0f);
    }
}

// Text from the session (a path may not be UTF-8), decoded with replacement characters.
static PyObject *fsuae_report_python_text(const std::string &text)
{
    return PyUnicode_DecodeUTF8(text.data(), (Py_ssize_t)text.size(), "replace");
}

static PyObject *fsuae_report_python_warning(const session_event &event)
{
    PyObject *id = fsuae_report_python_text(event.id);
    PyObject *title = fsuae_report_python_text(event.title);
    PyObject *body = fsuae_report_python_text(event.body);
    PyObject *path = fsuae_report_python_text(event.path);
    if (id == NULL || title == NULL || body == NULL || path == NULL) {
        Py_XDECREF(id);
        Py_XDECREF(title);
        Py_XDECREF(body);
        Py_XDECREF(path);
        return NULL;
    }
    return Py_BuildValue("(siNNNN)", "warning", event.launch, id, title, body, path);
}

static PyObject *fsuae_report_python_event(const session_event &event)
{
    if (event.type == SESSION_EVENT_STOPPED) {
        return Py_BuildValue("(si)", "stopped", event.launch);
    }
    if (event.type == SESSION_EVENT_FAILED) {
        PyObject *reason = fsuae_report_python_text(event.body);
        return reason == NULL ? NULL : Py_BuildValue("(siN)", "failed", event.launch, reason);
    }
    if (event.type == SESSION_EVENT_WARNING) {
        return fsuae_report_python_warning(event);
    }
    PyObject *key = fsuae_report_python_text(event.key);
    PyObject *value = fsuae_report_python_text(event.value);
    bool outcome = event.type == SESSION_EVENT_OUTCOME;
    // A rejection's reason, or a change's cause.
    PyObject *why = fsuae_report_python_text(outcome ? event.reason : event.cause);
    if (key == NULL || value == NULL || why == NULL) {
        Py_XDECREF(key);
        Py_XDECREF(value);
        Py_XDECREF(why);
        return NULL;
    }
    if (outcome) {
        return Py_BuildValue("(siiNsNN)", "outcome", event.launch, event.request, key,
                             fsuae_report_outcome_name(event.kind), value, why);
    }
    return Py_BuildValue("(siNNN)", "change", event.launch, key, value, why);
}

PyObject *fsuae_report_python_take(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":take_report_and_events")) {
        return NULL;
    }
    std::vector<session_event> events;
    SDL_Mutex *mutex = fsuae_report_get_mutex();
    SDL_LockMutex(mutex);
    shared_launch_report report = std::move(fsuae_report.slot);
    events.swap(fsuae_report.events);
    SDL_UnlockMutex(mutex);

    PyObject *list = PyList_New((Py_ssize_t)events.size());
    if (list == NULL) {
        return NULL;
    }
    for (size_t i = 0; i < events.size(); i++) {
        PyObject *event = fsuae_report_python_event(events[i]);
        if (event == NULL) {
            Py_DECREF(list);
            return NULL;
        }
        PyList_SET_ITEM(list, (Py_ssize_t)i, event);
    }
    if (!report) {
        return Py_BuildValue("(ON)", Py_None, list);
    }
    if (FS_IsTraceEnabled()) {
        FS_AddTraceInstant("configuration report taken", (int64_t)SDL_GetTicksNS(),
                           FS_TRACE_NO_FRAME, "bytes", (int64_t)report->text.size());
    }
    PyObject *text = fsuae_report_python_text(report->text);
    if (text == NULL) {
        Py_DECREF(list);
        return NULL;
    }
    return Py_BuildValue("((iN)N)", report->launch, text, list);
}
