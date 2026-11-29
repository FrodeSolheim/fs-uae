/*
 * The default screenshots directory: `<name>` in the user's Pictures folder, or
 * `<home>/Pictures/<name>` when the platform gives no Pictures folder or gives the home directory
 * itself (on Linux, user-dirs.dirs without XDG_PICTURES_DIR, or with "$HOME/", which turns the
 * folder off), so that no `~/<name>` is created. FS-UAE 3 and FS-UAE Launcher use the same rule
 * (od-fs/Docs/Development/Data directory and Paths.ini.md).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSEMU_SCREENSHOTDIR_H
#define FSEMU_SCREENSHOTDIR_H

#ifdef __cplusplus
extern "C" {
#endif

/**
 * Get the default screenshots directory for the given Pictures folder and home directory.
 *
 * A Pictures folder that is NULL, empty or relative counts as none. It is the home directory when
 * the two have the same elements: separators repeated or at the end and "." elements do not count,
 * ".." is kept, and on Windows '/' and '\\' are the same and ASCII letters match without case.
 * Nothing is looked up on disk or created.
 *
 * Free the returned string with SDL_free() when it is no longer needed.
 *
 * \param pictures_dir the user's Pictures folder, or NULL.
 * \param home_dir the home directory, or NULL.
 * \param name the folder name in the Pictures folder, such as "FS-UAE".
 * \returns a newly allocated path, or NULL when the home directory is needed and is NULL.
 */
char *fsemu_screenshotdir_get_default_for(const char *pictures_dir, const char *home_dir,
                                          const char *name);

/**
 * Get the default screenshots directory from SDL_GetUserFolder()'s Pictures folder and home
 * directory, as fsemu_screenshotdir_get_default_for() makes it.
 *
 * Free the returned string with SDL_free() when it is no longer needed.
 *
 * \param name the folder name in the Pictures folder, such as "FS-UAE".
 * \returns a newly allocated path, or NULL when there is neither a Pictures folder nor a home
 *          directory.
 */
char *fsemu_screenshotdir_get_default(const char *name);

#ifdef __cplusplus
} /* extern "C" */
#endif

#endif /* FSEMU_SCREENSHOTDIR_H */
