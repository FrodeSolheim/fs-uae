/*
 * The UI sync waits (see fs/app/uisync.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/app/uisync.h"

#include <deque>
#include <vector>

namespace
{

struct Wait {
    void *token;
    uint64_t ui_frame;
    // Whether the UI frame has ended, and then the record it waits for.
    bool ended;
    uint64_t record_ui_frame;
};

} // namespace

struct fsapp_uisync {
    // In the order added.
    std::vector<Wait> waits;
    std::deque<fsapp_uisync_ready_t> ready;
    // The latest record shown, and its swap.
    uint64_t shown_ui_frame = 0;
    int64_t shown_swap = 0;
};

fsapp_uisync_t *fsapp_uisync_create(void)
{
    return new fsapp_uisync_t();
}

void fsapp_uisync_destroy(fsapp_uisync_t *sync)
{
    delete sync;
}

void fsapp_uisync_add(fsapp_uisync_t *sync, void *token, uint64_t ui_frame)
{
    sync->waits.push_back({token, ui_frame, false, 0});
}

// Moves the waits that have ended and whose record has been shown to the ready ones.
static void move_ready(fsapp_uisync_t *sync)
{
    std::vector<Wait> waiting;
    for (const Wait &wait : sync->waits) {
        if (wait.ended && wait.record_ui_frame <= sync->shown_ui_frame) {
            sync->ready.push_back({wait.token, wait.ui_frame, sync->shown_swap});
        } else {
            waiting.push_back(wait);
        }
    }
    sync->waits.swap(waiting);
}

void fsapp_uisync_on_ui_frame_ended(fsapp_uisync_t *sync, uint64_t ui_frame,
                                    uint64_t record_ui_frame)
{
    for (Wait &wait : sync->waits) {
        if (!wait.ended && wait.ui_frame <= ui_frame) {
            wait.ended = true;
            wait.record_ui_frame = record_ui_frame;
        }
    }
    move_ready(sync);
}

void fsapp_uisync_on_record_shown(fsapp_uisync_t *sync, uint64_t record_ui_frame, int64_t swap)
{
    if (record_ui_frame >= sync->shown_ui_frame) {
        sync->shown_ui_frame = record_ui_frame;
        sync->shown_swap = swap;
    }
    move_ready(sync);
}

bool fsapp_uisync_take_ready(fsapp_uisync_t *sync, fsapp_uisync_ready_t *ready)
{
    if (sync->ready.empty()) {
        return false;
    }
    *ready = sync->ready.front();
    sync->ready.pop_front();
    return true;
}

bool fsapp_uisync_take_waiting(fsapp_uisync_t *sync, void **token)
{
    if (sync->waits.empty()) {
        return false;
    }
    *token = sync->waits.front().token;
    sync->waits.erase(sync->waits.begin());
    return true;
}
