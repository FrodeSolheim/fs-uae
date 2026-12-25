/*
 * The data directory, Paths.ini and the known directories.
 *
 * Finds the data directory by the lookup order (a chosen data directory, else the default data
 * directory and its Paths.ini, where the portable directory takes the default data directory's
 * place in portable mode), and resolves the known directories, the ROM
 * search list and the settings file in it, as "Data directory and Paths.ini.md" in
 * od-fs/Docs/Development specifies. Plain C with only the C library and the platform's APIs: no
 * SDL, GLib or FS-UAE modules, no logging, and errors are returned as values for FS-UAE to show
 * and log.
 *
 * Directory detection (finding an FS-UAE 3 or FS-UAE Launcher legacy base directory, and
 * publishing what it found in Paths.ini) runs only with the input's detect flag, which FS-UAE
 * never sets: it is kept, and tested, so that it can be turned on later. With the flag, Paths.ini
 * is read as detection writes it (every known directory's key and settings_file, and base_dir
 * required), also in a chosen or portable directory.
 *
 * Two layers: the per-user locations (the home directory, the default data directory, Documents and
 * the base-dir files), read from the real environment, creating nothing; and resolve, which takes
 * them through callbacks, so that tests can supply their own.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSUAE_DIRECTORIES_H
#define FSUAE_DIRECTORIES_H

#include <stdbool.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

/**
 * The size of every path buffer here, in bytes of UTF-8 with the terminating NUL.
 *
 * A path that does not fit is an error, never truncated.
 */
#define FSUAE_DIRECTORIES_PATH_MAX 4096

/** The most base-dir file candidates the per-user locations hold. */
#define FSUAE_DIRECTORIES_MAX_BASE_DIR_FILES 4

/** The most folders the ROM search list has: the ROMs directory and Kickstarts. */
#define FSUAE_DIRECTORIES_MAX_ROM_DIRS 2

/** The size of an error's message buffer. */
#define FSUAE_DIRECTORIES_MESSAGE_MAX 512

/**
 * The known directories.
 *
 * Each one's key (as Paths.ini and the logs name it) is fsuae_directories_get_key() and its folder
 * name, under the data directory, fsuae_directories_get_folder_name().
 */
typedef enum fsuae_directories_known_dir_t {
    FSUAE_DIRECTORIES_ROMS_DIR,
    FSUAE_DIRECTORIES_CONFIGURATIONS_DIR,
    FSUAE_DIRECTORIES_PLUGINS_DIR,
    FSUAE_DIRECTORIES_SAVES_DIR,
    FSUAE_DIRECTORIES_CACHE_DIR,
    FSUAE_DIRECTORIES_LOGS_DIR,
    FSUAE_DIRECTORIES_SCREENSHOTS_DIR,
    FSUAE_DIRECTORIES_SHADERS_DIR,
    FSUAE_DIRECTORIES_USER_RESOURCES_DIR,
    FSUAE_DIRECTORIES_KNOWN_DIR_COUNT
} fsuae_directories_known_dir_t;

/**
 * Which step of the lookup order found the folder: the default data directory, or the data
 * directory.
 */
typedef enum fsuae_directories_lookup_t {
    /** A chosen data directory (--base-dir, or FS_UAE_BASE_DIR). */
    FSUAE_DIRECTORIES_LOOKUP_CHOSEN,
    /**
     * The portable directory (a Portable.ini from the executable's directory upwards), which takes
     * the default data directory's place: its Paths.ini is read.
     */
    FSUAE_DIRECTORIES_LOOKUP_PORTABLE,
    /** The default data directory. */
    FSUAE_DIRECTORIES_LOOKUP_DEFAULT_DATA_DIR
} fsuae_directories_lookup_t;

/** What resolve did with Paths.ini. */
typedef enum fsuae_directories_paths_ini_status_t {
    /** No Paths.ini was read: there is none, or the folder is a chosen data directory. */
    FSUAE_DIRECTORIES_PATHS_INI_NONE,
    /** An existing Paths.ini was read. */
    FSUAE_DIRECTORIES_PATHS_INI_READ,
    /** Detection ran and wrote Paths.ini. */
    FSUAE_DIRECTORIES_PATHS_INI_WRITTEN,
    /** Detection ran in memory, and nothing was written. */
    FSUAE_DIRECTORIES_PATHS_INI_DETECTED
} fsuae_directories_paths_ini_status_t;

/** The kinds of errors. */
typedef enum fsuae_directories_error_code_t {
    FSUAE_DIRECTORIES_ERROR_NONE,
    /** The home directory was needed and the home directory callback gave none. */
    FSUAE_DIRECTORIES_ERROR_NO_HOME_DIR,
    /** The per-user locations were needed and their callback gave none. */
    FSUAE_DIRECTORIES_ERROR_NO_USER_LOCATIONS,
    /** A relative chosen data directory was given and the working directory was not found. */
    FSUAE_DIRECTORIES_ERROR_NO_WORKING_DIR,
    /** A path does not fit in FSUAE_DIRECTORIES_PATH_MAX bytes. */
    FSUAE_DIRECTORIES_ERROR_PATH_TOO_LONG,
    /** Paths.ini exists but cannot be read. */
    FSUAE_DIRECTORIES_ERROR_READ_PATHS_INI,
    /** Paths.ini is invalid; the file is left untouched and detection does not run. */
    FSUAE_DIRECTORIES_ERROR_INVALID_PATHS_INI,
    /** Paths.ini could not be written. */
    FSUAE_DIRECTORIES_ERROR_WRITE_PATHS_INI,
    /** A directory could not be created. */
    FSUAE_DIRECTORIES_ERROR_CREATE_DIR,
    FSUAE_DIRECTORIES_ERROR_OUT_OF_MEMORY
} fsuae_directories_error_code_t;

/** An error, for FS-UAE to show and log. */
typedef struct fsuae_directories_error_t {
    fsuae_directories_error_code_t code;
    /**
     * The file or directory the error is about (Paths.ini, or the known directory that could not
     * be created), or empty.
     */
    char path[FSUAE_DIRECTORIES_PATH_MAX];
    /** The line in Paths.ini, from 1, or 0 when the error is not about a line. */
    int line;
    /** The problem in English, without the path and the line. */
    char message[FSUAE_DIRECTORIES_MESSAGE_MAX];
} fsuae_directories_error_t;

/** The per-user locations: what resolve needs from the user's profile in per-user mode. */
typedef struct fsuae_directories_user_locations_t {
    /** The default data directory, the same folder as SDL3's SDL_GetPrefPath("", "FS-UAE"). */
    char default_data_dir[FSUAE_DIRECTORIES_PATH_MAX];
    /** The Documents directory, or empty when there is none. */
    char documents_dir[FSUAE_DIRECTORIES_PATH_MAX];
    /** The base-dir files to look for, in order (FS-UAE Launcher's first). */
    char base_dir_files[FSUAE_DIRECTORIES_MAX_BASE_DIR_FILES][FSUAE_DIRECTORIES_PATH_MAX];
    int base_dir_file_count;
} fsuae_directories_user_locations_t;

/**
 * A callback that copies the home directory into the buffer.
 *
 * \returns true on success, false when there is no home directory or it does not fit.
 */
typedef bool (*fsuae_directories_home_dir_callback_t)(void *user_data, char *buffer, size_t size);

/**
 * A callback that fills in the per-user locations.
 *
 * \returns true on success, false when they cannot be found.
 */
typedef bool (*fsuae_directories_user_locations_callback_t)(
    void *user_data, fsuae_directories_user_locations_t *locations);

/**
 * A callback for tests only, called just before a detected Paths.ini is published.
 *
 * \param paths_ini the path Paths.ini is about to be published at.
 */
typedef void (*fsuae_directories_before_publish_callback_t)(void *user_data, const char *paths_ini);

/** The input to fsuae_directories_resolve(). Set it up with fsuae_directories_input_init(). */
typedef struct fsuae_directories_input_t {
    /** The executable's directory, where the lookup for Portable.ini starts, or NULL. */
    const char *exe_dir;
    /**
     * FS_UAE_BASE_DIR's value, or NULL (or empty) when it is not set. A relative path, here or in
     * base_dir_option, is relative to the working directory.
     */
    const char *env_base_dir;
    /** The value of --base-dir, which comes before FS_UAE_BASE_DIR, or NULL (or empty). */
    const char *base_dir_option;
    /** Whether directory detection runs; FS-UAE 5 never sets it (see the file comment). */
    bool detect;
    /** Whether detection may write Paths.ini; when false it runs in memory. */
    bool allow_write;
    /** When detection runs, for the comment header of a written Paths.ini. */
    const char *timestamp;
    /** Called only when the home directory is needed. */
    fsuae_directories_home_dir_callback_t get_home_dir;
    /** Called only in per-user mode, when neither a chosen nor a portable directory wins. */
    fsuae_directories_user_locations_callback_t get_user_locations;
    /** Passed to the callbacks. */
    void *user_data;

    /** For tests only: called between detection and publication, or NULL. */
    fsuae_directories_before_publish_callback_t test_before_publish;
    /** For tests only: makes the no-replace rename report that the file system lacks it. */
    bool test_no_replace_rename_unsupported;
} fsuae_directories_input_t;

/** What fsuae_directories_resolve() found. All paths are absolute. */
typedef struct fsuae_directories_result_t {
    fsuae_directories_lookup_t lookup;
    fsuae_directories_paths_ini_status_t paths_ini_status;
    /**
     * The default data directory's Paths.ini (the portable directory's in portable mode), read
     * or not; with detection, the one read or written, or, when detected in memory, where it would
     * be. Empty for a chosen data directory.
     */
    char paths_ini[FSUAE_DIRECTORIES_PATH_MAX];
    /**
     * The default data directory, which is the portable directory in portable mode; empty for a
     * chosen data directory. A chosen or portable run does not look up the per-user locations.
     */
    char default_data_dir[FSUAE_DIRECTORIES_PATH_MAX];
    char base_dir[FSUAE_DIRECTORIES_PATH_MAX];
    /** By fsuae_directories_known_dir_t. */
    char known_dirs[FSUAE_DIRECTORIES_KNOWN_DIR_COUNT][FSUAE_DIRECTORIES_PATH_MAX];
    /**
     * The ROM search list, without Amiga Forever's ROM folder: the ROMs directory, then Kickstarts
     * in the data directory (found by its name without regard to case) when it exists and is not
     * the ROMs directory. Kickstarts is never created.
     */
    char rom_dirs[FSUAE_DIRECTORIES_MAX_ROM_DIRS][FSUAE_DIRECTORIES_PATH_MAX];
    int rom_dir_count;
    char settings_file[FSUAE_DIRECTORIES_PATH_MAX];
    /** The error, or FSUAE_DIRECTORIES_ERROR_NONE. */
    fsuae_directories_error_t error;
} fsuae_directories_result_t;

/**
 * Set up an input structure: no exe_dir, chosen data directories or test hooks, writing allowed, an
 * empty timestamp, and the per-user layer's fsuae_directories_get_home_dir() and
 * fsuae_directories_get_user_locations() as the callbacks.
 *
 * \param input the input to set up.
 */
void fsuae_directories_input_init(fsuae_directories_input_t *input);

/**
 * Find the data directory, reading the default data directory's Paths.ini when it exists, and
 * resolve the directories.
 *
 * Writes and creates nothing (with detection, it creates the folder Paths.ini is in when it writes
 * Paths.ini, through a temporary file there, so that the first product to publish it wins); the
 * known directories are created by fsuae_directories_create_startup_dirs() and
 * fsuae_directories_create_dir(). An existing Paths.ini that is invalid is an error
 * (FSUAE_DIRECTORIES_ERROR_INVALID_PATHS_INI, with the line).
 *
 * The result is large (about 60 KB); allocate it statically or on the heap.
 *
 * \param input the input.
 * \param result filled in; on failure only result->error is meaningful.
 * \returns true on success, false on failure, with the error in result->error.
 */
bool fsuae_directories_resolve(const fsuae_directories_input_t *input,
                               fsuae_directories_result_t *result);

/**
 * Create the startup directories, with missing parents.
 *
 * The ROMs, configurations, plugins and logs directories, wherever the result puts them.
 *
 * \param result a successful result of fsuae_directories_resolve().
 * \param error filled in on failure, with the known directory that could not be created as path.
 * \returns true on success, false on failure.
 */
bool fsuae_directories_create_startup_dirs(const fsuae_directories_result_t *result,
                                           fsuae_directories_error_t *error);

/**
 * Create one known directory, with missing parents, when it is first used.
 *
 * \param result a successful result of fsuae_directories_resolve().
 * \param dir the known directory.
 * \param error filled in on failure, with the known directory as path.
 * \returns true on success, false on failure.
 */
bool fsuae_directories_create_dir(const fsuae_directories_result_t *result,
                                  fsuae_directories_known_dir_t dir,
                                  fsuae_directories_error_t *error);

/**
 * Get a known directory's Paths.ini key, such as "roms_dir".
 *
 * \param dir the known directory.
 * \returns a static string, or NULL for an invalid value.
 */
const char *fsuae_directories_get_key(fsuae_directories_known_dir_t dir);

/**
 * Get a known directory's folder name under the data directory, such as "ROMs".
 *
 * \param dir the known directory.
 * \returns a static string, or NULL for an invalid value.
 */
const char *fsuae_directories_get_folder_name(fsuae_directories_known_dir_t dir);

/**
 * Get a lookup step's name for logs and tests: "chosen", "portable" or "default_data_dir".
 *
 * \param lookup the lookup step.
 * \returns a static string.
 */
const char *fsuae_directories_get_lookup_name(fsuae_directories_lookup_t lookup);

/**
 * Get a Paths.ini status's name for logs and tests: "read", "written" or "detected".
 *
 * \param status the Paths.ini status.
 * \returns a static string.
 */
const char *
fsuae_directories_get_paths_ini_status_name(fsuae_directories_paths_ini_status_t status);

/**
 * Get an error code's name for logs and tests, such as "create_dir" ("none" for no error).
 *
 * \param code the error code.
 * \returns a static string.
 */
const char *fsuae_directories_get_error_name(fsuae_directories_error_code_t code);

/**
 * Copy the home directory into the buffer, creating nothing.
 *
 * HOME on POSIX systems, the profile folder on Windows. It has the signature of
 * fsuae_directories_home_dir_callback_t, so that it can be the callback itself.
 *
 * \param user_data ignored.
 * \param buffer the buffer.
 * \param size the buffer's size.
 * \returns true on success, false when there is no home directory or it does not fit.
 */
bool fsuae_directories_get_home_dir(void *user_data, char *buffer, size_t size);

/**
 * Fill in the per-user locations from the real environment, creating nothing.
 *
 * It has the signature of fsuae_directories_user_locations_callback_t, so that it can be the
 * callback itself. FS-UAE 5's own callback takes the default data directory from
 * SDL_GetPrefPath() instead.
 *
 * \param user_data ignored.
 * \param locations filled in.
 * \returns true on success, false when they cannot be found.
 */
bool fsuae_directories_get_user_locations(void *user_data,
                                          fsuae_directories_user_locations_t *locations);

#ifdef __cplusplus
} /* extern "C" */
#endif

#endif /* FSUAE_DIRECTORIES_H */
