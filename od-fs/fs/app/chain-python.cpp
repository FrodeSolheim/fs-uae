/*
 * _fsapp_chain: the Python binding of fsapp's chain builder and set call (see
 * fs/app/chain-python.h).
 *
 * Copyright (c) 2026 Frode Solheim
 */

#include <Python.h>

#include "fs/app/chain-python.h"

#include "fs/app/chain.h"
#include "fs/app/surface.h"

namespace
{

// A description the binding made: the chain until it is set on a surface (which takes it), and
// its number of passes, to check the pass index of bindings.
struct python_chain {
    fsapp_chain_t *chain;
    int pass_count;
};

const char *const CAPSULE_NAME = "fsapp_chain_t";

} // namespace

static void destroy_python_chain(PyObject *capsule)
{
    python_chain *chain = (python_chain *)PyCapsule_GetPointer(capsule, CAPSULE_NAME);
    if (chain == NULL) {
        PyErr_Clear();
        return;
    }
    if (chain->chain != NULL) {
        fsapp_chain_destroy(chain->chain);
    }
    delete chain;
}

// The description in the capsule, or NULL with an exception set (not a chain's capsule, or a chain
// already set on a surface).
static python_chain *get_python_chain(PyObject *capsule)
{
    python_chain *chain = (python_chain *)PyCapsule_GetPointer(capsule, CAPSULE_NAME);
    if (chain == NULL) {
        return NULL;
    }
    if (chain->chain == NULL) {
        PyErr_SetString(PyExc_ValueError, "the chain has been set on a surface");
        return NULL;
    }
    return chain;
}

static bool check_value(const char *what, int value, int count)
{
    if (value < 0 || value >= count) {
        PyErr_Format(PyExc_ValueError, "invalid %s: %d", what, value);
        return false;
    }
    return true;
}

// _fsapp_chain.create(): an empty description.
static PyObject *python_create(PyObject *self, PyObject *args)
{
    python_chain *chain = new python_chain{fsapp_chain_create(), 0};
    PyObject *capsule = PyCapsule_New(chain, CAPSULE_NAME, destroy_python_chain);
    if (capsule == NULL) {
        fsapp_chain_destroy(chain->chain);
        delete chain;
    }
    return capsule;
}

// _fsapp_chain.add_pass(chain, vertex_source, vertex_version, fragment_source, fragment_version, *,
// scale_x, scale_y, filter, wrap, format, mipmap, frame_count_mod): the pass's index.
static PyObject *python_add_pass(PyObject *self, PyObject *args, PyObject *kwargs)
{
    static const char *keywords[] = {"",     "",        "",        "",
                                     "",     "scale_x", "scale_y", "filter",
                                     "wrap", "format",  "mipmap",  "frame_count_mod",
                                     NULL};
    PyObject *capsule;
    fsapp_chain_pass_t pass = {};
    int scale_x_type = FSAPP_CHAIN_SCALE_VIEWPORT;
    int scale_y_type = FSAPP_CHAIN_SCALE_VIEWPORT;
    pass.scale_x.factor = 1.0f;
    pass.scale_y.factor = 1.0f;
    int filter = FSAPP_CHAIN_FILTER_NEAREST;
    int wrap = FSAPP_CHAIN_WRAP_BORDER;
    int format = FSAPP_CHAIN_FORMAT_RGBA8;
    int mipmap = 0;
    if (!PyArg_ParseTupleAndKeywords(
            args, kwargs, "Osisi|$(ifi)(ifi)iiipi:add_pass", (char **)keywords, &capsule,
            &pass.vertex_source, &pass.vertex_version, &pass.fragment_source,
            &pass.fragment_version, &scale_x_type, &pass.scale_x.factor, &pass.scale_x.size,
            &scale_y_type, &pass.scale_y.factor, &pass.scale_y.size, &filter, &wrap, &format,
            &mipmap, &pass.frame_count_mod)) {
        return NULL;
    }
    python_chain *chain = get_python_chain(capsule);
    if (chain == NULL) {
        return NULL;
    }
    if (!check_value("scale type", scale_x_type, FSAPP_CHAIN_SCALE_ABSOLUTE + 1) ||
        !check_value("scale type", scale_y_type, FSAPP_CHAIN_SCALE_ABSOLUTE + 1) ||
        !check_value("filter", filter, FSAPP_CHAIN_FILTER_NEAREST + 1) ||
        !check_value("wrap mode", wrap, FSAPP_CHAIN_WRAP_MIRRORED_REPEAT + 1) ||
        !check_value("format", format, FSAPP_CHAIN_FORMAT_SRGB + 1)) {
        return NULL;
    }
    pass.scale_x.type = (fsapp_chain_scale_type_t)scale_x_type;
    pass.scale_y.type = (fsapp_chain_scale_type_t)scale_y_type;
    pass.filter = (fsapp_chain_filter_t)filter;
    pass.wrap = (fsapp_chain_wrap_t)wrap;
    pass.format = (fsapp_chain_format_t)format;
    pass.mipmap = mipmap != 0;
    int index = fsapp_chain_add_pass(chain->chain, &pass);
    chain->pass_count = index + 1;
    return PyLong_FromLong(index);
}

// _fsapp_chain.add_parameter(chain, value): the parameter's index.
static PyObject *python_add_parameter(PyObject *self, PyObject *args)
{
    PyObject *capsule;
    float value;
    if (!PyArg_ParseTuple(args, "Of:add_parameter", &capsule, &value)) {
        return NULL;
    }
    python_chain *chain = get_python_chain(capsule);
    if (chain == NULL) {
        return NULL;
    }
    return PyLong_FromLong(fsapp_chain_add_parameter(chain->chain, value));
}

// _fsapp_chain.add_lookup_texture(chain, width, height, pixels, *, filter, wrap, mipmap): the
// texture's index. The pixels are any buffer of width * height * 4 bytes (RGBA8), read in place.
static PyObject *python_add_lookup_texture(PyObject *self, PyObject *args, PyObject *kwargs)
{
    static const char *keywords[] = {"", "", "", "", "filter", "wrap", "mipmap", NULL};
    PyObject *capsule;
    fsapp_chain_lookup_texture_t texture = {};
    Py_buffer pixels;
    int filter = FSAPP_CHAIN_FILTER_LINEAR;
    int wrap = FSAPP_CHAIN_WRAP_BORDER;
    int mipmap = 0;
    if (!PyArg_ParseTupleAndKeywords(args, kwargs, "Oiiy*|$iip:add_lookup_texture",
                                     (char **)keywords, &capsule, &texture.width, &texture.height,
                                     &pixels, &filter, &wrap, &mipmap)) {
        return NULL;
    }
    PyObject *result = NULL;
    python_chain *chain = get_python_chain(capsule);
    if (chain != NULL && check_value("filter", filter, FSAPP_CHAIN_FILTER_NEAREST + 1) &&
        check_value("wrap mode", wrap, FSAPP_CHAIN_WRAP_MIRRORED_REPEAT + 1)) {
        if (texture.width < 1 || texture.height < 1 ||
            pixels.len != (Py_ssize_t)texture.width * texture.height * 4) {
            PyErr_Format(PyExc_ValueError, "%zd bytes of pixels for a texture of %d x %d",
                         pixels.len, texture.width, texture.height);
        } else {
            texture.pixels = pixels.buf;
            texture.filter = (fsapp_chain_filter_t)filter;
            texture.wrap = (fsapp_chain_wrap_t)wrap;
            texture.mipmap = mipmap != 0;
            result = PyLong_FromLong(fsapp_chain_add_lookup_texture(chain->chain, &texture));
        }
    }
    PyBuffer_Release(&pixels);
    return result;
}

// _fsapp_chain.bind(chain, pass, name, kind, meaning, texture, index).
static PyObject *python_bind(PyObject *self, PyObject *args)
{
    PyObject *capsule;
    int pass;
    fsapp_chain_binding_t binding = {};
    int kind, meaning, texture;
    if (!PyArg_ParseTuple(args, "Oisiiii:bind", &capsule, &pass, &binding.name, &kind, &meaning,
                          &texture, &binding.index)) {
        return NULL;
    }
    python_chain *chain = get_python_chain(capsule);
    if (chain == NULL) {
        return NULL;
    }
    if (!check_value("pass", pass, chain->pass_count) ||
        !check_value("kind", kind, FSAPP_CHAIN_KIND_INT + 1) ||
        !check_value("meaning", meaning, FSAPP_CHAIN_MEANING_PARAMETER + 1) ||
        !check_value("texture", texture, FSAPP_CHAIN_TEXTURE_LOOKUP + 1)) {
        return NULL;
    }
    binding.kind = (fsapp_chain_kind_t)kind;
    binding.meaning = (fsapp_chain_meaning_t)meaning;
    binding.texture = (fsapp_chain_texture_t)texture;
    fsapp_chain_bind(chain->chain, pass, &binding);
    Py_RETURN_NONE;
}

// _fsapp_chain.set_streamed_chain(surface, chain): sets the chain (taking it) or with None removes
// the chain.
static PyObject *python_set_streamed_chain(PyObject *self, PyObject *args)
{
    PyObject *surface_capsule, *capsule;
    if (!PyArg_ParseTuple(args, "OO:set_streamed_chain", &surface_capsule, &capsule)) {
        return NULL;
    }
    fsapp_surface_t *surface =
        (fsapp_surface_t *)PyCapsule_GetPointer(surface_capsule, "fsapp_surface_t");
    if (surface == NULL) {
        return NULL;
    }
    if (!surface->streamed) {
        PyErr_SetString(PyExc_ValueError, "the surface has no streamed content");
        return NULL;
    }
    fsapp_chain_t *description = NULL;
    if (capsule != Py_None) {
        python_chain *chain = get_python_chain(capsule);
        if (chain == NULL) {
            return NULL;
        }
        description = chain->chain;
        chain->chain = NULL;
    }
    fsapp_chain_set_streamed(surface, description);
    Py_RETURN_NONE;
}

static PyMethodDef python_methods[] = {
    {"create", python_create, METH_NOARGS, NULL},
    {"add_pass", (PyCFunction)(void (*)(void))python_add_pass, METH_VARARGS | METH_KEYWORDS, NULL},
    {"add_parameter", python_add_parameter, METH_VARARGS, NULL},
    {"add_lookup_texture", (PyCFunction)(void (*)(void))python_add_lookup_texture,
     METH_VARARGS | METH_KEYWORDS, NULL},
    {"bind", python_bind, METH_VARARGS, NULL},
    {"set_streamed_chain", python_set_streamed_chain, METH_VARARGS, NULL},
    {NULL, NULL, 0, NULL}};

static PyModuleDef python_module = {
    PyModuleDef_HEAD_INIT, "_fsapp_chain", NULL, -1, python_methods, NULL, NULL, NULL, NULL};

static PyObject *python_initfunc(void)
{
    PyObject *module = PyModule_Create(&python_module);
    if (module == NULL) {
        return NULL;
    }
    static const struct {
        const char *name;
        int value;
    } constants[] = {
        {"SCALE_SOURCE", FSAPP_CHAIN_SCALE_SOURCE},
        {"SCALE_VIEWPORT", FSAPP_CHAIN_SCALE_VIEWPORT},
        {"SCALE_ORIGINAL", FSAPP_CHAIN_SCALE_ORIGINAL},
        {"SCALE_ABSOLUTE", FSAPP_CHAIN_SCALE_ABSOLUTE},
        {"FILTER_LINEAR", FSAPP_CHAIN_FILTER_LINEAR},
        {"FILTER_NEAREST", FSAPP_CHAIN_FILTER_NEAREST},
        {"WRAP_BORDER", FSAPP_CHAIN_WRAP_BORDER},
        {"WRAP_EDGE", FSAPP_CHAIN_WRAP_EDGE},
        {"WRAP_REPEAT", FSAPP_CHAIN_WRAP_REPEAT},
        {"WRAP_MIRRORED_REPEAT", FSAPP_CHAIN_WRAP_MIRRORED_REPEAT},
        {"FORMAT_RGBA8", FSAPP_CHAIN_FORMAT_RGBA8},
        {"FORMAT_FLOAT", FSAPP_CHAIN_FORMAT_FLOAT},
        {"FORMAT_SRGB", FSAPP_CHAIN_FORMAT_SRGB},
        {"KIND_SAMPLER", FSAPP_CHAIN_KIND_SAMPLER},
        {"KIND_VEC2", FSAPP_CHAIN_KIND_VEC2},
        {"KIND_ATTRIBUTE", FSAPP_CHAIN_KIND_ATTRIBUTE},
        {"KIND_MAT4", FSAPP_CHAIN_KIND_MAT4},
        {"KIND_FLOAT", FSAPP_CHAIN_KIND_FLOAT},
        {"KIND_INT", FSAPP_CHAIN_KIND_INT},
        {"MEANING_TEXTURE", FSAPP_CHAIN_MEANING_TEXTURE},
        {"MEANING_TEXTURE_SIZE", FSAPP_CHAIN_MEANING_TEXTURE_SIZE},
        {"MEANING_INPUT_SIZE", FSAPP_CHAIN_MEANING_INPUT_SIZE},
        {"MEANING_TEX_COORD", FSAPP_CHAIN_MEANING_TEX_COORD},
        {"MEANING_OUTPUT_SIZE", FSAPP_CHAIN_MEANING_OUTPUT_SIZE},
        {"MEANING_MVP", FSAPP_CHAIN_MEANING_MVP},
        {"MEANING_VERTEX_COORD", FSAPP_CHAIN_MEANING_VERTEX_COORD},
        {"MEANING_COLOUR", FSAPP_CHAIN_MEANING_COLOUR},
        {"MEANING_FRAME_COUNT", FSAPP_CHAIN_MEANING_FRAME_COUNT},
        {"MEANING_FRAME_DIRECTION", FSAPP_CHAIN_MEANING_FRAME_DIRECTION},
        {"MEANING_PARAMETER", FSAPP_CHAIN_MEANING_PARAMETER},
        {"TEXTURE_SOURCE", FSAPP_CHAIN_TEXTURE_SOURCE},
        {"TEXTURE_ORIGINAL", FSAPP_CHAIN_TEXTURE_ORIGINAL},
        {"TEXTURE_PASS", FSAPP_CHAIN_TEXTURE_PASS},
        {"TEXTURE_EARLIER_FRAME", FSAPP_CHAIN_TEXTURE_EARLIER_FRAME},
        {"TEXTURE_LOOKUP", FSAPP_CHAIN_TEXTURE_LOOKUP},
    };
    for (const auto &constant : constants) {
        if (PyModule_AddIntConstant(module, constant.name, constant.value) < 0) {
            Py_DECREF(module);
            return NULL;
        }
    }
    return module;
}

void fsapp_chain_python_init(void)
{
    PyImport_AppendInittab("_fsapp_chain", &python_initfunc);
}
