/*
 * The crash reporter (see fs/uae/crashreporter.h): every call to sentry-native.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifdef HAVE_CONFIG_H
#include "config.h"
#endif

#include "fs/uae/crashreporter.h"

#include <SDL3/SDL.h>

#ifdef FSUAE_WITH_SENTRY
#include <sentry.h>

#include <string>

#include "fs/log.h"
#include "fs/path.h"
#include "fs/uae/buildinfo.h"
#include "fs/uae/path.h"
#include "fs/uae/settings.h"
#endif

#if defined(FSUAE_WITH_SENTRY) && defined(FSUAE_SENTRY_DSN)

static bool g_started;

#ifdef _WIN32
#define HELPER_NAME "sentry-crash.exe"
#else
#define HELPER_NAME "sentry-crash"
#endif

// The DSN's host and port (after the "@", before the path), for the log: the DSN is public (it is
// in the executable), but its key does not need to be in logs.
static std::string get_dsn_host(const char *dsn)
{
    std::string host = dsn;
    size_t at = host.find('@');
    if (at != std::string::npos) {
        host.erase(0, at + 1);
    }
    size_t slash = host.find('/');
    if (slash != std::string::npos) {
        host.erase(slash);
    }
    return host;
}

// "dev" for a development version (<version>-dev.<date>T<time>+g<hash>), "release" otherwise.
static const char *get_environment(const char *version)
{
    return SDL_strstr(version, "-dev.") != NULL ? "dev" : "release";
}

// Whether the setting is "never": then no crash is captured, and nothing is kept on disk.
static bool is_never(const char *settings_file)
{
    char *value = fsuae_settings_read(settings_file, FSUAE_CRASHREPORTER_SETTING);
    bool never = value != NULL && SDL_strcasecmp(value, "never") == 0;
    SDL_free(value);
    return never;
}

// Starts the SDK with the helper and the database at these paths, or logs why it is not started.
static void start_sdk(const char *helper_path, const char *database_path)
{
    if (!FS_IsFile(helper_path)) {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION,
                     "Crash reporter: not started: the helper is missing (%s)", helper_path);
        return;
    }

    const char *version = fsuae_buildinfo_get_version();
    std::string release = std::string("fs-uae@") + version;

    sentry_options_t *options = sentry_options_new();
    sentry_options_set_dsn(options, FSUAE_SENTRY_DSN);
    sentry_options_set_release(options, release.c_str());
    sentry_options_set_environment(options, get_environment(version));
    // On Windows, the SDK takes these paths as UTF-8 (it converts them with CP_UTF8), as SDL and
    // fs give them.
    sentry_options_set_database_path(options, database_path);
    sentry_options_set_handler_path(options, helper_path);
    // Every thread's stack, from the helper, and a minidump with the threads' stacks only.
    sentry_options_set_crash_reporting_mode(options,
                                            SENTRY_CRASH_REPORTING_MODE_NATIVE_WITH_MINIDUMP);
    sentry_options_set_minidump_mode(options, SENTRY_MINIDUMP_MODE_STACK_ONLY);
    // A hold: consent is never given, so the SDK sends nothing and keeps every envelope in its
    // cache folder, for Python. Whether to send is the user's decision, in Settings.ini.
    sentry_options_set_require_user_consent(options, 1);
    sentry_options_set_cache_keep(options, SENTRY_CACHE_KEEP_ALWAYS);
    // A session at every start would be usage statistics, not crash reports.
    sentry_options_set_auto_session_tracking(options, 0);
    sentry_options_set_symbolize_stacktraces(options, 1);
    sentry_options_set_attach_screenshot(options, 0);

    int result = sentry_init(options);
    if (result != 0) {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION,
                     "Crash reporter: sentry-native %s could not be started (%d)",
                     sentry_sdk_version(), result);
        return;
    }
    g_started = true;
    // On Windows, the native backend's exception filter does not call the filter before it, and
    // its SIGABRT handler replaces the log's: the log's come first again, write the crash line and
    // pass the crash on to the SDK's.
    FS_ReinstallCrashHandlers();

    // Without a user ID, the SDK puts its per-installation ID in every event.
    sentry_value_t user = sentry_value_new_object();
    sentry_value_set_by_key(user, "id", sentry_value_new_string("anonymous"));
    sentry_set_user(user);
    sentry_set_tag("origin", fsuae_buildinfo_get_origin());

    SDL_Log("Crash reporter: sentry-native %s started (DSN host %s, database %s)",
            sentry_sdk_version(), get_dsn_host(FSUAE_SENTRY_DSN).c_str(), database_path);
}

void fsuae_crashreporter_init(const char *cache_dir, const char *settings_file)
{
    if (is_never(settings_file)) {
        SDL_Log("Crash reporter: not started: %s is never in %s", FSUAE_CRASHREPORTER_SETTING,
                settings_file);
        return;
    }
    char *helper_path = fsuae_path_get_helper_path(HELPER_NAME);
    char *database_path = FS_JoinPath(cache_dir, FSUAE_CRASHREPORTER_DATABASE_NAME);
    if (helper_path == NULL || database_path == NULL) {
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "Crash reporter: not started: %s",
                     SDL_GetError());
    } else {
        start_sdk(helper_path, database_path);
    }
    SDL_free(helper_path);
    SDL_free(database_path);
}

const char *fsuae_crashreporter_get_dsn(void)
{
    return FSUAE_SENTRY_DSN;
}

void fsuae_crashreporter_on_session_started(const char *model, const char *cpu, const char *chipset,
                                            bool jit)
{
    if (!g_started) {
        return;
    }
    sentry_set_tag("model", model);
    sentry_set_tag("cpu", cpu);
    sentry_set_tag("chipset", chipset);
    sentry_set_tag("jit", jit ? "on" : "off");
}

#else

const char *fsuae_crashreporter_get_dsn(void)
{
    return NULL;
}

void fsuae_crashreporter_init(const char *cache_dir, const char *settings_file)
{
#ifdef FSUAE_WITH_SENTRY
    SDL_Log("Crash reporter: not started: this build has no DSN");
#else
    SDL_Log("Crash reporter: not in this build");
#endif
}

void fsuae_crashreporter_on_session_started(const char *model, const char *cpu, const char *chipset,
                                            bool jit)
{
}

#endif
