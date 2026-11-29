#include "fsuae-messages.h"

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

#include "fsuae-floppy.h"
#include "fsuae-report.h"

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

void fsuae_messages_set_channel(fsapp_channel_t *channel)
{
    g_channel = channel;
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

// Handles a command. At the frame boundary (not early), a restart with a newer one behind it in the
// queue is skipped: only the newest would run, and Python's current launch is already the newer.
static void fsuae_messages_handle_message(int type, const char *data, bool early)
{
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
        if (!early &&
            fsapp_channel_has_message_of_type(g_channel, FSUAE_MESSAGES_RESTART_WITH_CONFIG)) {
            SDL_Log("Restart with launch %ld's configuration skipped: a newer one is queued",
                    launch);
            return;
        }
        const char *base_start = end + 1;
        const char *base_end = SDL_strchr(base_start, '\n');
        if (base_end == NULL) {
            SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                        "A restart message without a base directory line, ignored");
            return;
        }
        std::string base(base_start, base_end);
        const char *config = base_end + 1;
        gchar *temp_path;
        gint handle = g_file_open_tmp("fsuae-temp-config-XXXXXX", &temp_path, NULL);
        close(handle);
        g_file_set_contents(temp_path, config, -1, NULL);

        SDL_Log("Restart with launch %ld's configuration", launch);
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

void fsuae_messages_process_early(void)
{
    SDL_assert(g_channel != NULL);

    int type;
    const char *data;
    while (fsapp_channel_get_next_message(g_channel, &type, &data)) {
        SDL_LogDebug(SDL_LOG_CATEGORY_APPLICATION, "[CHANNEL] Received message type %d", type);
        if (type == FSUAE_MESSAGES_EARLY_STOP) {
            break;
        }
        fsuae_messages_handle_message(type, data, true);
    }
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
        fsuae_messages_handle_message(type, data, false);
    }
    fsuae_messages_fill_outcome_values();
}
