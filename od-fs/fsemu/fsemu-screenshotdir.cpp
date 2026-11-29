/*
 * The default screenshots directory (see fsemu-screenshotdir.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fsemu-screenshotdir.h"

#include <SDL3/SDL.h>

#include <string>
#include <vector>

#include "fs/path.h"

static bool fsemu_screenshotdir_is_absolute(const char *path)
{
#ifdef _WIN32
    if (FS_IsPathSeparator(path[0]) && FS_IsPathSeparator(path[1])) {
        return true;
    }
    return SDL_isalpha(path[0]) && path[1] == ':' && FS_IsPathSeparator(path[2]);
#else
    return path[0] == '/';
#endif
}

static std::vector<std::string> fsemu_screenshotdir_get_elements(const char *path)
{
    std::vector<std::string> elements;
    std::string element;
    for (const char *c = path;; c++) {
        if (*c == '\0' || FS_IsPathSeparator(*c)) {
            if (!element.empty() && element != ".") {
#ifdef _WIN32
                for (char &letter : element) {
                    letter = (char)SDL_tolower((unsigned char)letter);
                }
#endif
                elements.push_back(element);
            }
            element.clear();
            if (*c == '\0') {
                break;
            }
        } else {
            element += *c;
        }
    }
    return elements;
}

char *fsemu_screenshotdir_get_default_for(const char *pictures_dir, const char *home_dir,
                                          const char *name)
{
    bool has_pictures = pictures_dir != NULL && fsemu_screenshotdir_is_absolute(pictures_dir);
    if (has_pictures && home_dir != NULL &&
        fsemu_screenshotdir_get_elements(pictures_dir) ==
            fsemu_screenshotdir_get_elements(home_dir)) {
        has_pictures = false;
    }
    if (has_pictures) {
        return FS_JoinPath(pictures_dir, name);
    }
    if (home_dir == NULL) {
        return NULL;
    }
    return FS_JoinPath(home_dir, "Pictures", name);
}

char *fsemu_screenshotdir_get_default(const char *name)
{
    return fsemu_screenshotdir_get_default_for(SDL_GetUserFolder(SDL_FOLDER_PICTURES),
                                               SDL_GetUserFolder(SDL_FOLDER_HOME), name);
}
