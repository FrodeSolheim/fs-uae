#include "fs/uae/messages.h"

#include <SDL3/SDL.h>
#include <glib.h>
#include <glib/gstdio.h>
#include <stdio.h>
#include <stdlib.h>

#include <string>

#define DUMMY_KEEP_INCLUDE_ORDER
#include "sysconfig.h"
#include "sysdeps.h"
#undef DUMMY_KEEP_INCLUDE_ORDER

#include "disk.h"
#include "libuae.h" // libamiga
#include "memory.h"
#include "options.h"
#include "uae.h"
#include "uae/fs.h"
#include "uae/uae.h" // libamiga

#include "fs/emu/emulatorplugin.h"
#include "fs/emu/frame.h"
#include "fs/emu/quit.h"
#include "fs/uae/floppy.h"
#include "fs/uae/pythonplugins.h"
#include "fs/uae/report.h"

// Write-protects drive n's disk, or makes it writable, and reinserts it ("similar" to
// floppysetwriteprotect in win32gui.cpp); an empty drive keeps the protection for the disk inserted
// next. Returns false, changing nothing, when the disk's protection cannot be changed.
static bool floppysetwriteprotect(int n, bool writeprotected)
{
    const char *path = changed_prefs.floppyslots[n].df;
    if (path[0] != '\0') {
        if (!disk_setwriteprotect(&changed_prefs, n, path, writeprotected)) {
            return false;
        }
        DISK_reinsert(n);
    }
    currprefs.floppyslots[n].forcedwriteprotect = writeprotected;
    changed_prefs.floppyslots[n].forcedwriteprotect = writeprotected;
    return true;
}

static fsapp_channel_t *g_channel;

// fsuae_messages_session_t: written on the emulation thread, read on any thread.
static SDL_AtomicInt g_session;
// fsemu has been told that the session has ended (fsuae_messages_on_session_ended), until the next
// session starts. Emulation thread only.
static bool g_session_ended;

// Where a message is handled: before the first session (the early messages), at a frame boundary,
// or between sessions (uae_fs_wait_between_sessions).
typedef enum {
    FSUAE_MESSAGES_BEFORE_FIRST_SESSION,
    FSUAE_MESSAGES_AT_FRAME_BOUNDARY,
    FSUAE_MESSAGES_BETWEEN_SESSIONS,
} fsuae_messages_handled_at_t;

// How long the wait between sessions sleeps at most before it looks for a quit request again, in
// case nothing wakes it.
#define FSUAE_MESSAGES_WAIT_NS SDL_MS_TO_NS(100)

void fsuae_messages_set_channel(fsapp_channel_t *channel)
{
    g_channel = channel;
}

fsuae_messages_session_t fsuae_messages_get_session(void)
{
    return (fsuae_messages_session_t)SDL_GetAtomicInt(&g_session);
}

void fsuae_messages_wake(void)
{
    if (g_channel != NULL) {
        fsapp_channel_wake(g_channel);
    }
}

// Parses the "<launch>\n<request>\n" that a command which can be a request starts with; returns
// the rest of the data, or NULL when it does not start so.
static const char *fsuae_messages_parse_request(const char *data, int *launch, int *request)
{
    char *end = NULL;
    long number = SDL_strtol(data, &end, 10);
    if (end == data || *end != '\n' || number < 0 || number > SDL_MAX_SINT32) {
        return NULL;
    }
    *launch = (int)number;
    const char *rest = end + 1;
    number = SDL_strtol(rest, &end, 10);
    if (end == rest || *end != '\n' || number < 0 || number > SDL_MAX_SINT32) {
        return NULL;
    }
    *request = (int)number;
    return end + 1;
}

// Whether a request (request > 0) of a launch that is not the current one is to be dropped
// (logged).
static bool fsuae_messages_should_drop_request(int launch, int request)
{
    if (request == 0 || launch == uae_fs_current_launch()) {
        return false;
    }
    SDL_Log("Request %d of launch %d dropped: the current launch is %d", request, launch,
            uae_fs_current_launch());
    return true;
}

// Fills in the values of the outcomes that are the keys' values in changed_prefs (what the session
// has, or will have once the core takes it), as the report writes them, with one format of the
// preferences for all of a frame boundary's commands.
static void fsuae_messages_fill_outcome_values(void)
{
    if (!fsuae_report_has_values_to_fill()) {
        return;
    }
    size_t length = 0;
    char *text = (char *)cfgfile_save_report(&changed_prefs, &length);
    fsuae_report_fill_values(text ? text : "");
    xfree(text);
}

// Sets an option in changed_prefs, which the core takes into currprefs later in the frame (or at a
// reset, for some options). A request gets an outcome: processed when the option was parsed (the
// parser recognised its name), rejected otherwise; its value is the key's in changed_prefs after
// the frame boundary's commands.
static void fsuae_messages_set_option(const char *data)
{
    int launch = 0;
    int request = 0;
    const char *option = fsuae_messages_parse_request(data, &launch, &request);
    const char *equals = option ? SDL_strchr(option, '=') : NULL;
    if (equals == NULL || equals == option) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "An option command that is not <launch>\\n<request>\\n<name>=<value>, ignored");
        return;
    }
    std::string name(option, equals);
    const char *value = equals + 1;
    if (fsuae_messages_should_drop_request(launch, request)) {
        return;
    }
    // The parser may change the value's text.
    char *parsed_value = SDL_strdup(value);
    bool parsed = cfgfile_parse_option(&changed_prefs, name.c_str(), parsed_value, 0) == 1;
    SDL_free(parsed_value);
    config_changed = 1;
    if (request == 0) {
        SDL_Log("Set option %s = \"%s\"%s", name.c_str(), value, parsed ? "" : " FAILED");
        if (!parsed) {
            gui_message("Option failed: %s = %s", name.c_str(), value);
        }
        return;
    }
    SDL_Log("Set option %s = \"%s\"%s (launch %d, request %d)", name.c_str(), value,
            parsed ? "" : " FAILED", launch, request);
    if (parsed) {
        fsuae_report_add_outcome(launch, request, name.c_str(), FSUAE_REPORT_OUTCOME_PROCESSED,
                                 NULL);
        return;
    }
    fsuae_report_add_rejection(launch, request, name.c_str(), NULL,
                               "The session cannot set %s to \"%s\"", name.c_str(), value);
}

// Handles a floppy command: <launch>\n<request>\n<drive>\n<path>.
static void fsuae_messages_floppy(const char *data)
{
    int launch = 0;
    int request = 0;
    const char *rest = fsuae_messages_parse_request(data, &launch, &request);
    char *end = NULL;
    long drive = rest ? SDL_strtol(rest, &end, 10) : -1;
    if (rest == NULL || end == rest || *end != '\n') {
        SDL_LogWarn(
            SDL_LOG_CATEGORY_APPLICATION,
            "A floppy command that is not <launch>\\n<request>\\n<drive>\\n<path>, ignored");
        return;
    }
    if (fsuae_messages_should_drop_request(launch, request)) {
        return;
    }
    fsuae_floppy_handle_command(launch, request, (int)drive, end + 1);
}

// Handles a write protection command: <launch>\n<request>\n<drive>\n<1|0>.
static void fsuae_messages_write_protect(const char *data)
{
    int launch = 0;
    int request = 0;
    const char *rest = fsuae_messages_parse_request(data, &launch, &request);
    char *end = NULL;
    long drive = rest ? SDL_strtol(rest, &end, 10) : -1;
    if (rest == NULL || end == rest || *end != '\n' || drive < 0 || drive > 3 ||
        (SDL_strcmp(end + 1, "0") != 0 && SDL_strcmp(end + 1, "1") != 0)) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "A write protection command that is not "
                    "<launch>\\n<request>\\n<drive>\\n<1|0>, ignored");
        return;
    }
    if (fsuae_messages_should_drop_request(launch, request)) {
        return;
    }
    bool protect = end[1] == '1';
    bool done = floppysetwriteprotect((int)drive, protect);
    SDL_Log("Write protection: DF%ld %s%s (launch %d, request %d)", drive,
            protect ? "write-protected" : "writable", done ? "" : " FAILED", launch, request);
    if (request == 0) {
        return;
    }
    char key[16];
    SDL_snprintf(key, sizeof(key), "floppy%ldwp", drive);
    const char *now = changed_prefs.floppyslots[drive].forcedwriteprotect ? "true" : "false";
    if (done) {
        fsuae_report_add_outcome(launch, request, key, FSUAE_REPORT_OUTCOME_PROCESSED, now);
        return;
    }
    fsuae_report_add_rejection(launch, request, key, now,
                               "The write protection of DF%ld's disk cannot be changed", drive);
}

// Handles the stop command at the frame boundary: <launch>.
static void fsuae_messages_stop(const char *data)
{
    char *end = NULL;
    long launch = SDL_strtol(data, &end, 10);
    if (end == data || *end != '\0' || launch <= 0 || launch > SDL_MAX_SINT32) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "A stop command without a launch number, ignored");
        return;
    }
    if (fsuae_messages_get_session() == FSUAE_MESSAGES_SESSION_STOPPING) {
        SDL_Log("Stop of launch %ld ignored: the session is stopping", launch);
        return;
    }
    if (launch != uae_fs_current_launch()) {
        // Python stops only the launch it started, and the start and stop messages come in order
        // on this channel, so this is not expected: Python only learns of it when the stop times
        // out.
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "Stop of launch %ld ignored: the session is launch %d's", launch,
                    uae_fs_current_launch());
        return;
    }
    SDL_SetAtomicInt(&g_session, FSUAE_MESSAGES_SESSION_STOPPING);
    SDL_Log("Stopping launch %ld's session (stop command)", launch);
    uae_fs_stop_session();
}

// FSUAE_TEST_STOP_DELAY=<ms> (for od-fs/tests/lifecycle): holds the stopped event back that long
// after the session's shutdown, with the session stopping, so that a test can see it stopping (or
// a stop that does not end). A quit request ends the delay.
static void fsuae_messages_test_stop_delay(void)
{
    const char *value = SDL_getenv("FSUAE_TEST_STOP_DELAY");
    int delay_ms = value != NULL ? SDL_atoi(value) : 0;
    if (delay_ms <= 0) {
        return;
    }
    SDL_Log("Test stop delay: %d ms (FSUAE_TEST_STOP_DELAY)", delay_ms);
    int64_t end_ns = (int64_t)SDL_GetTicksNS() + (int64_t)SDL_MS_TO_NS(delay_ms);
    while ((int64_t)SDL_GetTicksNS() < end_ns && !fsemu_quit_check()) {
        SDL_Delay(10);
    }
}

// The next line of text (up to a line break, which is skipped), or false if there is none.
static bool fsuae_messages_next_line(const char **text, std::string *line)
{
    const char *end = SDL_strchr(*text, '\n');
    if (end == NULL) {
        return false;
    }
    line->assign(*text, end);
    *text = end + 1;
    return true;
}

// Runs an emulator plugin as the launch's session (FSUAE_MESSAGES_START_PLUGIN), when there is no
// session of the core, and sends the session's stopped event when it has shut down.
static void fsuae_messages_start_plugin(const char *data, fsuae_messages_handled_at_t at)
{
    char *end = NULL;
    long launch = SDL_strtol(data, &end, 10);
    if (end == data || *end != '\n' || launch <= 0 || launch > SDL_MAX_SINT32) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "A plugin start without a launch number, ignored");
        return;
    }
    if (at == FSUAE_MESSAGES_AT_FRAME_BOUNDARY) {
        // Python starts a launch only when there is no session, so this is not expected.
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "Plugin start of launch %ld ignored: a session runs", launch);
        return;
    }
    const char *rest = end + 1;
    std::string name, module_path, roms_dir;
    if (!fsuae_messages_next_line(&rest, &name) || !fsuae_messages_next_line(&rest, &module_path) ||
        !fsuae_messages_next_line(&rest, &roms_dir)) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "A plugin start without a plugin, a module and a ROMs folder");
        return;
    }
    const char *file = rest;
    const fsemu_emulatorplugin_t *plugin = fsemu_emulatorplugin_find(name.c_str());
    SDL_Log("Launch %ld: the %s plugin runs %s", launch, name.c_str(), file);
    SDL_SetAtomicInt(&g_session, FSUAE_MESSAGES_SESSION_ACTIVE);
    g_session_ended = false;
    if (plugin == NULL) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "No emulator plugin named %s", name.c_str());
    } else if (!fsemu_emulatorplugin_run(plugin, module_path.c_str(),
                                         roms_dir.empty() ? NULL : roms_dir.c_str(), file,
                                         (int)launch)) {
        fsuae_report_add_failed((int)launch, fsemu_emulatorplugin_get_error());
    }
    // As when the core's session has stopped (uae_fs_wait_between_sessions), also when the plugin
    // could not be started: Python's launch ends with the stopped event.
    fflush(NULL);
    fsuae_messages_on_session_ended();
    SDL_SetAtomicInt(&g_session, FSUAE_MESSAGES_SESSION_STOPPED);
    if (!fsemu_quit_check()) {
        fsuae_report_add_stopped((int)launch);
        fsuae_report_send_events();
    }
}

// Handles a command. A start message is handled only when there is no session (early or between
// sessions); at the frame boundary, it is ignored. Not early, a start message with a newer one
// behind it in the queue is skipped: only the newest would run, and Python's current launch is
// already the newer. Between sessions, only the messages that need no session are handled.
static void fsuae_messages_handle_message(int type, const char *data,
                                          fsuae_messages_handled_at_t at)
{
    if (at == FSUAE_MESSAGES_BETWEEN_SESSIONS && type != FSUAE_MESSAGES_RESTART_WITH_CONFIG &&
        type != FSUAE_MESSAGES_START_PLUGIN && type != FSUAE_MESSAGES_ADD_ROM) {
        SDL_Log("Message type %d dropped: no session runs", type);
        return;
    }
    if (type == FSUAE_MESSAGES_STOP) {
        fsuae_messages_stop(data);
        return;
    }
    if (type == FSUAE_MESSAGES_START_PLUGIN) {
        fsuae_messages_start_plugin(data, at);
        return;
    }
    if (type == FSUAE_MESSAGES_SET_OPTION) {
        fsuae_messages_set_option(data);
        return;
    } else if (type == FSUAE_MESSAGES_FLOPPY) {
        fsuae_messages_floppy(data);
        return;
    } else if (type == FSUAE_MESSAGES_WRITE_PROTECT) {
        fsuae_messages_write_protect(data);
        return;
    } else if (type == FSUAE_MESSAGES_RESET) {
        SDL_Log("Hard reset (command)");
        uae_reset(1, 1);
        copy_prefs(&changed_prefs, &currprefs);
        memory_hardreset(2);

        return;
    } else if (type == FSUAE_MESSAGES_RESTART_WITH_CONFIG) {
        char *end = NULL;
        long launch = SDL_strtol(data, &end, 10);
        if (end == data || *end != '\n' || launch <= 0 || launch > SDL_MAX_SINT32) {
            SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                        "A restart message without a launch number, ignored");
            return;
        }
        if (at == FSUAE_MESSAGES_AT_FRAME_BOUNDARY) {
            bool stopping = fsuae_messages_get_session() == FSUAE_MESSAGES_SESSION_STOPPING;
            SDL_Log("Start of launch %ld ignored: %s", launch,
                    stopping ? "the session is stopping" : "a session runs");
            return;
        }
        if (at != FSUAE_MESSAGES_BEFORE_FIRST_SESSION &&
            fsapp_channel_has_message_of_type(g_channel, FSUAE_MESSAGES_RESTART_WITH_CONFIG)) {
            SDL_Log("Restart with launch %ld's configuration skipped: a newer one is queued",
                    launch);
            return;
        }
        const char *base_start = end + 1;
        const char *base_end = SDL_strchr(base_start, '\n');
        if (base_end == NULL) {
            SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                        "A restart message without a configuration's base directory line, ignored");
            return;
        }
        std::string base(base_start, base_end);
        const char *config = base_end + 1;
        gchar *temp_path;
        gint handle = g_file_open_tmp("fsuae-temp-config-XXXXXX", &temp_path, NULL);
        close(handle);
        g_file_set_contents(temp_path, config, -1, NULL);

        SDL_Log("Restart with launch %ld's configuration", launch);
        SDL_SetAtomicInt(&g_session, FSUAE_MESSAGES_SESSION_ACTIVE);
        g_session_ended = false;
        uae_fs_restart_with_launch(temp_path, (int)launch, base.c_str());

        // FIXME: Can't remove config just yet
        SDL_Log("FIXME: Not removing temp file %s", temp_path);
        // g_remove(temp_path);
        g_free(temp_path);
        return;
    } else if (type == FSUAE_MESSAGES_ADD_ROM) {
        // 8 + 1 + 40 + 1 = 49
        if (strlen(data) <= 42) {
            // No path
        } else {
            gchar *temp = g_strdup(data);
            temp[8] = '\0';
            temp[49] = '\0';
            // &temp(0) - crc32
            // &temp(9) - sha1
            // &temp(42) - sha1
            const char *path = &temp[50];

            uint32_t crc32 = strtoul(temp, NULL, 16);
            libuae_add_rom_file(path, crc32);

            // gchar *cache_path = g_strdup_printf("%s.cache", path);
            //  printf("amiga_add_rom_file %s\n", path);
            //  amiga_add_rom_file(path, cache_path);
            // g_free(cache_path);
            g_free(temp);
        }
        return;
    } else {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "Unhandled message type %d", type);
    }
}

bool fsuae_messages_process_early(void)
{
    SDL_assert(g_channel != NULL);

    int type;
    const char *data;
    while (!fsemu_quit_check()) {
        if (!fsapp_channel_get_next_message(g_channel, &type, &data)) {
            fsapp_channel_wait(g_channel, FSUAE_MESSAGES_WAIT_NS);
            continue;
        }
        SDL_LogDebug(SDL_LOG_CATEGORY_APPLICATION, "[CHANNEL] Received message type %d", type);
        if (type == FSUAE_MESSAGES_EARLY_STOP) {
            return true;
        }
        fsuae_messages_handle_message(type, data, FSUAE_MESSAGES_BEFORE_FIRST_SESSION);
    }
    SDL_Log("Quit requested before the first session");
    return false;
}

void fsuae_messages_process(void)
{
    SDL_assert(g_channel != NULL);

    int type;
    const char *data;
    for (int handled = 0; handled < FSUAE_MESSAGES_MAX_PER_FRAME; handled++) {
        if (!fsapp_channel_get_next_message(g_channel, &type, &data)) {
            break;
        }
        SDL_LogDebug(SDL_LOG_CATEGORY_APPLICATION, "[CHANNEL] Received message type %d", type);
        fsuae_messages_handle_message(type, data, FSUAE_MESSAGES_AT_FRAME_BOUNDARY);
    }
    fsuae_messages_fill_outcome_values();
}

void fsuae_messages_on_session_ended(void)
{
    if (!g_session_ended) {
        g_session_ended = true;
        fsemu_frame_on_session_ended();
        fsuae_pythonplugins_on_session_ended();
    }
}

void uae_fs_wait_between_sessions(int launch)
{
    SDL_assert(g_channel != NULL);

    // As after the core's last session (amiga_main).
    fflush(NULL);
    // The main loop's no-session mode: the session's picture is dropped and fsemu's pacer cleared,
    // until the next session's first frame.
    fsuae_messages_on_session_ended();
    fsuae_messages_test_stop_delay();
    SDL_SetAtomicInt(&g_session, FSUAE_MESSAGES_SESSION_STOPPED);
    fsuae_report_add_stopped(launch);
    fsuae_report_send_events();

    SDL_Log("Waiting for the next start");
    int type;
    const char *data;
    while (!fsemu_quit_check()) {
        if (!fsapp_channel_get_next_message(g_channel, &type, &data)) {
            fsapp_channel_wait(g_channel, FSUAE_MESSAGES_WAIT_NS);
            continue;
        }
        SDL_LogDebug(SDL_LOG_CATEGORY_APPLICATION, "[CHANNEL] Received message type %d", type);
        fsuae_messages_handle_message(type, data, FSUAE_MESSAGES_BETWEEN_SESSIONS);
        if (fsuae_messages_get_session() == FSUAE_MESSAGES_SESSION_ACTIVE) {
            return;
        }
    }
    SDL_Log("Quit requested between sessions");
}
