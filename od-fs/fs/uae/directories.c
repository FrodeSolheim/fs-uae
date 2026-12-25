/*
 * The data directory, Paths.ini and directory detection (see fs/uae/directories.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

// For syscall(), fsync() and fileno() also with -std=c99.
#if defined(__linux__) && !defined(_DEFAULT_SOURCE)
#define _DEFAULT_SOURCE
#endif

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <shlobj.h>
#include <knownfolders.h>
#include <io.h>
#endif

#include "fs/uae/directories.h"

#include <errno.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifndef _WIN32
#include <dirent.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#endif

#ifdef __linux__
#include <sys/syscall.h>
#ifndef RENAME_NOREPLACE
#define RENAME_NOREPLACE (1 << 0)
#endif
#endif

#ifdef _WIN32
#define SEPARATOR '\\'
#else
#define SEPARATOR '/'
#endif

typedef struct known_dir_info_t {
    const char *key;
    const char *folder_name;
    // Where FS-UAE 3 and FS-UAE Launcher kept it in a legacy base directory, in the order they
    // are looked for, with /.
    const char *legacy[3];
} known_dir_info_t;

static const known_dir_info_t known_dir_infos[FSUAE_DIRECTORIES_KNOWN_DIR_COUNT] = {
    {"roms_dir", "ROMs", {"Kickstarts"}},
    {"configurations_dir", "Configurations", {"Configurations"}},
    {"plugins_dir", "Plugins", {"Plugins", "System", "Data/Plugins"}},
    {"saves_dir", "Saves", {"Data/Saves"}},
    {"cache_dir", "Cache", {"Cache"}},
    {"logs_dir", "Logs", {"Cache/Logs"}},
    {"screenshots_dir", "Screenshots", {NULL}},
    {"shaders_dir", "Shaders", {"Data/Shaders"}},
    {"user_resources_dir", "Resources", {NULL}},
};

static const fsuae_directories_known_dir_t startup_dirs[] = {
    FSUAE_DIRECTORIES_ROMS_DIR,
    FSUAE_DIRECTORIES_CONFIGURATIONS_DIR,
    FSUAE_DIRECTORIES_PLUGINS_DIR,
    FSUAE_DIRECTORIES_LOGS_DIR,
};

#define PATHS_INI_NAME "Paths.ini"
#define SETTINGS_FILE_NAME "Settings.ini"
#define LEGACY_SETTINGS_FILE "Data/Settings.ini"
#define LEGACY_BASE_DIR_NAME "FS-UAE"
// FS-UAE 3's and FS-UAE Launcher's Kickstart folder, searched after the ROMs directory.
#define KICKSTARTS_DIR_NAME "Kickstarts"

// -------------------------------------------------------------------------------------------------
// Errors and strings
// -------------------------------------------------------------------------------------------------

// Sets the error and returns false. line is 0 when the error is not on a line of a file.
static bool set_error(fsuae_directories_error_t *error, fsuae_directories_error_code_t code,
                      const char *path, int line, const char *format, ...)
{
    error->code = code;
    snprintf(error->path, sizeof(error->path), "%s", path ? path : "");
    error->line = line;
    va_list ap;
    va_start(ap, format);
    vsnprintf(error->message, sizeof(error->message), format, ap);
    va_end(ap);
    return false;
}

static bool copy_string(char *buffer, size_t size, const char *value)
{
    size_t length = strlen(value);
    if (length >= size) {
        return false;
    }
    memcpy(buffer, value, length + 1);
    return true;
}

static char ascii_lower(char c)
{
    return (c >= 'A' && c <= 'Z') ? (char)(c - 'A' + 'a') : c;
}

static int ascii_compare_ignoring_case(const char *a, const char *b)
{
    while (*a && ascii_lower(*a) == ascii_lower(*b)) {
        a++;
        b++;
    }
    return (unsigned char)ascii_lower(*a) - (unsigned char)ascii_lower(*b);
}

static bool starts_with_ignoring_case(const char *s, const char *prefix)
{
    for (; *prefix; s++, prefix++) {
        if (ascii_lower(*s) != ascii_lower(*prefix)) {
            return false;
        }
    }
    return true;
}

static bool is_white_space(char c)
{
    return c == ' ' || c == '\t' || c == '\r' || c == '\n';
}

// Removes white space (line ends included) from both ends.
static char *trim(char *s)
{
    while (is_white_space(*s)) {
        s++;
    }
    size_t length = strlen(s);
    while (length > 0 && is_white_space(s[length - 1])) {
        s[--length] = '\0';
    }
    return s;
}

// The text after a UTF-8 byte order mark, if it starts with one.
static char *skip_bom(char *s)
{
    return strncmp(s, "\xef\xbb\xbf", 3) == 0 ? s + 3 : s;
}

// -------------------------------------------------------------------------------------------------
// Paths
// -------------------------------------------------------------------------------------------------

static bool is_separator(char c)
{
#ifdef _WIN32
    return c == '/' || c == '\\';
#else
    return c == '/';
#endif
}

static bool is_absolute(const char *path)
{
#ifdef _WIN32
    if (((path[0] >= 'A' && path[0] <= 'Z') || (path[0] >= 'a' && path[0] <= 'z')) &&
        path[1] == ':' && is_separator(path[2])) {
        return true;
    }
#endif
    return is_separator(path[0]);
}

// What follows a leading home directory name (such as "~") and the separator after it in the path,
// "" for the name alone, or NULL when the path does not start with the name. In a base-dir file, as
// FS-UAE Launcher read it, the name matches without regard to case, '/' and '\\' separate on every
// platform, and the name alone does not count.
static const char *skip_home_name(const char *path, const char *name, bool base_dir_file)
{
    size_t length = strlen(name);
    if (base_dir_file ? !starts_with_ignoring_case(path, name) : strncmp(path, name, length) != 0) {
        return NULL;
    }
    char next = path[length];
    if (base_dir_file) {
        return (next == '/' || next == '\\') ? path + length + 1 : NULL;
    }
    if (next == '\0') {
        return path + length;
    }
    return is_separator(next) ? path + length + 1 : NULL;
}

static void strip_trailing_separators(char *path)
{
    size_t length = strlen(path);
    while (length > 1 && is_separator(path[length - 1])) {
#ifdef _WIN32
        if (length == 3 && path[1] == ':') {
            break;
        }
#endif
        path[--length] = '\0';
    }
}

// Removes the last part of the path; false when there is none (the path is a root or one part).
static bool remove_last_part(char *path)
{
    strip_trailing_separators(path);
    size_t length = strlen(path);
    while (length > 0 && !is_separator(path[length - 1])) {
        length--;
    }
    if (length == 0 || path[length] == '\0') {
        return false;
    }
    path[length] = '\0';
    strip_trailing_separators(path);
    return true;
}

// Joins a relative path (with / or the platform's separator) to a folder; "." is the folder
// itself. On Windows, the relative path's / become \.
static bool join_path(char *out, size_t size, const char *folder, const char *relative)
{
    char result[FSUAE_DIRECTORIES_PATH_MAX];
    if (!copy_string(result, sizeof(result), folder)) {
        return false;
    }
    if (strcmp(relative, ".") != 0 && relative[0] != '\0') {
        size_t length = strlen(result);
        if (length > 0 && !is_separator(result[length - 1])) {
            if (length + 1 >= sizeof(result)) {
                return false;
            }
            result[length++] = SEPARATOR;
            result[length] = '\0';
        }
        if (length + strlen(relative) >= sizeof(result)) {
            return false;
        }
        for (const char *p = relative; *p; p++) {
            result[length++] = is_separator(*p) ? SEPARATOR : *p;
        }
        result[length] = '\0';
    }
    return copy_string(out, size, result);
}

// The path relative to the folder, with /, when it is the folder (".") or inside it; otherwise
// the path itself.
static bool make_relative(char *out, size_t size, const char *path, const char *folder)
{
    size_t length = strlen(folder);
    if (strcmp(path, folder) == 0) {
        return copy_string(out, size, ".");
    }
    if (strncmp(path, folder, length) == 0 && is_separator(path[length]) && path[length + 1]) {
        if (!copy_string(out, size, path + length + 1)) {
            return false;
        }
        for (char *p = out; *p; p++) {
            if (is_separator(*p)) {
                *p = '/';
            }
        }
        return true;
    }
    return copy_string(out, size, path);
}

// -------------------------------------------------------------------------------------------------
// The file system
// -------------------------------------------------------------------------------------------------

typedef enum path_type_t {
    PATH_TYPE_NONE,
    PATH_TYPE_FILE,
    PATH_TYPE_DIR,
    PATH_TYPE_OTHER
} path_type_t;

typedef enum rename_result_t {
    RENAME_DONE,
    RENAME_EXISTS,
    // The file system (or the platform) has no no-replace rename.
    RENAME_UNSUPPORTED,
    RENAME_FAILED
} rename_result_t;

#ifdef _WIN32

static wchar_t *to_wide(const char *path)
{
    int count = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, NULL, 0);
    if (count <= 0) {
        return NULL;
    }
    wchar_t *wide = (wchar_t *)malloc(count * sizeof(wchar_t));
    if (wide == NULL) {
        return NULL;
    }
    MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wide, count);
    return wide;
}

static bool from_wide(char *out, size_t size, const wchar_t *wide)
{
    int count = WideCharToMultiByte(CP_UTF8, 0, wide, -1, NULL, 0, NULL, NULL);
    if (count <= 0 || (size_t)count > size) {
        return false;
    }
    WideCharToMultiByte(CP_UTF8, 0, wide, -1, out, count, NULL, NULL);
    return true;
}

static bool get_working_dir(char *out, size_t size)
{
    wchar_t wide[FSUAE_DIRECTORIES_PATH_MAX];
    DWORD count = GetCurrentDirectoryW(FSUAE_DIRECTORIES_PATH_MAX, wide);
    return count > 0 && count < FSUAE_DIRECTORIES_PATH_MAX && from_wide(out, size, wide);
}

static void format_system_error(char *buffer, size_t size, DWORD code)
{
    wchar_t wide[FSUAE_DIRECTORIES_MESSAGE_MAX];
    DWORD count = FormatMessageW(FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS, NULL,
                                 code, 0, wide, FSUAE_DIRECTORIES_MESSAGE_MAX, NULL);
    while (count > 0 && (wide[count - 1] == L'\r' || wide[count - 1] == L'\n' ||
                         wide[count - 1] == L'.' || wide[count - 1] == L' ')) {
        wide[--count] = L'\0';
    }
    if (count == 0 || !from_wide(buffer, size, wide)) {
        snprintf(buffer, size, "error %lu", (unsigned long)code);
    }
}

static path_type_t get_path_type(const char *path)
{
    wchar_t *wide = to_wide(path);
    if (wide == NULL) {
        return PATH_TYPE_NONE;
    }
    DWORD attributes = GetFileAttributesW(wide);
    free(wide);
    if (attributes == INVALID_FILE_ATTRIBUTES) {
        return PATH_TYPE_NONE;
    }
    if (attributes & FILE_ATTRIBUTE_DIRECTORY) {
        return PATH_TYPE_DIR;
    }
    return PATH_TYPE_FILE;
}

static FILE *open_file(const char *path, const wchar_t *mode)
{
    wchar_t *wide = to_wide(path);
    if (wide == NULL) {
        return NULL;
    }
    FILE *f = _wfopen(wide, mode);
    free(wide);
    return f;
}

#define OPEN_READ L"rb"
#define OPEN_WRITE L"wb"

// Creates one directory; on failure, describes the system's error in the buffer.
static bool make_dir(const char *path, char *message, size_t size)
{
    wchar_t *wide = to_wide(path);
    if (wide == NULL) {
        snprintf(message, size, "the path is not valid UTF-8");
        return false;
    }
    BOOL ok = CreateDirectoryW(wide, NULL);
    DWORD code = GetLastError();
    free(wide);
    if (!ok) {
        format_system_error(message, size, code);
    }
    return ok;
}

static bool remove_file(const char *path)
{
    wchar_t *wide = to_wide(path);
    BOOL ok = wide != NULL && DeleteFileW(wide);
    free(wide);
    return ok;
}

// Writes the file's buffers through to the disk.
static bool sync_file(FILE *f)
{
    return _commit(_fileno(f)) == 0;
}

static unsigned long get_process_id(void)
{
    return (unsigned long)GetCurrentProcessId();
}

// Renames a file, replacing the destination only when replace is true.
static rename_result_t rename_file(const char *from, const char *to, bool replace, char *message,
                                   size_t size)
{
    wchar_t *wide_from = to_wide(from);
    wchar_t *wide_to = to_wide(to);
    BOOL ok = FALSE;
    DWORD code = ERROR_INVALID_NAME;
    if (wide_from != NULL && wide_to != NULL) {
        // Without MOVEFILE_REPLACE_EXISTING, it fails if the destination exists, on every file
        // system (FAT and exFAT included).
        ok = MoveFileExW(wide_from, wide_to, replace ? MOVEFILE_REPLACE_EXISTING : 0);
        code = GetLastError();
    }
    free(wide_from);
    free(wide_to);
    if (ok) {
        return RENAME_DONE;
    }
    if (code == ERROR_ALREADY_EXISTS || code == ERROR_FILE_EXISTS) {
        return RENAME_EXISTS;
    }
    format_system_error(message, size, code);
    return RENAME_FAILED;
}

typedef struct dir_listing_t {
    HANDLE handle;
    WIN32_FIND_DATAW data;
    bool first;
    char name[FSUAE_DIRECTORIES_PATH_MAX];
} dir_listing_t;

static bool open_dir_listing(dir_listing_t *listing, const char *path)
{
    char pattern[FSUAE_DIRECTORIES_PATH_MAX];
    if (!join_path(pattern, sizeof(pattern), path, "*")) {
        return false;
    }
    wchar_t *wide = to_wide(pattern);
    if (wide == NULL) {
        return false;
    }
    listing->handle = FindFirstFileW(wide, &listing->data);
    free(wide);
    listing->first = true;
    return listing->handle != INVALID_HANDLE_VALUE;
}

static const char *read_dir_listing(dir_listing_t *listing)
{
    while (true) {
        if (!listing->first && !FindNextFileW(listing->handle, &listing->data)) {
            return NULL;
        }
        listing->first = false;
        if (from_wide(listing->name, sizeof(listing->name), listing->data.cFileName)) {
            return listing->name;
        }
    }
}

static void close_dir_listing(dir_listing_t *listing)
{
    FindClose(listing->handle);
}

#else

static path_type_t get_path_type(const char *path)
{
    struct stat st;
    if (stat(path, &st) != 0) {
        return PATH_TYPE_NONE;
    }
    if (S_ISDIR(st.st_mode)) {
        return PATH_TYPE_DIR;
    }
    if (S_ISREG(st.st_mode)) {
        return PATH_TYPE_FILE;
    }
    return PATH_TYPE_OTHER;
}

static FILE *open_file(const char *path, const char *mode)
{
    return fopen(path, mode);
}

#define OPEN_READ "rb"
#define OPEN_WRITE "wb"

static bool make_dir(const char *path, char *message, size_t size)
{
    if (mkdir(path, 0777) != 0) {
        snprintf(message, size, "%s", strerror(errno));
        return false;
    }
    return true;
}

static bool remove_file(const char *path)
{
    return remove(path) == 0;
}

static bool sync_file(FILE *f)
{
    return fsync(fileno(f)) == 0;
}

static unsigned long get_process_id(void)
{
    return (unsigned long)getpid();
}

static bool get_working_dir(char *out, size_t size)
{
    return getcwd(out, size) != NULL;
}

// The no-replace rename, or ENOSYS where the platform has none.
static int rename_no_replace(const char *from, const char *to)
{
#if defined(__linux__) && defined(SYS_renameat2)
    // The system call, since glibc only has renameat2() from 2.28.
    return (int)syscall(SYS_renameat2, AT_FDCWD, from, AT_FDCWD, to, RENAME_NOREPLACE);
#elif defined(__APPLE__)
    return renamex_np(from, to, RENAME_EXCL);
#else
    (void)from;
    (void)to;
    errno = ENOSYS;
    return -1;
#endif
}

static rename_result_t rename_file(const char *from, const char *to, bool replace, char *message,
                                   size_t size)
{
    if ((replace ? rename(from, to) : rename_no_replace(from, to)) == 0) {
        return RENAME_DONE;
    }
    int error = errno;
    if (error == EEXIST) {
        return RENAME_EXISTS;
    }
    // How file systems without it (FAT and exFAT on some systems) and kernels refuse it.
    if (!replace && (error == EINVAL || error == ENOTSUP || error == EOPNOTSUPP || error == EPERM ||
                     error == ENOSYS)) {
        return RENAME_UNSUPPORTED;
    }
    snprintf(message, size, "%s", strerror(error));
    return RENAME_FAILED;
}

typedef struct dir_listing_t {
    DIR *dir;
} dir_listing_t;

static bool open_dir_listing(dir_listing_t *listing, const char *path)
{
    listing->dir = opendir(path);
    return listing->dir != NULL;
}

static const char *read_dir_listing(dir_listing_t *listing)
{
    struct dirent *entry = readdir(listing->dir);
    return entry ? entry->d_name : NULL;
}

static void close_dir_listing(dir_listing_t *listing)
{
    closedir(listing->dir);
}

#endif

static bool path_exists(const char *path)
{
    return get_path_type(path) != PATH_TYPE_NONE;
}

static bool is_dir(const char *path)
{
    return get_path_type(path) == PATH_TYPE_DIR;
}

// Creates a directory and its missing parents. On failure, failed is the directory that could not
// be created and message the system's reason.
static bool make_dirs(const char *path, char *failed, size_t failed_size, char *message,
                      size_t message_size)
{
    char partial[FSUAE_DIRECTORIES_PATH_MAX];
    if (!copy_string(partial, sizeof(partial), path)) {
        // As much of it as fits, with the reason.
        strncpy(failed, path, failed_size - 1);
        failed[failed_size - 1] = '\0';
        snprintf(message, message_size, "the path is too long");
        return false;
    }
    strip_trailing_separators(partial);
    size_t length = strlen(partial);
    // Each prefix that ends before a separator, then the whole path.
    for (size_t i = 1; i <= length; i++) {
        if (i < length && !is_separator(partial[i])) {
            continue;
        }
        char saved = partial[i];
        partial[i] = '\0';
        bool ok = true;
        if (!is_dir(partial) && !make_dir(partial, message, message_size)) {
            // Another process may have made it meanwhile.
            ok = is_dir(partial);
            if (!ok && path_exists(partial)) {
                snprintf(message, message_size, "a file is in the way");
            }
        }
        if (!ok) {
            snprintf(failed, failed_size, "%s", partial);
            return false;
        }
        partial[i] = saved;
    }
    return true;
}

// Finds the entry in the folder whose name matches the name without regard to (ASCII) case, of
// the given type, and copies its name as the file system lists it. An exact match is preferred;
// otherwise the lowest name in byte order, so that the choice does not depend on the listing's
// order.
static bool find_entry(const char *folder, const char *name, path_type_t type, char *actual,
                       size_t size)
{
    dir_listing_t listing;
    if (!open_dir_listing(&listing, folder)) {
        return false;
    }
    bool found = false;
    const char *entry;
    while ((entry = read_dir_listing(&listing)) != NULL) {
        if (ascii_compare_ignoring_case(entry, name) != 0 ||
            (found && strcmp(entry, name) != 0 && strcmp(entry, actual) > 0)) {
            continue;
        }
        char path[FSUAE_DIRECTORIES_PATH_MAX];
        if (!join_path(path, sizeof(path), folder, entry) || get_path_type(path) != type ||
            !copy_string(actual, size, entry)) {
            continue;
        }
        found = true;
        if (strcmp(entry, name) == 0) {
            break;
        }
    }
    close_dir_listing(&listing);
    return found;
}

// Finds a relative path (with /) under the folder, each part matched as find_entry() does, and
// copies it as the file system lists it, with /.
static bool find_relative(const char *folder, const char *relative, path_type_t type, char *actual,
                          size_t size)
{
    char current[FSUAE_DIRECTORIES_PATH_MAX];
    char result[FSUAE_DIRECTORIES_PATH_MAX] = "";
    if (!copy_string(current, sizeof(current), folder)) {
        return false;
    }
    const char *part = relative;
    while (*part) {
        const char *end = strchr(part, '/');
        size_t length = end ? (size_t)(end - part) : strlen(part);
        char name[FSUAE_DIRECTORIES_PATH_MAX];
        char found[FSUAE_DIRECTORIES_PATH_MAX];
        if (length >= sizeof(name)) {
            return false;
        }
        memcpy(name, part, length);
        name[length] = '\0';
        if (!find_entry(current, name, end ? PATH_TYPE_DIR : type, found, sizeof(found))) {
            return false;
        }
        if (!join_path(current, sizeof(current), current, found)) {
            return false;
        }
        if (result[0] && strlen(result) + 1 < sizeof(result)) {
            strcat(result, "/");
        }
        if (strlen(result) + strlen(found) >= sizeof(result)) {
            return false;
        }
        strcat(result, found);
        part = end ? end + 1 : part + length;
    }
    return copy_string(actual, size, result);
}

// -------------------------------------------------------------------------------------------------
// Resolve
// -------------------------------------------------------------------------------------------------

// Paths.ini's values as they are written: relative (with /) or absolute; empty when not listed.
typedef struct paths_values_t {
    char base_dir[FSUAE_DIRECTORIES_PATH_MAX];
    char known_dirs[FSUAE_DIRECTORIES_KNOWN_DIR_COUNT][FSUAE_DIRECTORIES_PATH_MAX];
    char settings_file[FSUAE_DIRECTORIES_PATH_MAX];
} paths_values_t;

typedef struct resolver_t {
    const fsuae_directories_input_t *input;
    fsuae_directories_result_t *result;
    fsuae_directories_error_t *error;
    bool home_dir_looked_up;
    bool has_home_dir;
    char home_dir[FSUAE_DIRECTORIES_PATH_MAX];
    fsuae_directories_user_locations_t locations;
    // The folder Paths.ini is in.
    char folder[FSUAE_DIRECTORIES_PATH_MAX];
    // What detection found: the legacy base directory (empty when none), and the base-dir file
    // that named it (empty when none did).
    char legacy_base_dir[FSUAE_DIRECTORIES_PATH_MAX];
    char legacy_source[FSUAE_DIRECTORIES_PATH_MAX];
    paths_values_t values;
} resolver_t;

static bool fail_too_long(resolver_t *r, const char *path)
{
    return set_error(r->error, FSUAE_DIRECTORIES_ERROR_PATH_TOO_LONG, path, 0,
                     "a path is too long");
}

static bool join(resolver_t *r, char *out, const char *folder, const char *relative)
{
    if (!join_path(out, FSUAE_DIRECTORIES_PATH_MAX, folder, relative)) {
        return fail_too_long(r, folder);
    }
    return true;
}

static const char *get_home_dir(resolver_t *r)
{
    if (!r->home_dir_looked_up) {
        r->home_dir_looked_up = true;
        const fsuae_directories_input_t *input = r->input;
        r->has_home_dir =
            input->get_home_dir != NULL &&
            input->get_home_dir(input->user_data, r->home_dir, FSUAE_DIRECTORIES_PATH_MAX) &&
            r->home_dir[0] != '\0';
        if (r->has_home_dir) {
            strip_trailing_separators(r->home_dir);
        }
    }
    if (!r->has_home_dir) {
        set_error(r->error, FSUAE_DIRECTORIES_ERROR_NO_HOME_DIR, NULL, 0,
                  "the home directory was not found");
        return NULL;
    }
    return r->home_dir;
}

// A path from Paths.ini made absolute: ~/ is under the home directory, a relative path under
// base.
static bool resolve_value(resolver_t *r, char *out, const char *base, const char *value)
{
    const char *rest = skip_home_name(value, "~", false);
    if (rest != NULL) {
        const char *home_dir = get_home_dir(r);
        return home_dir != NULL && join(r, out, home_dir, rest);
    }
    if (is_absolute(value)) {
        if (!copy_string(out, FSUAE_DIRECTORIES_PATH_MAX, value)) {
            return fail_too_long(r, value);
        }
        return true;
    }
    return join(r, out, base, value);
}

// The name (with /) of a file or folder under the data directory as the file system lists it (see
// find_relative()), or the name as it is when there is none.
static void get_listed_name(const char *base_dir, const char *name, path_type_t type, char *out)
{
    if (!find_relative(base_dir, name, type, out, FSUAE_DIRECTORIES_PATH_MAX)) {
        copy_string(out, FSUAE_DIRECTORIES_PATH_MAX, name);
    }
}

// The settings file a Paths.ini does not name: Settings.ini, else FS-UAE 3's and FS-UAE Launcher's
// Data/Settings.ini, else Settings.ini (made when first saved).
static void get_settings_file_name(const char *base_dir, char *out)
{
    if (find_relative(base_dir, SETTINGS_FILE_NAME, PATH_TYPE_FILE, out,
                      FSUAE_DIRECTORIES_PATH_MAX) ||
        find_relative(base_dir, LEGACY_SETTINGS_FILE, PATH_TYPE_FILE, out,
                      FSUAE_DIRECTORIES_PATH_MAX)) {
        return;
    }
    copy_string(out, FSUAE_DIRECTORIES_PATH_MAX, SETTINGS_FILE_NAME);
}

// The ROMs directory, then Kickstarts when the data directory has it.
static bool resolve_rom_dirs(resolver_t *r)
{
    fsuae_directories_result_t *result = r->result;
    const char *roms_dir = result->known_dirs[FSUAE_DIRECTORIES_ROMS_DIR];
    copy_string(result->rom_dirs[0], FSUAE_DIRECTORIES_PATH_MAX, roms_dir);
    result->rom_dir_count = 1;
    char name[FSUAE_DIRECTORIES_PATH_MAX];
    if (!find_relative(result->base_dir, KICKSTARTS_DIR_NAME, PATH_TYPE_DIR, name, sizeof(name))) {
        return true;
    }
    char *kickstarts_dir = result->rom_dirs[1];
    if (!join(r, kickstarts_dir, result->base_dir, name)) {
        return false;
    }
    if (strcmp(kickstarts_dir, roms_dir) != 0) {
        result->rom_dir_count = 2;
    }
    return true;
}

// Resolves the values; a known directory they do not give is found by its name, and so is the
// settings file without detection.
static bool resolve_values(resolver_t *r)
{
    fsuae_directories_result_t *result = r->result;
    const paths_values_t *values = &r->values;
    if (!resolve_value(r, result->base_dir, r->folder,
                       values->base_dir[0] ? values->base_dir : ".")) {
        return false;
    }
    strip_trailing_separators(result->base_dir);
    char name[FSUAE_DIRECTORIES_PATH_MAX];
    for (int i = 0; i < FSUAE_DIRECTORIES_KNOWN_DIR_COUNT; i++) {
        const char *value = values->known_dirs[i];
        if (!value[0]) {
            get_listed_name(result->base_dir, known_dir_infos[i].folder_name, PATH_TYPE_DIR, name);
            value = name;
        }
        if (!resolve_value(r, result->known_dirs[i], result->base_dir, value)) {
            return false;
        }
    }
    if (!resolve_rom_dirs(r)) {
        return false;
    }
    const char *settings_file = values->settings_file;
    if (!settings_file[0] && r->input->detect) {
        // Detection lists Data/Settings.ini when it uses it.
        settings_file = SETTINGS_FILE_NAME;
    } else if (!settings_file[0]) {
        get_settings_file_name(result->base_dir, name);
        settings_file = name;
    }
    return resolve_value(r, result->settings_file, result->base_dir, settings_file);
}

// -------------------------------------------------------------------------------------------------
// Reading Paths.ini
// -------------------------------------------------------------------------------------------------

// The buffer in the values for a key of the [paths] section, or NULL for a key that is not read:
// FS-UAE 5 reads base_dir, cache_dir and logs_dir; with detection, every key detection writes.
static char *get_value_buffer(resolver_t *r, const char *key)
{
    paths_values_t *values = &r->values;
    if (strcmp(key, "base_dir") == 0) {
        return values->base_dir;
    }
    if (!r->input->detect) {
        if (strcmp(key, "cache_dir") == 0) {
            return values->known_dirs[FSUAE_DIRECTORIES_CACHE_DIR];
        }
        if (strcmp(key, "logs_dir") == 0) {
            return values->known_dirs[FSUAE_DIRECTORIES_LOGS_DIR];
        }
        return NULL;
    }
    if (strcmp(key, "settings_file") == 0) {
        return values->settings_file;
    }
    for (int i = 0; i < FSUAE_DIRECTORIES_KNOWN_DIR_COUNT; i++) {
        if (strcmp(key, known_dir_infos[i].key) == 0) {
            return values->known_dirs[i];
        }
    }
    return NULL;
}

// Reads the whole file into a NUL-terminated buffer the caller frees.
static char *read_whole_file(resolver_t *r, const char *path, size_t *size)
{
    FILE *f = open_file(path, OPEN_READ);
    if (f == NULL) {
        set_error(r->error, FSUAE_DIRECTORIES_ERROR_READ_PATHS_INI, path, 0,
                  "could not open it: %s", strerror(errno));
        return NULL;
    }
    size_t capacity = 4096;
    size_t count = 0;
    char *data = (char *)malloc(capacity);
    while (data != NULL) {
        count += fread(data + count, 1, capacity - count - 1, f);
        if (count < capacity - 1) {
            break;
        }
        capacity *= 2;
        char *larger = (char *)realloc(data, capacity);
        if (larger == NULL) {
            free(data);
        }
        data = larger;
    }
    bool error = ferror(f) != 0;
    fclose(f);
    if (data == NULL) {
        set_error(r->error, FSUAE_DIRECTORIES_ERROR_OUT_OF_MEMORY, path, 0, "out of memory");
        return NULL;
    }
    if (error) {
        free(data);
        set_error(r->error, FSUAE_DIRECTORIES_ERROR_READ_PATHS_INI, path, 0, "could not read it");
        return NULL;
    }
    data[count] = '\0';
    *size = count;
    return data;
}

// The offset of the first byte that is not part of valid UTF-8 text (a NUL counts as invalid), or
// size when there is none.
static size_t find_invalid_utf8(const char *data, size_t size)
{
    const unsigned char *s = (const unsigned char *)data;
    size_t i = 0;
    while (i < size) {
        unsigned char c = s[i];
        size_t count;
        unsigned int min;
        unsigned int code;
        if (c == 0) {
            return i;
        } else if (c < 0x80) {
            i++;
            continue;
        } else if ((c & 0xe0) == 0xc0) {
            count = 1;
            min = 0x80;
            code = c & 0x1f;
        } else if ((c & 0xf0) == 0xe0) {
            count = 2;
            min = 0x800;
            code = c & 0x0f;
        } else if ((c & 0xf8) == 0xf0) {
            count = 3;
            min = 0x10000;
            code = c & 0x07;
        } else {
            return i;
        }
        if (size - i <= count) {
            return i;
        }
        for (size_t j = 1; j <= count; j++) {
            if ((s[i + j] & 0xc0) != 0x80) {
                return i;
            }
            code = (code << 6) | (s[i + j] & 0x3f);
        }
        // Overlong forms, surrogates and code points beyond Unicode.
        if (code < min || (code >= 0xd800 && code <= 0xdfff) || code > 0x10ffff) {
            return i;
        }
        i += count + 1;
    }
    return size;
}

static int count_lines(const char *data, size_t offset)
{
    int line = 1;
    for (size_t i = 0; i < offset; i++) {
        if (data[i] == '\n') {
            line++;
        }
    }
    return line;
}

static bool parse_paths_ini(resolver_t *r, char *data, size_t size)
{
    const char *paths_ini = r->result->paths_ini;
    const fsuae_directories_error_code_t invalid = FSUAE_DIRECTORIES_ERROR_INVALID_PATHS_INI;
    size_t offset = find_invalid_utf8(data, size);
    if (offset < size) {
        return set_error(r->error, invalid, paths_ini, count_lines(data, offset),
                         data[offset] ? "it is not UTF-8 text" : "it has a NUL byte");
    }
    paths_values_t *values = &r->values;
    memset(values, 0, sizeof(*values));
    bool in_paths = false;
    char *next = skip_bom(data);
    for (int number = 1; next != NULL; number++) {
        char *line = next;
        next = strchr(line, '\n');
        if (next != NULL) {
            *next++ = '\0';
        }
        line = trim(line);
        size_t length = strlen(line);
        if (line[0] == '\0' || line[0] == '#') {
            continue;
        }
        if (line[0] == '[' && line[length - 1] == ']') {
            line[length - 1] = '\0';
            in_paths = strcmp(trim(line + 1), "paths") == 0;
            continue;
        }
        char *equals = strchr(line, '=');
        if (line[0] == '[' || equals == NULL || equals == line) {
            return set_error(r->error, invalid, paths_ini, number,
                             "the line is not a section header, key = value or a comment");
        }
        *equals = '\0';
        const char *key = trim(line);
        const char *value = trim(equals + 1);
        // Unknown keys and other sections are for other versions and products.
        char *buffer = in_paths ? get_value_buffer(r, key) : NULL;
        if (buffer == NULL) {
            continue;
        }
        if (buffer[0] != '\0') {
            return set_error(r->error, invalid, paths_ini, number, "%s is there twice", key);
        }
        if (value[0] == '\0') {
            return set_error(r->error, invalid, paths_ini, number, "%s has no value", key);
        }
        if (!copy_string(buffer, FSUAE_DIRECTORIES_PATH_MAX, value)) {
            return set_error(r->error, FSUAE_DIRECTORIES_ERROR_PATH_TOO_LONG, paths_ini, number,
                             "the path is too long");
        }
    }
    // Without detection, no base_dir is the default data directory.
    if (r->input->detect && values->base_dir[0] == '\0') {
        return set_error(r->error, invalid, paths_ini, 0, "it has no base_dir in [paths]");
    }
    return true;
}

static bool read_paths_ini(resolver_t *r)
{
    size_t size;
    char *data = read_whole_file(r, r->result->paths_ini, &size);
    if (data == NULL) {
        return false;
    }
    bool ok = parse_paths_ini(r, data, size);
    free(data);
    if (!ok || !resolve_values(r)) {
        return false;
    }
    r->result->paths_ini_status = FSUAE_DIRECTORIES_PATHS_INI_READ;
    return true;
}

// -------------------------------------------------------------------------------------------------
// Directory detection
// -------------------------------------------------------------------------------------------------

// Reads the path a base-dir file names: its contents without surrounding white space, where ~/ or
// $HOME/ is the home directory. Only an absolute path counts.
static bool read_base_dir_file(resolver_t *r, const char *file, char *out)
{
    if (get_path_type(file) != PATH_TYPE_FILE) {
        return false;
    }
    FILE *f = open_file(file, OPEN_READ);
    if (f == NULL) {
        return false;
    }
    char buffer[FSUAE_DIRECTORIES_PATH_MAX];
    size_t count = fread(buffer, 1, sizeof(buffer) - 1, f);
    fclose(f);
    buffer[count] = '\0';
    const char *start = trim(skip_bom(buffer));
    const char *rest = skip_home_name(start, "~", true);
    if (rest == NULL) {
        rest = skip_home_name(start, "$HOME", true);
    }
    if (rest != NULL) {
        const char *home_dir = get_home_dir(r);
        return home_dir != NULL && join_path(out, FSUAE_DIRECTORIES_PATH_MAX, home_dir, rest);
    }
    // REVIEW: a relative path in a base-dir file is ignored; the products took it relative to
    // their working directory.
    return is_absolute(start) && copy_string(out, FSUAE_DIRECTORIES_PATH_MAX, start);
}

// Finds the legacy base directory in per-user mode: the folder a base-dir file names, ~/FS-UAE or
// Documents/FS-UAE, the first that exists.
static bool find_legacy_base_dir(resolver_t *r)
{
    const fsuae_directories_user_locations_t *locations = &r->locations;
    char path[FSUAE_DIRECTORIES_PATH_MAX];
    for (int i = 0; i < locations->base_dir_file_count; i++) {
        const char *file = locations->base_dir_files[i];
        if (read_base_dir_file(r, file, path) && is_dir(path)) {
            copy_string(r->legacy_base_dir, FSUAE_DIRECTORIES_PATH_MAX, path);
            copy_string(r->legacy_source, FSUAE_DIRECTORIES_PATH_MAX, file);
            return true;
        }
        if (r->error->code != FSUAE_DIRECTORIES_ERROR_NONE) {
            return false;
        }
    }
    const char *home_dir = get_home_dir(r);
    if (home_dir == NULL) {
        return false;
    }
    const char *candidates[] = {home_dir, locations->documents_dir};
    for (size_t i = 0; i < sizeof(candidates) / sizeof(candidates[0]); i++) {
        if (candidates[i][0] == '\0') {
            continue;
        }
        if (!join(r, path, candidates[i], LEGACY_BASE_DIR_NAME)) {
            return false;
        }
        if (is_dir(path)) {
            copy_string(r->legacy_base_dir, FSUAE_DIRECTORIES_PATH_MAX, path);
            return true;
        }
    }
    return true;
}

// The value for a known directory or the settings file in a legacy base directory: the first of
// its legacy locations, then its new name, that exists there (names matched without regard to
// case), unless that is exactly the new name.
static void detect_value(const char *base_dir, const char *const *legacy, size_t legacy_count,
                         const char *name, path_type_t type, char *value)
{
    char found[FSUAE_DIRECTORIES_PATH_MAX];
    for (size_t i = 0; i <= legacy_count; i++) {
        const char *candidate = i < legacy_count ? legacy[i] : name;
        if (candidate != NULL && find_relative(base_dir, candidate, type, found, sizeof(found))) {
            if (strcmp(found, name) != 0) {
                copy_string(value, FSUAE_DIRECTORIES_PATH_MAX, found);
            }
            return;
        }
    }
}

static bool detect(resolver_t *r)
{
    paths_values_t *values = &r->values;
    memset(values, 0, sizeof(*values));
    // A chosen or portable directory is the legacy base directory itself.
    if (r->result->lookup == FSUAE_DIRECTORIES_LOOKUP_DEFAULT_DATA_DIR &&
        !find_legacy_base_dir(r)) {
        return false;
    }
    if (r->legacy_base_dir[0] == '\0') {
        copy_string(values->base_dir, FSUAE_DIRECTORIES_PATH_MAX, ".");
        return true;
    }
    const char *base_dir = r->legacy_base_dir;
    make_relative(values->base_dir, FSUAE_DIRECTORIES_PATH_MAX, base_dir, r->folder);
    for (int i = 0; i < FSUAE_DIRECTORIES_KNOWN_DIR_COUNT; i++) {
        const known_dir_info_t *info = &known_dir_infos[i];
        size_t legacy_count = 0;
        while (legacy_count < sizeof(info->legacy) / sizeof(info->legacy[0]) &&
               info->legacy[legacy_count] != NULL) {
            legacy_count++;
        }
        detect_value(base_dir, info->legacy, legacy_count, info->folder_name, PATH_TYPE_DIR,
                     values->known_dirs[i]);
    }
    const char *legacy_settings[] = {LEGACY_SETTINGS_FILE};
    detect_value(base_dir, legacy_settings, 1, SETTINGS_FILE_NAME, PATH_TYPE_FILE,
                 values->settings_file);
    return true;
}

// -------------------------------------------------------------------------------------------------
// Writing Paths.ini
// -------------------------------------------------------------------------------------------------

static void write_header(resolver_t *r, FILE *f)
{
    const char *timestamp = r->input->timestamp;
    fprintf(f, "# Where FS-UAE, FS-UAE 3 and FS-UAE Launcher find their directories.\n");
    fprintf(f, "#\n");
    if (timestamp != NULL && timestamp[0]) {
        fprintf(f, "# Written by directory detection on %s.\n", timestamp);
    } else {
        fprintf(f, "# Written by directory detection.\n");
    }
    if (r->result->lookup == FSUAE_DIRECTORIES_LOOKUP_PORTABLE) {
        fprintf(f, "# It looked for the directories in this portable directory.\n");
    } else if (r->legacy_base_dir[0] == '\0') {
        fprintf(f, "# It found no legacy base directory, so the directories are in this folder.\n");
    } else if (r->legacy_source[0]) {
        fprintf(f, "# It found the legacy base directory %s,\n", r->legacy_base_dir);
        fprintf(f, "# named in %s.\n", r->legacy_source);
    } else {
        fprintf(f, "# It found the legacy base directory %s.\n", r->legacy_base_dir);
    }
    fprintf(f, "#\n");
    fprintf(f, "# A directory not listed here is the folder of its usual name in base_dir.\n");
    fprintf(f, "# Delete this file to run directory detection again.\n");
    fprintf(f, "\n");
}

static bool write_contents(resolver_t *r, FILE *f)
{
    const paths_values_t *values = &r->values;
    write_header(r, f);
    fprintf(f, "[paths]\n");
    fprintf(f, "base_dir = %s\n", values->base_dir);
    for (int i = 0; i < FSUAE_DIRECTORIES_KNOWN_DIR_COUNT; i++) {
        if (values->known_dirs[i][0]) {
            fprintf(f, "%s = %s\n", known_dir_infos[i].key, values->known_dirs[i]);
        }
    }
    if (values->settings_file[0]) {
        fprintf(f, "settings_file = %s\n", values->settings_file);
    }
    return fflush(f) == 0 && sync_file(f) && !ferror(f);
}

// Publishes the detected Paths.ini so that the first writer wins: written to a temporary file in
// the same folder, then moved into place only if Paths.ini does not exist. If another product got
// there first, its Paths.ini is read instead.
static bool write_paths_ini(resolver_t *r)
{
    const fsuae_directories_input_t *input = r->input;
    const char *paths_ini = r->result->paths_ini;
    const fsuae_directories_error_code_t code = FSUAE_DIRECTORIES_ERROR_WRITE_PATHS_INI;
    char failed[FSUAE_DIRECTORIES_PATH_MAX];
    char message[FSUAE_DIRECTORIES_MESSAGE_MAX];
    if (!make_dirs(r->folder, failed, sizeof(failed), message, sizeof(message))) {
        return set_error(r->error, code, paths_ini, 0, "could not create the folder %s: %s", failed,
                         message);
    }
    char name[64];
    char temp[FSUAE_DIRECTORIES_PATH_MAX];
    snprintf(name, sizeof(name), "%s.%lu.tmp", PATHS_INI_NAME, get_process_id());
    if (!join(r, temp, r->folder, name)) {
        return false;
    }
    FILE *f = open_file(temp, OPEN_WRITE);
    if (f == NULL) {
        return set_error(r->error, code, paths_ini, 0, "could not create %s: %s", temp,
                         strerror(errno));
    }
    bool ok = write_contents(r, f);
    ok = fclose(f) == 0 && ok;
    if (!ok) {
        remove_file(temp);
        return set_error(r->error, code, paths_ini, 0, "could not write %s", temp);
    }

    if (input->test_before_publish != NULL) {
        input->test_before_publish(input->user_data, paths_ini);
    }
    rename_result_t renamed = RENAME_UNSUPPORTED;
    if (!input->test_no_replace_rename_unsupported) {
        renamed = rename_file(temp, paths_ini, false, message, sizeof(message));
    }
    if (renamed == RENAME_UNSUPPORTED) {
        // Two products detecting at the same moment may both write here, and the last one stays;
        // detection on the same tree gives the same values, so only the comment header differs.
        renamed = path_exists(paths_ini)
                      ? RENAME_EXISTS
                      : rename_file(temp, paths_ini, true, message, sizeof(message));
    }
    if (renamed != RENAME_DONE) {
        remove_file(temp);
    }
    if (renamed == RENAME_EXISTS) {
        return read_paths_ini(r);
    }
    if (renamed != RENAME_DONE) {
        return set_error(r->error, code, paths_ini, 0, "could not move %s into place: %s", temp,
                         message);
    }
    return true;
}

// -------------------------------------------------------------------------------------------------
// The API
// -------------------------------------------------------------------------------------------------

void fsuae_directories_input_init(fsuae_directories_input_t *input)
{
    memset(input, 0, sizeof(*input));
    input->allow_write = true;
    input->timestamp = "";
    input->get_home_dir = fsuae_directories_get_home_dir;
    input->get_user_locations = fsuae_directories_get_user_locations;
}

static bool use_folder(resolver_t *r, fsuae_directories_lookup_t lookup, const char *folder)
{
    r->result->lookup = lookup;
    if (!copy_string(r->folder, FSUAE_DIRECTORIES_PATH_MAX, folder)) {
        return fail_too_long(r, folder);
    }
    strip_trailing_separators(r->folder);
    if (lookup != FSUAE_DIRECTORIES_LOOKUP_DEFAULT_DATA_DIR) {
        copy_string(r->legacy_base_dir, FSUAE_DIRECTORIES_PATH_MAX, r->folder);
    }
    return true;
}

// Finds the portable directory: the closest directory with a Portable.ini, from the executable's
// directory upwards.
static bool find_portable_dir(resolver_t *r, char *out)
{
    const char *exe_dir = r->input->exe_dir;
    if (exe_dir == NULL || exe_dir[0] == '\0' ||
        !copy_string(out, FSUAE_DIRECTORIES_PATH_MAX, exe_dir)) {
        return false;
    }
    strip_trailing_separators(out);
    do {
        char portable_ini[FSUAE_DIRECTORIES_PATH_MAX];
        if (join_path(portable_ini, sizeof(portable_ini), out, "Portable.ini") &&
            path_exists(portable_ini)) {
            return true;
        }
    } while (remove_last_part(out));
    return false;
}

// Finds the folder Paths.ini is in by the lookup order, with a relative chosen data directory
// made absolute against the working directory: a chosen data directory, else the default data
// directory, which is the portable directory in portable mode. The per-user locations are looked
// up only in the last step, so that a chosen or portable run never touches the user's profile.
static bool find_folder(resolver_t *r)
{
    const fsuae_directories_input_t *input = r->input;
    const char *chosen = input->base_dir_option;
    if (chosen == NULL || chosen[0] == '\0') {
        chosen = input->env_base_dir;
    }
    if (chosen != NULL && chosen[0] != '\0') {
        if (is_absolute(chosen)) {
            return use_folder(r, FSUAE_DIRECTORIES_LOOKUP_CHOSEN, chosen);
        }
        char working_dir[FSUAE_DIRECTORIES_PATH_MAX];
        if (!get_working_dir(working_dir, sizeof(working_dir))) {
            return set_error(r->error, FSUAE_DIRECTORIES_ERROR_NO_WORKING_DIR, chosen, 0,
                             "the working directory, which the data folder is relative to, "
                             "was not found");
        }
        char absolute[FSUAE_DIRECTORIES_PATH_MAX];
        return join(r, absolute, working_dir, chosen) &&
               use_folder(r, FSUAE_DIRECTORIES_LOOKUP_CHOSEN, absolute);
    }
    char portable_dir[FSUAE_DIRECTORIES_PATH_MAX];
    if (find_portable_dir(r, portable_dir)) {
        return use_folder(r, FSUAE_DIRECTORIES_LOOKUP_PORTABLE, portable_dir);
    }
    if (input->get_user_locations == NULL ||
        !input->get_user_locations(input->user_data, &r->locations) ||
        r->locations.default_data_dir[0] == '\0') {
        return set_error(r->error, FSUAE_DIRECTORIES_ERROR_NO_USER_LOCATIONS, NULL, 0,
                         "the default data folder was not found");
    }
    return use_folder(r, FSUAE_DIRECTORIES_LOOKUP_DEFAULT_DATA_DIR, r->locations.default_data_dir);
}

// FS-UAE 5's resolve: the default data directory's Paths.ini (the portable directory's in
// portable mode) is read when it exists, and a chosen data directory is the data directory,
// whatever Paths.ini it has.
static bool resolve_without_detection(resolver_t *r)
{
    fsuae_directories_result_t *result = r->result;
    result->paths_ini_status = FSUAE_DIRECTORIES_PATHS_INI_NONE;
    if (result->lookup == FSUAE_DIRECTORIES_LOOKUP_CHOSEN) {
        return resolve_values(r);
    }
    if (!join(r, result->paths_ini, r->folder, PATHS_INI_NAME)) {
        return false;
    }
    if (path_exists(result->paths_ini)) {
        return read_paths_ini(r);
    }
    return resolve_values(r);
}

static bool resolve(resolver_t *r)
{
    const fsuae_directories_input_t *input = r->input;
    fsuae_directories_result_t *result = r->result;
    if (!find_folder(r)) {
        return false;
    }
    if (result->lookup != FSUAE_DIRECTORIES_LOOKUP_CHOSEN) {
        copy_string(result->default_data_dir, FSUAE_DIRECTORIES_PATH_MAX, r->folder);
    }
    if (!input->detect) {
        return resolve_without_detection(r);
    }
    if (!join(r, result->paths_ini, r->folder, PATHS_INI_NAME)) {
        return false;
    }
    if (path_exists(result->paths_ini)) {
        return read_paths_ini(r);
    }
    if (!detect(r) || !resolve_values(r)) {
        return false;
    }
    // Detection on a chosen data directory never writes.
    if (!input->allow_write || result->lookup == FSUAE_DIRECTORIES_LOOKUP_CHOSEN) {
        result->paths_ini_status = FSUAE_DIRECTORIES_PATHS_INI_DETECTED;
        return true;
    }
    result->paths_ini_status = FSUAE_DIRECTORIES_PATHS_INI_WRITTEN;
    return write_paths_ini(r);
}

bool fsuae_directories_resolve(const fsuae_directories_input_t *input,
                               fsuae_directories_result_t *result)
{
    memset(result, 0, sizeof(*result));
    resolver_t *r = (resolver_t *)calloc(1, sizeof(resolver_t));
    if (r == NULL) {
        set_error(&result->error, FSUAE_DIRECTORIES_ERROR_OUT_OF_MEMORY, NULL, 0, "out of memory");
        return false;
    }
    r->input = input;
    r->result = result;
    r->error = &result->error;
    bool ok = resolve(r);
    free(r);
    return ok;
}

bool fsuae_directories_create_dir(const fsuae_directories_result_t *result,
                                  fsuae_directories_known_dir_t dir,
                                  fsuae_directories_error_t *error)
{
    memset(error, 0, sizeof(*error));
    const char *path = result->known_dirs[dir];
    char failed[FSUAE_DIRECTORIES_PATH_MAX];
    char message[FSUAE_DIRECTORIES_MESSAGE_MAX];
    if (!make_dirs(path, failed, sizeof(failed), message, sizeof(message))) {
        set_error(error, FSUAE_DIRECTORIES_ERROR_CREATE_DIR, path, 0, "could not create %s: %s",
                  failed, message);
        return false;
    }
    return true;
}

bool fsuae_directories_create_startup_dirs(const fsuae_directories_result_t *result,
                                           fsuae_directories_error_t *error)
{
    for (size_t i = 0; i < sizeof(startup_dirs) / sizeof(startup_dirs[0]); i++) {
        if (!fsuae_directories_create_dir(result, startup_dirs[i], error)) {
            return false;
        }
    }
    return true;
}

const char *fsuae_directories_get_key(fsuae_directories_known_dir_t dir)
{
    if ((int)dir < 0 || dir >= FSUAE_DIRECTORIES_KNOWN_DIR_COUNT) {
        return NULL;
    }
    return known_dir_infos[dir].key;
}

const char *fsuae_directories_get_folder_name(fsuae_directories_known_dir_t dir)
{
    if ((int)dir < 0 || dir >= FSUAE_DIRECTORIES_KNOWN_DIR_COUNT) {
        return NULL;
    }
    return known_dir_infos[dir].folder_name;
}

const char *fsuae_directories_get_lookup_name(fsuae_directories_lookup_t lookup)
{
    switch (lookup) {
    case FSUAE_DIRECTORIES_LOOKUP_CHOSEN:
        return "chosen";
    case FSUAE_DIRECTORIES_LOOKUP_PORTABLE:
        return "portable";
    case FSUAE_DIRECTORIES_LOOKUP_DEFAULT_DATA_DIR:
        return "default_data_dir";
    }
    return "unknown";
}

const char *fsuae_directories_get_paths_ini_status_name(fsuae_directories_paths_ini_status_t status)
{
    switch (status) {
    case FSUAE_DIRECTORIES_PATHS_INI_READ:
        return "read";
    case FSUAE_DIRECTORIES_PATHS_INI_WRITTEN:
        return "written";
    case FSUAE_DIRECTORIES_PATHS_INI_DETECTED:
        return "detected";
    case FSUAE_DIRECTORIES_PATHS_INI_NONE:
        return "none";
    }
    return "unknown";
}

const char *fsuae_directories_get_error_name(fsuae_directories_error_code_t code)
{
    switch (code) {
    case FSUAE_DIRECTORIES_ERROR_NONE:
        return "none";
    case FSUAE_DIRECTORIES_ERROR_NO_HOME_DIR:
        return "no_home_dir";
    case FSUAE_DIRECTORIES_ERROR_NO_USER_LOCATIONS:
        return "no_user_locations";
    case FSUAE_DIRECTORIES_ERROR_NO_WORKING_DIR:
        return "no_working_dir";
    case FSUAE_DIRECTORIES_ERROR_PATH_TOO_LONG:
        return "path_too_long";
    case FSUAE_DIRECTORIES_ERROR_READ_PATHS_INI:
        return "read_paths_ini";
    case FSUAE_DIRECTORIES_ERROR_INVALID_PATHS_INI:
        return "invalid_paths_ini";
    case FSUAE_DIRECTORIES_ERROR_WRITE_PATHS_INI:
        return "write_paths_ini";
    case FSUAE_DIRECTORIES_ERROR_CREATE_DIR:
        return "create_dir";
    case FSUAE_DIRECTORIES_ERROR_OUT_OF_MEMORY:
        return "out_of_memory";
    }
    return "unknown";
}

// -------------------------------------------------------------------------------------------------
// The per-user locations
// -------------------------------------------------------------------------------------------------

#ifdef _WIN32

static bool get_known_folder(REFKNOWNFOLDERID id, char *buffer, size_t size)
{
    // Without KF_FLAG_CREATE: nothing is created.
    PWSTR wide = NULL;
    if (FAILED(SHGetKnownFolderPath(id, 0, NULL, &wide))) {
        CoTaskMemFree(wide);
        return false;
    }
    bool ok = from_wide(buffer, size, wide);
    CoTaskMemFree(wide);
    return ok;
}

bool fsuae_directories_get_home_dir(void *user_data, char *buffer, size_t size)
{
    (void)user_data;
    return get_known_folder(&FOLDERID_Profile, buffer, size);
}

bool fsuae_directories_get_user_locations(void *user_data,
                                          fsuae_directories_user_locations_t *locations)
{
    (void)user_data;
    memset(locations, 0, sizeof(*locations));
    char roaming[FSUAE_DIRECTORIES_PATH_MAX];
    char local[FSUAE_DIRECTORIES_PATH_MAX];
    if (!get_known_folder(&FOLDERID_RoamingAppData, roaming, sizeof(roaming)) ||
        !get_known_folder(&FOLDERID_LocalAppData, local, sizeof(local))) {
        return false;
    }
    if (!get_known_folder(&FOLDERID_Documents, locations->documents_dir,
                          FSUAE_DIRECTORIES_PATH_MAX)) {
        locations->documents_dir[0] = '\0';
    }
    // FS-UAE Launcher's base-dir files are in Roaming, FS-UAE 3's (GLib's user config directory)
    // in Local.
    if (!join_path(locations->default_data_dir, FSUAE_DIRECTORIES_PATH_MAX, roaming, "FS-UAE") ||
        !join_path(locations->base_dir_files[0], FSUAE_DIRECTORIES_PATH_MAX, roaming,
                   "fs-uae-launcher/base-dir") ||
        !join_path(locations->base_dir_files[1], FSUAE_DIRECTORIES_PATH_MAX, roaming,
                   "fs-uae/base-dir") ||
        !join_path(locations->base_dir_files[2], FSUAE_DIRECTORIES_PATH_MAX, local,
                   "fs-uae/base-dir")) {
        return false;
    }
    locations->base_dir_file_count = 3;
    return true;
}

#else

bool fsuae_directories_get_home_dir(void *user_data, char *buffer, size_t size)
{
    (void)user_data;
    const char *home = getenv("HOME");
    return home != NULL && home[0] != '\0' && copy_string(buffer, size, home);
}

#ifndef __APPLE__

// The default data directory as SDL_GetPrefPath("", "FS-UAE") makes it: /FS-UAE appended to
// XDG_DATA_HOME whenever it is set, also when it is relative or empty, else ~/.local/share/FS-UAE.
static bool get_default_data_dir(const char *home_dir, char *out)
{
    const char *value = getenv("XDG_DATA_HOME");
    if (value == NULL) {
        return join_path(out, FSUAE_DIRECTORIES_PATH_MAX, home_dir, ".local/share/FS-UAE");
    }
    char data_home[FSUAE_DIRECTORIES_PATH_MAX];
    if (!copy_string(data_home, sizeof(data_home), value[0] ? value : "/")) {
        return false;
    }
    strip_trailing_separators(data_home);
    return join_path(out, FSUAE_DIRECTORIES_PATH_MAX, data_home, "FS-UAE");
}

// The user config directory as GLib (FS-UAE 3) and xdg-user-dir take it: XDG_CONFIG_HOME when it is
// not empty, also when it is relative, else ~/.config.
static bool get_config_dir(const char *home_dir, char *out)
{
    const char *value = getenv("XDG_CONFIG_HOME");
    if (value != NULL && value[0] != '\0') {
        if (!copy_string(out, FSUAE_DIRECTORIES_PATH_MAX, value)) {
            return false;
        }
        strip_trailing_separators(out);
        return true;
    }
    return join_path(out, FSUAE_DIRECTORIES_PATH_MAX, home_dir, ".config");
}

// Documents from user-dirs.dirs (XDG_DOCUMENTS_DIR), as xdg-user-dir finds it, or the home
// directory, which xdg-user-dir gives without it.
static bool get_documents_dir(const char *config_dir, const char *home_dir, char *out)
{
    char path[FSUAE_DIRECTORIES_PATH_MAX];
    if (!copy_string(out, FSUAE_DIRECTORIES_PATH_MAX, home_dir) ||
        !join_path(path, sizeof(path), config_dir, "user-dirs.dirs")) {
        return false;
    }
    FILE *f = fopen(path, "rb");
    if (f == NULL) {
        return true;
    }
    char line[FSUAE_DIRECTORIES_PATH_MAX];
    while (fgets(line, sizeof(line), f) != NULL) {
        const char *p = line;
        while (*p == ' ' || *p == '\t') {
            p++;
        }
        const char *prefix = "XDG_DOCUMENTS_DIR=\"";
        if (strncmp(p, prefix, strlen(prefix)) != 0) {
            continue;
        }
        p += strlen(prefix);
        const char *end = strchr(p, '"');
        if (end == NULL) {
            continue;
        }
        char value[FSUAE_DIRECTORIES_PATH_MAX];
        memcpy(value, p, (size_t)(end - p));
        value[end - p] = '\0';
        const char *rest = skip_home_name(value, "$HOME", false);
        if (rest != NULL) {
            join_path(out, FSUAE_DIRECTORIES_PATH_MAX, home_dir, rest);
        } else if (value[0] == '/') {
            copy_string(out, FSUAE_DIRECTORIES_PATH_MAX, value);
        }
        strip_trailing_separators(out);
    }
    fclose(f);
    return true;
}

#endif

bool fsuae_directories_get_user_locations(void *user_data,
                                          fsuae_directories_user_locations_t *locations)
{
    (void)user_data;
    memset(locations, 0, sizeof(*locations));
    char home_dir[FSUAE_DIRECTORIES_PATH_MAX];
    if (!fsuae_directories_get_home_dir(NULL, home_dir, sizeof(home_dir))) {
        return false;
    }
    strip_trailing_separators(home_dir);
    char config_dir[FSUAE_DIRECTORIES_PATH_MAX];
#ifdef __APPLE__
    if (!join_path(locations->default_data_dir, FSUAE_DIRECTORIES_PATH_MAX, home_dir,
                   "Library/Application Support/FS-UAE") ||
        !join_path(locations->documents_dir, FSUAE_DIRECTORIES_PATH_MAX, home_dir, "Documents") ||
        !join_path(config_dir, sizeof(config_dir), home_dir, "Library/Preferences")) {
        return false;
    }
#else
    if (!get_default_data_dir(home_dir, locations->default_data_dir) ||
        !get_config_dir(home_dir, config_dir) ||
        !get_documents_dir(config_dir, home_dir, locations->documents_dir)) {
        return false;
    }
#endif
    if (!join_path(locations->base_dir_files[0], FSUAE_DIRECTORIES_PATH_MAX, config_dir,
                   "fs-uae-launcher/base-dir") ||
        !join_path(locations->base_dir_files[1], FSUAE_DIRECTORIES_PATH_MAX, config_dir,
                   "fs-uae/base-dir")) {
        return false;
    }
    locations->base_dir_file_count = 2;
    return true;
}

#endif
