/*
 * fsapp's start-up, the host window's events, quitting and the input grab state.
 *
 * Copyright (c) 2025-2026 Frode Solheim
 */

#ifdef HAVE_CONFIG_H
#include <config.h>
#endif

#define PY_SSIZE_T_CLEAN
#include <Python.h>

#include <SDL3/SDL.h>
#include <SDL3_image/SDL_image.h>
#include <glib.h>
#ifdef __APPLE__
#include <dlfcn.h>
// Darwin's dlfcn.h defines RTLD_DEFAULT only without _POSIX_C_SOURCE, which Python.h sets.
#ifndef RTLD_DEFAULT
#define RTLD_DEFAULT ((void *)-2)
#endif
#endif
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include <vector>

#include "fs/app/automation-input.h"
#include "fs/app/automation-screenshot.h"
#include "fs/app/automation-ui.h"
#include "fs/app/chain-python.h"
#include "fs/app/channel.h"
#include "fs/app/events.h"
#include "fs/app/font.h"
#include "fs/app/frame.h"
#include "fs/app/gl.h"
#include "fs/app/image.h"
#include "fs/app/input.h"
#include "fs/app/main.h"
#include "fs/app/mainthread.h"
#include "fs/app/os.h"
#include "fs/app/pixels.h"
#include "fs/app/pythonthread.h"
#include "fs/app/shortcuts.h"
#include "fs/app/surface.h"
#include "fs/app/synthetic.h"
#include "fs/app/testaids.h"
#include "fs/app/time.h"
#include "fs/app/window.h"

// To protect access to the copy of event queue "shared" with python
SDL_Mutex *g_fsapp_event_mutex;
static GList *g_event_list;

// #define DEBUG_MOUSE_CAPTURE_COORD_CLIP_ISSUE

// static SDL_Renderer* g_renderer;
SDL_Window *g_window = NULL;
int g_window_width = 0;
int g_window_height = 0;

static bool g_want_fullscreen;

// static int numargs = 0;

enum {
    FSAPP_WINDOW_CREATE,
    FSAPP_WINDOW_MINIMIZE,
    FSAPP_WINDOW_MAXIMIZE,
    FSAPP_WINDOW_ENTER_FULLSCREEN,
    FSAPP_WINDOW_LEAVE_FULLSCREEN,
    FSAPP_WINDOW_RESTORE,
    FSAPP_WINDOW_CLOSE,
    // data1: 1 to turn full keyboard emulation on, 0 to turn it off (_fsapp.set_full_keyboard).
    FSAPP_WINDOW_FULL_KEYBOARD,
    // data1: 1 when an emulation session runs, 0 when not (fsapp_main_set_session_running).
    FSAPP_WINDOW_SESSION,
};

static struct {
    // PyThreadState* pythread_state;
    // SDL_Thread* python_thread;
    fsapp_main_quit_function_t quit_function;
    // The message given to fsapp_main_stop_with_error (main thread only).
    char *error;
    // Uint32 SDL_EVENT_FSAPP_WINDOW;
} fsapp;

uint32_t SDL_EVENT_FSAPP_WINDOW;
uint32_t SDL_EVENT_FSAPP_CUSTOM;

// typedef struct {
//     uint8_t r;
//     uint8_t g;
//     uint8_t b;
//     uint8_t a;
// } color_type;

// typedef struct {
//     SDL_Window* sdl_window;
//     color_type background_color;
//     const char* title;
//     int width;
//     int height;
//     bool fullscreen;
//     // bool mousegrab;
//     bool relative_mouse;
// } window_type;

// The windows (main thread only): added when the main thread handles a window's creation.
static GList *g_windows = NULL;

// -------------------------------------------------------------------------------------

fsapp_channel_t *g_fsapp_main_channel;

// -------------------------------------------------------------------------------------

typedef struct {
    SDL_Window *window;
    PyObject *dialog;
    // The paths chosen (a NULL-terminated array), or NULL when the dialog was cancelled.
    char **selected_paths;
    // A dialog that chooses where to save a file, instead of a file to open.
    bool save;
    // A dialog that chooses a folder, instead of a file to open.
    bool folder;
    // Whether more than one file or folder may be chosen.
    bool allow_many;
    // The file types the dialog offers, the first chosen at the start, or NULL: SDL keeps a
    // pointer to them until the callback.
    SDL_DialogFileFilter *filters;
    int nfilters;
    // Where the dialog starts (a folder), or NULL.
    char *default_location;
} dialog_data_type;

static GList *dialog_data_results = NULL;
static SDL_Mutex *dialog_data_mutex = NULL;

void fsapp_main_handle_dialog_result(void)
{
    SDL_LockMutex(dialog_data_mutex);
    for (GList *item = dialog_data_results; item; item = item->next) {
        // while (item) {
        dialog_data_type *dialog_data = (dialog_data_type *)item->data;

        const char *callable_name;
        if (dialog_data->selected_paths) {
            for (char **path = dialog_data->selected_paths; *path; path++) {
                PyObject *result =
                    PyObject_CallMethod(dialog_data->dialog, "_add_file", "s", *path);
                Py_XDECREF(result);
                SDL_free(*path);
            }
            SDL_free(dialog_data->selected_paths);
            callable_name = "on_accept";
        } else {
            callable_name = "on_cancel";
        }
        // callable = PyObject_GetAttrString(dialog_data->dialog,
        // callable_name);
        PyObject_CallMethod(dialog_data->dialog, callable_name, "");

        Py_DECREF(dialog_data->dialog);
        for (int i = 0; i < dialog_data->nfilters; i++) {
            SDL_free((void *)dialog_data->filters[i].name);
            SDL_free((void *)dialog_data->filters[i].pattern);
        }
        SDL_free(dialog_data->filters);
        SDL_free(dialog_data->default_location);
        SDL_free(dialog_data);

        // item = item->next;
    }
    g_list_free(dialog_data_results);
    dialog_data_results = NULL;
    SDL_UnlockMutex(dialog_data_mutex);
}

static void SDLCALL open_file_dialog_callback(void *userdata, const char *const *filelist,
                                              int filter)
{
    dialog_data_type *dialog_data = (dialog_data_type *)userdata;

    if (!filelist) {
        // FIXME: SDL_LogError?
        SDL_Log("An error occured: %s", SDL_GetError());
        // return;
    } else if (!*filelist) {
        SDL_Log("The user did not select any file.");
        SDL_Log("Most likely, the dialog was canceled.");
        // return;
    } else {
        int count = 0;
        while (filelist[count]) {
            SDL_Log("Full path to selected file: '%s'", filelist[count]);
            count++;
        }
        dialog_data->selected_paths = (char **)SDL_calloc(count + 1, sizeof(char *));
        for (int i = 0; i < count; i++) {
            dialog_data->selected_paths[i] = SDL_strdup(filelist[i]);
        }
    }

    // FIXME: Add files to dialog_data_type result

    // The callback may be called from a different thread thn the main thread according to SDL
    // docs, so we must protect the result list with a mutex.

    SDL_LockMutex(dialog_data_mutex);
    dialog_data_results = g_list_append(dialog_data_results, dialog_data);
    SDL_UnlockMutex(dialog_data_mutex);
    // The UI thread handles the result at the start of its next UI frame.
    fsapp_pythonthread_wake();
}

static void SDLCALL open_file_dialog_run_in_main(void *userdata)
{
    dialog_data_type *dialog_data = (dialog_data_type *)userdata;

    SDL_Window *window = dialog_data->window;
    const SDL_DialogFileFilter *filters = dialog_data->filters;
    int nfilters = dialog_data->nfilters;
    const char *default_location = dialog_data->default_location;
    bool allow_many = dialog_data->allow_many;
    if (dialog_data->folder) {
        SDL_ShowOpenFolderDialog(open_file_dialog_callback, userdata, window, default_location,
                                 allow_many);
    } else if (dialog_data->save) {
        SDL_ShowSaveFileDialog(open_file_dialog_callback, userdata, window, filters, nfilters,
                               default_location);
    } else {
        SDL_ShowOpenFileDialog(open_file_dialog_callback, userdata, window, filters, nfilters,
                               default_location, allow_many);
    }
}

static PyObject *fsapp_py_open_file_dialog(PyObject *self, PyObject *args)
{
    PyObject *capsule;
    PyObject *dialog;
    int save = 0;
    // A file type: its name and its extensions, separated by semicolons ("fs-uae;uae"); a list of
    // them, the first chosen at the start; or None.
    PyObject *file_type = Py_None;
    // The folder the dialog starts in, or None.
    const char *default_location = NULL;
    // Whether more than one may be chosen, and whether the dialog chooses folders.
    int allow_many = 0;
    int folder = 0;
    if (!PyArg_ParseTuple(args, "OO|pOzpp", &capsule, &dialog, &save, &file_type, &default_location,
                          &allow_many, &folder)) {
        return NULL;
    }
    PyObject *file_types = NULL;
    if (PyList_Check(file_type)) {
        file_types = PySequence_Fast(file_type, "file types");
    } else if (!Py_IsNone(file_type)) {
        file_types = PyTuple_Pack(1, file_type);
    }
    int nfilters = 0;
    SDL_DialogFileFilter *filters = NULL;
    if (file_types != NULL) {
        nfilters = (int)PySequence_Fast_GET_SIZE(file_types);
        filters = (SDL_DialogFileFilter *)SDL_calloc(nfilters, sizeof(SDL_DialogFileFilter));
        for (int i = 0; i < nfilters; i++) {
            const char *name;
            const char *pattern;
            if (!PyArg_ParseTuple(PySequence_Fast_GET_ITEM(file_types, i), "ss", &name, &pattern)) {
                for (int j = 0; j < i; j++) {
                    SDL_free((void *)filters[j].name);
                    SDL_free((void *)filters[j].pattern);
                }
                SDL_free(filters);
                Py_DECREF(file_types);
                return NULL;
            }
            filters[i].name = SDL_strdup(name);
            filters[i].pattern = SDL_strdup(pattern);
        }
        Py_DECREF(file_types);
    }
    Py_INCREF(dialog);

    SDL_Window *window = NULL;
    if (!Py_IsNone(capsule)) {
        fsapp_surface_t *surface =
            (fsapp_surface_t *)PyCapsule_GetPointer(capsule, "fsapp_surface_t");
        SDL_assert(surface != NULL);
        // We can use surface to get the Window here in the future, for now
        // assume one window
        window = g_window;
    }
    dialog_data_type *dialog_data = (dialog_data_type *)SDL_calloc(1, sizeof(dialog_data_type));
    dialog_data->dialog = dialog;
    dialog_data->window = window;
    dialog_data->save = save != 0;
    dialog_data->allow_many = allow_many != 0;
    dialog_data->folder = folder != 0;
    dialog_data->filters = filters;
    dialog_data->nfilters = nfilters;
    if (default_location != NULL && default_location[0]) {
        dialog_data->default_location = SDL_strdup(default_location);
    }

    SDL_RunOnMainThread(open_file_dialog_run_in_main, dialog_data, false);

    Py_RETURN_NONE;
}

// -------------------------------------------------------------------------------------------------

static void open_url_in_main(void *userdata)
{
    char *url = (char *)userdata;
    SDL_Log("Open URL: %s", url);
    SDL_OpenURL(url);
    free(url);
}

static PyObject *fsapp_py_open_url(PyObject *self, PyObject *args)
{
    const char *url;
    if (!PyArg_ParseTuple(args, "s", &url)) {
        return NULL;
    }

    // Not sure if we need to run this one the main thread, but just to be sure..
    SDL_RunOnMainThread(open_url_in_main, strdup(url), false);

    Py_RETURN_NONE;
}

static void set_window_title_in_main(void *userdata)
{
    char *title = (char *)userdata;
    if (g_window != NULL) {
        SDL_SetWindowTitle(g_window, title);
    }
    SDL_free(title);
}

// Sets the host window's title (what the desktop shows in its task bar or dock, and in its own
// title bar with native decorations), on the main thread; returns at once.
static PyObject *fsapp_py_set_window_title(PyObject *self, PyObject *args)
{
    const char *title;
    if (!PyArg_ParseTuple(args, "s:set_window_title", &title)) {
        return NULL;
    }
    char *copy = SDL_strdup(title);
    if (copy == NULL || !SDL_RunOnMainThread(set_window_title_in_main, copy, false)) {
        SDL_free(copy);
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "Could not set the window title: %s",
                    SDL_GetError());
    }
    Py_RETURN_NONE;
}

// -------------------------------------------------------------------------------------------------

// FIXME: Could also use a single WINDOW_REQUEST variable here..
// static bool g_minimize_requested = false;
// static bool g_maximize_requested = false;
// static bool g_restore_requested = false;
// static bool g_close_requested = false;

static PyObject *fsapp_py_minimize_window(PyObject *self, PyObject *args)
{
    // g_minimize_requested = true;

    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_EVENT_FSAPP_WINDOW;
    event.user.code = FSAPP_WINDOW_MINIMIZE;
    // FIXME:
    // event.user.data1 = window;
    SDL_PushEvent(&event);

    Py_RETURN_NONE;
}

static PyObject *fsapp_py_maximize_window(PyObject *self, PyObject *args)
{
    // printf("maximize_requested\n");
    // g_maximize_requested = true;

    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_EVENT_FSAPP_WINDOW;
    event.user.code = FSAPP_WINDOW_MAXIMIZE;
    // FIXME:
    // event.user.data1 = window;
    SDL_PushEvent(&event);

    Py_RETURN_NONE;
}

static PyObject *fsapp_py_restore_window(PyObject *self, PyObject *args)
{
    // g_restore_requested = true;
    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_EVENT_FSAPP_WINDOW;
    event.user.code = FSAPP_WINDOW_RESTORE;
    // FIXME:
    // event.user.data1 = window;
    SDL_PushEvent(&event);

    Py_RETURN_NONE;
}

static PyObject *fsapp_py_close_window(PyObject *self, PyObject *args)
{
    // g_close_requested = true;
    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_EVENT_FSAPP_WINDOW;
    event.user.code = FSAPP_WINDOW_CLOSE;
    // FIXME:
    // event.user.data1 = window;
    SDL_PushEvent(&event);

    Py_RETURN_NONE;
}

static PyObject *fsapp_py_set_fullscreen(PyObject *self, PyObject *args)
{
    int fullscreen;
    if (!PyArg_ParseTuple(args, "p:set_fullscreen", &fullscreen)) {
        return NULL;
    }

    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_EVENT_FSAPP_WINDOW;
    event.user.code = fullscreen ? FSAPP_WINDOW_ENTER_FULLSCREEN : FSAPP_WINDOW_LEAVE_FULLSCREEN;
    // FIXME:
    // event.user.data1 = window;
    SDL_PushEvent(&event);

    Py_RETURN_NONE;
}

// _fsapp.set_full_keyboard(on): asks the host window side to turn full keyboard emulation on or
// off (_fsapp.pyi).
static PyObject *fsapp_py_set_full_keyboard(PyObject *self, PyObject *args)
{
    int on;
    if (!PyArg_ParseTuple(args, "p:set_full_keyboard", &on)) {
        return NULL;
    }
    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_EVENT_FSAPP_WINDOW;
    event.user.code = FSAPP_WINDOW_FULL_KEYBOARD;
    event.user.data1 = (void *)(intptr_t)(on ? 1 : 0);
    SDL_PushEvent(&event);
    Py_RETURN_NONE;
}

// _fsapp.get_full_keyboard(): whether full keyboard emulation is on (_fsapp.pyi).
static PyObject *fsapp_py_get_full_keyboard(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":get_full_keyboard")) {
        return NULL;
    }
    return PyBool_FromLong(fsapp_main_is_full_keyboard());
}

// -------------------------------------------------------------------------------------

static void window_destructor(PyObject *image_capsule)
{
    // Note, this will be called from the Python thread, so take care..
    printf("window_destructor\n");
    fsapp_window_t *window = (fsapp_window_t *)PyCapsule_GetPointer(image_capsule, "fsapp_window");
    SDL_assert(window != NULL);

    // SDL_DestroySurface(image->surface);
}

fsapp_window_t *fsapp_main_create_window(const char *title, int width, int height, bool fullscreen,
                                         bool native_decorations)
{
    fsapp_window_t *window = (fsapp_window_t *)g_malloc0(sizeof(fsapp_window_t));
    window->title = g_strdup(title);
    window->width = width;
    window->height = height;
    window->fullscreen = fullscreen;
    window->native_decorations = native_decorations;

    // The window is created, and added to the list of windows (the main thread's), by the main
    // thread when it handles the event.
    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_EVENT_FSAPP_WINDOW;
    event.user.code = FSAPP_WINDOW_CREATE;
    event.user.data1 = window;
    SDL_PushEvent(&event);
    return window;
}

// create_window(title, (width, height), fullscreen, native_decorations=False), the size in pixels.
static PyObject *emb_create_window(PyObject *self, PyObject *args)
{
    const char *title;
    int width, height;
    int fullscreen;
    int native_decorations = 0;
    if (!PyArg_ParseTuple(args, "s(ii)p|p:create_window", &title, &width, &height, &fullscreen,
                          &native_decorations)) {
        return NULL;
    }

    fsapp_window_t *window =
        fsapp_main_create_window(title, width, height, fullscreen, native_decorations);

    PyObject *capsule = PyCapsule_New(window, "fsapp_window", window_destructor);
    return capsule;
}

SDL_Color fsapp_main_get_background_color(void)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    // Assuming a single host window.
    return g_fsapp_window->background_color;
}

void fsapp_main_set_window_background_color(fsapp_window_t *window, SDL_Color color)
{
    // REVIEW: Written on the UI thread and read on the main thread without a lock, as before.
    window->background_color = color;
}

fsapp_background_dots_t fsapp_main_get_background_dots(void)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    SDL_LockSpinlock(&g_fsapp_window->background_dots_lock);
    fsapp_background_dots_t dots = g_fsapp_window->background_dots;
    SDL_UnlockSpinlock(&g_fsapp_window->background_dots_lock);
    return dots;
}

void fsapp_main_set_window_background_dots(fsapp_window_t *window,
                                           const fsapp_background_dots_t *dots)
{
    SDL_LockSpinlock(&window->background_dots_lock);
    bool changed = SDL_memcmp(&window->background_dots, dots, sizeof(*dots)) != 0;
    window->background_dots = *dots;
    SDL_UnlockSpinlock(&window->background_dots_lock);
    if (changed) {
        fsapp_frame_wake();
    }
}

static PyObject *emb_set_window_background_dots(PyObject *self, PyObject *args)
{
    PyObject *window_capsule;
    fsapp_background_dots_t dots = {};
    int r, g, b, a;
    if (!PyArg_ParseTuple(args, "Oi(iiii)(ff)(iiii):set_window_background_dots", &window_capsule,
                          &dots.spacing, &dots.area.x, &dots.area.y, &dots.area.w, &dots.area.h,
                          &dots.min_radius, &dots.max_radius, &r, &g, &b, &a)) {
        return NULL;
    }
    fsapp_window_t *window = (fsapp_window_t *)PyCapsule_GetPointer(window_capsule, "fsapp_window");
    SDL_assert(window != NULL);
    dots.spacing = SDL_max(dots.spacing, 0);
    dots.color = {(Uint8)r, (Uint8)g, (Uint8)b, (Uint8)a};
    fsapp_main_set_window_background_dots(window, &dots);
    Py_RETURN_NONE;
}

static PyObject *emb_set_window_background_color(PyObject *self, PyObject *args)
{
    PyObject *window_capsule;
    int r, g, b, a;
    if (!PyArg_ParseTuple(args, "O(iiii):set_window_background_color", &window_capsule, &r, &g, &b,
                          &a)) {
        return NULL;
    }
    fsapp_window_t *window = (fsapp_window_t *)PyCapsule_GetPointer(window_capsule, "fsapp_window");
    SDL_assert(window != NULL);
    fsapp_main_set_window_background_color(window, {(Uint8)r, (Uint8)g, (Uint8)b, (Uint8)a});
    Py_RETURN_NONE;
}

void fsapp_main_set_quit_function(fsapp_main_quit_function_t quit_function)
{
    fsapp.quit_function = quit_function;
}

void fsapp_main_quit(void)
{
    if (fsapp.quit_function == NULL) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "Quit requested, but no quit function is set");
        return;
    }
    fsapp.quit_function();
    // The main loop looks at the quit request when it runs (also from Python, on the UI thread).
    fsapp_frame_wake();
}

void fsapp_main_stop_with_error(const char *message)
{
    SDL_assert(SDL_IsMainThread());
    SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "%s", message);
    if (fsapp.error == NULL) {
        fsapp.error = SDL_strdup(message);
    }
    fsapp_main_quit();
}

const char *fsapp_main_get_error(void)
{
    SDL_assert(SDL_IsMainThread());
    return fsapp.error;
}

static PyObject *fsapp_main_python_quit(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":quit")) {
        return NULL;
    }

    fsapp_main_quit();

    Py_RETURN_NONE;
}

static PyObject *fsapp_main_python_get_mouse_grab(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":get_mouse_grab")) {
        return NULL;
    }
    if (fsapp_input_is_grab_wanted()) {
        Py_RETURN_TRUE;
    } else {
        Py_RETURN_FALSE;
    }
}

static PyObject *fsapp_main_python_release_input_grab(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":release_input_grab")) {
        return NULL;
    }
    fsapp_input_release_grab();
    Py_RETURN_NONE;
}

// -------------------------------------------------------------------------------------------------

static void fsapp_event_capsule_destructor(PyObject *capsule)
{
    SDL_Event *event = (SDL_Event *)PyCapsule_GetPointer(capsule, "SDL_Event");
    // printf("Free SDL Event %p\n", event);
    if (event->type == SDL_EVENT_FSAPP_CUSTOM) {
        printf("Freeing SDL_EVENT_FSAPP_CUSTOM event %p\n", event);
        // data1 is used to pass integers
        // if (event->user.data1 != NULL) {
        //     free(event->user.data1);
        // }
        if (event->user.data2 != NULL) {
            free(event->user.data2);
        }
    }
    free(event);
}

static PyObject *fsapp_main_python_get_events(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":get_events")) {
        return NULL;
    }

    // Using python capsules to tie the lifetime of the data to the python references. The downside
    // is that we must call another function to get the pointer.

    SDL_LockMutex(g_fsapp_event_mutex);

    int len = g_list_length(g_event_list);
    PyObject *result = PyList_New(len);
    int k = 0;
    for (GList *item = g_event_list; item; item = item->next) {
        PyObject *capsule = PyCapsule_New(item->data, "SDL_Event", fsapp_event_capsule_destructor);
        PyList_SET_ITEM(result, k++, capsule);
        // PyList_SET_ITEM(result, k++, PyLong_FromVoidPtr(item->data));
    }

    // Only free list itself; item ownership is moved to the Python capsules
    g_list_free(g_event_list);
    g_event_list = NULL;

    SDL_UnlockMutex(g_fsapp_event_mutex);

    return result;
}

static PyObject *fsapp_main_python_get_event_pointer(PyObject *self, PyObject *args)
{
    PyObject *event_capsule;
    if (!PyArg_ParseTuple(args, "O:get_event_pointer", &event_capsule)) {
        return NULL;
    }
    void *pointer = PyCapsule_GetPointer(event_capsule, "SDL_Event");
    SDL_assert(pointer != NULL);

    return PyLong_FromVoidPtr(pointer);
}

static PyObject *fsapp_main_python_get_main_channel(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":get_main_channel")) {
        return NULL;
    }

    // We don't really need an destructor here; the main channel should have lifetime equal the
    // program, so we don't bother, for now at least.
    PyObject *capsule = PyCapsule_New(g_fsapp_main_channel, "fsapp_channel_t", NULL);
    return capsule;
}

static PyObject *fsapp_main_python_get_monotonic_us(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":get_monotonic_us")) {
        return NULL;
    }
    return PyLong_FromLongLong((int64_t)SDL_NS_TO_US(SDL_GetTicksNS()));
}

static PyObject *fsapp_main_python_request_ui_frame(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":request_ui_frame")) {
        return NULL;
    }
    fsapp_pythonthread_request_ui_frame();
    Py_RETURN_NONE;
}

// _fsapp.log(priority, text): logs the text with SDL's logging at SDL's priority, the one way from
// Python into the log (fsapp/log.py). The text is never the format. What UTF-8 cannot encode (a
// lone surrogate) is written as a backslash escape.
static PyObject *fsapp_main_python_log(PyObject *self, PyObject *args)
{
    int priority;
    PyObject *text;
    if (!PyArg_ParseTuple(args, "iU:log", &priority, &text)) {
        return NULL;
    }
    if (priority < SDL_LOG_PRIORITY_TRACE || priority > SDL_LOG_PRIORITY_CRITICAL) {
        PyErr_Format(PyExc_ValueError, "Not a log priority: %d", priority);
        return NULL;
    }
    PyObject *utf8 = PyUnicode_AsEncodedString(text, "utf-8", "backslashreplace");
    if (utf8 == NULL) {
        return NULL;
    }
    SDL_LogMessage(SDL_LOG_CATEGORY_APPLICATION, (SDL_LogPriority)priority, "%s",
                   PyBytes_AS_STRING(utf8));
    Py_DECREF(utf8);
    Py_RETURN_NONE;
}

// The display scale predicted before the host window exists (fsapp_main_init).
static float g_predicted_display_scale = 1.0f;

// The display scale of the last configure, or the predicted one before the host window exists.
static float get_display_scale(void)
{
    fsapp_pixels_configure_t configure;
    if (fsapp_input_get_configure(&configure)) {
        return configure.scale;
    }
    return g_predicted_display_scale;
}

// _fsapp.get_display_scale().
static PyObject *fsapp_main_python_get_display_scale(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":get_display_scale")) {
        return NULL;
    }
    return PyFloat_FromDouble(get_display_scale());
}

// The system's theme (an SDL_SystemTheme), read on the main thread (fs/app/main.h), and the test
// aid's theme that stands for it (-1: none).
static SDL_AtomicInt g_system_theme;
static SDL_AtomicInt g_test_system_theme = {-1};

static const char *system_theme_name(int theme)
{
    switch (theme) {
    case SDL_SYSTEM_THEME_LIGHT:
        return "light";
    case SDL_SYSTEM_THEME_DARK:
        return "dark";
    default:
        return "unknown";
    }
}

// The system's theme as SDL has it, or the test aid's. Main thread.
static int read_system_theme(void)
{
    int test_theme = SDL_GetAtomicInt(&g_test_system_theme);
    return test_theme >= 0 ? test_theme : (int)SDL_GetSystemTheme();
}

// Reads the system's theme when fsapp starts, before the UI thread does.
static void init_system_theme(void)
{
    int theme = read_system_theme();
    SDL_SetAtomicInt(&g_system_theme, theme);
    SDL_Log("System theme: %s", system_theme_name(theme));
}

// SDL says the system's theme has changed: keeps the new one, and tells the UI thread when it
// differs. Main thread.
static void update_system_theme(void)
{
    int theme = read_system_theme();
    int previous = SDL_SetAtomicInt(&g_system_theme, theme);
    if (theme != previous) {
        SDL_Log("System theme: %s (was %s)", system_theme_name(theme), system_theme_name(previous));
        fsapp_events_push_int(FSAPP_SYSTEM_THEME_CHANGED_EVENT, theme);
    }
}

void fsapp_main_set_test_system_theme(SDL_SystemTheme theme)
{
    SDL_SetAtomicInt(&g_test_system_theme, (int)theme);
}

// _fsapp.get_system_theme(): the system's theme, an SDL_SystemTheme (0 unknown, 1 light, 2 dark).
static PyObject *fsapp_main_python_get_system_theme(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":get_system_theme")) {
        return NULL;
    }
    return PyLong_FromLong(SDL_GetAtomicInt(&g_system_theme));
}

static PyObject *fsapp_main_python_register_shortcut(PyObject *self, PyObject *args);
static PyObject *fsapp_main_python_take_shortcut_callbacks(PyObject *self, PyObject *args);
static PyObject *fsapp_main_python_register_menu_input(PyObject *self, PyObject *args);

// -------------------------------------------------------------------------------------------------

static PyMethodDef EmbMethods[] = {
    {"create_window", emb_create_window, METH_VARARGS, "..."},
    {"set_window_background_color", emb_set_window_background_color, METH_VARARGS, "..."},
    {"set_window_background_dots", emb_set_window_background_dots, METH_VARARGS, "..."},
    // { "set_surface_position", emb_set_surface_position, METH_VARARGS,
    // "..." },
    {"maximize_window", fsapp_py_maximize_window, METH_VARARGS, "..."},
    {"restore_window", fsapp_py_restore_window, METH_VARARGS, "..."},
    {"minimize_window", fsapp_py_minimize_window, METH_VARARGS, "..."},
    {"close_window", fsapp_py_close_window, METH_VARARGS, "..."},
    {"open_file_dialog", fsapp_py_open_file_dialog, METH_VARARGS,
     "open_file_dialog(surface, dialog, save=False, file_type=None, default_location=None, "
     "allow_many=False, folder=False): a file dialog that calls the dialog's _add_file for each "
     "path chosen and on_accept, or on_cancel; with save, it chooses where to save a file, with "
     "folder, folders. file_type is (name, extensions), the extensions separated by semicolons, "
     "or a list of them, the first chosen at the start; default_location is the folder it starts "
     "in; allow_many lets more than one be chosen."},
    {"open_url", fsapp_py_open_url, METH_VARARGS, "..."},
    {"set_window_title", fsapp_py_set_window_title, METH_VARARGS,
     "set_window_title(title): the host window's title, set on the main thread."},
    {"set_fullscreen", fsapp_py_set_fullscreen, METH_VARARGS, "..."},
    {"set_full_keyboard", fsapp_py_set_full_keyboard, METH_VARARGS, "..."},
    {"get_full_keyboard", fsapp_py_get_full_keyboard, METH_VARARGS, "..."},
    {"quit", fsapp_main_python_quit, METH_VARARGS, "..."},
    {"get_mouse_grab", fsapp_main_python_get_mouse_grab, METH_VARARGS, "..."},
    {"release_input_grab", fsapp_main_python_release_input_grab, METH_VARARGS, "..."},
    {"get_events", fsapp_main_python_get_events, METH_VARARGS, "..."},
    {"get_event_pointer", fsapp_main_python_get_event_pointer, METH_VARARGS, "..."},
    {"get_main_channel", fsapp_main_python_get_main_channel, METH_VARARGS, "..."},
    {"get_monotonic_us", fsapp_main_python_get_monotonic_us, METH_VARARGS, "..."},
    {"request_ui_frame", fsapp_main_python_request_ui_frame, METH_VARARGS, "..."},
    {"log", fsapp_main_python_log, METH_VARARGS, "..."},
    {"register_shortcut", fsapp_main_python_register_shortcut, METH_VARARGS, "..."},
    {"take_shortcut_callbacks", fsapp_main_python_take_shortcut_callbacks, METH_VARARGS, "..."},
    {"register_menu_input", fsapp_main_python_register_menu_input, METH_VARARGS, "..."},
    {"get_display_scale", fsapp_main_python_get_display_scale, METH_VARARGS, "..."},
    {"get_system_theme", fsapp_main_python_get_system_theme, METH_VARARGS,
     "get_system_theme(): the system's theme, an SDL_SystemTheme (0 unknown, 1 light, 2 dark)"},
    {NULL, NULL, 0, NULL}};

static PyModuleDef EmbModule = {
    PyModuleDef_HEAD_INIT, "_fsapp", NULL, -1, EmbMethods, NULL, NULL, NULL, NULL};

static PyObject *PyInit_fsapp(void)
{
    PyObject *module = PyModule_Create(&EmbModule);
    if (module == NULL) {
        return NULL;
    }
    // SDL's log priorities, for _fsapp.log.
    static const struct {
        const char *name;
        SDL_LogPriority priority;
    } priorities[] = {
        {"LOG_PRIORITY_TRACE", SDL_LOG_PRIORITY_TRACE},
        {"LOG_PRIORITY_VERBOSE", SDL_LOG_PRIORITY_VERBOSE},
        {"LOG_PRIORITY_DEBUG", SDL_LOG_PRIORITY_DEBUG},
        {"LOG_PRIORITY_INFO", SDL_LOG_PRIORITY_INFO},
        {"LOG_PRIORITY_WARN", SDL_LOG_PRIORITY_WARN},
        {"LOG_PRIORITY_ERROR", SDL_LOG_PRIORITY_ERROR},
        {"LOG_PRIORITY_CRITICAL", SDL_LOG_PRIORITY_CRITICAL},
    };
    for (const auto &entry : priorities) {
        if (PyModule_AddIntConstant(module, entry.name, entry.priority) < 0) {
            Py_DECREF(module);
            return NULL;
        }
    }
    if (PyModule_AddIntConstant(module, "SHORTCUT_MOD", fsapp_main_get_shortcut_mod()) < 0 ||
        PyModule_AddIntConstant(module, "TITLE_BAR_HEIGHT", FSAPP_PIXELS_TITLE_BAR_HEIGHT) < 0) {
        Py_DECREF(module);
        return NULL;
    }
    return module;
}

bool fsapp_main_install_python_log(void)
{
    PyObject *module = PyImport_ImportModule("fsapp.log");
    PyObject *result = module ? PyObject_CallMethod(module, "install", NULL) : NULL;
    Py_XDECREF(module);
    if (result == NULL) {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "Could not send Python's output to the log");
        // To the real stderr, as sys.stderr was not replaced.
        PyErr_Print();
        return false;
    }
    Py_DECREF(result);
    return true;
}

// The window's size in window coordinates and in pixels, as SDL has them now (the size in pixels
// is the size in window coordinates when SDL cannot give it).
static void get_pixels_sizes(SDL_Window *window, fsapp_pixels_sizes_t *sizes)
{
    SDL_GetWindowSize(window, &sizes->width, &sizes->height);
    if (!SDL_GetWindowSizeInPixels(window, &sizes->pixel_width, &sizes->pixel_height)) {
        sizes->pixel_width = sizes->width;
        sizes->pixel_height = sizes->height;
    }
}

static SDL_HitTestResult SDLCALL hit_test_callback(SDL_Window *win, const SDL_Point *area,
                                                   void *data)
{
    // FIXME: Not if maximized / fullscreen?
    // FIXME: Possibly get these rectangle areas via Python

    // No special areas while a button other than the left is held, such as the right button that
    // holds the workspace's menus open over the title bar: on macOS, SDL drops the pointer events
    // over a draggable area (Cocoa's processHitTest, for right and middle presses, drags and
    // releases too), so the menus would neither open nor follow the pointer there, nor see the
    // release. Only the left button drags the window. SDL asks before it records a press or a
    // release, so the buttons are the system's (with the button being pressed) and SDL's (with the
    // button being released). The hit test comes from the system, never from the automation
    // channel's pushed events, which change neither.
    SDL_MouseButtonFlags buttons =
        SDL_GetGlobalMouseState(NULL, NULL) | SDL_GetMouseState(NULL, NULL);
    if ((buttons & ~SDL_BUTTON_LMASK) != 0) {
        return SDL_HITTEST_NORMAL;
    }

    // The point converted from window coordinates to pixels, and the zones scaled by the display
    // scale of the last configure, the one fsgui's title bar follows.
    fsapp_pixels_sizes_t sizes;
    get_pixels_sizes(win, &sizes);
    float x, y;
    fsapp_pixels_convert_from_window_position(&sizes, (float)area->x, (float)area->y, &x, &y);
    float display_scale = get_display_scale();
    switch (fsapp_pixels_hit_test(sizes.pixel_width, sizes.pixel_height, x, y, display_scale)) {
    case FSAPP_PIXELS_HIT_DRAGGABLE:
        return SDL_HITTEST_DRAGGABLE;
    case FSAPP_PIXELS_HIT_RESIZE_LEFT:
        return SDL_HITTEST_RESIZE_LEFT;
    case FSAPP_PIXELS_HIT_RESIZE_RIGHT:
        return SDL_HITTEST_RESIZE_RIGHT;
    case FSAPP_PIXELS_HIT_RESIZE_BOTTOM:
        return SDL_HITTEST_RESIZE_BOTTOM;
    case FSAPP_PIXELS_HIT_RESIZE_BOTTOM_LEFT:
        return SDL_HITTEST_RESIZE_BOTTOMLEFT;
    case FSAPP_PIXELS_HIT_RESIZE_BOTTOM_RIGHT:
        return SDL_HITTEST_RESIZE_BOTTOMRIGHT;
    case FSAPP_PIXELS_HIT_NORMAL:
        break;
    }
    return SDL_HITTEST_NORMAL;
}

static void init_shortcuts(void);

// The pixel density the host window will have, predicted before it exists and knows its display:
// the primary display's desktop mode's (1 except on macOS and Wayland).
// REVIEW: Wrong when the window opens on another display with another density, such as a Retina
// display beside a non-Retina primary display on a Mac (the window may open at twice its intended
// size), and unknown on Wayland, where SDL may not know an output's density before a window is on
// it. Check on such a Mac and on GNOME Wayland at 150 %: the log's SDL_CreateWindow line (the
// predicted density) against the Host window line (the window's sizes).
static float predict_pixel_density(void)
{
    const SDL_DisplayMode *mode = SDL_GetDesktopDisplayMode(SDL_GetPrimaryDisplay());
    if (mode != NULL && mode->pixel_density > 0.0f) {
        return mode->pixel_density;
    }
    return 1.0f;
}

// The display scale the host window will have (SDL_GetWindowDisplayScale is the display's content
// scale times the window's pixel density), predicted before it exists: the primary display's
// content scale times the predicted pixel density.
// REVIEW: Wrong where predict_pixel_density is, or when the window opens on a display with another
// content scale than the primary display's (Windows with monitors at different scales). Check on a
// Retina Mac, on Windows at 125 % and 150 % and on GNOME Wayland at 150 % that the log's Predicted
// display scale equals the first Configure's; until that configure, fsgui is laid out at the
// predicted scale.
static float predict_display_scale(void)
{
    float content_scale = SDL_GetDisplayContentScale(SDL_GetPrimaryDisplay());
    if (content_scale <= 0.0f) {
        content_scale = 1.0f;
    }
    return fsapp_testaids_override_display_scale(content_scale * predict_pixel_density());
}

bool fsapp_main_init(int argc, char *argv[], int *error)
{
    // FIXME: Maybe option parsing can be moved to python...?
    for (int i = 1; i < argc; i++) {
        // printf("%d %s\n", i, argv[i]);
        if (SDL_strcmp(argv[i], "--fullscreen")) {
            g_want_fullscreen = true;
        }
    }

    dialog_data_mutex = SDL_CreateMutex();
    g_fsapp_event_mutex = SDL_CreateMutex();

    g_fsapp_main_channel = fsapp_channel_create();

    init_shortcuts();

    // FIXME: Order should be (roughly):
    // - Init SDL
    // - Init Python
    // - Create window
    // - Run initial Python code
    // - Start main rendering loop
    // = (Get a basic UI "skeleton" UP and running as quickly as possible?)
    // - Init emulation - via C and/or Python
    // - Start emulation

    // Maybe control emulation init via Python - Python can also call back
    // into C for some setup (callbacks), but why not control the order of that
    // from Python?

    // if (!SDL_Init(SDL_INIT_VIDEO)) {
    //     SDL_Log("Couldn't initialize SDL: %s", SDL_GetError());
    //     return SDL_APP_FAILURE;
    // }

    // We want all clicks, also the "first ones"
    SDL_SetHint(SDL_HINT_MOUSE_FOCUS_CLICKTHROUGH, "1");
    // Text fields draw the input method's composition themselves (TextEditing, fs/app/input.h); the
    // system draws the candidates.
    SDL_SetHint(SDL_HINT_IME_IMPLEMENTED_UI, "composition");

    g_predicted_display_scale = predict_display_scale();
    SDL_Log("Predicted display scale: %g", g_predicted_display_scale);
    init_system_theme();

    // Init fsapp modules
    fsapp_automation_input_init();
    fsapp_automation_ui_init();
    fsapp_automation_screenshot_init();
    fsapp_chain_python_init();
    fsapp_channel_init();
    fsapp_events_init();

    fsapp_font_init();
    fsapp_image_init();
    fsapp_surface_init();

    // Must initialize the embedded modules before Py_Initialize
    // numargs = argc;
    PyImport_AppendInittab("_fsapp", &PyInit_fsapp);

    // Initializing Python after SDL makes Ctrl+C work in terminals.
    // (Comment no longer relevant?, Python in isolation mode does not set up
    // signal handlers?)

    return true;
}

// ----------------------------------------------------------------------------

static void fsapp_main_toggle_fullscreen(void)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    fsapp_window_t *window = (fsapp_window_t *)g_windows->data;
    window->fullscreen = !window->fullscreen;
    SDL_Log("Set fullscreen = %d", window->fullscreen);
    SDL_SetWindowFullscreen(g_window, window->fullscreen);
}

void fsapp_main_get_window_size(int *width, int *height)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    *width = g_window_width;
    *height = g_window_height;
}

void fsapp_main_get_window_size_in_pixels(int *width, int *height)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    SDL_GetWindowSizeInPixels(g_window, width, height);
}

void fsapp_main_convert_to_window_position(float pixel_x, float pixel_y, float *x, float *y)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    if (g_window == NULL) {
        *x = pixel_x;
        *y = pixel_y;
        return;
    }
    fsapp_pixels_sizes_t sizes;
    get_pixels_sizes(g_window, &sizes);
    fsapp_pixels_convert_to_window_position(&sizes, pixel_x, pixel_y, x, y);
}

void fsapp_main_convert_event_to_pixels(SDL_Event *event)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    float *x, *y;
    switch (event->type) {
    case SDL_EVENT_MOUSE_MOTION:
        x = &event->motion.x;
        y = &event->motion.y;
        break;
    case SDL_EVENT_MOUSE_BUTTON_DOWN:
    case SDL_EVENT_MOUSE_BUTTON_UP:
        x = &event->button.x;
        y = &event->button.y;
        break;
    case SDL_EVENT_MOUSE_WHEEL:
        x = &event->wheel.mouse_x;
        y = &event->wheel.mouse_y;
        break;
    case SDL_EVENT_DROP_FILE:
    case SDL_EVENT_DROP_POSITION:
        x = &event->drop.x;
        y = &event->drop.y;
        break;
    default:
        return;
    }
    if (g_window == NULL) {
        return;
    }
    fsapp_pixels_sizes_t sizes;
    get_pixels_sizes(g_window, &sizes);
    fsapp_pixels_convert_from_window_position(&sizes, *x, *y, x, y);
}

bool fsapp_main_is_relative_mouse(void)
{
    if (g_fsapp_window == NULL) {
        return false;
    }
    return g_fsapp_window->relative_mouse;
}

void fsapp_main_set_relative_mouse(bool relative_mouse)
{
    if (g_fsapp_window != NULL) {
        g_fsapp_window->relative_mouse = relative_mouse;
    }
}

// ----------------------------------------------------------------------------
// Shortcuts (fs/app/main.h).

namespace
{

// What a shortcut does: a C callback on the main thread, or a Python callable for the UI thread.
// Registrations are never removed, so the Python callable (a reference of the registration's own)
// lives as long as the program.
struct shortcut {
    SDL_Keycode key;
    SDL_Keymod modifiers;
    fsapp_main_shortcut_callback_t callback;
    void *data;
    PyObject *python_callback;
};

} // namespace

// The registry, written by registrations (any thread) and read by the host window side, the menu
// input's Python callable, and the Python callables of the shortcuts (and the menu input) pressed
// since the UI thread last took them, under the mutex. Registrations are never removed, so their
// callables live as long as the program.
static struct {
    SDL_Mutex *mutex;
    fsapp_shortcuts_t *registry;
    std::vector<PyObject *> pressed_python_callbacks;
    PyObject *menu_input_callback;
} fsapp_main_shortcuts;

SDL_Keymod fsapp_main_get_shortcut_mod(void)
{
#ifdef FSAPP_OS_MACOS
    return SDL_KMOD_LGUI;
#else
    return SDL_KMOD_LALT;
#endif
}

SDL_Scancode fsapp_main_get_shortcut_mod_scancode(void)
{
#ifdef FSAPP_OS_MACOS
    return SDL_SCANCODE_LGUI;
#else
    return SDL_SCANCODE_LALT;
#endif
}

static int register_shortcut(SDL_Keycode key, SDL_Keymod modifiers,
                             fsapp_main_shortcut_callback_t callback, void *data,
                             PyObject *python_callback)
{
    SDL_assert(fsapp_main_shortcuts.mutex != NULL);
    shortcut *s = new shortcut{key, modifiers, callback, data, python_callback};
    SDL_LockMutex(fsapp_main_shortcuts.mutex);
    int id = fsapp_shortcuts_add(fsapp_main_shortcuts.registry, key, modifiers, s);
    SDL_UnlockMutex(fsapp_main_shortcuts.mutex);
    if (id == 0) {
        delete s;
    }
    return id;
}

int fsapp_main_register_shortcut(SDL_Keycode key, SDL_Keymod modifiers,
                                 fsapp_main_shortcut_callback_t callback, void *data)
{
    SDL_assert(callback != NULL);
    return register_shortcut(key, modifiers, callback, data, NULL);
}

bool fsapp_main_set_shortcut_flags(int id, unsigned flags)
{
    SDL_assert(fsapp_main_shortcuts.mutex != NULL);
    SDL_LockMutex(fsapp_main_shortcuts.mutex);
    bool found = fsapp_shortcuts_set_flags(fsapp_main_shortcuts.registry, id, flags);
    SDL_UnlockMutex(fsapp_main_shortcuts.mutex);
    return found;
}

// The shortcut's name for the log, such as "Mod+G" or "F12".
static void get_shortcut_name(const shortcut *s, char *name, size_t size)
{
    char modifiers[16] = "";
    if (s->modifiers == fsapp_main_get_shortcut_mod()) {
        SDL_strlcpy(modifiers, "Mod+", sizeof(modifiers));
    } else if (s->modifiers != SDL_KMOD_NONE) {
        SDL_snprintf(modifiers, sizeof(modifiers), "0x%04x+", s->modifiers);
    }
    SDL_snprintf(name, size, "%s%s", modifiers, SDL_GetKeyName(s->key));
}

// Full keyboard emulation (fs/app/main.h). The mode is written on the host window side and read on
// any thread; the rest is the host window side's.
static SDL_AtomicInt g_full_keyboard;
// Applied: on, while the emulation has the input (fsapp_main_is_full_keyboard_applied).
static SDL_AtomicInt g_full_keyboard_applied;
static struct {
    // Turned on (Mod+K, _fsapp.set_full_keyboard), and whether an emulation session runs: the
    // mode is on while both are.
    bool wanted;
    bool session_running;
    // The system's quit keys (Cmd+Q on macOS, Alt+F4 elsewhere) are down, as the key events handled
    // so far say, so that the quit request they make comes while they are (SDL_EVENT_QUIT is queued
    // after the key's press and before its release).
    bool quit_keys_down;
    // macOS: the system's hot keys are turned off (CGSSetGlobalHotKeyOperatingMode).
    bool system_hot_keys_off;
} g_full_keyboard_state;

bool fsapp_main_is_full_keyboard(void)
{
    return SDL_GetAtomicInt(&g_full_keyboard) != 0;
}

bool fsapp_main_is_full_keyboard_applied(void)
{
    return SDL_GetAtomicInt(&g_full_keyboard_applied) != 0;
}

static void follow_quit_keys(const SDL_Event *event)
{
#ifdef FSAPP_OS_MACOS
    SDL_Keycode quit_key = SDLK_Q;
    SDL_Keymod quit_mod = SDL_KMOD_GUI;
#else
    SDL_Keycode quit_key = SDLK_F4;
    SDL_Keymod quit_mod = SDL_KMOD_ALT;
#endif
    if (event->key.key == quit_key) {
        g_full_keyboard_state.quit_keys_down = event->key.down && (event->key.mod & quit_mod) != 0;
    }
}

#ifdef FSAPP_OS_MACOS
// The private CoreGraphics call that SDL's keyboard grab makes on macOS only when SDL is built with
// SDL_MAC_NO_SANDBOX (not by default), looked up at run time so that FS-UAE starts also where it is
// missing. The mode belongs to the process's connection to the window server.
typedef int (*cgs_default_connection_t)(void);
typedef int (*cgs_set_hot_key_mode_t)(int connection, int mode);
static const int CGS_GLOBAL_HOT_KEY_ENABLE = 0;
static const int CGS_GLOBAL_HOT_KEY_DISABLE = 1;

static bool set_system_hot_keys_off(bool off)
{
    static cgs_default_connection_t default_connection =
        (cgs_default_connection_t)dlsym(RTLD_DEFAULT, "_CGSDefaultConnection");
    static cgs_set_hot_key_mode_t set_mode =
        (cgs_set_hot_key_mode_t)dlsym(RTLD_DEFAULT, "CGSSetGlobalHotKeyOperatingMode");
    if (default_connection == NULL || set_mode == NULL) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "Full keyboard emulation: the system's shortcuts cannot be turned off "
                    "(CGSSetGlobalHotKeyOperatingMode not found)");
        return false;
    }
    int error = set_mode(default_connection(),
                         off ? CGS_GLOBAL_HOT_KEY_DISABLE : CGS_GLOBAL_HOT_KEY_ENABLE);
    if (error != 0) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "Full keyboard emulation: CGSSetGlobalHotKeyOperatingMode failed (%d)", error);
        return false;
    }
    SDL_Log("Full keyboard emulation: the system's shortcuts %s", off ? "off" : "on again");
    return true;
}

static void turn_system_hot_keys_on_at_exit(void)
{
    if (g_full_keyboard_state.system_hot_keys_off) {
        set_system_hot_keys_off(false);
        g_full_keyboard_state.system_hot_keys_off = false;
    }
}
#endif

// macOS: the system's hot keys are off while full keyboard emulation is on and the host window has
// the keyboard focus (SDL's own keyboard grab follows the focus by itself).
static void update_system_hot_keys(void)
{
#ifdef FSAPP_OS_MACOS
    bool off = fsapp_main_is_full_keyboard_applied() && g_window != NULL &&
               (SDL_GetWindowFlags(g_window) & SDL_WINDOW_INPUT_FOCUS) != 0;
    if (off == g_full_keyboard_state.system_hot_keys_off) {
        return;
    }
    static bool exit_handler_added;
    if (off && !exit_handler_added) {
        atexit(turn_system_hot_keys_on_at_exit);
        exit_handler_added = true;
    }
    // REVIEW: When the call fails, it is not tried again until the mode or the focus changes.
    if (set_system_hot_keys_off(off) || !off) {
        g_full_keyboard_state.system_hot_keys_off = off;
    }
#endif
}

// Carries out the mode while the emulation has the input: Mod ignored by the shortcuts, the
// keyboard grab, Alt+F4 on Windows and the system's hot keys on macOS. With force, also when it was
// applied already (the host window made since).
static void apply_full_keyboard(bool force)
{
    bool on = fsapp_main_is_full_keyboard() && fsapp_input_has_emulation_input();
    if (on == fsapp_main_is_full_keyboard_applied() && !force) {
        return;
    }
    SDL_SetAtomicInt(&g_full_keyboard_applied, on ? 1 : 0);
    if (fsapp_main_is_full_keyboard()) {
        SDL_Log("Full keyboard emulation %s",
                on ? "applied (the keyboard grabbed)" : "suspended (a UI window has the keys)");
    }
    SDL_LockMutex(fsapp_main_shortcuts.mutex);
    fsapp_shortcuts_set_ignored_modifiers(fsapp_main_shortcuts.registry,
                                          on ? fsapp_main_get_shortcut_mod() : SDL_KMOD_NONE);
    SDL_UnlockMutex(fsapp_main_shortcuts.mutex);
    // Windows: Alt+F4 reaches the Amiga instead of closing the window.
    SDL_SetHint(SDL_HINT_WINDOWS_CLOSE_ON_ALT_F4, on ? "0" : "1");
    if (g_window != NULL && !SDL_SetWindowKeyboardGrab(g_window, on)) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "Full keyboard emulation: no keyboard grab: %s",
                    SDL_GetError());
    }
    update_system_hot_keys();
}

// The mode follows what is wanted while a session runs, and is off without one.
static void update_full_keyboard(void)
{
    bool on = g_full_keyboard_state.wanted && g_full_keyboard_state.session_running;
    if (on == fsapp_main_is_full_keyboard()) {
        return;
    }
    SDL_SetAtomicInt(&g_full_keyboard, on ? 1 : 0);
    bool session_ended = !on && g_full_keyboard_state.wanted;
    SDL_Log("Full keyboard emulation %s%s", on ? "on" : "off",
            session_ended ? " (the session ended)" : "");
    apply_full_keyboard(false);
    // The UI hears of it from an app event (fsuae/gui/fullkeyboardnotification.py): 1 on, 0 off,
    // -1 off because the session ended.
    fsapp_events_push_int("FSAPP_FULL_KEYBOARD", on ? 1 : session_ended ? -1 : 0);
}

void fsapp_main_on_emulation_input_changed(void)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    apply_full_keyboard(false);
}

void fsapp_main_set_full_keyboard(bool on)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    g_full_keyboard_state.wanted = on;
    update_full_keyboard();
}

void fsapp_main_set_session_running(bool running)
{
    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_EVENT_FSAPP_WINDOW;
    event.user.code = FSAPP_WINDOW_SESSION;
    event.user.data1 = (void *)(intptr_t)(running ? 1 : 0);
    SDL_PushEvent(&event);
}

bool fsapp_main_handle_shortcut_event(const SDL_Event *event)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    if (event->type != SDL_EVENT_KEY_DOWN && event->type != SDL_EVENT_KEY_UP) {
        return false;
    }
    follow_quit_keys(event);
    fsapp_shortcuts_hit_t hit;
    shortcut pressed = {};
    // As routing decides it (fs/app/routing.h): the emulation has the input while its surface is
    // the key target or the input grab is applied.
    const void *emulation_surface = fsapp_input_get_emulation_surface();
    bool emulation_input =
        fsapp_input_is_grab_applied() ||
        (emulation_surface != NULL && fsapp_input_get_key_target() == emulation_surface);
    SDL_LockMutex(fsapp_main_shortcuts.mutex);
    fsapp_shortcuts_handle_key(fsapp_main_shortcuts.registry, event->key.key, event->key.mod,
                               event->key.down, event->key.repeat, emulation_input, &hit);
    if (hit.activated) {
        pressed = *(const shortcut *)hit.data;
        if (pressed.python_callback != NULL) {
            fsapp_main_shortcuts.pressed_python_callbacks.push_back(pressed.python_callback);
        }
    }
    SDL_UnlockMutex(fsapp_main_shortcuts.mutex);
    if (hit.activated) {
        if (!event->key.repeat) {
            char name[64];
            get_shortcut_name(&pressed, name, sizeof(name));
            SDL_Log("Shortcut %s", name);
        }
        // The C callback runs outside the lock, so that it may register shortcuts.
        if (pressed.callback != NULL) {
            pressed.callback(pressed.data);
        } else {
            // The UI thread runs the Python callback in its next UI frame (fsapp._frame).
            fsapp_pythonthread_wake();
        }
    }
    return hit.consumed;
}

static void toggle_fullscreen_shortcut(void *data)
{
    fsapp_main_toggle_fullscreen();
}

static void toggle_mouse_grab_shortcut(void *data)
{
    fsapp_input_toggle_grab();
}

static void quit_shortcut(void *data)
{
    fsapp_main_quit();
}

static void toggle_full_keyboard_shortcut(void *data)
{
    if (!g_full_keyboard_state.session_running) {
        SDL_Log("Full keyboard emulation: only while an emulation session runs");
        return;
    }
    fsapp_main_set_full_keyboard(!fsapp_main_is_full_keyboard());
}

static void init_shortcuts(void)
{
    fsapp_main_shortcuts.mutex = SDL_CreateMutex();
    fsapp_main_shortcuts.registry = fsapp_shortcuts_create();
    SDL_Keymod mod = fsapp_main_get_shortcut_mod();
    // F12 is also a modifier key, the same as Mod: F12+G is Mod+G, and F12 alone (the workspace,
    // registered by the top) is activated on its release.
    fsapp_shortcuts_set_modifier_key(fsapp_main_shortcuts.registry, SDLK_F12, mod);
    fsapp_main_register_shortcut(SDLK_F11, SDL_KMOD_NONE, toggle_fullscreen_shortcut, NULL);
    fsapp_main_register_shortcut(SDLK_F, mod, toggle_fullscreen_shortcut, NULL);
    fsapp_main_register_shortcut(SDLK_G, mod, toggle_mouse_grab_shortcut, NULL);
    // Mod+K (and F12+K) only while the emulation has the input: in the F12 workspace it does
    // nothing, and the key goes to the focused window.
    int full_keyboard =
        fsapp_main_register_shortcut(SDLK_K, mod, toggle_full_keyboard_shortcut, NULL);
    fsapp_main_set_shortcut_flags(full_keyboard, FSAPP_SHORTCUTS_EMULATION_INPUT);
    fsapp_main_register_shortcut(SDLK_Q, mod, quit_shortcut, NULL);
}

// _fsapp.register_shortcut(key, modifiers, callback): registers a shortcut whose callback runs on
// the UI thread (_fsapp.pyi).
static PyObject *fsapp_main_python_register_shortcut(PyObject *self, PyObject *args)
{
    unsigned int key;
    unsigned int modifiers;
    PyObject *callback;
    if (!PyArg_ParseTuple(args, "IIO:register_shortcut", &key, &modifiers, &callback)) {
        return NULL;
    }
    if (!PyCallable_Check(callback)) {
        PyErr_SetString(PyExc_TypeError, "The callback is not callable");
        return NULL;
    }
    if (modifiers > 0xffff) {
        PyErr_Format(PyExc_ValueError, "Not SDL's modifiers: 0x%x", modifiers);
        return NULL;
    }
    Py_INCREF(callback);
    int id = register_shortcut(key, (SDL_Keymod)modifiers, NULL, NULL, callback);
    if (id == 0) {
        Py_DECREF(callback);
        PyErr_Format(PyExc_ValueError, "The key 0x%x with modifiers 0x%x is already a shortcut",
                     key, modifiers);
        return NULL;
    }
    return PyLong_FromLong(id);
}

bool fsapp_main_handle_menu_input(void)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    SDL_LockMutex(fsapp_main_shortcuts.mutex);
    PyObject *callback = fsapp_main_shortcuts.menu_input_callback;
    if (callback != NULL) {
        fsapp_main_shortcuts.pressed_python_callbacks.push_back(callback);
    }
    SDL_UnlockMutex(fsapp_main_shortcuts.mutex);
    if (callback == NULL) {
        return false;
    }
    // The UI thread runs it in its next UI frame (fsapp._frame).
    fsapp_pythonthread_wake();
    return true;
}

// _fsapp.register_menu_input(callback): registers the callback of the menu input, run on the UI
// thread (_fsapp.pyi).
static PyObject *fsapp_main_python_register_menu_input(PyObject *self, PyObject *args)
{
    PyObject *callback;
    if (!PyArg_ParseTuple(args, "O:register_menu_input", &callback)) {
        return NULL;
    }
    if (!PyCallable_Check(callback)) {
        PyErr_SetString(PyExc_TypeError, "The callback is not callable");
        return NULL;
    }
    SDL_LockMutex(fsapp_main_shortcuts.mutex);
    bool registered = fsapp_main_shortcuts.menu_input_callback != NULL;
    if (!registered) {
        Py_INCREF(callback);
        fsapp_main_shortcuts.menu_input_callback = callback;
    }
    SDL_UnlockMutex(fsapp_main_shortcuts.mutex);
    if (registered) {
        PyErr_SetString(PyExc_ValueError, "The menu input is already registered");
        return NULL;
    }
    Py_RETURN_NONE;
}

// _fsapp.take_shortcut_callbacks(): the callbacks of the Python shortcuts and the menu input
// pressed since the last call, in the order pressed (fsapp._frame runs them in the UI frame).
static PyObject *fsapp_main_python_take_shortcut_callbacks(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":take_shortcut_callbacks")) {
        return NULL;
    }
    std::vector<PyObject *> callbacks;
    SDL_LockMutex(fsapp_main_shortcuts.mutex);
    callbacks.swap(fsapp_main_shortcuts.pressed_python_callbacks);
    SDL_UnlockMutex(fsapp_main_shortcuts.mutex);
    PyObject *result = PyList_New((Py_ssize_t)callbacks.size());
    if (result == NULL) {
        return NULL;
    }
    for (size_t i = 0; i < callbacks.size(); i++) {
        Py_INCREF(callbacks[i]);
        PyList_SET_ITEM(result, (Py_ssize_t)i, callbacks[i]);
    }
    return result;
}

// ----------------------------------------------------------------------------

static void add_python_event(SDL_Event *event)
{
    void *event_copy = malloc(sizeof(SDL_Event));
    memcpy(event_copy, event, sizeof(SDL_Event));
    SDL_LockMutex(g_fsapp_event_mutex);
    g_event_list = g_list_append(g_event_list, event_copy);
    SDL_UnlockMutex(g_fsapp_event_mutex);
    // The UI thread runs a UI frame for the copied events: one for all those copied while it runs
    // a UI frame or waits for its last record to be taken in. Pointer events are not copied
    // (fs/app/input.h), so mouse motion does not wake it here.
    fsapp_pythonthread_wake();
}

// static void add_custom_python_event(int code, const char* data1, const char* data2) {
//     SDL_Event event;
//     SDL_zero(event);
//     event.type = SDL_EVENT_FSAPP_CUSTOM;
//     event.user.code = code;
//     if (data1 != NULL) {
//         event.user.data1 = strdup(data1);
//     }
//     if (data2 != NULL) {
//         event.user.data2 =  strdup(data2);
//     }
//     add_python_event(&event);
// }

static void add_custom_python_event(int code, int intdata, const char *strdata)
{
    SDL_Event event;
    SDL_zero(event);

    // For now, this is an assumption (because we haven't bothered communicating
    // the value of SDL_EVENT_FSAPP_CUSTOM to the Python code.
    SDL_assert(SDL_EVENT_FSAPP_CUSTOM == SDL_EVENT_USER);

    event.type = SDL_EVENT_FSAPP_CUSTOM;
    event.user.code = code;
    event.user.data1 = (void *)(intptr_t)intdata;
    if (strdata != NULL) {
        event.user.data2 = strdup(strdata);
    }
    add_python_event(&event);
}

// Stops the program because it cannot have the OpenGL context it needs (what failed, then SDL's
// error).
static void stop_without_opengl(const char *what)
{
    char *message = NULL;
    if (SDL_asprintf(&message, "OpenGL 2.1 is needed, but %s: %s", what, SDL_GetError()) < 0) {
        message = NULL;
    }
    fsapp_main_stop_with_error(message ? message : "OpenGL 2.1 is needed");
    SDL_free(message);
}

// Sends a configure when the host window's size in pixels or display scale differs from the last
// sent (or none has been sent).
static void update_configure(void)
{
    if (g_window == NULL) {
        return;
    }
    fsapp_pixels_sizes_t sizes;
    get_pixels_sizes(g_window, &sizes);
    fsapp_pixels_configure_t configure;
    configure.width = sizes.pixel_width;
    configure.height = sizes.pixel_height;
    configure.scale = fsapp_testaids_override_display_scale(SDL_GetWindowDisplayScale(g_window));
    if (configure.scale <= 0.0f) {
        configure.scale = 1.0f;
    }
    fsapp_surface_set_display_scale(configure.scale);
    if (fsapp_input_send_configure(&configure)) {
        SDL_Log("Configure: %dx%d pixels, display scale %g", configure.width, configure.height,
                configure.scale);
    }
}

// The host window's state, sent to the UI when it changes (fsapp_input_send_window_state).
static fsapp_input_window_state_t g_window_state;

// Updates the host window's state from an event, and sends it when a window event has changed it.
// REVIEW: Restoring a maximized window from minimized says not maximized; SDL's window flags would
// say maximized.
static void update_window_state(const SDL_Event *event)
{
    switch (event->type) {
    case SDL_EVENT_WINDOW_MAXIMIZED:
        g_window_state.maximized = true;
        break;
    case SDL_EVENT_WINDOW_RESTORED:
        g_window_state.maximized = false;
        break;
    case SDL_EVENT_WINDOW_ENTER_FULLSCREEN:
        g_window_state.fullscreen = true;
        break;
    case SDL_EVENT_WINDOW_LEAVE_FULLSCREEN:
        g_window_state.fullscreen = false;
        break;
    default:
        return;
    }
    fsapp_input_send_window_state(&g_window_state);
}

// Creates the host window and its GL context. The host window side makes the GL context and no GL
// objects; the drawing side makes those, and logs the OpenGL information, when its first frame
// starts. Without the window or the context, the program stops with an error, and the host window
// stays unset, so that no frame is drawn.
static void create_window(fsapp_window_t *window)
{
    int window_flags = SDL_WINDOW_OPENGL | SDL_WINDOW_RESIZABLE | SDL_WINDOW_HIGH_PIXEL_DENSITY;
    // With native decorations, the desktop draws the title bar and borders, and moves and resizes
    // the window itself (no hit test).
    if (!window->native_decorations) {
        window_flags |= SDL_WINDOW_BORDERLESS;
    }
    if (window->fullscreen) {
        window_flags |= SDL_WINDOW_FULLSCREEN;
    }

    fsapp_gl_profile_t profile = fsapp_gl_get_wanted_profile();
    fsapp_gl_set_context_attributes(profile);
    // The mode is decided before the window is created. On macOS, after the host window changed (a
    // resize, a fullscreen switch), the render thread's next swap has the GL context's update run
    // on the main thread (AppKit's). It must wait for it there: with the update dispatched without
    // waiting (SDL_HINT_MAC_OPENGL_ASYNC_DISPATCH, set here until 2026-11-17), the render thread
    // drew the next frame while the main thread replaced the drawable, and crashed in the driver
    // (beginRenderPass) when switching to or from fullscreen. So the main thread must never wait
    // for the render thread without running the main queue (render_thread_stop). Set to 0, so that
    // the environment cannot turn it on. It does nothing elsewhere.
    if (fsapp_mainthread_has_render_thread()) {
        SDL_SetHint(SDL_HINT_MAC_OPENGL_ASYNC_DISPATCH, "0");
    }
    // Under Wayland, SDL does swap interval 1 itself. By default it waits for the frame callback of
    // the previous commit and then commits the new buffer, which misses the repaint that callback
    // started: one buffer is always queued ahead of the display, and every frame is shown a
    // refresh later than its swap's return says (a frame of input lag). With
    // SDL_HINT_VIDEO_DOUBLE_BUFFER, SDL commits first and waits after, so the frame makes that
    // repaint. SDL reads it when the window is created. Set with normal priority, so that the
    // environment variable (SDL_VIDEO_DOUBLE_BUFFER=0) can still turn it off. Only for Wayland: the
    // hint also changes how SDL's KMSDRM and Raspberry Pi drivers swap.
    const char *driver = SDL_GetCurrentVideoDriver();
    if (driver != NULL && SDL_strcmp(driver, "wayland") == 0) {
        SDL_SetHint(SDL_HINT_VIDEO_DOUBLE_BUFFER, "1");
        SDL_Log("Wayland: double buffer %s",
                SDL_GetHintBoolean(SDL_HINT_VIDEO_DOUBLE_BUFFER, false) ? "on" : "off");
    }
    // The size asked for is in pixels; SDL takes window coordinates, so it is converted with the
    // pixel density the window will have.
    float density = predict_pixel_density();
    int width = fsapp_pixels_convert_to_window_length(window->width, density);
    int height = fsapp_pixels_convert_to_window_length(window->height, density);
    SDL_Log("SDL_CreateWindow %dx%d (%dx%d pixels at a predicted pixel density of %g)", width,
            height, window->width, window->height, density);
    window->window = SDL_CreateWindow(window->title, width, height, window_flags);
    if (window->window == NULL) {
        stop_without_opengl("the window could not be created");
        return;
    }
    SDL_GLContext context = SDL_GL_CreateContext(window->window);
    if (context == NULL && profile == FSAPP_GL_PROFILE_CORE) {
        // The profile and version are read when the context is made, not with the window.
        SDL_Log("The core OpenGL context could not be created (%s); trying a compatibility context",
                SDL_GetError());
        fsapp_gl_set_context_attributes(FSAPP_GL_PROFILE_COMPATIBILITY);
        context = SDL_GL_CreateContext(window->window);
    }
    if (context == NULL) {
        stop_without_opengl("the OpenGL context could not be created");
        SDL_DestroyWindow(window->window);
        window->window = NULL;
        return;
    }

    // Not sure why, but on macOS, if the program is not running as an .app bundle, the window is
    // not raised to the foreground. Doing it manually seems to work.
    SDL_RaiseWindow(window->window);

    g_fsapp_window = window;
    g_window = window->window;
    fsapp_synthetic_set_host_window_id(SDL_GetWindowID(g_window));
    // Full keyboard emulation turned on before the window was made gets its keyboard grab now.
    if (fsapp_main_is_full_keyboard_applied()) {
        apply_full_keyboard(true);
    }

    SDL_GetWindowSize(window->window, &g_window_width, &g_window_height);
    window->width = g_window_width;
    window->height = g_window_height;
    int pixel_width = 0, pixel_height = 0;
    SDL_GetWindowSizeInPixels(window->window, &pixel_width, &pixel_height);
    SDL_Log("Host window: %dx%d, %dx%d pixels", g_window_width, g_window_height, pixel_width,
            pixel_height);

    if (window->native_decorations) {
        SDL_Log("Host window: native decorations");
    } else {
        SDL_SetWindowHitTest(g_window, hit_test_callback, NULL);
    }

    update_configure();
    SDL_WindowFlags flags = SDL_GetWindowFlags(g_window);
    g_window_state.maximized = (flags & SDL_WINDOW_MAXIMIZED) != 0;
    g_window_state.fullscreen = (flags & SDL_WINDOW_FULLSCREEN) != 0;
    fsapp_input_send_window_state(&g_window_state);
}

void fsapp_main_handle_event(SDL_Event *event, bool copy_for_ui)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    // SDL_Log("Handle event\n");
    fsapp_window_t *window = NULL;
    char guid[33];

    if (g_windows == NULL) {
        // Window not created yet...
    } else {
        window = (fsapp_window_t *)g_windows->data;
    }

    update_window_state(event);
    switch (event->type) {
    case SDL_EVENT_GAMEPAD_ADDED:
        // SDL_GUIDToString(SDL_GetGamepadGUIDForID(event->gdevice.which), guid, 33);
        // fsapp_events_push("GAMEPAD_ADDED", SDL_GetGamepadNameForID(event->gdevice.which),
        // guid,
        //                   event->gdevice.which, 0, 0, 0);
        break;

    case SDL_EVENT_QUIT:
        // In full keyboard emulation, the system's quit keys (Cmd+Q, Alt+F4) go to the Amiga, and
        // F12+Q quits. Other quit requests (the Dock's Quit, logging out) still quit.
        if (fsapp_main_is_full_keyboard_applied() && g_full_keyboard_state.quit_keys_down) {
            SDL_Log("Quit request from the quit keys ignored (full keyboard emulation; F12+Q "
                    "quits)");
            break;
        }
        fsapp_main_quit();
        break;

    case SDL_EVENT_WINDOW_FOCUS_GAINED:
    case SDL_EVENT_WINDOW_FOCUS_LOST:
        update_system_hot_keys();
        break;

    case SDL_EVENT_SYSTEM_THEME_CHANGED:
        update_system_theme();
        break;

    case SDL_EVENT_WINDOW_RESIZED:
        window->width = event->window.data1;
        window->height = event->window.data2;
        g_window_width = window->width;
        g_window_height = window->height;
        update_configure();
        break;

    case SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED:
    case SDL_EVENT_WINDOW_DISPLAY_SCALE_CHANGED:
    case SDL_EVENT_WINDOW_DISPLAY_CHANGED:
        update_configure();
        break;

    case SDL_EVENT_WINDOW_MOUSE_ENTER:
#ifdef DEBUG_MOUSE_CAPTURE_COORD_CLIP_ISSUE
        SDL_Log("mouse enter\n");
#endif
        break;
    case SDL_EVENT_WINDOW_MOUSE_LEAVE:
#ifdef DEBUG_MOUSE_CAPTURE_COORD_CLIP_ISSUE
        SDL_Log("mouse leave\n");
#endif
        break;
    case SDL_EVENT_MOUSE_MOTION:
#ifdef DEBUG_MOUSE_CAPTURE_COORD_CLIP_ISSUE
        SDL_Log("mm %0.1f %0.1f\n", event->motion.x, event->motion.y);
#endif
        break;

    default:
        if (event->type == SDL_EVENT_FSAPP_WINDOW) {
            // FIXME: Should get from event for all subcodes
            fsapp_window_t *window = g_windows ? (fsapp_window_t *)g_windows->data : NULL;

            if (event->user.code == FSAPP_WINDOW_CREATE) {
                // FIXME: Move out of if later when all events send window
                // pointer
                window = (fsapp_window_t *)event->user.data1;
                g_windows = g_list_append(g_windows, window);
                create_window(window);
            } else if (event->user.code == FSAPP_WINDOW_MINIMIZE) {
                SDL_MinimizeWindow(window->window);
            } else if (event->user.code == FSAPP_WINDOW_MAXIMIZE) {
                SDL_MaximizeWindow(window->window);
            } else if (event->user.code == FSAPP_WINDOW_RESTORE) {
                SDL_RestoreWindow(window->window);
            } else if (event->user.code == FSAPP_WINDOW_ENTER_FULLSCREEN) {
                SDL_SetWindowFullscreen(window->window, true);
                window->fullscreen = true;
            } else if (event->user.code == FSAPP_WINDOW_LEAVE_FULLSCREEN) {
                SDL_SetWindowFullscreen(window->window, false);
                window->fullscreen = false;
            } else if (event->user.code == FSAPP_WINDOW_FULL_KEYBOARD) {
                fsapp_main_set_full_keyboard(event->user.data1 != NULL);
            } else if (event->user.code == FSAPP_WINDOW_SESSION) {
                g_full_keyboard_state.session_running = event->user.data1 != NULL;
                update_full_keyboard();
            } else if (event->user.code == FSAPP_WINDOW_CLOSE) {
                // SDL_RestoreWindow(window->window);
                fsapp_main_quit();
            } else {
                SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "Unknown window event code: %d",
                            event->user.code);
            }
        }
    }

    /*
    case fsapp.SDL_EVENT_CREATE_FSAPP_WINDOW:
    break;
    }
    if (event->type == SDL_EVENT_QUIT) {
    } else if (event->type == SDL_EVENT_KEY_DOWN) {
    } else if (event->type == fsapp.SDL_EVENT_CREATE_FSAPP_WINDOW) {
    }
    */

    // printf("--- %d ---\n", event->type);

    // FIXME: Don't recall why we got some events with type 0?
    if (event->type != 0 && copy_for_ui) {
        add_python_event(event);
        // void* event_copy = malloc(sizeof(SDL_Event));
        // memcpy(event_copy, event, sizeof(SDL_Event));
        // SDL_LockMutex(g_fsapp_event_mutex);
        // g_event_list = g_list_append(g_event_list, event_copy);
        // SDL_UnlockMutex(g_fsapp_event_mutex);
    }

    switch (event->type) {
    case SDL_EVENT_KEYBOARD_ADDED: {
        const char *keyboard_name = SDL_GetKeyboardNameForID(event->kdevice.which);
        SDL_Log("SDL_EVENT_KEYBOARD_ADDED (%d): %s\n", event->kdevice.which, keyboard_name);
        add_custom_python_event(FSAPP_EVENT_KEYBOARD_NAME, event->kdevice.which, keyboard_name);
        break;
    }
    case SDL_EVENT_MOUSE_ADDED: {
        const char *mouse_name = SDL_GetMouseNameForID(event->mdevice.which);
        SDL_Log("SDL_EVENT_MOUSE_ADDED (%d): %s\n", event->mdevice.which, mouse_name);
        add_custom_python_event(FSAPP_EVENT_MOUSE_NAME, event->mdevice.which, mouse_name);
        break;
    }
    case SDL_EVENT_JOYSTICK_ADDED: {
        const char *joystick_name = SDL_GetJoystickNameForID(event->jdevice.which);
        SDL_Log("SDL_EVENT_JOYSTICK_ADDED (%d): %s\n", event->jdevice.which, joystick_name);
        add_custom_python_event(FSAPP_EVENT_JOYSTICK_NAME, event->jdevice.which, joystick_name);
        break;
    }
    case SDL_EVENT_GAMEPAD_ADDED: {
        // Note: gdevice.which is the joystick ID, so the gamepad can be matched with the
        // joystick based on the ID.
        const char *gamepad_name = SDL_GetGamepadNameForID(event->gdevice.which);
        SDL_Log("SDL_EVENT_GAMEPAD_ADDED (%d): %s\n", event->gdevice.which, gamepad_name);
        add_custom_python_event(FSAPP_EVENT_GAMEPAD_NAME, event->gdevice.which, gamepad_name);
        break;
    }
    }
}
