/*
 * The global settings, read in C before Python has started: one key of the [settings] section of
 * the settings file (Settings.ini). Python owns the file and writes it
 * (od-fs/Python/fsuae/services/settingsservice.py); this reads it as Python reads it, for the few
 * settings that matter before Python starts.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSUAE_SETTINGS_H
#define FSUAE_SETTINGS_H

#ifdef __cplusplus
extern "C" {
#endif

// Reads a key of the [settings] section of the settings file at path: its value without
// surrounding white space, which the caller frees with SDL_free, or NULL when the file or the key
// is missing, its value is empty, or the file cannot be read. Keys are case-sensitive, as Python
// keeps them. The first of a key that is there twice counts (Python then reads no settings).
char *fsuae_settings_read(const char *path, const char *key);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSUAE_SETTINGS_H */
