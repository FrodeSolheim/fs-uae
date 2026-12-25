/*
 * The free-running pacer (see fs/emu/freerun.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/emu/freerun.h"

#include <math.h>
#include <string.h>

#include <algorithm>

// ----------------------------------------------------------------------------
// The display's clock.

// A refresh period this different (as a share) is another mode, or another display.
#define FSEMU_DISPLAYCLOCK_CHANGE 0.02
// ...when it is reported this many times in a row.
#define FSEMU_DISPLAYCLOCK_CHANGED_REFRESHES 8
// How far from the grid the refreshes may be, in periods (root mean square). Times that have
// nothing to do with a grid are 0.29 from it.
#define FSEMU_DISPLAYCLOCK_MAX_SPREAD 0.2
// How well the rate must be known (its standard error, as a share): a hundredth of the tolerance.
#define FSEMU_DISPLAYCLOCK_MAX_ERROR 0.0002
// How fast a refresh's number follows those before it, rather than the times alone.
#define FSEMU_DISPLAYCLOCK_FOLLOW 0.1
// Without a refresh for this long, the grid is not known any more (and starts afresh).
#define FSEMU_DISPLAYCLOCK_MAX_AGE_NS 500000000

void fsemu_displayclock_init(fsemu_displayclock_t *clock)
{
    memset(clock, 0, sizeof(*clock));
}

void fsemu_displayclock_on_refresh(fsemu_displayclock_t *clock, int64_t refresh_ns,
                                   int64_t period_ns)
{
    if (clock->count > 0) {
        int64_t last_ns = clock->refreshes_ns[(clock->count - 1) % FSEMU_DISPLAYCLOCK_REFRESHES];
        if (refresh_ns <= last_ns) {
            return;
        }
        if (refresh_ns - last_ns > FSEMU_DISPLAYCLOCK_MAX_AGE_NS) {
            clock->count = 0;
        }
    }
    if (period_ns > 0) {
        if (clock->period_hint_ns > 0.0 &&
            fabs((double)period_ns / clock->period_hint_ns - 1.0) > FSEMU_DISPLAYCLOCK_CHANGE) {
            if (++clock->changed_count < FSEMU_DISPLAYCLOCK_CHANGED_REFRESHES) {
                return;
            }
            clock->count = 0;
        }
        clock->changed_count = 0;
        clock->period_hint_ns = (double)period_ns;
    }
    clock->refreshes_ns[clock->count % FSEMU_DISPLAYCLOCK_REFRESHES] = refresh_ns;
    clock->count++;
}

bool fsemu_displayclock_get_grid(const fsemu_displayclock_t *clock, int64_t now_ns,
                                 double mode_period_ns, fsemu_displayclock_grid_t *grid)
{
    if (clock->count < FSEMU_DISPLAYCLOCK_MIN_REFRESHES) {
        return false;
    }
    int count = (int)std::min<int64_t>(clock->count, FSEMU_DISPLAYCLOCK_REFRESHES);
    // Relative to the newest, so that the fit does not lose precision.
    int64_t newest_ns = clock->refreshes_ns[(clock->count - 1) % FSEMU_DISPLAYCLOCK_REFRESHES];
    if (now_ns - newest_ns > FSEMU_DISPLAYCLOCK_MAX_AGE_NS) {
        return false;
    }
    double times[FSEMU_DISPLAYCLOCK_REFRESHES];
    double intervals[FSEMU_DISPLAYCLOCK_REFRESHES];
    for (int i = 0; i < count; i++) {
        int64_t n = clock->count - count + i;
        times[i] = (double)(clock->refreshes_ns[n % FSEMU_DISPLAYCLOCK_REFRESHES] - newest_ns);
        if (i > 0) {
            intervals[i - 1] = times[i] - times[i - 1];
        }
    }
    double nominal = clock->period_hint_ns > 0.0 ? clock->period_hint_ns : mode_period_ns;
    if (nominal <= 0.0) {
        std::nth_element(intervals, intervals + (count - 1) / 2, intervals + count - 1);
        nominal = intervals[(count - 1) / 2];
    }
    // Each refresh's number, and the line through them.
    double numbers[FSEMU_DISPLAYCLOCK_REFRESHES];
    double mean_number = 0.0;
    double mean_time = 0.0;
    numbers[0] = 0.0;
    // Where the last refresh should have been, so that an early one after a late one is not missed.
    double expected = times[0];
    for (int i = 0; i < count; i++) {
        if (i > 0) {
            double refreshes = std::max(0.0, round((times[i] - expected) / nominal));
            numbers[i] = numbers[i - 1] + refreshes;
            expected += refreshes * nominal;
            expected += (times[i] - expected) * FSEMU_DISPLAYCLOCK_FOLLOW;
        }
        mean_number += numbers[i] / count;
        mean_time += times[i] / count;
    }
    double covariance = 0.0;
    double variance = 0.0;
    for (int i = 0; i < count; i++) {
        covariance += (numbers[i] - mean_number) * (times[i] - mean_time);
        variance += (numbers[i] - mean_number) * (numbers[i] - mean_number);
    }
    if (variance <= 0.0) {
        return false;
    }
    double period = covariance / variance;
    if (fabs(period / nominal - 1.0) > FSEMU_DISPLAYCLOCK_CHANGE) {
        return false;
    }
    double squares = 0.0;
    for (int i = 0; i < count; i++) {
        double off = times[i] - (mean_time + (numbers[i] - mean_number) * period);
        squares += off * off;
    }
    double spread = sqrt(squares / count) / period;
    if (spread > FSEMU_DISPLAYCLOCK_MAX_SPREAD ||
        spread / sqrt(variance) > FSEMU_DISPLAYCLOCK_MAX_ERROR) {
        return false;
    }
    grid->period_ns = period;
    grid->refresh_ns = (double)newest_ns + mean_time + (numbers[count - 1] - mean_number) * period;
    return true;
}

// ----------------------------------------------------------------------------
// The swap offset.

// It is raised when the time nearly all frames are ready in comes within this of it, and lowered
// when it could be this much lower.
#define FSEMU_SWAPOFFSET_RAISE_NS 200000
#define FSEMU_SWAPOFFSET_LOWER_NS 500000

void fsemu_swapoffset_init(fsemu_swapoffset_t *offset)
{
    memset(offset, 0, sizeof(*offset));
    offset->lower_frames = FSEMU_SWAPOFFSET_LOWER_FRAMES;
}

int64_t fsemu_swapoffset_add(fsemu_swapoffset_t *offset, int64_t ready_after_ns)
{
    offset->ready_ns[offset->count % FSEMU_SWAPOFFSET_FRAMES] = ready_after_ns;
    offset->count++;
    if (offset->count == 2 * FSEMU_SWAPOFFSET_FRAMES) {
        offset->count = FSEMU_SWAPOFFSET_FRAMES; // Full; the next one goes first again.
    }
    offset->frames_since_set++;
    if (offset->count < FSEMU_SWAPOFFSET_MIN_FRAMES) {
        return offset->offset_ns;
    }
    int count = std::min(offset->count, FSEMU_SWAPOFFSET_FRAMES);
    int64_t sorted[FSEMU_SWAPOFFSET_FRAMES];
    memcpy(sorted, offset->ready_ns, count * sizeof(sorted[0]));
    int nth = (count - 1) * 19 / 20;
    std::nth_element(sorted, sorted + nth, sorted + count);
    int64_t ready = sorted[nth];
    int64_t wanted = ready + FSEMU_SWAPOFFSET_MARGIN_NS;
    bool raise = offset->offset_ns == 0 || ready > offset->offset_ns - FSEMU_SWAPOFFSET_RAISE_NS;
    bool lower = offset->frames_since_set >= offset->lower_frames &&
                 wanted < offset->offset_ns - FSEMU_SWAPOFFSET_LOWER_NS;
    if (raise && offset->lowered) {
        offset->lower_frames =
            std::min(2 * offset->lower_frames, FSEMU_SWAPOFFSET_MAX_LOWER_FRAMES);
    }
    if (raise || lower) {
        offset->lowered = !raise;
        offset->offset_ns = wanted;
        offset->frames_since_set = 0;
    }
    return offset->offset_ns;
}

// ----------------------------------------------------------------------------
// The timeline.

void fsemu_freerun_init(fsemu_freerun_t *freerun)
{
    memset(freerun, 0, sizeof(*freerun));
}

// The period to run with to match the display: the whole multiple of its refresh period nearest the
// frame's, 0 when that is out of the tolerance.
static double fsemu_freerun_get_matched_period(const fsemu_freerun_t *freerun,
                                               const fsemu_freerun_input_t *input,
                                               const fsemu_displayclock_grid_t *grid)
{
    if (grid == NULL || grid->period_ns <= 0.0) {
        return 0.0;
    }
    double period = grid->period_ns;
    double refreshes = std::max(1.0, round(input->frame_period_ns / period));
    double tolerance =
        FSEMU_FREERUN_TOLERANCE + (freerun->matched ? FSEMU_FREERUN_HYSTERESIS : 0.0);
    if (fabs(refreshes * period / input->frame_period_ns - 1.0) > tolerance) {
        return 0.0;
    }
    return refreshes * period;
}

void fsemu_freerun_plan(fsemu_freerun_t *freerun, const fsemu_freerun_input_t *input,
                        fsemu_freerun_frame_t *frame)
{
    memset(frame, 0, sizeof(*frame));
    const fsemu_displayclock_grid_t *grid = input->grid;
    if (grid == NULL && input->match && freerun->matched &&
        input->now_ns - freerun->grid_ns <= FSEMU_FREERUN_HOLD_NS) {
        grid = &freerun->grid;
    }
    double matched_period = fsemu_freerun_get_matched_period(freerun, input, grid);
    freerun->matched = matched_period > 0.0;
    if (freerun->matched && input->grid != NULL) {
        freerun->grid = *input->grid;
        freerun->grid_ns = input->now_ns;
    }
    frame->matched = freerun->matched;
    frame->period_ns = freerun->matched ? matched_period : input->frame_period_ns;

    double now = (double)input->now_ns;
    if (input->warp) {
        freerun->start_ns = now;
        freerun->late_frames = 0;
        frame->start_ns = input->now_ns;
        frame->end_ns = input->now_ns;
        return;
    }
    freerun->start_ns = freerun->start_ns == 0.0 ? now : freerun->start_ns + frame->period_ns;

    if (freerun->matched && input->swap_offset_ns > 0) {
        // How far the swap is after its place in the refresh, the shorter way round.
        double refresh = grid->period_ns;
        double swap = freerun->start_ns + (double)input->swap_offset_ns;
        double after = (swap - grid->refresh_ns) / refresh - input->swap_place;
        after -= round(after);
        double steer = after * refresh * FSEMU_FREERUN_STEER_SHARE;
        freerun->start_ns -=
            std::min(std::max(steer, -FSEMU_FREERUN_MAX_STEER_NS), FSEMU_FREERUN_MAX_STEER_NS);
    }

    // More than half a frame after its planned start: behind schedule. A few frames can catch up,
    // which keeps the average rate right, but not many in a row.
    freerun->late_frames =
        now - freerun->start_ns > frame->period_ns / 2 ? freerun->late_frames + 1 : 0;
    if (freerun->late_frames >= FSEMU_FREERUN_LATE_FRAMES) {
        freerun->start_ns = now;
        freerun->late_frames = 0;
        frame->timeline_reset = true;
    }
    frame->start_ns = llround(freerun->start_ns);
    frame->end_ns = llround(freerun->start_ns + frame->period_ns);
    frame->swap_ns = input->swap_offset_ns > 0 ? frame->start_ns + input->swap_offset_ns : 0;
}
