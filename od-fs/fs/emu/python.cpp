#include <Python.h>

#include "fs/emu/python.h"

#include <SDL3/SDL.h>

#include "fs/app/surface.h"
#include "fs/emu/control.h"
#include "fs/emu/input.h"
#include "fs/emu/layout.h"
#include "fs/emu/mainloop.h"
#include "fs/emu/mouse.h"
#include "fs/emu/frame.h"
#include "fs/emu/perfgui.h"
#include "fs/emu/screenshot.h"
#include "fs/emu/sdlinput.h"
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

// Sets how the emulation keeps time without vsync from a pacing value (match, exact or asap).
static PyObject *fsemu_python_set_pacing(PyObject *self, PyObject *args)
{
    const char *value;
    if (!PyArg_ParseTuple(args, "s:set_pacing", &value)) {
        return NULL;
    }
    return PyBool_FromLong(fsemu_frame_set_pacing_from_string(value));
}

// Sets the performance graph's mode from a performance_gui value (off, simple, detailed, sidebars,
// or the old values 1 and 2), as given in a config. Returns False for another value (which is
// logged).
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

// set_initial_input_grab(on): whether the next session grabs the input when it starts.
static PyObject *fsemu_python_set_initial_input_grab(PyObject *self, PyObject *args)
{
    int on;
    if (!PyArg_ParseTuple(args, "p:set_initial_input_grab", &on)) {
        return NULL;
    }
    fsemu_mouse_set_initial_grab(on != 0);
    Py_RETURN_NONE;
}

// set_controllers_in_background(in_background): True, False or None for the default.
static PyObject *fsemu_python_set_controllers_in_background(PyObject *self, PyObject *args)
{
    PyObject *in_background;
    if (!PyArg_ParseTuple(args, "O:set_controllers_in_background", &in_background)) {
        return NULL;
    }
    fsemu_sdlinput_background_t value = FSEMU_SDLINPUT_BACKGROUND_DEFAULT;
    if (in_background != Py_None) {
        int on = PyObject_IsTrue(in_background);
        if (on < 0) {
            return NULL;
        }
        value = on ? FSEMU_SDLINPUT_BACKGROUND_ON : FSEMU_SDLINPUT_BACKGROUND_OFF;
    }
    fsemu_sdlinput_set_controllers_in_background(value);
    Py_RETURN_NONE;
}

static PyObject *fsemu_python_get_default_controllers_in_background(PyObject *self, PyObject *args)
{
    return PyBool_FromLong(fsemu_sdlinput_get_default_controllers_in_background());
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

static PyObject *fsemu_python_inputmode_clear(PyObject *self, PyObject *args)
{
    PyObject *capsule;
    if (!PyArg_ParseTuple(args, "O:inputmode_clear", &capsule)) {
        return NULL;
    }
    fsemu_inputmode_t *mode =
        (fsemu_inputmode_t *)PyCapsule_GetPointer(capsule, "fsemu_inputmode_t");
    if (mode == NULL) {
        return NULL;
    }
    fsemu_inputmode_clear(mode);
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
// rectangle (pixels), under the current picture policies, with half steps (the Amiga's own screens,
// not RTG):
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
    fsemu_layout_fit_picture(&area, source_width, source_height, pixel_aspect_ratio, true,
                             &picture);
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

// Sets the monitor knobs (fs/emu/layout.h): set_monitor_knobs(h_position, v_position, pal_h_size,
// pal_v_size, ntsc_h_size, ntsc_v_size).
static PyObject *fsemu_python_set_monitor_knobs(PyObject *self, PyObject *args)
{
    int h_position, v_position, pal_h_size, pal_v_size, ntsc_h_size, ntsc_v_size;
    if (!PyArg_ParseTuple(args, "iiiiii:set_monitor_knobs", &h_position, &v_position, &pal_h_size,
                          &pal_v_size, &ntsc_h_size, &ntsc_v_size)) {
        return NULL;
    }
    fsemu_layout_set_monitor_position(h_position, v_position);
    fsemu_layout_set_monitor_size(FSEMU_LAYOUT_VIDEO_STANDARD_PAL, pal_h_size, pal_v_size);
    fsemu_layout_set_monitor_size(FSEMU_LAYOUT_VIDEO_STANDARD_NTSC, ntsc_h_size, ntsc_v_size);
    Py_RETURN_NONE;
}

// Shows the picture with square pixels (the square pixels stretch mode), or with the source's own
// pixel aspect ratio (the correct aspect stretch mode): set_square_pixels(on).
static PyObject *fsemu_python_set_square_pixels(PyObject *self, PyObject *args)
{
    int on;
    if (!PyArg_ParseTuple(args, "p:set_square_pixels", &on)) {
        return NULL;
    }
    // REVIEW: The stretch mode is a plain int, set here on the UI thread and read on the drawing
    // side, as FSEMU_STRETCH_MODE's was only at start-up so far.
    fsemu_layout_set_stretch_mode(on ? FSEMU_STRETCH_MODE_SQUARE_PIXELS
                                     : FSEMU_STRETCH_MODE_CORRECT_ASPECT);
    Py_RETURN_NONE;
}

// Parses an area picture: None (no picture), or (x, y, w, h, pixel_aspect_ratio).
static bool fsemu_python_parse_area_picture(PyObject *object, fsemu_layout_area_picture_t *picture)
{
    *picture = {};
    if (object == Py_None) {
        return true;
    }
    if (!PyArg_ParseTuple(object, "iiiid:set_area_pictures", &picture->x, &picture->y, &picture->w,
                          &picture->h, &picture->pixel_aspect_ratio)) {
        return false;
    }
    if (picture->w <= 0 || picture->h <= 0) {
        PyErr_SetString(PyExc_ValueError, "an area must have a width and a height");
        return false;
    }
    picture->set = true;
    return true;
}

// Sets the area fit's pictures (fs/emu/layout.h) for PAL and NTSC, each None or
// (x, y, w, h, pixel_aspect_ratio): set_area_pictures(pal, ntsc). With both None, the area fit is
// off.
static PyObject *fsemu_python_set_area_pictures(PyObject *self, PyObject *args)
{
    PyObject *pal_object, *ntsc_object;
    if (!PyArg_ParseTuple(args, "OO:set_area_pictures", &pal_object, &ntsc_object)) {
        return NULL;
    }
    fsemu_layout_area_picture_t pal, ntsc;
    if (!fsemu_python_parse_area_picture(pal_object, &pal) ||
        !fsemu_python_parse_area_picture(ntsc_object, &ntsc)) {
        return NULL;
    }
    fsemu_layout_set_area_pictures(&pal, &ntsc);
    Py_RETURN_NONE;
}

// Sets whether the area fit shows the area in whole steps: set_integer_scaling(on).
static PyObject *fsemu_python_set_integer_scaling(PyObject *self, PyObject *args)
{
    int on;
    if (!PyArg_ParseTuple(args, "p:set_integer_scaling", &on)) {
        return NULL;
    }
    fsemu_layout_set_integer_scaling(on != 0);
    Py_RETURN_NONE;
}

// Whether the picture is shown with square pixels (the square pixels stretch mode).
static PyObject *fsemu_python_get_square_pixels(PyObject *self, PyObject *args)
{
    return PyBool_FromLong(fsemu_layout_stretch_mode() == FSEMU_STRETCH_MODE_SQUARE_PIXELS);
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
    {"set_pacing", fsemu_python_set_pacing, METH_VARARGS, "..."},
    {"set_monitor_knobs", fsemu_python_set_monitor_knobs, METH_VARARGS, "..."},
    {"set_square_pixels", fsemu_python_set_square_pixels, METH_VARARGS, "..."},
    {"get_square_pixels", fsemu_python_get_square_pixels, METH_NOARGS, "..."},
    {"set_area_pictures", fsemu_python_set_area_pictures, METH_VARARGS, "..."},
    {"set_integer_scaling", fsemu_python_set_integer_scaling, METH_VARARGS, "..."},
    {"set_performance_gui", fsemu_python_set_performance_gui, METH_VARARGS, "..."},
    {"set_screenshots_output_dir", fsemu_python_set_screenshots_output_dir, METH_VARARGS, "..."},
    {"set_controllers_in_background", fsemu_python_set_controllers_in_background, METH_VARARGS,
     "..."},
    {"set_initial_input_grab", fsemu_python_set_initial_input_grab, METH_VARARGS, "..."},
    {"get_default_controllers_in_background", fsemu_python_get_default_controllers_in_background,
     METH_NOARGS, "..."},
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
    {"inputmode_clear", fsemu_python_inputmode_clear, METH_VARARGS, "..."},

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
