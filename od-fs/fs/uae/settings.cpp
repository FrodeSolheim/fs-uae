/*
 * The global settings, read in C (see fs/uae/settings.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/uae/settings.h"

#include <SDL3/SDL.h>

#include <string>

#define SECTION "settings"

static std::string trim(const std::string &text)
{
    const char *space = " \t\r\n";
    size_t start = text.find_first_not_of(space);
    if (start == std::string::npos) {
        return "";
    }
    return text.substr(start, text.find_last_not_of(space) - start + 1);
}

char *fsuae_settings_read(const char *path, const char *key)
{
    size_t size;
    char *data = (char *)SDL_LoadFile(path, &size);
    if (data == NULL) {
        return NULL;
    }
    std::string text(data, size);
    SDL_free(data);
    // A byte order mark, which an editor may have added.
    if (text.compare(0, 3, "\xef\xbb\xbf") == 0) {
        text.erase(0, 3);
    }

    bool in_section = false;
    size_t start = 0;
    while (start < text.size()) {
        size_t end = text.find('\n', start);
        if (end == std::string::npos) {
            end = text.size();
        }
        std::string line = trim(text.substr(start, end - start));
        start = end + 1;
        // Comments, as Python's configparser takes them: whole lines only.
        if (line.empty() || line[0] == '#' || line[0] == ';') {
            continue;
        }
        if (line[0] == '[') {
            in_section = line == "[" SECTION "]";
            continue;
        }
        if (!in_section) {
            continue;
        }
        // configparser's delimiters: the first = or :.
        size_t delimiter = line.find_first_of("=:");
        if (delimiter == std::string::npos || trim(line.substr(0, delimiter)) != key) {
            continue;
        }
        std::string value = trim(line.substr(delimiter + 1));
        return value.empty() ? NULL : SDL_strdup(value.c_str());
    }
    return NULL;
}
