#ifdef HAVE_CONFIG_H
#include "config.h"
#endif

#include <Python.h>

#include "fs/uae/init.h"

#ifdef _WIN32
#include <windows.h>
#endif

#include <SDL3/SDL.h>
#include <glib.h>

#include <string>

#include "fs/file.h"
#include "fs/log.h"
#include "fs/app/main.h"
#include "fs/app/time.h"

#define FSEMU_INTERNAL
#include "fs/path.h"
#include "fs/emu/application.h"
#include "fs/emu/audio.h"
#include "fs/emu/automation.h"
#include "fs/emu/frame.h"
#include "fs/emu/input.h"
#include "fs/emu/inputdevice.h"
#include "fs/emu/inputport.h"
#include "fs/emu/mainloop.h"
#include "fs/emu/option.h"
#include "fs/emu/python.h"
#include "fs/emu/screenshot.h"
#include "fs/uae/crashreporter.h"
#include "fs/uae/directories.h"
#include "fs/uae/main.h"
#include "fs/uae/path.h"
#include "fs/uae/plugins.h"
#include "fs/uae/pythonplugins.h"

// Defined in od-fs/3rdparty/lhafile/lzhlib.c (used by the lhafile Python package)
PyMODINIT_FUNC PyInit_lzhlib(void);

// -------------------------------------------------------------------------------------------------

static const char *g_cache_dir = NULL;
static const char *g_default_data_dir = NULL;
static const char *g_base_dir_source = "";

// Large (fs/uae/directories.h), so not on the stack.
static fsuae_directories_result_t g_directories;
static bool g_directories_resolved = false;

// FS-UAE's per-user locations: the C implementation's, with SDL_GetPrefPath's default data
// directory.
// Called only in per-user mode, since SDL_GetPrefPath creates the directory.
static bool get_user_locations(void *user_data, fsuae_directories_user_locations_t *locations)
{
    if (!fsuae_directories_get_user_locations(user_data, locations)) {
        return false;
    }
    char *pref_path = SDL_GetPrefPath("", "FS-UAE");
    if (pref_path == NULL) {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "SDL_GetPrefPath failed: %s", SDL_GetError());
        return false;
    }
    // With a trailing separator, which the resolver strips.
    bool fits =
        SDL_strlcpy(locations->default_data_dir, pref_path, sizeof(locations->default_data_dir)) <
        sizeof(locations->default_data_dir);
    SDL_free(pref_path);
    return fits;
}

// Logs the error and shows it in a message box if it can (it cannot without a display).
static void show_directories_error(const char *problem, const fsuae_directories_error_t *error,
                                   const char *hint)
{
    char *where = NULL;
    if (error->path[0] && error->line > 0) {
        SDL_asprintf(&where, "%s, line %d: ", error->path, error->line);
    } else if (error->path[0]) {
        SDL_asprintf(&where, "%s: ", error->path);
    }
    char *message = NULL;
    SDL_asprintf(&message, "FS-UAE cannot start: %s\n\n%s%s\n\n%s", problem, where ? where : "",
                 error->message, hint);
    SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "%s", message);
    SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "FS-UAE", message, NULL);
    SDL_free(message);
    SDL_free(where);
}

static void log_directories(const fsuae_directories_result_t *result)
{
    const char *lookup = fsuae_directories_get_lookup_name(result->lookup);
    const char *status = fsuae_directories_get_paths_ini_status_name(result->paths_ini_status);
    if (result->paths_ini[0]) {
        SDL_Log("Directories: lookup %s, Paths.ini %s: %s", lookup, status, result->paths_ini);
    } else {
        SDL_Log("Directories: lookup %s, Paths.ini %s", lookup, status);
    }
    SDL_Log("Directories: base_dir = %s", result->base_dir);
    for (int i = 0; i < FSUAE_DIRECTORIES_KNOWN_DIR_COUNT; i++) {
        SDL_Log("Directories: %s = %s", fsuae_directories_get_key((fsuae_directories_known_dir_t)i),
                result->known_dirs[i]);
    }
    std::string rom_dirs;
    for (int i = 0; i < result->rom_dir_count; i++) {
        rom_dirs += (i > 0 ? ", " : "") + std::string(result->rom_dirs[i]);
    }
    SDL_Log("Directories: rom_dirs = %s", rom_dirs.c_str());
    SDL_Log("Directories: settings_file = %s", result->settings_file);
}

// Cleans up one of the result's paths in place (FS_CleanPath, which is never longer): each `..`
// taken out where that names the same folder. The resolver keeps them, as its rules are shared
// with FS-UAE 3 and FS-UAE Launcher, which use the paths as it gives them.
static void clean_directory(char *path)
{
    char *clean = FS_CleanPath(path);
    if (clean == NULL) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "Could not clean up %s: %s", path,
                    SDL_GetError());
        return;
    }
    SDL_strlcpy(path, clean, FSUAE_DIRECTORIES_PATH_MAX);
    SDL_free(clean);
}

// Cleans up every path in the result, so that FS-UAE uses, logs and shows the folders without the
// `..` of a relative base_dir in Paths.ini (`<portable>/../../Amiga`). Logs base_dir as the
// resolver gave it when it changes.
static void clean_directories(fsuae_directories_result_t *result)
{
    std::string given = result->base_dir;
    clean_directory(result->paths_ini);
    clean_directory(result->default_data_dir);
    clean_directory(result->base_dir);
    for (int i = 0; i < FSUAE_DIRECTORIES_KNOWN_DIR_COUNT; i++) {
        clean_directory(result->known_dirs[i]);
    }
    for (int i = 0; i < result->rom_dir_count; i++) {
        clean_directory(result->rom_dirs[i]);
    }
    clean_directory(result->settings_file);
    if (given != result->base_dir) {
        SDL_Log("Directories: base_dir as resolved: %s", given.c_str());
    }
}

// The value of --base-dir=PATH or --base-dir PATH on the command line (the last one given), or NULL
// when it is not given or empty. app/commandline.py skips the same arguments.
static const char *find_base_dir_option(int argc, char *argv[])
{
    static const char option[] = "--base-dir";
    const size_t option_len = sizeof(option) - 1;
    const char *value = NULL;
    for (int i = 1; i < argc; i++) {
        if (SDL_strcmp(argv[i], option) == 0) {
            if (i + 1 < argc) {
                value = argv[++i];
            }
        } else if (SDL_strncmp(argv[i], option, option_len) == 0 && argv[i][option_len] == '=') {
            value = argv[i] + option_len + 1;
        }
    }
    return value != NULL && value[0] != '\0' ? value : NULL;
}

// What chose the data directory, as fsuae_init_get_base_dir_source() gives it.
static const char *get_base_dir_source(const fsuae_directories_input_t *input)
{
    if (g_directories.lookup == FSUAE_DIRECTORIES_LOOKUP_CHOSEN) {
        return input->base_dir_option != NULL && input->base_dir_option[0] ? "option"
                                                                           : "environment";
    }
    return fsuae_directories_get_lookup_name(g_directories.lookup);
}

// The default data directory, for SDL_free: the resolver's, which is the portable directory in
// portable mode; in a chosen run it is looked up here without SDL_GetPrefPath, which would create
// it. "" when it is not found.
static char *get_default_data_dir(void)
{
    if (g_directories.default_data_dir[0]) {
        return SDL_strdup(g_directories.default_data_dir);
    }
    fsuae_directories_user_locations_t locations;
    if (!fsuae_directories_get_user_locations(NULL, &locations)) {
        return SDL_strdup("");
    }
    return SDL_strdup(locations.default_data_dir);
}

// Finds the data directory by the lookup order (a chosen data directory from --base-dir or
// FS_UAE_BASE_DIR, else the default data directory, or the portable directory in its place, and its
// Paths.ini), and resolves the known directories, cleaned up (clean_directories). Also sets
// FSAPP_DEFAULT_DATA_DIR (the default data directory, which a chosen run does not create) and
// FSAPP_CACHE_DIR, for fsapp's Python side.
static bool resolve_directories(int argc, char *argv[])
{
    fsuae_directories_input_t input;
    fsuae_directories_input_init(&input);
    input.exe_dir = SDL_GetBasePath();
    input.base_dir_option = find_base_dir_option(argc, argv);
    input.env_base_dir = SDL_getenv("FS_UAE_BASE_DIR");
    input.get_user_locations = get_user_locations;

    if (!fsuae_directories_resolve(&input, &g_directories)) {
        const fsuae_directories_error_t *error = &g_directories.error;
        if (error->code == FSUAE_DIRECTORIES_ERROR_INVALID_PATHS_INI ||
            error->code == FSUAE_DIRECTORIES_ERROR_READ_PATHS_INI) {
            show_directories_error("Paths.ini is not valid.", error, "Correct it, or delete it.");
        } else {
            show_directories_error("its folders could not be found.", error, "");
        }
        return false;
    }
    clean_directories(&g_directories);
    log_directories(&g_directories);
    g_directories_resolved = true;
    g_base_dir_source = get_base_dir_source(&input);

    g_default_data_dir = get_default_data_dir();
    g_cache_dir = SDL_strdup(g_directories.known_dirs[FSUAE_DIRECTORIES_CACHE_DIR]);
    SDL_setenv_unsafe("FSAPP_DEFAULT_DATA_DIR", g_default_data_dir, 1);
    SDL_setenv_unsafe("FSAPP_CACHE_DIR", g_cache_dir, 1);
    return true;
}

// Shows that a directory could not be created, naming it and what chose the data directory.
static void show_create_error(const fsuae_directories_error_t *error)
{
    char *hint = NULL;
    if (g_directories.lookup == FSUAE_DIRECTORIES_LOOKUP_CHOSEN) {
        SDL_asprintf(&hint, "The data folder %s was chosen for this run.", g_directories.base_dir);
    } else if (g_directories.paths_ini_status == FSUAE_DIRECTORIES_PATHS_INI_READ) {
        SDL_asprintf(&hint, "The folders are set in %s.", g_directories.paths_ini);
    } else if (g_directories.lookup == FSUAE_DIRECTORIES_LOOKUP_PORTABLE) {
        SDL_asprintf(&hint, "The data folder is the portable folder %s.", g_directories.base_dir);
    } else {
        SDL_asprintf(&hint, "The data folder is the default data folder %s.",
                     g_directories.base_dir);
    }
    show_directories_error("a folder could not be created.", error, hint ? hint : "");
    SDL_free(hint);
}

// Creates the logs directory, or with startup the startup directories, showing an error.
static bool create_dirs(bool startup)
{
    fsuae_directories_error_t error;
    bool ok =
        startup ? fsuae_directories_create_startup_dirs(&g_directories, &error)
                : fsuae_directories_create_dir(&g_directories, FSUAE_DIRECTORIES_LOGS_DIR, &error);
    if (!ok) {
        show_create_error(&error);
    }
    return ok;
}

// -------------------------------------------------------------------------------------------------

#ifdef _WIN32
// Python loads extension modules (.pyd) with LoadLibraryEx, which since Python 3.8 does not search
// PATH for their dependencies, only the executable's folder, the module's own folder, the system
// folders and folders added with AddDllDirectory. The executable in a native MSYS2 build directory
// (run from the MINGW64 shell) is not next to the DLLs (they are in the MinGW bin folder, found
// through PATH when the program starts), so a module whose DLL nothing else has loaded yet
// (_ctypes, which needs libffi-8.dll) fails to load. Adding the folder Python's own DLL was loaded
// from fixes that. In a dist and in a development build's Libs/<triplet>/, that is the
// executable's folder already.
// REVIEW: With the dist layout, the build directory's own fs-uae.exe no longer starts (its root
// would be two levels above it, see fs/uae/path.cpp): Windows development builds run from
// Libs/<triplet>/ (build/windows/dev_layout.py). Kept for a Python DLL that is not next to the
// executable; remove it if nothing needs that any more.
static void add_python_dll_directory(void)
{
    // By name: the address of a Python function would be that of its import stub in the
    // executable. libpython3.X.dll is MinGW's name, python3X.dll MSVC's.
    wchar_t name[32];
    swprintf(name, 32, L"libpython%d.%d.dll", PY_MAJOR_VERSION, PY_MINOR_VERSION);
    HMODULE module = GetModuleHandleW(name);
    if (module == NULL) {
        swprintf(name, 32, L"python%d%d.dll", PY_MAJOR_VERSION, PY_MINOR_VERSION);
        module = GetModuleHandleW(name);
    }
    if (module == NULL) {
        SDL_Log("Could not find the Python DLL (error %lu)", GetLastError());
        return;
    }
    wchar_t path[MAX_PATH];
    DWORD length = GetModuleFileNameW(module, path, MAX_PATH);
    if (length == 0 || length == MAX_PATH) {
        SDL_Log("Could not get the path of the Python DLL (error %lu)", GetLastError());
        return;
    }
    wchar_t *separator = wcsrchr(path, L'\\');
    if (separator == NULL) {
        return;
    }
    *separator = L'\0';
    char *utf8 = g_utf16_to_utf8((const gunichar2 *)path, -1, NULL, NULL, NULL);
    if (AddDllDirectory(path) == NULL) {
        SDL_Log("Could not add %s to the DLL search (error %lu)", utf8 ? utf8 : "?",
                GetLastError());
    } else {
        SDL_Log("Added the Python DLL's folder to the DLL search: %s", utf8 ? utf8 : "?");
    }
    g_free(utf8);
}
#endif

static bool init_python(int argc, char *argv[])
{
    SDL_Log("Initialize Python");

    for (int i = 0; i < argc; i++) {
        SDL_LogDebug(SDL_LOG_CATEGORY_APPLICATION, "ARG: %d %s\n", i, argv[i]);
    }

    fsemu_python_init();
#ifdef _WIN32
    add_python_dll_directory();
#endif
    PyImport_AppendInittab("lzhlib", &PyInit_lzhlib);
    fsuae_pythonplugins_init();

    PyStatus status;

    PyConfig config;
    PyConfig_InitPythonConfig(&config);
    config.isolated = 1;
    // PyConfig_SetString(&config, &config.home, value);

    // FIXME: Initialize elsewhere? (we're in init python now)
    // FIXME: Why does not SDL_setenv_unsafe work here...? g_setenv does work...
    g_setenv("FSAPP_RESOURCES_DIR", fsuae_path_get_resources_dir(), true);

    // The Python home, when the layout has the standard library (see fsuae_path_get_python_home).
    const char *python_home = fsuae_path_get_python_home();
    if (python_home != NULL) {
        SDL_Log("Setting Python Home to %s\n", python_home);
        PyConfig_SetBytesString(&config, &config.home, python_home);
    }

    // Optional but recommended, according to Python docs
    // status = PyConfig_SetBytesString(&config, &config.program_name,
    // argv[0]); if (PyStatus_Exception(status)) {
    //     PyConfig_Clear(&config);
    //     Py_ExitStatusException(status);
    //     return false;
    // }

    // char *argv2[] = {"example.py", "arg1", "arg2"};
    // status = PyConfig_SetBytesArgv(&config, 3, argv2);

    // printf("--- a ---\n");

    // FS-UAE's own arguments, program name first, as sys.argv: Python must not parse them as the
    // interpreter's (it stops at an option it does not know, such as --base-dir).
    config.parse_argv = 0;
    status = PyConfig_SetBytesArgv(&config, argc, argv);
    if (PyStatus_Exception(status)) {
        PyConfig_Clear(&config);
        Py_ExitStatusException(status);
        // goto exception;
        return false;
    }

    // printf("--- b ---\n");

    status = Py_InitializeFromConfig(&config);
    if (PyStatus_Exception(status)) {
        PyConfig_Clear(&config);
        Py_ExitStatusException(status);
        return false;
    }
    PyConfig_Clear(&config);

    // printf("--- c ---\n");

    PyObject *sys_path = PySys_GetObject("path");
    PyObject *str_object;

    // The third-party packages (in a dist), after FS-UAE's own code (inserted before them below).
    const char *python_packages_dir = fsuae_path_get_python_packages_dir();
    SDL_Log("Adding directory to python sys.path: %s", python_packages_dir);
    str_object = PyUnicode_FromString(python_packages_dir);
    PyList_Insert(sys_path, 0, str_object);

    const char *python_zip = fsuae_path_get_python_zip();
    SDL_Log("Adding zip file to python sys.path: %s", python_zip);
    // FIXME: This only works when the (glib) locale is UTF-8!?!
    str_object = PyUnicode_FromString(python_zip);
    PyList_Insert(sys_path, 0, str_object);

    // const char *fs_uae_dat = fsuae_path_get_fs_uae_dat();
    // SDL_Log("Adding dat file to python sys.path: %s", fs_uae_dat);
    // // FIXME: This only works when the (glib) locale is UTF-8!?!
    // str_object = PyUnicode_FromString(python_zip);
    // PyList_Insert(sys_path, 0, str_object);

    // In a dist, the Python code folder only has FS-UAE.zip (added above), so adding the folder
    // itself does no harm; in a development build, it is the source tree's od-fs/Python.
    const char *python_dir = fsuae_path_get_python_dir();
    SDL_Log("Adding directory to python sys.path: %s", python_dir);
    // FIXME: This only works when the (glib) locale is UTF-8!?!
    // FIXME: Possibly just require UTF-8 as a locale on startup, and fail if not? Probably
    // not the only UTF-8 assumption around
    str_object = PyUnicode_FromString(python_dir);
    PyList_Insert(sys_path, 0, str_object);

    // Python's print, logging and tracebacks go to the log from here on (fsapp needs the path
    // above to import its Python side).
    fsapp_main_install_python_log();

    PyRun_SimpleString("print('Hello from Python')\n");
    PyRun_SimpleString("import sys; print('sys.path =', end=''); print(sys.path)\n");
    PyRun_SimpleString("import time; print('Today is', time.ctime(time.time()))\n");

    // PyEval_InitThreads();

    // // Must register custom events before starting Python thread
    // fsapp.SDL_EVENT_FSAPP_WINDOW = SDL_RegisterEvents(1);

    // // Release the GIL and allow the Python thread to use the Python API
    // fsapp.pythread_state = PyEval_SaveThread();
    // // FIXME: Maybe use thread names (such as this also for emulation thread,
    // // etc)
    // fsapp.python_thread = SDL_CreateThread(python_thread_function, "python", (void*)NULL);

    return true;
}

// -------------------------------------------------------------------------------------------------

// Opens the log file, by default FS-UAE-5.log.txt in the logs directory, created by create_dirs
// (FS_LOG_FILE puts it elsewhere, fs/log.h). It gets every line logged since the start, the build
// header first.
static void open_log_file(void)
{
    char *path =
        FS_JoinPath(g_directories.known_dirs[FSUAE_DIRECTORIES_LOGS_DIR], "FS-UAE-5.log.txt");
    FS_OpenLogFile(path);
    SDL_free(path);
}

// Checks that the Python code folder and the resources folder of the layout are there. If one is
// missing, logs an error naming the folder and the layout, shows it in a message box if it can, and
// returns false, so that FS-UAE stops at startup instead of failing later on a Python import.
static bool check_layout(void)
{
    const char *what = NULL;
    const char *missing = NULL;
    if (!FS_IsDirectory(fsuae_path_get_python_dir())) {
        what = "Python code";
        missing = fsuae_path_get_python_dir();
    } else if (!FS_IsDirectory(fsuae_path_get_resources_dir())) {
        what = "resources";
        missing = fsuae_path_get_resources_dir();
    } else {
        return true;
    }
    char *message = g_strdup_printf("FS-UAE cannot start: the %s folder is missing.\n\n"
                                    "Expected: %s\n\n"
                                    "FS-UAE was built for %s.",
                                    what, missing, fsuae_path_get_layout_name());
    SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "%s", message);
    // Fails (and returns at once) when there is no display.
    SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "FS-UAE", message, NULL);
    g_free(message);
    return false;
}

// Set when fsemu has been initialized; the UAE glue checks it (declared in sysdeps.h).
int fsemu = 0;

static void init_fsemu(void)
{
    fsemu = 1;

    // The input modules, which also add their Python module definitions (before init_python).
    fsemu_input_init_module();
    fsemu_inputdevice_init_module();
    fsemu_inputport_init_module();

    fsapp_time_init();

    // Needed by fsemu_frame (maybe fsemu_frame should call it...)
    fsemu_option_init();

    fsemu_application_init();
    fsemu_application_set_name("FS-UAE");
    // Taken screenshots go to Screenshots in the data directory unless screenshots_output_dir (or
    // FSEMU_SCREENSHOTS_DIR) says otherwise; fsemu creates it when the first one is saved.
    fsemu_screenshot_set_default_dir(fsuae_init_get_known_dir(FSUAE_DIRECTORIES_SCREENSHOTS_DIR));

    fsemu_audio_init();

    fsemu_frame_init();
    fsemu_input_init();

    // The emulation surface, and fsemu's hooks and pacer for fsapp's main loop.
    fsemu_mainloop_init();

    // fsemu's automation commands (pause, run, wait.frame, ...), with the channel on.
    fsemu_automation_init();
}

// Sets the error code, when the caller asked for one, and returns false.
static bool fail_init(int *error, int code)
{
    if (error != NULL) {
        *error = code;
    }
    return false;
}

bool fsuae_init(int argc, char *argv[], int *error)
{
    if (error != NULL) {
        *error = 0;
    }
    if (!SDL_Init(SDL_INIT_VIDEO)) {
        SDL_Log("Couldn't initialize SDL: %s", SDL_GetError());
        return fail_init(error, 1);
    }

    // The directories, before the log file (in the cache directory) and Python. The log keeps
    // the lines logged until it opens.
    if (!resolve_directories(argc, argv) || !create_dirs(false)) {
        return fail_init(error, 1);
    }
    open_log_file();
    if (!create_dirs(true)) {
        return fail_init(error, 1);
    }
    // The crash reporter's signal handlers come after the log's (FS_InitLog) and before the JIT's
    // (installed when the emulation starts), so that a crash reaches all three in the right order.
    fsuae_crashreporter_init(g_cache_dir, g_directories.settings_file);

    // Where FS-UAE's own files are (the layout it was built for), and stop now if they are not
    // there.

    fsuae_path_init();
    if (!check_layout()) {
        return fail_init(error, 1);
    }

    // Modules must be initialized before init_python creates the Python interpreter, because
    // Python module definitions must be registered first.

    fsuae_main_init();
    fsuae_plugins_init();

    // FIXME: Can also set data dir directly now?
    // fslib_data_init_directory() ?

    // FIXME: This is only partially used...
    // fslib_data_init_prefix("../../Data");
    // fslib_data_init_dev_prefix("System/FS-UAE/Data");
    // fslib_data_init_dev_test("od-fs/fs/uae/fsuae-main.c");
    // fslib_data_init();

    // exit(1);

    // Initialize fsemu/fsapp - and implicitly, Python!

    if (!fsapp_main_init(argc, argv, error)) {
        return false;
    }

    init_fsemu();

    if (!init_python(argc, argv)) {
        SDL_LogError(SDL_LOG_CATEGORY_ERROR, "Could not init Python\n");
        return fail_init(error, 3);
    }

    return true;
}

const char *fsuae_init_get_default_data_dir(void)
{
    return g_default_data_dir;
}

const char *fsuae_init_get_base_dir_source(void)
{
    return g_base_dir_source;
}

const fsuae_directories_result_t *fsuae_init_get_directories(void)
{
    return g_directories_resolved ? &g_directories : NULL;
}

const char *fsuae_init_get_known_dir(fsuae_directories_known_dir_t dir)
{
    if (!g_directories_resolved || (int)dir < 0 || dir >= FSUAE_DIRECTORIES_KNOWN_DIR_COUNT) {
        return NULL;
    }
    return g_directories.known_dirs[dir];
}
