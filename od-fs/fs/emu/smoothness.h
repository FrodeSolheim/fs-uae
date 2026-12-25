/*
 * How smoothly the emulated frames are shown: for each frame, how many of the display's refreshes
 * it was on screen for, and where in a refresh it was swapped. The right half of the performance
 * graph's simple view (fs/emu/perfgui.h) is drawn from it.
 *
 * Fed each frame's swap and what the windowing system reports: the display's refreshes (macOS), or
 * when each swap was shown (Wayland, X11). With presentations the time on screen is measured; with
 * refreshes only it is estimated, taking a frame to be shown at the first refresh after its swap.
 * (A compositor takes a window's content in a little before that, so the estimate can be a frame
 * off when a frame is swapped close to a refresh.) With neither, it is not known.
 *
 * No dependency on the GPU, SDL or other modules, so that it can be tested alone
 * (od-fs/tests/fsemu). Not thread safe.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSEMU_SMOOTHNESS_H
#define FSEMU_SMOOTHNESS_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// How many of the newest swapped frames, and of the newest refreshes, are kept.
#define FSEMU_SMOOTHNESS_FRAMES 512
#define FSEMU_SMOOTHNESS_REFRESHES 128

// How far (as a share) the display's refresh rate may be from a whole multiple of the emulated
// frame rate for every frame to be expected on screen for that many refreshes. The two then only
// drift slowly past each other, and the place of the swaps in the refresh is a line.
#define FSEMU_SMOOTHNESS_TOLERANCE 0.02

// The row of the simple view's right half: its columns, the time on screen's (a bar from the left,
// FSEMU_SMOOTHNESS_NORMAL_COLUMNS wide for the expected time) and the swap's place in the refresh
// (with the refresh in the middle).
#define FSEMU_SMOOTHNESS_WIDTH 240
#define FSEMU_SMOOTHNESS_TIME_COLUMNS 100
#define FSEMU_SMOOTHNESS_NORMAL_COLUMNS 45
#define FSEMU_SMOOTHNESS_PLACE_COLUMN 112
#define FSEMU_SMOOTHNESS_PLACE_COLUMNS (FSEMU_SMOOTHNESS_WIDTH - FSEMU_SMOOTHNESS_PLACE_COLUMN)

typedef enum {
    FSEMU_SMOOTHNESS_UNKNOWN,
    FSEMU_SMOOTHNESS_NORMAL,
    // On screen for more, or fewer, refreshes than expected, or for none.
    FSEMU_SMOOTHNESS_LONG,
    FSEMU_SMOOTHNESS_SHORT,
    FSEMU_SMOOTHNESS_NEVER,
} fsemu_smoothness_verdict_t;

typedef struct fsemu_smoothness_frame_t {
    fsemu_smoothness_verdict_t verdict;
    // Whether a verdict other than normal is the best the two rates allow (one frame in five is
    // long with 50 Hz on 60 Hz), so not a glitch.
    bool expected;
    // The refreshes it was on screen for, and how many are normal (0 when not known).
    int refreshes;
    int normal_refreshes;
    // The swap's place in the refresh: 0 at the refresh before it, up to 1 at the next one. Below 0
    // when not known, or when the rates are not close to a multiple (it then jumps about).
    double place;
} fsemu_smoothness_frame_t;

typedef struct fsemu_smoothness_summary_t {
    // The emulation's real speed: frames per second over the last half second or so (0: not known).
    double frame_rate_hz;
    // The display's refresh rate, measured when it is reported (0: not known).
    double refresh_rate_hz;
    // Whether the time on screen is known, the frames that were on screen for an unexpected time,
    // and the time they are counted over.
    bool known;
    int glitches;
    double seconds;
    // How much the swaps' distance from their frames' origins varies (from the 1st to the 99th
    // percentile).
    int64_t jitter_ns;
} fsemu_smoothness_summary_t;

typedef struct fsemu_smoothness_swap_t {
    int frame;
    int64_t swap_number;
    int64_t swap_ns;
    int64_t origin_ns;
    int64_t presented_ns;
    // The first after a pause, a session start, warp or a timeline reset: it says nothing about how
    // long the one before it was shown.
    bool restarted;
} fsemu_smoothness_swap_t;

typedef struct fsemu_smoothness_t {
    // The swaps and refreshes, in rings; counts of all that ever came.
    fsemu_smoothness_swap_t swaps[FSEMU_SMOOTHNESS_FRAMES];
    int64_t swap_count;
    int64_t refreshes_ns[FSEMU_SMOOTHNESS_REFRESHES];
    int64_t refresh_count;
    double frame_period_ns;
    // The refresh period: as told (the display's mode), and as reported with the refreshes.
    double told_period_ns;
    double reported_period_ns;
    bool has_presentations;
    bool restarted;
} fsemu_smoothness_t;

void fsemu_smoothness_init(fsemu_smoothness_t *smoothness);

// The emulated frame rate, and the display's refresh rate as its mode has it (0: not known).
void fsemu_smoothness_set_rates(fsemu_smoothness_t *smoothness, double frame_rate_hz,
                                double refresh_rate_hz);

// The display refreshed at refresh_ns, with this refresh period (0: not reported). In time order.
void fsemu_smoothness_on_refresh(fsemu_smoothness_t *smoothness, int64_t refresh_ns,
                                 int64_t period_ns);

// The emulation's time does not follow on from before (a pause, a session start, warp, a timeline
// reset).
void fsemu_smoothness_on_restart(fsemu_smoothness_t *smoothness);

// A frame was swapped (again for a repeat, which is ignored).
void fsemu_smoothness_on_swap(fsemu_smoothness_t *smoothness, int frame, int64_t swap_number,
                              int64_t swap_ns, int64_t origin_ns);

// The swap was shown at presented_ns, as the windowing system reported it.
void fsemu_smoothness_on_presented(fsemu_smoothness_t *smoothness, int64_t swap_number,
                                   int64_t presented_ns, int64_t period_ns);

// A frame that was emulated: how it was shown. It can change until the frame after it has been
// swapped and the next refreshes reported. A frame that was never swapped, between two that were,
// was never shown.
void fsemu_smoothness_get_frame(const fsemu_smoothness_t *smoothness, int frame,
                                fsemu_smoothness_frame_t *out);

// Over the newest frames (at most max_frames of those kept).
void fsemu_smoothness_get_summary(const fsemu_smoothness_t *smoothness, int max_frames,
                                  fsemu_smoothness_summary_t *summary);

// Draws the frame's row (FSEMU_SMOOTHNESS_WIDTH pixels of bytes R, G, B and A). With risk, the zone
// around the refresh where a small change decides which refresh a frame is shown at (1 ms either
// side) is marked: not with vsync, where the swaps are meant to be at the refresh.
void fsemu_smoothness_draw_row(const fsemu_smoothness_t *smoothness,
                               const fsemu_smoothness_frame_t *frame, bool risk, uint8_t *pixels);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSEMU_SMOOTHNESS_H */
