#include <Python.h>

#include "fs/uae/pythonplugins.h"

#define DUMMY_KEEP_INCLUDE_ORDER
#include "sysconfig.h"
#include "sysdeps.h"
#undef DUMMY_KEEP_INCLUDE_ORDER

#include "options.h"
#include "memory.h"

#include <SDL3/SDL.h>

#include <mutex>
#include <string>
#include <vector>

#include "fs/path.h"
#include "fs/trace.h"
#include "fs/emu/emuthread.h"
#include "fs/emu/frame.h"
#include "fs/emu/input.h"
#include "fs/uae/path.h"
#include "fs/uae/plugins.h"

typedef enum {
    // No interpreter: before a session's first frame boundary, or after the session has ended.
    PLUGINS_NONE,
    PLUGINS_RUNNING,
    // Turned off, none found, or failed: nothing more until the session has ended.
    PLUGINS_OFF,
} plugins_state_t;

static struct {
    plugins_state_t state;
    // The emulation interpreter's thread state, on the emulation thread, detached between calls.
    PyThreadState *tstate;
    // fsuae.api.plugin._host.frame_end, in the emulation interpreter.
    PyObject *frame_end;
    // While the emulation thread runs plugin code: the API's functions work only then.
    bool in_call;
    // A savestate has been restored since the last frame end (Frame.restored).
    bool restored;
} g_plugins;

// -------------------------------------------------------------------------------------------------
// The _fsuae_plugin extension module, imported in the emulation interpreter, and in the main
// interpreter for folders and log (the UI halves). Multi-phase initialisation and no state of its
// own, so that an interpreter with its own GIL can import it.

static bool check_in_call(void)
{
    if (!g_plugins.in_call || !fsemu_emuthread_is_current()) {
        PyErr_SetString(PyExc_RuntimeError,
                        "the plugin API can only be used by an emulation handler, on the "
                        "emulation thread");
        return false;
    }
    return true;
}

// Whether the bank behind address is RAM or ROM (reading it has no side effects).
static bool is_memory_bank(uaecptr address)
{
    addrbank *bank = &get_mem_bank(address);
    return (bank->flags & (ABFLAG_RAM | ABFLAG_ROM)) && !(bank->flags & ABFLAG_IO);
}

// Copies length bytes of RAM or ROM from address, bank by bank, without accessing the bus.
static bool read_memory(uaecptr address, uae_u32 length, uae_u8 *out)
{
    while (length > 0) {
        uae_u32 chunk = 0x10000 - (address & 0xffff);
        if (chunk > length) {
            chunk = length;
        }
        if (!is_memory_bank(address) || !valid_address(address, chunk)) {
            // LookupError: fsuae.api.plugin._host raises the emulation API's UnreadableAddress for it.
            PyErr_Format(PyExc_LookupError, "not RAM or ROM at $%08X", (unsigned int)address);
            return false;
        }
        SDL_memcpy(out, get_real_address(address), chunk);
        address += chunk;
        out += chunk;
        length -= chunk;
    }
    return true;
}

static bool read_value(PyObject *arg, int size, uae_u32 *value)
{
    if (!check_in_call()) {
        return false;
    }
    unsigned long address = PyLong_AsUnsignedLongMask(arg);
    if (PyErr_Occurred()) {
        return false;
    }
    uae_u8 bytes[4];
    if (!read_memory((uaecptr)address, size, bytes)) {
        return false;
    }
    *value = 0;
    for (int i = 0; i < size; i++) {
        *value = (*value << 8) | bytes[i];
    }
    return true;
}

static PyObject *python_read_u8(PyObject *self, PyObject *arg)
{
    uae_u32 value;
    return read_value(arg, 1, &value) ? PyLong_FromUnsignedLong(value) : NULL;
}

static PyObject *python_read_u16(PyObject *self, PyObject *arg)
{
    uae_u32 value;
    return read_value(arg, 2, &value) ? PyLong_FromUnsignedLong(value) : NULL;
}

static PyObject *python_read_u32(PyObject *self, PyObject *arg)
{
    uae_u32 value;
    return read_value(arg, 4, &value) ? PyLong_FromUnsignedLong(value) : NULL;
}

static PyObject *python_read(PyObject *self, PyObject *args)
{
    unsigned int address;
    Py_ssize_t length;
    if (!PyArg_ParseTuple(args, "In:read", &address, &length) || !check_in_call()) {
        return NULL;
    }
    if (length < 0 || length > 0x1000000) {
        PyErr_SetString(PyExc_ValueError, "length must be from 0 to 16 MB");
        return NULL;
    }
    PyObject *result = PyBytes_FromStringAndSize(NULL, length);
    if (result == NULL) {
        return NULL;
    }
    if (!read_memory(address, (uae_u32)length, (uae_u8 *)PyBytes_AS_STRING(result))) {
        Py_DECREF(result);
        return NULL;
    }
    return result;
}

// [(start, size, name)] of the RAM and ROM in the address space, one entry for each run of
// 64 KB banks with the same bank.
static PyObject *python_regions(PyObject *self, PyObject *noargs)
{
    if (!check_in_call()) {
        return NULL;
    }
    PyObject *list = PyList_New(0);
    if (list == NULL) {
        return NULL;
    }
    int bank_count = currprefs.address_space_24 ? 0x100 : MEMORY_BANKS;
    int first = 0;
    for (int i = 1; i <= bank_count; i++) {
        addrbank *bank = i < bank_count ? mem_banks[i] : NULL;
        if (bank == mem_banks[first]) {
            continue;
        }
        uaecptr start = (uaecptr)first << 16;
        if (is_memory_bank(start)) {
            const char *name = mem_banks[first]->name ? mem_banks[first]->name : "";
            PyObject *item = Py_BuildValue("(kks)", (unsigned long)start,
                                           (unsigned long)(i - first) << 16, name);
            if (item == NULL || PyList_Append(list, item) < 0) {
                Py_XDECREF(item);
                Py_DECREF(list);
                return NULL;
            }
            Py_DECREF(item);
        }
        first = i;
    }
    return list;
}

// The fsemu input port of an Amiga port. REVIEW: fsemu's ports are added by Python/app/map_ports.py
// in the order joystick port 1, 0, 2, 3; this mapping must follow it.
static int fsemu_port_index(int amiga_port)
{
    switch (amiga_port) {
    case 0:
        return 1;
    case 1:
        return 0;
    default:
        return amiga_port;
    }
}

static PyObject *python_rumble(PyObject *self, PyObject *args)
{
    int port;
    float low;
    float high;
    unsigned int duration_ms;
    if (!PyArg_ParseTuple(args, "iffI:rumble", &port, &low, &high, &duration_ms) ||
        !check_in_call()) {
        return NULL;
    }
    if (port < 0 || port > 3) {
        PyErr_SetString(PyExc_ValueError, "port must be from 0 to 3");
        return NULL;
    }
    fsemu_input_rumble_port(fsemu_port_index(port), low, high, duration_ms);
    Py_RETURN_NONE;
}

// Logs any text: what UTF-8 cannot hold (a lone surrogate, as from a file name that is not UTF-8)
// is escaped, so that logging a plugin's error never fails.
static PyObject *python_log(PyObject *self, PyObject *arg)
{
    PyObject *bytes = PyUnicode_AsEncodedString(arg, "utf-8", "backslashreplace");
    if (bytes == NULL) {
        return NULL;
    }
    SDL_Log("[PLUGINS] %s", PyBytes_AS_STRING(bytes));
    Py_DECREF(bytes);
    Py_RETURN_NONE;
}

// Whether the folder's Plugin.ini has a [python] section.
static bool has_python_section(const char *folder)
{
    char *path = FS_JoinPath(folder, "Plugin.ini");
    size_t size = 0;
    char *text = (char *)SDL_LoadFile(path, &size);
    SDL_free(path);
    bool result = text != NULL && SDL_strcasestr(text, "[python]") != NULL;
    SDL_free(text);
    return result;
}

// noexcept here and in the functions below that use containers or the mutex, and that C or Python
// calls: a failed allocation ends the program (std::terminate()), as no exception may leave them.
static void add_python_folder(const char *folder, void *data) noexcept
{
    if (has_python_section(folder)) {
        static_cast<std::vector<std::string> *>(data)->push_back(folder);
    }
}

// Whether Python plugins are turned on (not with FSUAE_PYTHON_PLUGINS=0), and if so the plugin
// folders with a [python] section, in the order the plugins are chosen in.
static bool get_python_folders(std::vector<std::string> &folders)
{
    const char *setting = SDL_getenv("FSUAE_PYTHON_PLUGINS");
    if (setting != NULL && SDL_strcmp(setting, "0") == 0) {
        return false;
    }
    fsuae_plugins_for_each_folder(add_python_folder, &folders);
    return true;
}

// A list of the paths, decoded as Python decodes file names (a name that is not UTF-8 too).
static PyObject *path_list(const std::vector<std::string> &paths)
{
    PyObject *list = PyList_New(0);
    if (list == NULL) {
        return NULL;
    }
    for (const std::string &path : paths) {
        PyObject *item = PyUnicode_DecodeFSDefault(path.c_str());
        if (item == NULL || PyList_Append(list, item) < 0) {
            Py_XDECREF(item);
            Py_DECREF(list);
            return NULL;
        }
        Py_DECREF(item);
    }
    return list;
}

// The plugin folders for the main interpreter's UI halves (fsuae.api.plugin._uihost), or None when
// Python plugins are turned off.
static PyObject *python_folders(PyObject *self, PyObject *noargs) noexcept
{
    std::vector<std::string> folders;
    if (!get_python_folders(folders)) {
        Py_RETURN_NONE;
    }
    return path_list(folders);
}

// The plugins chosen once a run, at the UI's start-up, by the main interpreter
// (fsuae.api.plugin._uihost.choose): those with an emulation half, for each session's emulation
// interpreter, so that both halves come from the same copies. Set on the UI thread, read on the
// emulation thread.
static struct {
    std::mutex mutex;
    bool set;
    // fsuae.api.plugin._discovery.dumps of the choices.
    std::string json;
    int count;
} g_chosen;

static PyObject *python_set_emulation_choices(PyObject *self, PyObject *args) noexcept
{
    const char *json = NULL;
    int count = 0;
    if (!PyArg_ParseTuple(args, "si", &json, &count)) {
        return NULL;
    }
    std::lock_guard<std::mutex> lock(g_chosen.mutex);
    g_chosen.set = true;
    g_chosen.json = json;
    g_chosen.count = count;
    Py_RETURN_NONE;
}

static PyMethodDef python_methods[] = {
    {"read_u8", python_read_u8, METH_O, "The byte at an address in RAM or ROM."},
    {"read_u16", python_read_u16, METH_O, "The big-endian 16-bit word at an address."},
    {"read_u32", python_read_u32, METH_O, "The big-endian 32-bit long word at an address."},
    {"read", python_read, METH_VARARGS, "read(address, length): bytes of RAM or ROM."},
    {"regions", python_regions, METH_NOARGS, "[(start, size, name)] of the RAM and ROM."},
    {"rumble", python_rumble, METH_VARARGS,
     "rumble(amiga_port, low, high, duration_ms): rumble the port's game controller."},
    {"log", python_log, METH_O, "Log a line."},
    {"folders", python_folders, METH_NOARGS,
     "The plugin folders with Python plugins, in order, or None when they are turned off."},
    {"set_emulation_choices", python_set_emulation_choices, METH_VARARGS,
     "set_emulation_choices(json, count): the chosen plugins with an emulation half, for every "
     "session."},
    {NULL, NULL, 0, NULL},
};

static PyModuleDef_Slot python_slots[] = {
    {Py_mod_multiple_interpreters, Py_MOD_PER_INTERPRETER_GIL_SUPPORTED},
    {0, NULL},
};

static struct PyModuleDef python_module = {
    PyModuleDef_HEAD_INIT,
    "_fsuae_plugin",
    "FS-UAE's side of the Python plugin hosts (fsuae.api.plugin._host, fsuae.api.plugin._uihost).",
    0,
    python_methods,
    python_slots,
    NULL,
    NULL,
    NULL,
};

static PyObject *python_initfunc(void)
{
    return PyModuleDef_Init(&python_module);
}

void fsuae_pythonplugins_init(void)
{
    PyImport_AppendInittab("_fsuae_plugin", &python_initfunc);
}

// -------------------------------------------------------------------------------------------------
// The emulation interpreter.

// Logs the Python error and clears it. PyErr_Print would exit the process for a SystemExit.
static void log_python_error(void)
{
    if (PyErr_ExceptionMatches(PyExc_SystemExit)) {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "[PLUGINS] SystemExit from a plugin, ignored");
        PyErr_Clear();
        return;
    }
    PyErr_Print();
}

// Runs the start-up in the new interpreter (attached): FS-UAE's Python code on sys.path, then
// fsuae.api.plugin._host.start_chosen(json) with the run's choices, or without them
// _host.start(folders), which loads the plugins' emulation halves. Returns _host.frame_end, or NULL
// with no error set when no emulation half was loaded.
static PyObject *start_plugins(const std::vector<std::string> &folders, const std::string *chosen)
{
    PyObject *sys_path = PySys_GetObject("path");
    for (const char *path : {fsuae_path_get_python_dir(), fsuae_path_get_python_zip()}) {
        PyObject *item = PyUnicode_DecodeFSDefault(path);
        if (item == NULL || PyList_Insert(sys_path, 0, item) < 0) {
            Py_XDECREF(item);
            return NULL;
        }
        Py_DECREF(item);
    }
    PyObject *host = PyImport_ImportModule("fsuae.api.plugin._host");
    if (host == NULL) {
        return NULL;
    }
    PyObject *result = NULL;
    if (chosen != NULL) {
        result = PyObject_CallMethod(host, "start_chosen", "s", chosen->c_str());
    } else {
        PyObject *list = path_list(folders);
        if (list != NULL) {
            result = PyObject_CallMethod(host, "start", "O", list);
            Py_DECREF(list);
        }
    }
    PyObject *frame_end = NULL;
    if (result != NULL) {
        int loaded = PyObject_IsTrue(result);
        Py_DECREF(result);
        if (loaded > 0) {
            frame_end = PyObject_GetAttrString(host, "frame_end");
        }
    }
    Py_DECREF(host);
    return frame_end;
}

// Creates the emulation interpreter, with its own GIL, and loads the plugins in it. Creating it
// needs an attached thread state, so the emulation thread takes the main interpreter's GIL for a
// moment, once a session (not in later frames).
static void create_interpreter(void) noexcept
{
    std::string chosen;
    int chosen_count = 0;
    bool chosen_set = false;
    {
        std::lock_guard<std::mutex> lock(g_chosen.mutex);
        chosen_set = g_chosen.set;
        chosen = g_chosen.json;
        chosen_count = g_chosen.count;
    }
    std::vector<std::string> folders;
    if (chosen_set) {
        if (chosen_count == 0) {
            SDL_Log("[PLUGINS] No Python plugins with an emulation half");
            g_plugins.state = PLUGINS_OFF;
            return;
        }
    } else {
        // Not chosen by the UI's start-up (yet): the session chooses.
        if (!get_python_folders(folders)) {
            SDL_Log("[PLUGINS] Python plugins are turned off (FSUAE_PYTHON_PLUGINS=0)");
            g_plugins.state = PLUGINS_OFF;
            return;
        }
        if (folders.empty()) {
            SDL_Log("[PLUGINS] No Python plugins");
            g_plugins.state = PLUGINS_OFF;
            return;
        }
    }

    int64_t began_ns = (int64_t)SDL_GetTicksNS();
    PyThreadState *main_tstate = PyThreadState_New(PyInterpreterState_Main());
    PyEval_RestoreThread(main_tstate);

    PyInterpreterConfig config = {};
    config.use_main_obmalloc = 0;
    config.allow_fork = 0;
    config.allow_exec = 0;
    // No threads: ending the interpreter would wait for a plugin's threads, and a thread waiting
    // for work would keep the session from ending.
    config.allow_threads = 0;
    config.allow_daemon_threads = 0;
    config.check_multi_interp_extensions = 1;
    config.gil = PyInterpreterConfig_OWN_GIL;
    PyThreadState *tstate = NULL;
    PyStatus status = Py_NewInterpreterFromConfig(&tstate, &config);
    if (PyStatus_Exception(status)) {
        // The main interpreter's thread state is still attached.
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION,
                     "[PLUGINS] Could not create the emulation interpreter: %s",
                     status.err_msg ? status.err_msg : "?");
        PyThreadState_Clear(main_tstate);
        PyThreadState_DeleteCurrent();
        g_plugins.state = PLUGINS_OFF;
        return;
    }

    // The new interpreter's thread state is attached, and the main one detached.
    g_plugins.in_call = true;
    PyObject *frame_end = start_plugins(folders, chosen_set ? &chosen : NULL);
    g_plugins.in_call = false;
    if (frame_end == NULL) {
        // No emulation half to call every frame (such as a copy with only a UI half chosen), or
        // an error.
        if (PyErr_Occurred()) {
            SDL_LogError(SDL_LOG_CATEGORY_APPLICATION,
                         "[PLUGINS] Could not start the Python plugins");
            log_python_error();
        } else {
            SDL_Log("[PLUGINS] No Python plugins with an emulation half");
        }
        Py_EndInterpreter(tstate);
        g_plugins.state = PLUGINS_OFF;
    } else {
        g_plugins.tstate = tstate;
        g_plugins.frame_end = frame_end;
        g_plugins.state = PLUGINS_RUNNING;
        PyEval_SaveThread();
    }

    // The main interpreter's thread state was only needed for creating the new one.
    PyEval_RestoreThread(main_tstate);
    PyThreadState_Clear(main_tstate);
    PyThreadState_DeleteCurrent();
    SDL_Log("[PLUGINS] Python plugins %s (%d ms)",
            g_plugins.state == PLUGINS_RUNNING ? "started" : "not started",
            (int)SDL_NS_TO_MS((int64_t)SDL_GetTicksNS() - began_ns));
}

void fsuae_pythonplugins_on_state_restored(void)
{
    g_plugins.restored = true;
}

void fsuae_pythonplugins_on_frame_end(int64_t number, double duration_ms, bool warp)
{
    bool restored = g_plugins.restored;
    g_plugins.restored = false;
    if (g_plugins.state == PLUGINS_NONE) {
        create_interpreter();
    }
    if (g_plugins.state != PLUGINS_RUNNING) {
        return;
    }
    int64_t began_ns = FS_IsTraceEnabled() ? (int64_t)SDL_GetTicksNS() : 0;
    PyEval_RestoreThread(g_plugins.tstate);
    g_plugins.in_call = true;
    PyObject *result =
        PyObject_CallFunction(g_plugins.frame_end, "LdOO", (long long)number, duration_ms,
                              warp ? Py_True : Py_False, restored ? Py_True : Py_False);
    g_plugins.in_call = false;
    if (result == NULL) {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION,
                     "[PLUGINS] The Python plugins failed; turned off for the session");
        log_python_error();
        g_plugins.state = PLUGINS_OFF;
    } else {
        Py_DECREF(result);
    }
    PyEval_SaveThread();
    if (began_ns) {
        FS_AddTraceSpan("python plugins", began_ns, (int64_t)SDL_GetTicksNS(),
                        fsemu_frame_get_number(), FS_TRACE_NO_VALUE, 0);
    }
}

void fsuae_pythonplugins_on_session_ended(void)
{
    if (g_plugins.tstate != NULL) {
        PyEval_RestoreThread(g_plugins.tstate);
        Py_CLEAR(g_plugins.frame_end);
        Py_EndInterpreter(g_plugins.tstate);
        g_plugins.tstate = NULL;
        SDL_Log("[PLUGINS] Python plugins ended");
    }
    g_plugins.state = PLUGINS_NONE;
    g_plugins.restored = false;
}
