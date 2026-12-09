/*
 * Files dragged over and dropped on the host window (see fs/app/drop.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/app/drop.h"

#include "fs/app/events.h"
#include "fs/app/input.h"

// Pushes an app event with the surface under the event's position and the position in it.
static void push_with_target(const char *type, const SDL_DropEvent *drop, const char *path)
{
    float x, y;
    const void *surface = fsapp_input_find_drop_target(drop->x, drop->y, &x, &y);
    char id[32];
    if (surface != NULL) {
        SDL_snprintf(id, sizeof(id), "%llu", (unsigned long long)(uintptr_t)surface);
    }
    // Copied: SDL frees the path after the event.
    fsapp_events_push(type, path, surface != NULL ? id : NULL, 0, 0, x, y);
}

bool fsapp_drop_handle_event(const SDL_Event *event)
{
    switch (event->type) {
    case SDL_EVENT_DROP_FILE:
        if (event->drop.data != NULL) {
            SDL_Log("Dropped file: %s", event->drop.data);
            push_with_target(FSAPP_DROP_FILE_EVENT, &event->drop, event->drop.data);
        }
        return true;
    case SDL_EVENT_DROP_POSITION:
        push_with_target(FSAPP_DROP_POSITION_EVENT, &event->drop, NULL);
        return true;
    case SDL_EVENT_DROP_COMPLETE:
        fsapp_events_push(FSAPP_DROP_COMPLETE_EVENT, NULL, NULL, 0, 0, 0.0f, 0.0f);
        return true;
    case SDL_EVENT_DROP_TEXT:
    case SDL_EVENT_DROP_BEGIN:
        return true;
    default:
        return false;
    }
}
