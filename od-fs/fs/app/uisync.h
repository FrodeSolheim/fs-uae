/*
 * The UI sync waits: the bookkeeping behind the automation channel's ui.sync
 * (fs/app/automation-ui.h), which replies once the state of a UI frame has been shown in a swap.
 *
 * UI frames are numbered from 1 (fsapp_surface_get_ui_frame), and each record carries the number
 * of the UI frame that handed it over. A UI frame that changes nothing hands over no record: what
 * it shows is the latest record before it. So a wait for UI frame N's state is ready once N has
 * ended and the latest record handed over by then (N's own, or the latest before it) has been shown
 * in a swap. Records are shown in the order they were handed over (one is in flight at a time), so
 * the unit keeps only the latest record shown and its swap.
 *
 * A pure unit with no SDL, clock, thread or other module, like routing (fs/app/routing.h), so that
 * its tests (od-fs/tests/fsapp) compile its source file alone. Not thread-safe: the caller locks.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSAPP_UISYNC_H
#define FSAPP_UISYNC_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct fsapp_uisync fsapp_uisync_t;

// A wait that is ready: its token, the UI frame it waited for, and the swap that showed that UI
// frame's state (the swap that showed its record, or the latest record before it; 0 when no
// record had been handed over).
typedef struct fsapp_uisync_ready {
    void *token;
    uint64_t ui_frame;
    int64_t swap;
} fsapp_uisync_ready_t;

fsapp_uisync_t *fsapp_uisync_create(void);
void fsapp_uisync_destroy(fsapp_uisync_t *sync);

// Adds a wait for the state of UI frame ui_frame (one that has not ended yet) to be shown, with a
// token that comes back when it is ready.
void fsapp_uisync_add(fsapp_uisync_t *sync, void *token, uint64_t ui_frame);

// UI frame ui_frame has ended, and the latest record handed over by then is from UI frame
// record_ui_frame (ui_frame itself when it handed one over; 0 when none has been): the waits for it
// and earlier UI frames now wait for that record, and those whose record has been shown already are
// ready.
void fsapp_uisync_on_ui_frame_ended(fsapp_uisync_t *sync, uint64_t ui_frame,
                                    uint64_t record_ui_frame);

// The record handed over by UI frame record_ui_frame has been shown in the swap: the waits for it
// are ready.
void fsapp_uisync_on_record_shown(fsapp_uisync_t *sync, uint64_t record_ui_frame, int64_t swap);

// Takes the next ready wait, in the order they became ready (and were added): returns false when
// there is none.
bool fsapp_uisync_take_ready(fsapp_uisync_t *sync, fsapp_uisync_ready_t *ready);

// Takes the next wait that is not ready (to cancel it, at quit), in the order added: returns false
// when there is none.
bool fsapp_uisync_take_waiting(fsapp_uisync_t *sync, void **token);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_UISYNC_H */
