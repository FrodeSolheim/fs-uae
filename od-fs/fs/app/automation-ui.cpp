/*
 * The automation channel's ui.* commands (see fs/app/automation-ui.h): the queue to the UI thread,
 * the Python module _fsapp_automation that takes and replies to them, and ui.sync's waits.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include <Python.h>

#include "fs/app/automation-ui.h"

#include <SDL3/SDL.h>
#include <cjson/cJSON.h>

#include <map>
#include <string>
#include <vector>

#include "fs/app/input.h"
#include "fs/app/pythonthread.h"
#include "fs/app/routing.h"
#include "fs/app/stacking.h"
#include "fs/app/surface.h"
#include "fs/app/uisync.h"

#define CAPSULE_NAME "fsapp_automation_ui_command"

namespace
{

// A registered ui.* command.
struct UiCommandType {
    std::string name;
    const fsapp_automation_field_t *fields;
    fsapp_automation_ui_capture_t capture;
    void *data;
};

// A command on its way to the UI thread, and then in Python's hands (in a capsule) until its final
// reply.
struct UiCommand {
    fsapp_automation_pending_t *pending;
    std::string command;
    // The request's fields as a JSON object, and the captured JSON (empty when none).
    std::string arguments;
    std::string captured;
};

// A ui.sync-style reply waiting for a UI frame's state to be shown: the extra fields (a JSON
// object's text, or empty).
struct ShownReply {
    fsapp_automation_pending_t *pending;
    std::string fields;
};

} // namespace

static struct {
    // Main thread only, at init: the registered commands (never freed).
    std::map<std::string, UiCommandType *> *types;
    // Under the mutex: the commands queued for the UI thread, the replies waiting to be shown, and
    // whether the main loop has ended.
    SDL_Mutex *mutex;
    std::vector<UiCommand *> *queue;
    fsapp_uisync_t *sync;
    bool stopped;
} g_ui;

// ------------------------------------------------------------------------------------------------
// The main thread.

// The request's fields (those its command takes) as a JSON object.
static std::string arguments_json(fsapp_automation_request_t *request,
                                  const fsapp_automation_field_t *fields)
{
    cJSON *object = cJSON_CreateObject();
    for (const fsapp_automation_field_t *field = fields; field != NULL && field->name != NULL;
         field++) {
        if (!fsapp_automation_request_has_field(request, field->name)) {
            continue;
        }
        switch (field->type) {
        case FSAPP_AUTOMATION_STRING:
            cJSON_AddStringToObject(object, field->name,
                                    fsapp_automation_request_get_string(request, field->name, ""));
            break;
        case FSAPP_AUTOMATION_INTEGER:
            cJSON_AddNumberToObject(
                object, field->name,
                (double)fsapp_automation_request_get_integer(request, field->name, 0));
            break;
        case FSAPP_AUTOMATION_NUMBER:
            cJSON_AddNumberToObject(object, field->name,
                                    fsapp_automation_request_get_number(request, field->name, 0));
            break;
        case FSAPP_AUTOMATION_BOOLEAN:
            cJSON_AddBoolToObject(
                object, field->name,
                fsapp_automation_request_get_boolean(request, field->name, false));
            break;
        }
    }
    char *text = cJSON_PrintUnformatted(object);
    std::string result = text != NULL ? text : "{}";
    cJSON_free(text);
    cJSON_Delete(object);
    return result;
}

// Every ui.* command's callback: captures, defers and queues the request for the UI thread.
static void handle_ui_command(fsapp_automation_request_t *request, void *data)
{
    const UiCommandType *type = (const UiCommandType *)data;
    if (fsapp_pythonthread_has_failed()) {
        // REVIEW: Nothing would ever take the command. (The test scene's stand-in UI thread,
        // FSAPP_TEST_SCENE, takes none either, but the channel is not used with it.)
        fsapp_automation_send_error(request, "the UI thread has failed");
        return;
    }
    char *captured = NULL;
    if (type->capture != NULL && !type->capture(request, type->data, &captured)) {
        SDL_free(captured);
        return;
    }
    UiCommand *command = new UiCommand();
    command->command = type->name;
    command->arguments = arguments_json(request, type->fields);
    if (captured != NULL) {
        command->captured = captured;
        SDL_free(captured);
    }
    command->pending = fsapp_automation_defer(request);
    SDL_LockMutex(g_ui.mutex);
    bool stopped = g_ui.stopped;
    if (!stopped) {
        g_ui.queue->push_back(command);
    }
    SDL_UnlockMutex(g_ui.mutex);
    if (stopped) {
        fsapp_automation_cancel_pending(command->pending, FSAPP_AUTOMATION_QUIT_REASON);
        delete command;
        return;
    }
    // A wake reason: the UI thread runs a UI frame for it.
    fsapp_pythonthread_wake();
}

void fsapp_automation_ui_add_command(const char *command, const fsapp_automation_field_t *fields,
                                     fsapp_automation_ui_capture_t capture, void *data)
{
    if (g_ui.types == NULL) {
        g_ui.types = new std::map<std::string, UiCommandType *>();
    }
    UiCommandType *&type = (*g_ui.types)[command];
    if (type == NULL) {
        type = new UiCommandType();
    }
    type->name = command;
    type->fields = fields;
    type->capture = capture;
    type->data = data;
    fsapp_automation_add_command(command, fields, handle_ui_command, type);
}

// ------------------------------------------------------------------------------------------------
// The surface list (the host window side's), for ui.tree.

static const char *role_name(fsapp_stacking_role_t role)
{
    switch (role) {
    case FSAPP_STACKING_ROLE_TOP_LEVEL:
        return "top-level";
    case FSAPP_STACKING_ROLE_CHILD:
        return "child";
    case FSAPP_STACKING_ROLE_POPUP:
        return "popup";
    case FSAPP_STACKING_ROLE_OVERLAY:
        return "overlay";
    }
    return "unknown";
}

static const char *band_name(int band)
{
    switch (band) {
    case FSAPP_STACKING_BAND_BACKGROUND:
        return "background";
    case FSAPP_STACKING_BAND_NORMAL:
        return "normal";
    case FSAPP_STACKING_BAND_PANEL:
        return "panel";
    case FSAPP_STACKING_BAND_CHROME:
        return "chrome";
    }
    return "unknown";
}

// A surface id (its address, as _fsapp_surface.get_id gives it) as a JSON integer, written as one
// (a double could be printed with an exponent), or null.
static void add_id(cJSON *object, const char *name, const void *id)
{
    if (id == NULL) {
        cJSON_AddNullToObject(object, name);
        return;
    }
    char text[32];
    SDL_snprintf(text, sizeof(text), "%llu", (unsigned long long)(uintptr_t)id);
    cJSON_AddRawToObject(object, name, text);
}

static void add_integers(cJSON *object, const char *name, const int *values, int count)
{
    cJSON *array = cJSON_CreateIntArray(values, count);
    cJSON_AddItemToObject(object, name, array);
}

char *fsapp_automation_ui_capture_surfaces(void)
{
    cJSON *object = cJSON_CreateObject();
    fsapp_pixels_configure_t configure;
    if (fsapp_input_get_configure(&configure)) {
        cJSON_AddNumberToObject(object, "scale", configure.scale);
        int window[2] = {configure.width, configure.height};
        add_integers(object, "window", window, 2);
    } else {
        // Before the host window exists.
        cJSON_AddNullToObject(object, "scale");
        cJSON_AddNullToObject(object, "window");
    }
    const void *emulation = fsapp_input_get_emulation_surface();
    const void *key_target = fsapp_input_get_key_target();
    int count;
    const fsapp_routing_surface_t *surfaces = fsapp_surface_get_routing_surfaces(&count);
    cJSON *list = cJSON_AddArrayToObject(object, "surfaces");
    for (int i = 0; i < count; i++) {
        const fsapp_routing_surface_t &surface = surfaces[i];
        fsapp_stacking_role_t role = FSAPP_STACKING_ROLE_TOP_LEVEL;
        const void *parent = NULL;
        fsapp_surface_get_applied_role(surface.id, &role, &parent);
        cJSON *entry = cJSON_CreateObject();
        add_id(entry, "id", surface.id);
        cJSON_AddStringToObject(entry, "role", role_name(role));
        // The band of the surface's tree (its top-level's); overlays have none.
        if (role == FSAPP_STACKING_ROLE_OVERLAY) {
            cJSON_AddNullToObject(entry, "band");
        } else {
            int band = surface.band;
            for (int j = 0; j < count; j++) {
                if (surfaces[j].id == surface.top_level) {
                    band = surfaces[j].band;
                    break;
                }
            }
            cJSON_AddStringToObject(entry, "band", band_name(band));
        }
        add_id(entry, "parent", parent);
        const fsapp_routing_rectangle_t &r = surface.rectangle;
        int rect[4] = {r.x, r.y, r.width, r.height};
        add_integers(entry, "rect", rect, 4);
        // What provides it: the describer of the surface's client says more on the UI thread (an
        // fsgui window is "fsgui").
        const char *kind = surface.id == emulation               ? "emulation"
                           : role == FSAPP_STACKING_ROLE_OVERLAY ? "overlay"
                                                                 : "surface";
        cJSON_AddStringToObject(entry, "kind", kind);
        // The rest only when not at its default.
        if (!surface.visible) {
            cJSON_AddFalseToObject(entry, "visible");
        }
        // As the hit test has it (fsapp_routing_hit_test).
        bool input = surface.takes_pointer && surface.visible && r.width > 0 && r.height > 0;
        if (!input) {
            cJSON_AddFalseToObject(entry, "input");
        }
        // REVIEW: The key target (the surface that gets the keys), not the focused tree's
        // top-level, so that the emulation surface has it while the Amiga has the keys.
        if (surface.id == key_target) {
            cJSON_AddTrueToObject(entry, "focus");
        }
        cJSON_AddItemToArray(list, entry);
    }
    char *text = cJSON_PrintUnformatted(object);
    cJSON_Delete(object);
    // cJSON's allocator is SDL's (fs/app/automation.cpp sets its hooks), so the caller's SDL_free
    // frees it.
    return text;
}

// ui.tree's capture: the surface list; err for a surface id not in it.
static bool capture_tree(fsapp_automation_request_t *request, void *data, char **json)
{
    (void)data;
    if (fsapp_automation_request_has_field(request, "surface")) {
        int64_t id = fsapp_automation_request_get_integer(request, "surface", 0);
        int count;
        const fsapp_routing_surface_t *surfaces = fsapp_surface_get_routing_surfaces(&count);
        bool found = false;
        for (int i = 0; i < count && !found; i++) {
            found = (uint64_t)(uintptr_t)surfaces[i].id == (uint64_t)id;
        }
        if (!found) {
            fsapp_automation_send_error(request, "no surface with id %lld", (long long)id);
            return false;
        }
    }
    *json = fsapp_automation_ui_capture_surfaces();
    return true;
}

static const fsapp_automation_field_t g_tree_fields[] = {
    {"path", FSAPP_AUTOMATION_STRING, false},
    {"surface", FSAPP_AUTOMATION_INTEGER, false},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

// ------------------------------------------------------------------------------------------------
// ui.hittest.

// ui.hittest's capture: fsapp's routing hit test at the position (host window pixels, the device
// pixels routing works in), the code that real pointer events use, on the routing list as of the
// last record applied: {"surface": id or null, "x", "y"}, with the position in the surface's buffer
// pixels (as its pointer events have it) when there is one. The UI thread asks the surface's
// describer for its widget there.
// REVIEW: The plain hit test: during a drag (pointer focus stays on the drag's surface) or for the
// outside click while a popup is open, a real press goes elsewhere (fs/app/routing.h).
static bool capture_hittest(fsapp_automation_request_t *request, void *data, char **json)
{
    (void)data;
    double x = fsapp_automation_request_get_number(request, "x", 0);
    double y = fsapp_automation_request_get_number(request, "y", 0);
    int count;
    const fsapp_routing_surface_t *surfaces = fsapp_surface_get_routing_surfaces(&count);
    const void *surface = fsapp_routing_hit_test(surfaces, count, x, y);
    cJSON *object = cJSON_CreateObject();
    add_id(object, "surface", surface);
    if (surface != NULL) {
        float relative_x, relative_y;
        fsapp_surface_get_relative_position(surface, x, y, &relative_x, &relative_y);
        cJSON_AddNumberToObject(object, "x", relative_x);
        cJSON_AddNumberToObject(object, "y", relative_y);
    }
    *json = cJSON_PrintUnformatted(object);
    cJSON_Delete(object);
    return true;
}

static const fsapp_automation_field_t g_hittest_fields[] = {
    {"x", FSAPP_AUTOMATION_NUMBER, true},
    {"y", FSAPP_AUTOMATION_NUMBER, true},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

// ------------------------------------------------------------------------------------------------
// ui.sync's waits.

// Sends the ready replies (taken under the lock) with ui_frame and swap.
static void send_ready(const std::vector<fsapp_uisync_ready_t> &ready)
{
    for (const fsapp_uisync_ready_t &wait : ready) {
        ShownReply *shown = (ShownReply *)wait.token;
        fsapp_automation_reply_t *reply = fsapp_automation_create_pending_done(shown->pending);
        fsapp_automation_reply_add_integer(reply, "ui_frame", (int64_t)wait.ui_frame);
        fsapp_automation_reply_add_integer(reply, "swap", wait.swap);
        // The handler's own fields, after ui_frame and swap.
        cJSON *fields = shown->fields.empty() ? NULL : cJSON_Parse(shown->fields.c_str());
        for (cJSON *field = fields != NULL ? fields->child : NULL; field != NULL;
             field = field->next) {
            char *text = cJSON_PrintUnformatted(field);
            if (text != NULL) {
                fsapp_automation_reply_add_json(reply, field->string, text);
                cJSON_free(text);
            }
        }
        cJSON_Delete(fields);
        fsapp_automation_send_reply(reply);
        delete shown;
    }
}

static std::vector<fsapp_uisync_ready_t> take_ready_locked(void)
{
    std::vector<fsapp_uisync_ready_t> ready;
    fsapp_uisync_ready_t wait;
    while (fsapp_uisync_take_ready(g_ui.sync, &wait)) {
        ready.push_back(wait);
    }
    return ready;
}

void fsapp_automation_ui_on_ui_frame_ended(void)
{
    if (g_ui.mutex == NULL) {
        return;
    }
    SDL_LockMutex(g_ui.mutex);
    fsapp_uisync_on_ui_frame_ended(g_ui.sync, fsapp_surface_get_ui_frame(),
                                   fsapp_surface_get_record_ui_frame());
    std::vector<fsapp_uisync_ready_t> ready = take_ready_locked();
    SDL_UnlockMutex(g_ui.mutex);
    send_ready(ready);
}

void fsapp_automation_ui_on_record_shown(uint64_t ui_frame, int64_t swap)
{
    if (g_ui.mutex == NULL) {
        return;
    }
    SDL_LockMutex(g_ui.mutex);
    fsapp_uisync_on_record_shown(g_ui.sync, ui_frame, swap);
    std::vector<fsapp_uisync_ready_t> ready = take_ready_locked();
    SDL_UnlockMutex(g_ui.mutex);
    send_ready(ready);
}

void fsapp_automation_ui_stop(void)
{
    if (g_ui.mutex == NULL) {
        return;
    }
    std::vector<UiCommand *> queued;
    std::vector<ShownReply *> waiting;
    SDL_LockMutex(g_ui.mutex);
    g_ui.stopped = true;
    queued.swap(*g_ui.queue);
    void *token;
    while (fsapp_uisync_take_waiting(g_ui.sync, &token)) {
        waiting.push_back((ShownReply *)token);
    }
    SDL_UnlockMutex(g_ui.mutex);
    for (UiCommand *command : queued) {
        fsapp_automation_cancel_pending(command->pending, FSAPP_AUTOMATION_QUIT_REASON);
        delete command;
    }
    for (ShownReply *shown : waiting) {
        fsapp_automation_cancel_pending(shown->pending, FSAPP_AUTOMATION_QUIT_REASON);
        delete shown;
    }
}

// ------------------------------------------------------------------------------------------------
// The Python module _fsapp_automation (the UI thread, with the GIL held).

static void command_capsule_destructor(PyObject *capsule)
{
    UiCommand *command = (UiCommand *)PyCapsule_GetPointer(capsule, CAPSULE_NAME);
    if (command == NULL) {
        PyErr_Clear();
        return;
    }
    if (command->pending != NULL) {
        // REVIEW: fsapp/_automation.py replies to every command it takes; this is a last resort,
        // so that the client is not left waiting.
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] The UI gave %s no reply",
                     command->command.c_str());
        fsapp_automation_send_pending_error(command->pending, "the UI gave %s no reply",
                                            command->command.c_str());
    }
    delete command;
}

// The capsule's command, with a Python error set (and NULL) when it is not one or has had its
// final reply.
static UiCommand *command_of(PyObject *capsule)
{
    UiCommand *command = (UiCommand *)PyCapsule_GetPointer(capsule, CAPSULE_NAME);
    if (command != NULL && command->pending == NULL) {
        PyErr_SetString(PyExc_RuntimeError, "the command has had its reply");
        return NULL;
    }
    return command;
}

static PyObject *python_take_ui_commands(PyObject *self, PyObject *args)
{
    (void)self;
    (void)args;
    std::vector<UiCommand *> taken;
    if (g_ui.mutex != NULL) {
        SDL_LockMutex(g_ui.mutex);
        taken.swap(*g_ui.queue);
        SDL_UnlockMutex(g_ui.mutex);
    }
    PyObject *list = PyList_New(0);
    if (list == NULL) {
        // REVIEW: Out of memory: the commands are lost (their capsules would reply err).
        return NULL;
    }
    for (UiCommand *command : taken) {
        PyObject *capsule = PyCapsule_New(command, CAPSULE_NAME, command_capsule_destructor);
        if (capsule == NULL) {
            Py_DECREF(list);
            return NULL;
        }
        PyObject *captured;
        if (command->captured.empty()) {
            captured = Py_NewRef(Py_None);
        } else {
            captured = PyUnicode_FromString(command->captured.c_str());
        }
        PyObject *item = Py_BuildValue("(NssN)", capsule, command->command.c_str(),
                                       command->arguments.c_str(), captured);
        if (item == NULL || PyList_Append(list, item) < 0) {
            Py_XDECREF(item);
            Py_DECREF(list);
            return NULL;
        }
        Py_DECREF(item);
    }
    return list;
}

static PyObject *python_reply_done(PyObject *self, PyObject *args)
{
    (void)self;
    PyObject *capsule;
    const char *fields;
    if (!PyArg_ParseTuple(args, "Os", &capsule, &fields)) {
        return NULL;
    }
    UiCommand *command = command_of(capsule);
    if (command == NULL) {
        return NULL;
    }
    cJSON *object = cJSON_Parse(fields);
    if (!cJSON_IsObject(object)) {
        cJSON_Delete(object);
        PyErr_SetString(PyExc_ValueError, "the fields are not a JSON object");
        return NULL;
    }
    fsapp_automation_reply_t *reply = fsapp_automation_create_pending_done(command->pending);
    command->pending = NULL;
    for (cJSON *field = object->child; field != NULL; field = field->next) {
        char *text = cJSON_PrintUnformatted(field);
        if (text != NULL) {
            fsapp_automation_reply_add_json(reply, field->string, text);
            cJSON_free(text);
        }
    }
    cJSON_Delete(object);
    fsapp_automation_send_reply(reply);
    Py_RETURN_NONE;
}

static PyObject *python_reply_error(PyObject *self, PyObject *args)
{
    (void)self;
    PyObject *capsule;
    const char *error;
    if (!PyArg_ParseTuple(args, "Os", &capsule, &error)) {
        return NULL;
    }
    UiCommand *command = command_of(capsule);
    if (command == NULL) {
        return NULL;
    }
    fsapp_automation_send_pending_error(command->pending, "%s", error);
    command->pending = NULL;
    Py_RETURN_NONE;
}

static PyObject *python_reply_done_when_shown(PyObject *self, PyObject *args)
{
    (void)self;
    PyObject *capsule;
    const char *fields;
    if (!PyArg_ParseTuple(args, "Os", &capsule, &fields)) {
        return NULL;
    }
    UiCommand *command = command_of(capsule);
    if (command == NULL) {
        return NULL;
    }
    cJSON *object = cJSON_Parse(fields);
    bool is_object = cJSON_IsObject(object);
    cJSON_Delete(object);
    if (!is_object) {
        PyErr_SetString(PyExc_ValueError, "the fields are not a JSON object");
        return NULL;
    }
    ShownReply *shown = new ShownReply{command->pending, fields};
    command->pending = NULL;
    // The UI frame after this one: its state is what the reply waits for.
    uint64_t ui_frame = fsapp_surface_get_ui_frame() + 1;
    SDL_LockMutex(g_ui.mutex);
    bool stopped = g_ui.stopped;
    if (!stopped) {
        fsapp_uisync_add(g_ui.sync, shown, ui_frame);
    }
    SDL_UnlockMutex(g_ui.mutex);
    if (stopped) {
        fsapp_automation_cancel_pending(shown->pending, FSAPP_AUTOMATION_QUIT_REASON);
        delete shown;
        Py_RETURN_NONE;
    }
    // Requests that UI frame, and a host window frame to show it (also while idle or paused).
    fsapp_pythonthread_request_ui_frame();
    Py_RETURN_NONE;
}

static PyObject *python_get_ui_frame(PyObject *self, PyObject *args)
{
    (void)self;
    (void)args;
    return PyLong_FromUnsignedLongLong(fsapp_surface_get_ui_frame());
}

static PyObject *python_get_frame(PyObject *self, PyObject *args)
{
    (void)self;
    (void)args;
    int64_t frame;
    if (!fsapp_automation_get_frame(&frame)) {
        Py_RETURN_NONE;
    }
    return PyLong_FromLongLong(frame);
}

static PyMethodDef g_python_methods[] = {
    {"take_ui_commands", python_take_ui_commands, METH_NOARGS,
     "The ui.* commands queued for the UI thread: (command, cmd, arguments JSON, captured JSON or "
     "None) each."},
    {"reply_done", python_reply_done, METH_VARARGS,
     "Sends the command's done with the fields (a JSON object's text)."},
    {"reply_error", python_reply_error, METH_VARARGS, "Sends the command's err with the error."},
    {"reply_done_when_shown", python_reply_done_when_shown, METH_VARARGS,
     "Sends the command's done, with ui_frame, swap and the fields (a JSON object's text), once "
     "the next UI frame's state has been shown in a swap; requests that UI frame."},
    {"get_ui_frame", python_get_ui_frame, METH_NOARGS, "The current UI frame's number."},
    {"get_frame", python_get_frame, METH_NOARGS,
     "The frame number while an emulation session runs, else None."},
    {NULL, NULL, 0, NULL}};

static PyModuleDef g_python_module = {
    PyModuleDef_HEAD_INIT, "_fsapp_automation", NULL, -1, g_python_methods, NULL, NULL, NULL, NULL};

static PyObject *python_init(void)
{
    return PyModule_Create(&g_python_module);
}

// ------------------------------------------------------------------------------------------------

void fsapp_automation_ui_init(void)
{
    static bool initialized;
    if (initialized) {
        return;
    }
    initialized = true;
    g_ui.mutex = SDL_CreateMutex();
    g_ui.queue = new std::vector<UiCommand *>();
    g_ui.sync = fsapp_uisync_create();
    PyImport_AppendInittab("_fsapp_automation", &python_init);
    fsapp_automation_ui_add_command("ui.sync", NULL, NULL, NULL);
    fsapp_automation_ui_add_command("ui.tree", g_tree_fields, capture_tree, NULL);
    fsapp_automation_ui_add_command("ui.hittest", g_hittest_fields, capture_hittest, NULL);
}
