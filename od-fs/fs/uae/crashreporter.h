/*
 * The crash reporter: sentry-native, in builds configured with --with-sentry and a DSN
 * (FSUAE_WITH_SENTRY and FSUAE_SENTRY_DSN in configure.ac). Every call to the SDK is in
 * fs/uae/crashreporter.cpp, so that changing the SDK or its backend touches that file only.
 *
 * The SDK holds every report on disk: its consent is required and never given, so it sends
 * nothing, and with its native backend the helper executable (sentry-crash, next to the real
 * executable, see fsuae_path_get_helper_path) writes a crash's envelope and stack-only minidump
 * into the SDK's cache folder (<database>/cache), where Python finds them at the next start.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSUAE_CRASHREPORTER_H
#define FSUAE_CRASHREPORTER_H

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

// Starts the SDK, with its database in the cache directory (FSUAE_CRASHREPORTER_DATABASE_NAME
// there), unless the global setting FSUAE_CRASHREPORTER_SETTING in the settings file is "never",
// and logs what it did: started, or why not (not in this build, no DSN, never, no helper). Called
// once, in fsuae_init right after the log file is opened and the directories are created: before
// Python and the emulation thread, so that the JIT's signal handler, installed when the emulation
// starts, comes after the SDK's. The SDK is never closed or started again while the process runs:
// that would put back the signal handlers from before it and drop the JIT's.
void fsuae_crashreporter_init(const char *cache_dir, const char *settings_file);

// The DSN crash reports are sent to in a reporting build (configured with --with-sentry and a DSN),
// or NULL in other builds, which send no crash reports. Python gets it as
// _fsuae_main.CRASH_REPORTS_DSN ("" when NULL).
const char *fsuae_crashreporter_get_dsn(void);

// The global setting that chooses whether crash reports are sent: "ask" (the default), "always" or
// "never", in any case (od-fs/Python/fsuae/crashreportsettings.py).
#define FSUAE_CRASHREPORTER_SETTING "crash_reports"

// The SDK's database folder in the cache directory.
#define FSUAE_CRASHREPORTER_DATABASE_NAME "sentry-native"

// Sets the tags of the emulation session that starts (the emulated model, CPU and chipset, and
// whether the JIT is on), for the reports of crashes from then on. Called when a session starts,
// on the emulation thread; not in the crash path. Does nothing when the SDK was not started.
void fsuae_crashreporter_on_session_started(const char *model, const char *cpu, const char *chipset,
                                            bool jit);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSUAE_CRASHREPORTER_H */
