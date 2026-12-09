#include <Python.h>

#include "fs/emu/python.h"

#include <SDL3/SDL.h>

#include "fs/app/surface.h"
#include "fs/emu/control.h"
#include "fs/emu/input.h"
#include "fs/emu/layout.h"
#include "fs/emu/mainloop.h"
#include "fs/emu/perfgui.h"
#include "fs/emu/screenshot.h"
#include "fs/emu/video.h"

// ----------------------

static PyObject *fsemu_python_post(PyObject *self, PyObject *args)
{
    int action;
    if (!PyArg_ParseTuple(args, "i", &action)) {
        return NULL;
    }
    SDL_LogDebug(SDL_LOG_CATEGORY_APPLICATION, "Post action %d", action);

    // FIXME: This is safe for "emu" actions at least; these will be added to a
    // queue. It might not be safe for other types of events...
    fsemu_input_process_action(action, 1);

    Py_RETURN_NONE;
}

// Sets the performance graph's mode from a performance_gui value (off, sidebars, detailed, or the
// old values 1 and 2), as given in a config. Returns False for another value (which is logged).
static PyObject *fsemu_python_set_performance_gui(PyObject *self, PyObject *args)
{
    const char *value;
    if (!PyArg_ParseTuple(args, "s:set_performance_gui", &value)) {
        return NULL;
    }
    return PyBool_FromLong(fsemu_perfgui_set_mode_from_string(value));
}

static PyObject *fsemu_python_set_screenshots_output_dir(PyObject *self, PyObject *args)
{
    const char *dir;
    if (!PyArg_ParseTuple(args, "s:set_screenshots_output_dir", &dir)) {
        return NULL;
    }
    fsemu_screenshot_set_output_dir(dir);
    Py_RETURN_NONE;
}

static PyObject *fsemu_python_get_screenshots_dir(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":get_screenshots_dir")) {
        return NULL;
    }
    char *dir = fsemu_screenshot_find_dir();
    if (dir == NULL) {
        return PyUnicode_FromString("");
    }
    PyObject *result = PyUnicode_DecodeFSDefault(dir);
    SDL_free(dir);
    return result;
}

static void set_paused_on_main_thread(void *userdata)
{
    fsemu_control_set_paused(userdata != NULL);
}

// Pauses or resumes the emulation: posted to the main thread, where fsemu's pause actions run. The
// change comes back as the app event FSEMU_PAUSED (fs/emu/control.h).
static PyObject *fsemu_python_set_paused(PyObject *self, PyObject *args)
{
    int paused;
    if (!PyArg_ParseTuple(args, "p:set_paused", &paused)) {
        return NULL;
    }
    if (!SDL_RunOnMainThread(set_paused_on_main_thread, paused ? (void *)1 : NULL, false)) {
        SDL_Log("Could not post the pause to the main thread: %s", SDL_GetError());
    }
    Py_RETURN_NONE;
}

// Whether the emulation is paused now.
static PyObject *fsemu_python_is_paused(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":is_paused")) {
        return NULL;
    }
    return PyBool_FromLong(fsemu_control_is_paused());
}

// ----------------------

#include "fs/emu/inputport.h"
#if 0
static void fsemu_inputport_destructor(PyObject *)
{
    SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                "fsemu_inputport_destructor IS NOT IMPLEMENTED");
}

static PyObject *fsemu_python_inputport_new(PyObject *self, PyObject *args)
{
    fsemu_inputport_t *port = fsemu_inputport_new();
    PyObject *capsule =
        PyCapsule_New(port, "fsemu_inputport_t", fsemu_inputport_destructor);
    return capsule;
}

static PyObject *fsemu_python_inputport_set_name(PyObject *self,
                                                 PyObject *args)
{
    PyObject *capsule;
    const char *name;
    if (!PyArg_ParseTuple(args, "Os:inputport_set_name", &capsule, &name)) {
        return NULL;
    }
    fsemu_inputport_t *port = (fsemu_inputport_t *) PyCapsule_GetPointer(
        capsule, "fsemu_inputport_t");
    fsemu_inputport_set_name(port, name);
    Py_RETURN_NONE;
}

static PyObject *fsemu_python_inputport_add_mode(PyObject *self,
                                                 PyObject *args)
{
    PyObject *port_capsule;
    PyObject *mode_capsule;
    if (!PyArg_ParseTuple(
            args, "OO:inputport_add_mode", &port_capsule, &mode_capsule)) {
        return NULL;
    }
    fsemu_inputport_t *port = (fsemu_inputport_t *) PyCapsule_GetPointer(
        port_capsule, "fsemu_inputport_t");
    fsemu_inputmode_t *mode = (fsemu_inputmode_t *) PyCapsule_GetPointer(
        mode_capsule, "fsemu_inputmode_t");
    fsemu_inputport_add_mode(port, mode);
    Py_RETURN_NONE;
}
#endif

static void fsemu_inputmode_destructor(PyObject *object)
{
    SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "fsemu_inputmode_destructor IS NOT IMPLEMENTED");
}

static PyObject *fsemu_python_inputmode_new(PyObject *self, PyObject *args)
{
    fsemu_inputmode_t *mode = fsemu_inputmode_new();
    PyObject *capsule = PyCapsule_New(mode, "fsemu_inputmode_t", fsemu_inputmode_destructor);
    return capsule;
}

static PyObject *fsemu_python_inputmode_set_name(PyObject *self, PyObject *args)
{
    PyObject *capsule;
    const char *name;
    if (!PyArg_ParseTuple(args, "Os:inputmode_set_name", &capsule, &name)) {
        return NULL;
    }
    fsemu_inputmode_t *mode =
        (fsemu_inputmode_t *)PyCapsule_GetPointer(capsule, "fsemu_inputmode_t");
    fsemu_inputmode_set_name(mode, name);
    Py_RETURN_NONE;
}

static PyObject *fsemu_python_inputmode_map(PyObject *self, PyObject *args)
{
    PyObject *capsule;
    int input, action;
    if (!PyArg_ParseTuple(args, "Oii:inputmode_map", &capsule, &input, &action)) {
        return NULL;
    }
    fsemu_inputmode_t *mode =
        (fsemu_inputmode_t *)PyCapsule_GetPointer(capsule, "fsemu_inputmode_t");
    if (!fsemu_inputmode_map(mode, input, action)) {
        return NULL;
    }
    Py_RETURN_NONE;
}

// ----------------------

// Hands the emulation surface (created by fsemu) over to the program's emulator window. Unstable:
// for the program only, not for plugins. Always returns the same capsule, which is kept for the
// life of the process.
static PyObject *fsemu_python_emulation_surface(PyObject *self, PyObject *args)
{
    static PyObject *capsule;
    if (!PyArg_ParseTuple(args, ":emulation_surface")) {
        return NULL;
    }
    if (capsule == NULL) {
        capsule = fsapp_surface_create_python_capsule(fsemu_mainloop_emulation_surface());
        if (capsule == NULL) {
            return NULL;
        }
    }
    Py_INCREF(capsule);
    return capsule;
}

// The picture rectangle fsemu's layout gives for a source size in an emulation surface at a
// rectangle (pixels), under the current picture policies:
// fit_picture(area, source_size, pixel_aspect_ratio).
static PyObject *fsemu_python_fit_picture(PyObject *self, PyObject *args)
{
    fsemu_rect_t area;
    int source_width, source_height;
    double pixel_aspect_ratio;
    if (!PyArg_ParseTuple(args, "(iiii)(ii)d:fit_picture", &area.x, &area.y, &area.w, &area.h,
                          &source_width, &source_height, &pixel_aspect_ratio)) {
        return NULL;
    }
    fsemu_rect_t picture;
    fsemu_layout_fit_picture(&area, source_width, source_height, pixel_aspect_ratio, &picture);
    return Py_BuildValue("(iiii)", picture.x, picture.y, picture.w, picture.h);
}

// Whether the emulation surface is filled (black) while it has no picture:
// set_filled_while_empty(filled). UI thread.
static PyObject *fsemu_python_set_filled_while_empty(PyObject *self, PyObject *args)
{
    int filled;
    if (!PyArg_ParseTuple(args, "p:set_filled_while_empty", &filled)) {
        return NULL;
    }
    fsemu_mainloop_set_filled_while_empty(filled != 0);
    Py_RETURN_NONE;
}

// The emulation surface's rectangle and its picture rectangle, or None with no picture:
// get_picture_rectangle(). For tests.
static PyObject *fsemu_python_get_picture_rectangle(PyObject *self, PyObject *args)
{
    SDL_Rect surface;
    SDL_Rect picture;
    if (!fsemu_video_get_picture_rectangle(&surface, &picture)) {
        Py_RETURN_NONE;
    }
    return Py_BuildValue("((iiii)(iiii))", surface.x, surface.y, surface.w, surface.h, picture.x,
                         picture.y, picture.w, picture.h);
}

// ----------------------

static PyMethodDef fsemu_python_methods[] = {
    {"emulation_surface", fsemu_python_emulation_surface, METH_VARARGS, "..."},
    {"fit_picture", fsemu_python_fit_picture, METH_VARARGS, "..."},
    {"set_filled_while_empty", fsemu_python_set_filled_while_empty, METH_VARARGS, "..."},
    {"get_picture_rectangle", fsemu_python_get_picture_rectangle, METH_NOARGS, "..."},
    {"post", fsemu_python_post, METH_VARARGS, "..."},
    {"set_paused", fsemu_python_set_paused, METH_VARARGS, "..."},
    {"is_paused", fsemu_python_is_paused, METH_VARARGS, "..."},
    {"set_performance_gui", fsemu_python_set_performance_gui, METH_VARARGS, "..."},
    {"set_screenshots_output_dir", fsemu_python_set_screenshots_output_dir, METH_VARARGS, "..."},
    {"get_screenshots_dir", fsemu_python_get_screenshots_dir, METH_VARARGS,
     "The directory screenshots go to, which may not exist yet, or \"\" when there is none."},
#if 0
    {"inputport_new", fsemu_python_inputport_new, METH_VARARGS, "..."},
    {"inputport_set_name",
     fsemu_python_inputport_set_name,
     METH_VARARGS,
     "..."},
    {"inputport_add_mode",
     fsemu_python_inputport_add_mode,
     METH_VARARGS,
     "..."},
#endif
    {"inputmode_new", fsemu_python_inputmode_new, METH_VARARGS, "..."},
    {"inputmode_set_name", fsemu_python_inputmode_set_name, METH_VARARGS, "..."},
    // {"inputmode_set_title",
    //  fsemu_python_inputmode_set_title,
    //  METH_VARARGS,
    //  "..."},
    {"inputmode_map", fsemu_python_inputmode_map, METH_VARARGS, "..."},

    {NULL, NULL, 0, NULL}};

static PyModuleDef fsemu_python_module = {
    PyModuleDef_HEAD_INIT, "fsemu_c", NULL, -1, fsemu_python_methods, NULL, NULL, NULL, NULL};

static PyObject *fsemu_python_init_module(void)
{
    return PyModule_Create(&fsemu_python_module);
}

void fsemu_python_init(void)
{
    PyImport_AppendInittab("fsemu_c", &fsemu_python_init_module);
}
