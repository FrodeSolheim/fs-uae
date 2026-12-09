/*
 * The automation channel (see fs/app/automation.h): the reader thread, dispatching on the main
 * thread, replies through the log writer, the pending count and the end of stdin, and fsapp's own
 * commands (status, sync, log and quit). The protocol itself (lines, parsing, checking and making
 * replies) is in fs/app/automation-protocol.cpp.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/app/automation.h"

#include <SDL3/SDL.h>

#include <atomic>
#include <map>
#include <set>
#include <string>
#include <vector>

#include "fs/log.h"
#include "fs/app/automation-protocol.h"
#include "fs/app/input.h"
#include "fs/app/main.h"
#include "fs/app/pixels.h"

#ifdef _WIN32
#include <windows.h>
#else
#include <errno.h>
#include <unistd.h>
#endif

#define AUTOMATION_VARIABLE "FSUAE_AUTOMATION"
#define AUTOMATION_LOG_VARIABLE "FSUAE_AUTOMATION_LOG"

// The channel's events on the main thread (the user event's code).
enum {
    // data1: a parsed line (fsapp_automation_protocol_parsed_t), to dispatch.
    AUTOMATION_EVENT_REQUEST = 1,
    // data1: an AfterEvents, whose callback is called.
    AUTOMATION_EVENT_AFTER_EVENTS,
    // stdin has ended (or could not be read).
    AUTOMATION_EVENT_END_OF_INPUT,
    // The pending count has gone to 0: check the end of stdin again.
    AUTOMATION_EVENT_CHECK_END,
};

namespace
{

struct Command {
    std::vector<fsapp_automation_protocol_field_t> fields;
    fsapp_automation_command_callback_t callback;
    void *data;
};

struct StatusFields {
    fsapp_automation_status_callback_t callback;
    void *data;
};

struct AfterEvents {
    fsapp_automation_after_events_callback_t callback;
    void *data;
};

} // namespace

struct fsapp_automation_request {
    const fsapp_automation_protocol_parsed_t *parsed;
    // Whether the final reply has been sent, or deferred.
    bool replied;
};

struct fsapp_automation_pending {
    std::string id;
    // Cancelled at quit (fsapp_automation_quit): the final reply its command gives later is not
    // sent.
    bool cancelled_at_quit;
};

struct fsapp_automation_reply {
    cJSON *object;
    // For a deferred command's final reply: the pending reply it uses up.
    fsapp_automation_pending_t *pending;
    bool droppable;
};

static struct {
    bool enabled;
    // What fsapp_automation_init found wrong in the variables, logged by fsapp_automation_start.
    char warning[256];
    // The event type of the channel's events (0 until the channel starts), and whether the main
    // loop has ended (requests are dropped from then on); both read on the reader thread too.
    SDL_AtomicU32 event_type;
    SDL_AtomicInt stopped;
    // Main thread only: the commands, the status fields, whether stdin has ended, and whether the
    // end of stdin has asked to quit.
    std::map<std::string, Command> *commands;
    std::vector<StatusFields> *status_fields;
    bool input_ended;
    bool quit_asked;
    // Commands deferred and not yet given their final reply: their count, and (guarded by
    // pending_mutex) their pending replies, which fsapp_automation_quit cancels.
    SDL_AtomicInt pending;
    SDL_Mutex *pending_mutex;
    std::set<fsapp_automation_pending_t *> *pending_set;
    // Gives the frame number for done replies (fsapp_automation_set_frame_function), or NULL.
    std::atomic<fsapp_automation_frame_function_t> frame_function;
} g_automation;

// ------------------------------------------------------------------------------------------------
// Replies.

static fsapp_automation_reply_t *create_reply(const char *type, const char *id)
{
    fsapp_automation_reply_t *reply = new fsapp_automation_reply_t();
    reply->object = fsapp_automation_protocol_create_reply(type, id);
    reply->pending = NULL;
    reply->droppable = false;
    return reply;
}

static void push_event(Sint32 code, void *data)
{
    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_GetAtomicU32(&g_automation.event_type);
    event.user.code = code;
    event.user.data1 = data;
    if (event.type == 0 || !SDL_PushEvent(&event)) {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] Could not push an event: %s",
                     event.type == 0 ? "the channel has not started" : SDL_GetError());
    }
}

// Every done while a session runs has frame: the frame number now, unless the command added its
// own.
static void add_frame_to_done(fsapp_automation_reply_t *reply)
{
    fsapp_automation_frame_function_t function = g_automation.frame_function;
    if (function == NULL) {
        return;
    }
    const cJSON *type = cJSON_GetObjectItemCaseSensitive(reply->object, "type");
    if (!cJSON_IsString(type) || SDL_strcmp(type->valuestring, "done") != 0 ||
        cJSON_GetObjectItemCaseSensitive(reply->object, "frame") != NULL) {
        return;
    }
    int64_t frame;
    if (function(&frame)) {
        fsapp_automation_reply_add_integer(reply, "frame", frame);
    }
}

void fsapp_automation_set_frame_function(fsapp_automation_frame_function_t function)
{
    g_automation.frame_function = function;
}

bool fsapp_automation_get_frame(int64_t *frame)
{
    fsapp_automation_frame_function_t function = g_automation.frame_function;
    return function != NULL && function(frame);
}

// A deferred command's final reply is being sent: returns false (and frees the pending reply) when
// it was cancelled at quit, so that the request does not get a second final reply.
static bool take_pending(fsapp_automation_pending_t *pending)
{
    SDL_LockMutex(g_automation.pending_mutex);
    bool cancelled = pending->cancelled_at_quit;
    if (!cancelled) {
        g_automation.pending_set->erase(pending);
    }
    SDL_UnlockMutex(g_automation.pending_mutex);
    if (cancelled) {
        delete pending;
    }
    return !cancelled;
}

void fsapp_automation_send_reply(fsapp_automation_reply_t *reply)
{
    if (reply == NULL) {
        return;
    }
    if (reply->pending != NULL && !take_pending(reply->pending)) {
        cJSON_Delete(reply->object);
        delete reply;
        return;
    }
    add_frame_to_done(reply);
    char *line = fsapp_automation_protocol_format_reply(reply->object);
    if (line != NULL) {
        if (reply->droppable) {
            FS_QueueDroppableChannelLine(line);
        } else {
            FS_QueueChannelLine(line);
        }
        cJSON_free(line);
    } else {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] Could not format a reply");
    }
    if (reply->pending != NULL) {
        delete reply->pending;
        // The last pending command has its final reply: the end of stdin may be waiting for it.
        if (SDL_AddAtomicInt(&g_automation.pending, -1) == 1) {
            push_event(AUTOMATION_EVENT_CHECK_END, NULL);
        }
    }
    cJSON_Delete(reply->object);
    delete reply;
}

fsapp_automation_reply_t *fsapp_automation_create_done(fsapp_automation_request_t *request)
{
    SDL_assert(!request->replied);
    request->replied = true;
    return create_reply("done", request->parsed->id);
}

static void reply_error_v(const char *id, fsapp_automation_pending_t *pending, const char *format,
                          va_list args)
{
    char *error = NULL;
    if (SDL_vasprintf(&error, format, args) < 0) {
        error = NULL;
    }
    fsapp_automation_reply_t *reply = create_reply("err", id);
    reply->pending = pending;
    fsapp_automation_reply_add_string(reply, "error", error != NULL ? error : format);
    SDL_free(error);
    fsapp_automation_send_reply(reply);
}

void fsapp_automation_send_error(fsapp_automation_request_t *request, const char *format, ...)
{
    SDL_assert(!request->replied);
    request->replied = true;
    va_list args;
    va_start(args, format);
    reply_error_v(request->parsed->id, NULL, format, args);
    va_end(args);
}

fsapp_automation_pending_t *fsapp_automation_defer(fsapp_automation_request_t *request)
{
    SDL_assert(!request->replied);
    request->replied = true;
    fsapp_automation_pending_t *pending = new fsapp_automation_pending_t();
    pending->id = request->parsed->id;
    pending->cancelled_at_quit = false;
    SDL_LockMutex(g_automation.pending_mutex);
    g_automation.pending_set->insert(pending);
    SDL_UnlockMutex(g_automation.pending_mutex);
    SDL_AddAtomicInt(&g_automation.pending, 1);
    fsapp_automation_send_reply(create_reply("ok", request->parsed->id));
    return pending;
}

fsapp_automation_reply_t *fsapp_automation_create_pending_done(fsapp_automation_pending_t *pending)
{
    fsapp_automation_reply_t *reply = create_reply("done", pending->id.c_str());
    reply->pending = pending;
    return reply;
}

void fsapp_automation_send_pending_error(fsapp_automation_pending_t *pending, const char *format,
                                         ...)
{
    std::string id = pending->id;
    va_list args;
    va_start(args, format);
    reply_error_v(id.c_str(), pending, format, args);
    va_end(args);
}

void fsapp_automation_cancel_pending(fsapp_automation_pending_t *pending, const char *reason)
{
    fsapp_automation_reply_t *reply = create_reply("cancelled", pending->id.c_str());
    reply->pending = pending;
    fsapp_automation_reply_add_string(reply, "reason", reason);
    fsapp_automation_send_reply(reply);
}

static fsapp_automation_reply_t *create_event(const char *event, bool droppable)
{
    if (!g_automation.enabled) {
        return NULL;
    }
    fsapp_automation_reply_t *reply = create_reply("event", NULL);
    reply->droppable = droppable;
    fsapp_automation_reply_add_string(reply, "event", event);
    return reply;
}

fsapp_automation_reply_t *fsapp_automation_create_event(const char *event)
{
    return create_event(event, false);
}

fsapp_automation_reply_t *fsapp_automation_create_droppable_event(const char *event)
{
    return create_event(event, true);
}

void fsapp_automation_reply_add_string(fsapp_automation_reply_t *reply, const char *name,
                                       const char *value)
{
    if (reply != NULL) {
        cJSON_AddStringToObject(reply->object, name, value);
    }
}

void fsapp_automation_reply_add_integer(fsapp_automation_reply_t *reply, const char *name,
                                        int64_t value)
{
    if (reply != NULL) {
        cJSON_AddNumberToObject(reply->object, name, (double)value);
    }
}

void fsapp_automation_reply_add_number(fsapp_automation_reply_t *reply, const char *name,
                                       double value)
{
    if (reply != NULL) {
        cJSON_AddNumberToObject(reply->object, name, value);
    }
}

void fsapp_automation_reply_add_boolean(fsapp_automation_reply_t *reply, const char *name,
                                        bool value)
{
    if (reply != NULL) {
        cJSON_AddBoolToObject(reply->object, name, value);
    }
}

void fsapp_automation_reply_add_null(fsapp_automation_reply_t *reply, const char *name)
{
    if (reply != NULL) {
        cJSON_AddNullToObject(reply->object, name);
    }
}

void fsapp_automation_reply_add_integers(fsapp_automation_reply_t *reply, const char *name,
                                         const int64_t *values, int count)
{
    if (reply == NULL) {
        return;
    }
    cJSON *array = cJSON_AddArrayToObject(reply->object, name);
    for (int i = 0; array != NULL && i < count; i++) {
        cJSON_AddItemToArray(array, cJSON_CreateNumber((double)values[i]));
    }
}

void fsapp_automation_reply_add_json(fsapp_automation_reply_t *reply, const char *name,
                                     const char *json)
{
    if (reply != NULL) {
        cJSON_AddRawToObject(reply->object, name, json);
    }
}

int fsapp_automation_get_pending_count(void)
{
    return SDL_GetAtomicInt(&g_automation.pending);
}

// ------------------------------------------------------------------------------------------------
// Requests.

const char *fsapp_automation_request_get_command(const fsapp_automation_request_t *request)
{
    return request->parsed->command;
}

const char *fsapp_automation_request_get_id(const fsapp_automation_request_t *request)
{
    return request->parsed->id;
}

static const cJSON *get_field(const fsapp_automation_request_t *request, const char *name)
{
    return cJSON_GetObjectItemCaseSensitive(request->parsed->object, name);
}

bool fsapp_automation_request_has_field(const fsapp_automation_request_t *request, const char *name)
{
    return get_field(request, name) != NULL;
}

const char *fsapp_automation_request_get_string(const fsapp_automation_request_t *request,
                                                const char *name, const char *default_value)
{
    const cJSON *value = get_field(request, name);
    return cJSON_IsString(value) ? value->valuestring : default_value;
}

int64_t fsapp_automation_request_get_integer(const fsapp_automation_request_t *request,
                                             const char *name, int64_t default_value)
{
    const cJSON *value = get_field(request, name);
    return cJSON_IsNumber(value) ? (int64_t)value->valuedouble : default_value;
}

double fsapp_automation_request_get_number(const fsapp_automation_request_t *request,
                                           const char *name, double default_value)
{
    const cJSON *value = get_field(request, name);
    return cJSON_IsNumber(value) ? value->valuedouble : default_value;
}

bool fsapp_automation_request_get_boolean(const fsapp_automation_request_t *request,
                                          const char *name, bool default_value)
{
    const cJSON *value = get_field(request, name);
    return cJSON_IsBool(value) ? cJSON_IsTrue(value) : default_value;
}

void fsapp_automation_add_command(const char *command, const fsapp_automation_field_t *fields,
                                  fsapp_automation_command_callback_t callback, void *data)
{
    static_assert((int)FSAPP_AUTOMATION_STRING == (int)FSAPP_AUTOMATION_PROTOCOL_STRING &&
                      (int)FSAPP_AUTOMATION_INTEGER == (int)FSAPP_AUTOMATION_PROTOCOL_INTEGER &&
                      (int)FSAPP_AUTOMATION_NUMBER == (int)FSAPP_AUTOMATION_PROTOCOL_NUMBER &&
                      (int)FSAPP_AUTOMATION_BOOLEAN == (int)FSAPP_AUTOMATION_PROTOCOL_BOOLEAN,
                  "the field types are the protocol's");
    if (g_automation.commands == NULL) {
        // Never deleted: registered once, for the program's lifetime.
        g_automation.commands = new std::map<std::string, Command>();
    }
    Command &entry = (*g_automation.commands)[command];
    entry.fields.clear();
    for (const fsapp_automation_field_t *field = fields; field != NULL && field->name != NULL;
         field++) {
        entry.fields.push_back(
            {field->name, (fsapp_automation_protocol_type_t)field->type, field->required});
    }
    entry.callback = callback;
    entry.data = data;
}

void fsapp_automation_add_status_fields(fsapp_automation_status_callback_t callback, void *data)
{
    if (g_automation.status_fields == NULL) {
        g_automation.status_fields = new std::vector<StatusFields>();
    }
    g_automation.status_fields->push_back({callback, data});
}

// Dispatches a parsed line on the main thread: an err for a line that is not a request, an unknown
// command or wrong fields, else the command's callback.
static void dispatch(const fsapp_automation_protocol_parsed_t *parsed)
{
    if (parsed->kind == FSAPP_AUTOMATION_PROTOCOL_IGNORED) {
        return;
    }
    fsapp_automation_request_t request = {parsed, false};
    if (parsed->kind == FSAPP_AUTOMATION_PROTOCOL_ERROR) {
        fsapp_automation_send_error(&request, "%s", parsed->error);
        return;
    }
    const Command *found = NULL;
    if (g_automation.commands != NULL) {
        auto entry = g_automation.commands->find(parsed->command);
        if (entry != g_automation.commands->end()) {
            found = &entry->second;
        }
    }
    if (found == NULL) {
        fsapp_automation_send_error(&request, "unknown command: %s", parsed->command);
        return;
    }
    const Command &command = *found;
    char *error = fsapp_automation_protocol_check_fields(parsed->object, command.fields.data(),
                                                         (int)command.fields.size());
    if (error != NULL) {
        fsapp_automation_send_error(&request, "%s", error);
        cJSON_free(error);
        return;
    }
    command.callback(&request, command.data);
    if (!request.replied) {
        // REVIEW: A bug in the command; the client gets an err rather than waiting forever.
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] The command %s gave no reply",
                     parsed->command);
        fsapp_automation_send_error(&request, "%s gave no reply", parsed->command);
    }
}

// A line read once the main loop has ended: a request gets cancelled (its final reply), as it
// never takes effect. Any thread.
static void cancel_parsed(const fsapp_automation_protocol_parsed_t *parsed)
{
    if (parsed->kind == FSAPP_AUTOMATION_PROTOCOL_IGNORED) {
        return;
    }
    fsapp_automation_reply_t *reply = create_reply("cancelled", parsed->id);
    fsapp_automation_reply_add_string(reply, "reason", FSAPP_AUTOMATION_QUIT_REASON);
    fsapp_automation_send_reply(reply);
}

// Quits once stdin has ended and nothing is pending (main thread).
static void check_end_of_input(void)
{
    if (!g_automation.input_ended || g_automation.quit_asked ||
        SDL_GetAtomicInt(&g_automation.pending) > 0) {
        return;
    }
    g_automation.quit_asked = true;
    SDL_Log("[AUTO] stdin has ended and nothing is pending: quitting");
    fsapp_main_quit();
}

bool fsapp_automation_handle_event(const SDL_Event *event)
{
    Uint32 type = SDL_GetAtomicU32(&g_automation.event_type);
    if (type == 0 || event->type != type) {
        return false;
    }
    bool stopped = SDL_GetAtomicInt(&g_automation.stopped) != 0;
    switch (event->user.code) {
    case AUTOMATION_EVENT_REQUEST: {
        fsapp_automation_protocol_parsed_t *parsed =
            (fsapp_automation_protocol_parsed_t *)event->user.data1;
        if (stopped) {
            cancel_parsed(parsed);
        } else {
            dispatch(parsed);
        }
        fsapp_automation_protocol_free_parsed(parsed);
        delete parsed;
        break;
    }
    case AUTOMATION_EVENT_AFTER_EVENTS: {
        AfterEvents *after = (AfterEvents *)event->user.data1;
        after->callback(after->data);
        delete after;
        break;
    }
    case AUTOMATION_EVENT_END_OF_INPUT:
        g_automation.input_ended = true;
        check_end_of_input();
        break;
    case AUTOMATION_EVENT_CHECK_END:
        check_end_of_input();
        break;
    default:
        break;
    }
    return true;
}

void fsapp_automation_call_after_events(fsapp_automation_after_events_callback_t callback,
                                        void *data)
{
    push_event(AUTOMATION_EVENT_AFTER_EVENTS, new AfterEvents{callback, data});
}

// ------------------------------------------------------------------------------------------------
// The reader thread.

// Reads from stdin into the buffer: the bytes read, 0 at its end, or -1 on an error.
static int64_t read_stdin(char *buffer, size_t size)
{
#ifdef _WIN32
    // The real executable is a GUI program: it has a stdin only when the proxy (or the caller)
    // passes one on.
    HANDLE handle = GetStdHandle(STD_INPUT_HANDLE);
    if (handle == NULL || handle == INVALID_HANDLE_VALUE) {
        return -1;
    }
    DWORD read = 0;
    if (!ReadFile(handle, buffer, (DWORD)size, &read, NULL)) {
        // A pipe whose writer has closed it ends with ERROR_BROKEN_PIPE.
        return GetLastError() == ERROR_BROKEN_PIPE ? 0 : -1;
    }
    return (int64_t)read;
#else
    while (true) {
        ssize_t result = read(STDIN_FILENO, buffer, size);
        if (result < 0 && errno == EINTR) {
            continue;
        }
        return (int64_t)result;
    }
#endif
}

static int SDLCALL run_reader(void *data)
{
    (void)data;
    fsapp_automation_protocol_lines_t *lines =
        fsapp_automation_protocol_create_lines(FSAPP_AUTOMATION_PROTOCOL_MAX_LINE_BYTES);
    std::vector<char> buffer(16 * 1024);
    bool ended = false;
    while (!ended) {
        int64_t read = read_stdin(buffer.data(), buffer.size());
        if (read > 0) {
            fsapp_automation_protocol_add_input(lines, buffer.data(), (size_t)read);
        } else {
            if (read < 0) {
                SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] Could not read stdin");
            }
            fsapp_automation_protocol_end_input(lines);
            ended = true;
        }
        const char *line;
        int line_number;
        bool too_long;
        while (fsapp_automation_protocol_take_line(lines, &line, &line_number, &too_long)) {
            fsapp_automation_protocol_parsed_t *parsed = new fsapp_automation_protocol_parsed_t();
            fsapp_automation_protocol_parse_line(line, line_number, too_long, parsed);
            if (SDL_GetAtomicInt(&g_automation.stopped)) {
                cancel_parsed(parsed);
                fsapp_automation_protocol_free_parsed(parsed);
                delete parsed;
                continue;
            }
            push_event(AUTOMATION_EVENT_REQUEST, parsed);
        }
    }
    fsapp_automation_protocol_destroy_lines(lines);
    if (!SDL_GetAtomicInt(&g_automation.stopped)) {
        SDL_Log("[AUTO] stdin has ended");
        push_event(AUTOMATION_EVENT_END_OF_INPUT, NULL);
    }
    return 0;
}

// ------------------------------------------------------------------------------------------------
// fsapp's commands.

// The log levels of FSUAE_AUTOMATION_LOG and the log command: SDL's priorities, and off.
static bool find_log_priority(const char *name, SDL_LogPriority *priority)
{
    static const struct {
        const char *name;
        SDL_LogPriority priority;
    } levels[] = {
        {"off", SDL_LOG_PRIORITY_COUNT},       {"critical", SDL_LOG_PRIORITY_CRITICAL},
        {"error", SDL_LOG_PRIORITY_ERROR},     {"warning", SDL_LOG_PRIORITY_WARN},
        {"info", SDL_LOG_PRIORITY_INFO},       {"debug", SDL_LOG_PRIORITY_DEBUG},
        {"verbose", SDL_LOG_PRIORITY_VERBOSE}, {"trace", SDL_LOG_PRIORITY_TRACE},
    };
    for (const auto &level : levels) {
        if (SDL_strcmp(level.name, name) == 0) {
            *priority = level.priority;
            return true;
        }
    }
    return false;
}

static void handle_status(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    fsapp_automation_reply_t *reply = fsapp_automation_create_done(request);
    if (g_automation.status_fields != NULL) {
        for (const StatusFields &fields : *g_automation.status_fields) {
            fields.callback(reply, fields.data);
        }
    }
    fsapp_pixels_configure_t configure;
    if (fsapp_input_get_configure(&configure)) {
        int64_t window[2] = {configure.width, configure.height};
        fsapp_automation_reply_add_integers(reply, "window", window, 2);
        fsapp_automation_reply_add_number(reply, "scale", configure.scale);
    } else {
        // Before the host window exists.
        fsapp_automation_reply_add_null(reply, "window");
        fsapp_automation_reply_add_null(reply, "scale");
    }
    fsapp_automation_reply_add_integer(reply, "pending", fsapp_automation_get_pending_count());
    fsapp_automation_reply_add_integer(reply, "dropped_events",
                                       (int64_t)FS_GetDroppedChannelLineCount());
    fsapp_automation_send_reply(reply);
}

static void send_pending_done(void *pending)
{
    fsapp_automation_send_reply(
        fsapp_automation_create_pending_done((fsapp_automation_pending_t *)pending));
}

static void handle_sync(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    fsapp_automation_call_after_events(send_pending_done, fsapp_automation_defer(request));
}

static const fsapp_automation_field_t g_log_fields[] = {
    {"level", FSAPP_AUTOMATION_STRING, true},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

static void handle_log(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    const char *level = fsapp_automation_request_get_string(request, "level", "");
    SDL_LogPriority priority;
    if (!find_log_priority(level, &priority)) {
        fsapp_automation_send_error(request, "unknown log level: %s", level);
        return;
    }
    // Logged before the change, so that it is on stdout either way.
    SDL_Log("[AUTO] Log lines on stdout from now on: %s", level);
    FS_SetStdoutLogPriority(priority);
    fsapp_automation_send_reply(fsapp_automation_create_done(request));
}

static void handle_quit(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    SDL_Log("[AUTO] Quitting (quit command)");
    fsapp_main_quit();
    fsapp_automation_send_reply(fsapp_automation_create_done(request));
}

// ------------------------------------------------------------------------------------------------
// Lifetime.

static void *cjson_malloc(size_t size)
{
    return SDL_malloc(size);
}

static void cjson_free(void *pointer)
{
    SDL_free(pointer);
}

void fsapp_automation_init(void)
{
    const char *value = SDL_getenv(AUTOMATION_VARIABLE);
    if (value == NULL || value[0] == '\0') {
        return;
    }
    // The warnings are logged when the main loop starts (fsapp_automation_start), so that the
    // build header stays first in the log.
    if (SDL_strcmp(value, "stdio") != 0) {
        SDL_snprintf(g_automation.warning, sizeof(g_automation.warning),
                     "[AUTO] Unknown %s value: %s (the automation channel is off)",
                     AUTOMATION_VARIABLE, value);
        return;
    }
    g_automation.enabled = true;
    g_automation.pending_mutex = SDL_CreateMutex();
    // Never deleted: for the program's lifetime.
    g_automation.pending_set = new std::set<fsapp_automation_pending_t *>();
    cJSON_Hooks hooks = {cjson_malloc, cjson_free};
    cJSON_InitHooks(&hooks);
    SDL_LogPriority priority = SDL_LOG_PRIORITY_INFO;
    const char *level = SDL_getenv(AUTOMATION_LOG_VARIABLE);
    if (level != NULL && level[0] != '\0' && !find_log_priority(level, &priority)) {
        SDL_snprintf(g_automation.warning, sizeof(g_automation.warning),
                     "[AUTO] Unknown %s value: %s (info is used)", AUTOMATION_LOG_VARIABLE, level);
    }
    FS_SetStdoutLogPriority(priority);
    fsapp_automation_add_command("status", NULL, handle_status, NULL);
    fsapp_automation_add_command("sync", NULL, handle_sync, NULL);
    fsapp_automation_add_command("log", g_log_fields, handle_log, NULL);
    fsapp_automation_add_command("quit", NULL, handle_quit, NULL);
}

bool fsapp_automation_is_enabled(void)
{
    return g_automation.enabled;
}

void fsapp_automation_start(void)
{
    if (g_automation.warning[0] != '\0') {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "%s", g_automation.warning);
        g_automation.warning[0] = '\0';
    }
    if (!g_automation.enabled || SDL_GetAtomicU32(&g_automation.event_type) != 0) {
        return;
    }
    Uint32 type = SDL_RegisterEvents(1);
    if (type == 0) {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION,
                     "[AUTO] Could not register the channel's event: %s", SDL_GetError());
        return;
    }
    SDL_SetAtomicU32(&g_automation.event_type, type);
    SDL_Thread *thread = SDL_CreateThread(run_reader, "stdin", NULL);
    if (thread == NULL) {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] Could not start the reader thread: %s",
                     SDL_GetError());
        return;
    }
    // It stays blocked in its read until the process exits, so it is never waited for.
    SDL_DetachThread(thread);
    SDL_Log("[AUTO] Automation channel on: reading requests from stdin");
}

// Once the main loop has ended, the channel's events still queued are never handled: their requests
// are cancelled. The commands waiting for the main thread (AFTER_EVENTS) are pending, and are
// cancelled at quit.
static void cancel_queued_events(void)
{
    Uint32 type = SDL_GetAtomicU32(&g_automation.event_type);
    if (type == 0) {
        return;
    }
    SDL_Event events[64];
    int count;
    while ((count = SDL_PeepEvents(events, SDL_arraysize(events), SDL_GETEVENT, type, type)) > 0) {
        for (int i = 0; i < count; i++) {
            if (events[i].user.code == AUTOMATION_EVENT_REQUEST) {
                fsapp_automation_protocol_parsed_t *parsed =
                    (fsapp_automation_protocol_parsed_t *)events[i].user.data1;
                cancel_parsed(parsed);
                fsapp_automation_protocol_free_parsed(parsed);
                delete parsed;
            } else if (events[i].user.code == AUTOMATION_EVENT_AFTER_EVENTS) {
                // Its data is the command's (left as it is, at quit).
                delete (AfterEvents *)events[i].user.data1;
            }
        }
    }
}

void fsapp_automation_stop(void)
{
    SDL_SetAtomicInt(&g_automation.stopped, 1);
    cancel_queued_events();
}

void fsapp_automation_quit(void)
{
    if (!g_automation.enabled) {
        return;
    }
    SDL_SetAtomicInt(&g_automation.stopped, 1);
    // Again: the reader thread may have pushed a request just as the main loop ended.
    cancel_queued_events();
    std::vector<std::string> ids;
    SDL_LockMutex(g_automation.pending_mutex);
    for (fsapp_automation_pending_t *pending : *g_automation.pending_set) {
        // Freed when its command gives its final reply after all (take_pending), else never.
        pending->cancelled_at_quit = true;
        ids.push_back(pending->id);
    }
    g_automation.pending_set->clear();
    SDL_UnlockMutex(g_automation.pending_mutex);
    SDL_SetAtomicInt(&g_automation.pending, 0);
    if (!ids.empty()) {
        SDL_Log("[AUTO] %d pending commands cancelled at quit", (int)ids.size());
    }
    for (const std::string &id : ids) {
        fsapp_automation_reply_t *reply = create_reply("cancelled", id.c_str());
        fsapp_automation_reply_add_string(reply, "reason", FSAPP_AUTOMATION_QUIT_REASON);
        fsapp_automation_send_reply(reply);
    }
}
