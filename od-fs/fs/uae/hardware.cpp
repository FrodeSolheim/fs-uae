#include <Python.h>

#include "fs/uae/hardware.h"

#define DUMMY_KEEP_INCLUDE_ORDER
#include "sysconfig.h"
#include "sysdeps.h"
#undef DUMMY_KEEP_INCLUDE_ORDER

#include "autoconf.h"
#include "libuae.h"
#include <midi.h>
#include "rommgr.h"

#include <string>
#include <vector>

static const char *get_bus(const struct expansionromtype *ert)
{
    if (ert->deviceflags & EXPANSIONTYPE_CLOCKPORT) {
        return "clockport";
    }
    if (ert->deviceflags & EXPANSIONTYPE_X86_EXPANSION) {
        return "isa";
    }
    switch (ert->zorro) {
    case BOARD_AUTOCONFIG_Z2:
        return "zorro2";
    case BOARD_AUTOCONFIG_Z3:
        return "zorro3";
    case BOARD_PCI:
        return "pci";
    default:
        return "other";
    }
}

PyObject *fsuae_hardware_python_list_sound_boards(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":list_sound_boards")) {
        return NULL;
    }
    PyObject *list = PyList_New(0);
    if (list == NULL) {
        return NULL;
    }
    for (const struct expansionromtype *ert = expansionroms; ert->name != NULL; ert++) {
        if (!(ert->deviceflags & EXPANSIONTYPE_SOUND)) {
            continue;
        }
        PyObject *item =
            Py_BuildValue("(sszsO)", ert->name, ert->friendlyname, ert->friendlymanufacturer,
                          get_bus(ert), ert->singleonly ? Py_True : Py_False);
        if (item == NULL || PyList_Append(list, item) < 0) {
            Py_XDECREF(item);
            Py_DECREF(list);
            return NULL;
        }
        Py_DECREF(item);
    }
    return list;
}

#ifdef WITH_MIDI
static void add_midi_device(const char *name, void *data)
{
    ((std::vector<std::string> *)data)->push_back(name);
}
#endif

PyObject *fsuae_hardware_python_list_midi_output_devices(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":list_midi_output_devices")) {
        return NULL;
    }
    PyObject *list = PyList_New(0);
    if (list == NULL) {
        return NULL;
    }
#ifdef WITH_MIDI
    // PortMidi may take a moment to enumerate; let the other Python threads run.
    std::vector<std::string> names;
    Py_BEGIN_ALLOW_THREADS;
    midi_list_output_devices(add_midi_device, &names);
    Py_END_ALLOW_THREADS;
    for (const std::string &name : names) {
        PyObject *item = PyUnicode_DecodeUTF8(name.c_str(), name.size(), "replace");
        if (item == NULL || PyList_Append(list, item) < 0) {
            Py_XDECREF(item);
            Py_DECREF(list);
            return NULL;
        }
        Py_DECREF(item);
    }
#endif
    return list;
}

PyObject *fsuae_hardware_python_has_midi_devices(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":has_midi_devices")) {
        return NULL;
    }
#ifdef WITH_MIDI
    Py_RETURN_TRUE;
#else
    Py_RETURN_FALSE;
#endif
}

PyObject *fsuae_hardware_python_find_rom(PyObject *self, PyObject *args)
{
    PyObject *ids;
    if (!PyArg_ParseTuple(args, "O!:find_rom", &PyTuple_Type, &ids)) {
        return NULL;
    }
    // REVIEW: Reads the core's ROM list from the UI thread; the emulation thread adds to it
    // (ADD_ROM messages), but only while FS-UAE starts.
    for (Py_ssize_t i = 0; i < PyTuple_GET_SIZE(ids); i++) {
        long id = PyLong_AsLong(PyTuple_GET_ITEM(ids, i));
        if (id == -1 && PyErr_Occurred()) {
            return NULL;
        }
        const TCHAR *path = romlist_get(getromdatabyid((int)id));
        if (path != NULL) {
            return PyUnicode_DecodeFSDefault(path);
        }
    }
    return PyUnicode_FromString("");
}

PyObject *fsuae_hardware_python_is_known_rom(PyObject *self, PyObject *args)
{
    unsigned long crc32;
    if (!PyArg_ParseTuple(args, "k:is_known_rom", &crc32)) {
        return NULL;
    }
    // The same lookup as add_rom's, in the core's static ROM table only.
    return PyBool_FromLong(getromdatabycrc((uae_u32)crc32) != NULL);
}

PyObject *fsuae_hardware_python_add_rom(PyObject *self, PyObject *args)
{
    const char *path;
    unsigned long crc32;
    if (!PyArg_ParseTuple(args, "sk:add_rom", &path, &crc32)) {
        return NULL;
    }
    return PyBool_FromLong(libuae_add_rom_file(path, (uint32_t)crc32));
}

PyObject *fsuae_hardware_python_rom_id(PyObject *self, PyObject *args)
{
    unsigned long crc32;
    if (!PyArg_ParseTuple(args, "k:rom_id", &crc32)) {
        return NULL;
    }
    const struct romdata *rd = getromdatabycrc((uae_u32)crc32);
    return PyLong_FromLong(rd != NULL ? rd->id : -1);
}

PyObject *fsuae_hardware_python_clear_roms(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":clear_roms")) {
        return NULL;
    }
    // REVIEW: Frees the core's ROM list from the UI thread, as add_rom adds to it; while a session
    // runs, the emulation thread reads the list when it loads ROMs (at a reset or a new
    // configuration).
    romlist_clear();
    Py_RETURN_NONE;
}
