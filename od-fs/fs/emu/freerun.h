/*
 * The free-running pacer: the emulated frames' timeline when the emulation does not follow the host
 * vertical blank with vsync. It gives each frame a planned start and end, and a planned swap, so
 * that the frames are shown evenly although the time it takes to emulate and draw them varies.
 *
 * - Exact: the timeline runs at the emulated frame rate. On a display at nearly that rate the two
 *   drift past each other, and a frame is shown for a refresh too long, or not at all, each time.
 * - Match: when the display's refreshes are known and its rate is within FSEMU_FREERUN_TOLERANCE of
 *   the emulated rate, or of a whole multiple of it, the timeline runs at the display's rate
 *   instead, and is steered so that the planned swaps are at a given place in the refresh. The
 *   swaps never wait for the display, as with vsync.
 *
 * Three parts, fed from outside: the display's clock (fsemu_displayclock_t), from the refreshes or
 * the presentations the windowing system reports; the swap offset (fsemu_swapoffset_t), how long
 * after its planned start a frame is ready to be swapped; and the timeline (fsemu_freerun_t).
 *
 * No dependency on the GPU, SDL or other modules, so that it can be tested alone
 * (od-fs/tests/fsemu). Not thread safe. Times are in nanoseconds.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSEMU_FREERUN_H
#define FSEMU_FREERUN_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// ----------------------------------------------------------------------------
// The display's clock.

// Some seconds of refreshes: with ProMotion, macOS reports them a millisecond or two early or late
// at times, so it takes many to know the rate and where the refreshes are.
#define FSEMU_DISPLAYCLOCK_REFRESHES 512
#define FSEMU_DISPLAYCLOCK_MIN_REFRESHES 30

typedef struct fsemu_displayclock_t {
    int64_t refreshes_ns[FSEMU_DISPLAYCLOCK_REFRESHES];
    // How many have come since the start (or the last change of rate).
    int64_t count;
    // The refresh period reported with them (0: none).
    double period_hint_ns;
    // Refreshes in a row reported with another period.
    int changed_count;
} fsemu_displayclock_t;

// The display's refreshes, as an even grid.
typedef struct fsemu_displayclock_grid_t {
    double period_ns;
    double refresh_ns;
} fsemu_displayclock_grid_t;

void fsemu_displayclock_init(fsemu_displayclock_t *clock);

// The display refreshed (or showed a swap) at refresh_ns, with this refresh period (0: not
// reported). Some may be missing.
void fsemu_displayclock_on_refresh(fsemu_displayclock_t *clock, int64_t refresh_ns,
                                   int64_t period_ns);

// The grid fitted to the refreshes. False when they are too few to tell the rate (the more they
// vary, the more it takes), too old at now_ns, or not even, as with adaptive sync. mode_period_ns
// is the period of the display's mode, for when none is reported (0: not known).
bool fsemu_displayclock_get_grid(const fsemu_displayclock_t *clock, int64_t now_ns,
                                 double mode_period_ns, fsemu_displayclock_grid_t *grid);

// ----------------------------------------------------------------------------
// The swap offset.

#define FSEMU_SWAPOFFSET_FRAMES 120
#define FSEMU_SWAPOFFSET_MIN_FRAMES 30
// What is added to the time nearly all frames are ready in, and how long to wait, in frames, before
// it is lowered: twice as long each time it had to be raised again after that, up to the most.
#define FSEMU_SWAPOFFSET_MARGIN_NS 1000000
#define FSEMU_SWAPOFFSET_LOWER_FRAMES 300
#define FSEMU_SWAPOFFSET_MAX_LOWER_FRAMES 9600

typedef struct fsemu_swapoffset_t {
    int64_t ready_ns[FSEMU_SWAPOFFSET_FRAMES];
    int count;
    // Frames since the offset was set, and the offset (0: not known yet).
    int frames_since_set;
    int64_t offset_ns;
    // How long to wait before lowering it, and whether it was lowered last.
    int lower_frames;
    bool lowered;
} fsemu_swapoffset_t;

void fsemu_swapoffset_init(fsemu_swapoffset_t *offset);

// A frame was ready to be swapped (its rendering finished) this long after its planned start.
// Returns the swap offset: the time that 19 in 20 of the last frames were ready in, and a margin.
// It is raised as soon as it is too short, and lowered only now and then, since each change moves
// the swaps.
int64_t fsemu_swapoffset_add(fsemu_swapoffset_t *offset, int64_t ready_after_ns);

// ----------------------------------------------------------------------------
// The timeline.

// How far (as a share) the emulation may run from its own rate to match the display's.
#define FSEMU_FREERUN_TOLERANCE 0.01
#define FSEMU_FREERUN_HYSTERESIS 0.002

// Steering: a frame's share of the distance to the place in the refresh, at most this much a
// frame (0.3 % of the speed at 60 Hz: half a refresh takes about three seconds).
#define FSEMU_FREERUN_STEER_SHARE 0.05
#define FSEMU_FREERUN_MAX_STEER_NS 50000.0

// How long to go on with the last grid that matched when there is none (a gap in the refreshes, or
// some that are too uneven).
#define FSEMU_FREERUN_HOLD_NS 5000000000

// Frames in a row that start more than half a period late before the timeline starts again.
#define FSEMU_FREERUN_LATE_FRAMES 10

typedef struct fsemu_freerun_input_t {
    int64_t now_ns;
    // The emulated frame period.
    double frame_period_ns;
    // The swap offset, 0 for no planned swaps (swap as soon as ready).
    int64_t swap_offset_ns;
    // Whether to match the display (else exact), its refreshes (NULL: not known now), and the place
    // in the refresh to swap at (0 to 1 from one refresh to the next).
    bool match;
    const fsemu_displayclock_grid_t *grid;
    double swap_place;
    // Not paced: the frame starts now.
    bool warp;
} fsemu_freerun_input_t;

typedef struct fsemu_freerun_frame_t {
    int64_t start_ns;
    int64_t end_ns;
    // 0 for none.
    int64_t swap_ns;
    // The period the timeline runs with: the frame's, or the display's when it is matched.
    double period_ns;
    bool matched;
    // The timeline started again from now (the frames were late too many times in a row).
    bool timeline_reset;
} fsemu_freerun_frame_t;

typedef struct fsemu_freerun_t {
    // The last frame's planned start (0: none).
    double start_ns;
    bool matched;
    int late_frames;
    // The last grid that matched, and when.
    fsemu_displayclock_grid_t grid;
    int64_t grid_ns;
} fsemu_freerun_t;

void fsemu_freerun_init(fsemu_freerun_t *freerun);

// The next frame's plan.
void fsemu_freerun_plan(fsemu_freerun_t *freerun, const fsemu_freerun_input_t *input,
                        fsemu_freerun_frame_t *frame);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSEMU_FREERUN_H */
