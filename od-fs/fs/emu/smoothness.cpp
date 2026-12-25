/*
 * How smoothly the emulated frames are shown (see fs/emu/smoothness.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/emu/smoothness.h"

#include <math.h>
#include <string.h>

#include <algorithm>

#define FSEMU_SMOOTHNESS_NS_PER_SECOND 1e9

// The refresh rate is measured over at least this many refreshes.
#define FSEMU_SMOOTHNESS_MEASURED_REFRESHES 30

// The frames the emulation's speed is measured over.
#define FSEMU_SMOOTHNESS_SPEED_FRAMES 30

// ----------------------------------------------------------------------------
// The rings.

static const fsemu_smoothness_swap_t *fsemu_smoothness_swap_at(const fsemu_smoothness_t *s,
                                                               int64_t n)
{
    return &s->swaps[n % FSEMU_SMOOTHNESS_FRAMES];
}

static int64_t fsemu_smoothness_first_swap(const fsemu_smoothness_t *s)
{
    return std::max<int64_t>(0, s->swap_count - FSEMU_SMOOTHNESS_FRAMES);
}

static int64_t fsemu_smoothness_refresh_at(const fsemu_smoothness_t *s, int64_t n)
{
    return s->refreshes_ns[n % FSEMU_SMOOTHNESS_REFRESHES];
}

static int64_t fsemu_smoothness_first_refresh(const fsemu_smoothness_t *s)
{
    return std::max<int64_t>(0, s->refresh_count - FSEMU_SMOOTHNESS_REFRESHES);
}

// The refresh period: measured over the refreshes kept, else as reported with them, else as told.
// 0 when not known.
static double fsemu_smoothness_get_period_ns(const fsemu_smoothness_t *s)
{
    double period = s->reported_period_ns > 0.0 ? s->reported_period_ns : s->told_period_ns;
    int64_t first = fsemu_smoothness_first_refresh(s);
    if (period > 0.0 && s->refresh_count - first >= FSEMU_SMOOTHNESS_MEASURED_REFRESHES) {
        // Some may be missing (presentations come once per swap), so they are counted by the time.
        double time = (double)(fsemu_smoothness_refresh_at(s, s->refresh_count - 1) -
                               fsemu_smoothness_refresh_at(s, first));
        double count = round(time / period);
        if (count >= 1.0 && fabs(time / count / period - 1.0) < FSEMU_SMOOTHNESS_TOLERANCE) {
            return time / count;
        }
    }
    return period;
}

// The last refresh at or before time_ns: from the nearest one reported, in whole periods (one may
// be missing, or not reported yet). False when none is known.
static bool fsemu_smoothness_get_refresh_before(const fsemu_smoothness_t *s, double period,
                                                int64_t time_ns, double *refresh_ns)
{
    if (s->refresh_count == 0 || period <= 0.0) {
        return false;
    }
    int64_t n = s->refresh_count - 1;
    int64_t first = fsemu_smoothness_first_refresh(s);
    while (n > first && fsemu_smoothness_refresh_at(s, n) > time_ns) {
        n--;
    }
    double anchor = (double)fsemu_smoothness_refresh_at(s, n);
    *refresh_ns = anchor + floor(((double)time_ns - anchor) / period) * period;
    return true;
}

// The whole multiple of the frame rate that the refresh rate is close to, 0 for none.
static int fsemu_smoothness_get_multiple(const fsemu_smoothness_t *s, double period)
{
    if (period <= 0.0 || s->frame_period_ns <= 0.0) {
        return 0;
    }
    double ratio = s->frame_period_ns / period;
    double multiple = round(ratio);
    if (multiple < 1.0 || fabs(ratio / multiple - 1.0) > FSEMU_SMOOTHNESS_TOLERANCE) {
        return 0;
    }
    return (int)multiple;
}

// ----------------------------------------------------------------------------
// Feeding.

void fsemu_smoothness_init(fsemu_smoothness_t *s)
{
    memset(s, 0, sizeof(*s));
    s->restarted = true;
}

void fsemu_smoothness_set_rates(fsemu_smoothness_t *s, double frame_rate_hz, double refresh_rate_hz)
{
    s->frame_period_ns = frame_rate_hz > 0.0 ? FSEMU_SMOOTHNESS_NS_PER_SECOND / frame_rate_hz : 0.0;
    s->told_period_ns =
        refresh_rate_hz > 0.0 ? FSEMU_SMOOTHNESS_NS_PER_SECOND / refresh_rate_hz : 0.0;
}

void fsemu_smoothness_on_refresh(fsemu_smoothness_t *s, int64_t refresh_ns, int64_t period_ns)
{
    if (refresh_ns == 0 || (s->refresh_count > 0 &&
                            refresh_ns <= fsemu_smoothness_refresh_at(s, s->refresh_count - 1))) {
        return;
    }
    if (period_ns > 0) {
        if (s->reported_period_ns > 0.0 &&
            fabs((double)period_ns / s->reported_period_ns - 1.0) > FSEMU_SMOOTHNESS_TOLERANCE) {
            // Another mode, or another display: the refreshes before say nothing about it.
            s->refresh_count = 0;
        }
        s->reported_period_ns = (double)period_ns;
    }
    s->refreshes_ns[s->refresh_count % FSEMU_SMOOTHNESS_REFRESHES] = refresh_ns;
    s->refresh_count++;
}

void fsemu_smoothness_on_restart(fsemu_smoothness_t *s)
{
    s->restarted = true;
}

void fsemu_smoothness_on_swap(fsemu_smoothness_t *s, int frame, int64_t swap_number,
                              int64_t swap_ns, int64_t origin_ns)
{
    if (swap_ns == 0 ||
        (s->swap_count > 0 && fsemu_smoothness_swap_at(s, s->swap_count - 1)->frame >= frame)) {
        return;
    }
    fsemu_smoothness_swap_t *swap = &s->swaps[s->swap_count % FSEMU_SMOOTHNESS_FRAMES];
    memset(swap, 0, sizeof(*swap));
    swap->frame = frame;
    swap->swap_number = swap_number;
    swap->swap_ns = swap_ns;
    swap->origin_ns = origin_ns;
    swap->restarted = s->restarted;
    s->restarted = false;
    s->swap_count++;
}

void fsemu_smoothness_on_presented(fsemu_smoothness_t *s, int64_t swap_number, int64_t presented_ns,
                                   int64_t period_ns)
{
    if (swap_number <= 0 || presented_ns == 0) {
        return;
    }
    s->has_presentations = true;
    fsemu_smoothness_on_refresh(s, presented_ns, period_ns);
    for (int64_t n = s->swap_count - 1; n >= fsemu_smoothness_first_swap(s); n--) {
        fsemu_smoothness_swap_t *swap = &s->swaps[n % FSEMU_SMOOTHNESS_FRAMES];
        if (swap->swap_number <= swap_number) {
            if (swap->swap_number == swap_number) {
                swap->presented_ns = presented_ns;
            }
            return;
        }
    }
}

// ----------------------------------------------------------------------------
// The verdicts.

// How many refreshes swap n was on screen for, -1 when not known (yet).
static int fsemu_smoothness_get_refreshes(const fsemu_smoothness_t *s, double period, int64_t n)
{
    if (period <= 0.0) {
        return -1;
    }
    const fsemu_smoothness_swap_t *swap = fsemu_smoothness_swap_at(s, n);
    if (s->has_presentations) {
        for (int64_t next = n + 1; next < s->swap_count; next++) {
            const fsemu_smoothness_swap_t *after = fsemu_smoothness_swap_at(s, next);
            if (after->restarted) {
                return -1;
            }
            if (after->presented_ns != 0) {
                return swap->presented_ns == 0
                           ? 0
                           : (int)lround((double)(after->presented_ns - swap->presented_ns) /
                                         period);
            }
        }
        return -1;
    }
    if (n + 1 >= s->swap_count || fsemu_smoothness_swap_at(s, n + 1)->restarted) {
        return -1;
    }
    double from, to;
    if (!fsemu_smoothness_get_refresh_before(s, period, swap->swap_ns, &from) ||
        !fsemu_smoothness_get_refresh_before(s, period, fsemu_smoothness_swap_at(s, n + 1)->swap_ns,
                                             &to)) {
        return -1;
    }
    return (int)lround((to - from) / period);
}

// The verdict on a number of refreshes (0 for a frame that was never swapped).
static void fsemu_smoothness_judge(const fsemu_smoothness_t *s, double period, int refreshes,
                                   fsemu_smoothness_frame_t *out)
{
    if (refreshes < 0 || period <= 0.0 || s->frame_period_ns <= 0.0) {
        return;
    }
    int multiple = fsemu_smoothness_get_multiple(s, period);
    int least = (int)floor(s->frame_period_ns / period);
    int normal = multiple > 0 ? multiple : std::max(1, least);
    out->refreshes = refreshes;
    out->normal_refreshes = normal;
    if (refreshes == normal) {
        out->verdict = FSEMU_SMOOTHNESS_NORMAL;
    } else if (refreshes == 0) {
        out->verdict = FSEMU_SMOOTHNESS_NEVER;
    } else {
        out->verdict = refreshes > normal ? FSEMU_SMOOTHNESS_LONG : FSEMU_SMOOTHNESS_SHORT;
    }
    // Rates that are no multiple of each other: both whole numbers around the ratio are expected.
    out->expected = multiple == 0 && (refreshes == least || refreshes == least + 1);
}

void fsemu_smoothness_get_frame(const fsemu_smoothness_t *s, int frame,
                                fsemu_smoothness_frame_t *out)
{
    memset(out, 0, sizeof(*out));
    out->place = -1.0;
    double period = fsemu_smoothness_get_period_ns(s);
    for (int64_t n = s->swap_count - 1; n >= fsemu_smoothness_first_swap(s); n--) {
        const fsemu_smoothness_swap_t *swap = fsemu_smoothness_swap_at(s, n);
        if (swap->frame > frame) {
            continue;
        }
        if (swap->frame < frame) {
            // Between this swap and the next one, without a swap of its own.
            if (n + 1 < s->swap_count && !fsemu_smoothness_swap_at(s, n + 1)->restarted) {
                fsemu_smoothness_judge(s, period, 0, out);
            }
            return;
        }
        fsemu_smoothness_judge(s, period, fsemu_smoothness_get_refreshes(s, period, n), out);
        double refresh_ns;
        if (fsemu_smoothness_get_multiple(s, period) > 0 &&
            fsemu_smoothness_get_refresh_before(s, period, swap->swap_ns, &refresh_ns)) {
            out->place = std::min(((double)swap->swap_ns - refresh_ns) / period, 0.999999);
        }
        return;
    }
}

void fsemu_smoothness_get_summary(const fsemu_smoothness_t *s, int max_frames,
                                  fsemu_smoothness_summary_t *summary)
{
    memset(summary, 0, sizeof(*summary));
    double period = fsemu_smoothness_get_period_ns(s);
    summary->refresh_rate_hz = period > 0.0 ? FSEMU_SMOOTHNESS_NS_PER_SECOND / period : 0.0;
    if (s->swap_count == 0) {
        return;
    }
    // From the newest swap back to the first one that followed on from the one before it.
    int64_t last = s->swap_count - 1;
    int64_t first = last;
    int newest_frame = fsemu_smoothness_swap_at(s, last)->frame;
    while (first > fsemu_smoothness_first_swap(s) &&
           !fsemu_smoothness_swap_at(s, first)->restarted &&
           newest_frame - fsemu_smoothness_swap_at(s, first - 1)->frame < max_frames) {
        first--;
    }
    const fsemu_smoothness_swap_t *oldest = fsemu_smoothness_swap_at(s, first);
    const fsemu_smoothness_swap_t *newest = fsemu_smoothness_swap_at(s, last);
    summary->seconds = (double)(newest->swap_ns - oldest->swap_ns) / FSEMU_SMOOTHNESS_NS_PER_SECOND;

    int64_t speed_from = std::max(first, last - FSEMU_SMOOTHNESS_SPEED_FRAMES);
    const fsemu_smoothness_swap_t *from = fsemu_smoothness_swap_at(s, speed_from);
    if (newest->origin_ns > from->origin_ns && from->origin_ns != 0) {
        summary->frame_rate_hz = (newest->frame - from->frame) * FSEMU_SMOOTHNESS_NS_PER_SECOND /
                                 (double)(newest->origin_ns - from->origin_ns);
    }

    int64_t distances[FSEMU_SMOOTHNESS_FRAMES];
    int count = 0;
    for (int64_t n = first; n <= last; n++) {
        const fsemu_smoothness_swap_t *swap = fsemu_smoothness_swap_at(s, n);
        if (swap->origin_ns != 0) {
            distances[count++] = swap->swap_ns - swap->origin_ns;
        }
        if (n == last) {
            break;
        }
        fsemu_smoothness_frame_t frame = {};
        fsemu_smoothness_judge(s, period, fsemu_smoothness_get_refreshes(s, period, n), &frame);
        if (frame.verdict != FSEMU_SMOOTHNESS_UNKNOWN) {
            summary->known = true;
        }
        if (frame.verdict > FSEMU_SMOOTHNESS_NORMAL && !frame.expected) {
            summary->glitches++;
        }
        // The frames between this swap and the next, which were never swapped.
        int missing = fsemu_smoothness_swap_at(s, n + 1)->frame - swap->frame - 1;
        fsemu_smoothness_frame_t never = {};
        fsemu_smoothness_judge(s, period, 0, &never);
        if (never.verdict == FSEMU_SMOOTHNESS_NEVER && !never.expected) {
            summary->glitches += missing;
        }
    }
    if (count > 0) {
        std::sort(distances, distances + count);
        summary->jitter_ns = distances[(count - 1) * 99 / 100] - distances[(count - 1) / 100];
    }
}

// ----------------------------------------------------------------------------
// Drawing.

static void fsemu_smoothness_put(uint8_t *pixels, int x, uint32_t rgb)
{
    pixels[x * 4] = (uint8_t)(rgb >> 16);
    pixels[x * 4 + 1] = (uint8_t)(rgb >> 8);
    pixels[x * 4 + 2] = (uint8_t)rgb;
    pixels[x * 4 + 3] = 0xff;
}

#define FSEMU_SMOOTHNESS_BACKGROUND 0x0a0a0a
#define FSEMU_SMOOTHNESS_GAP 0x1c1c1c
#define FSEMU_SMOOTHNESS_NORMAL_COLOR 0x78808a
#define FSEMU_SMOOTHNESS_LONG_COLOR 0xffb020
#define FSEMU_SMOOTHNESS_LONG_EXPECTED_COLOR 0x8a6a30
#define FSEMU_SMOOTHNESS_SHORT_COLOR 0x409cff
#define FSEMU_SMOOTHNESS_SHORT_EXPECTED_COLOR 0x36587e
#define FSEMU_SMOOTHNESS_NEVER_COLOR 0xeb3c3c
#define FSEMU_SMOOTHNESS_NEVER_EXPECTED_COLOR 0x702828
#define FSEMU_SMOOTHNESS_RISK_COLOR 0x3e1a1a
#define FSEMU_SMOOTHNESS_REFRESH_COLOR 0x00c8d2
#define FSEMU_SMOOTHNESS_SWAP_COLOR 0xf0f0f0

// The zone either side of the refresh that is marked as risky.
#define FSEMU_SMOOTHNESS_RISK_NS 1e6

static uint32_t fsemu_smoothness_get_color(const fsemu_smoothness_frame_t *frame)
{
    switch (frame->verdict) {
    case FSEMU_SMOOTHNESS_LONG:
        return frame->expected ? FSEMU_SMOOTHNESS_LONG_EXPECTED_COLOR : FSEMU_SMOOTHNESS_LONG_COLOR;
    case FSEMU_SMOOTHNESS_SHORT:
        return frame->expected ? FSEMU_SMOOTHNESS_SHORT_EXPECTED_COLOR
                               : FSEMU_SMOOTHNESS_SHORT_COLOR;
    case FSEMU_SMOOTHNESS_NEVER:
        return frame->expected ? FSEMU_SMOOTHNESS_NEVER_EXPECTED_COLOR
                               : FSEMU_SMOOTHNESS_NEVER_COLOR;
    default:
        return FSEMU_SMOOTHNESS_NORMAL_COLOR;
    }
}

void fsemu_smoothness_draw_row(const fsemu_smoothness_t *s, const fsemu_smoothness_frame_t *frame,
                               bool risk, uint8_t *pixels)
{
    for (int x = 0; x < FSEMU_SMOOTHNESS_WIDTH; x++) {
        bool gap = x >= FSEMU_SMOOTHNESS_TIME_COLUMNS && x < FSEMU_SMOOTHNESS_PLACE_COLUMN;
        fsemu_smoothness_put(pixels, x, gap ? FSEMU_SMOOTHNESS_GAP : FSEMU_SMOOTHNESS_BACKGROUND);
    }
    if (frame->verdict != FSEMU_SMOOTHNESS_UNKNOWN) {
        int width =
            frame->verdict == FSEMU_SMOOTHNESS_NEVER
                ? FSEMU_SMOOTHNESS_TIME_COLUMNS
                : FSEMU_SMOOTHNESS_NORMAL_COLUMNS * frame->refreshes / frame->normal_refreshes;
        uint32_t color = fsemu_smoothness_get_color(frame);
        for (int x = 0; x < width && x < FSEMU_SMOOTHNESS_TIME_COLUMNS; x++) {
            fsemu_smoothness_put(pixels, x, color);
        }
    }
    if (frame->place < 0.0) {
        return;
    }
    const int middle = FSEMU_SMOOTHNESS_PLACE_COLUMN + FSEMU_SMOOTHNESS_PLACE_COLUMNS / 2;
    double period = fsemu_smoothness_get_period_ns(s);
    if (risk && period > 0.0) {
        int half = (int)lround(FSEMU_SMOOTHNESS_RISK_NS / period * FSEMU_SMOOTHNESS_PLACE_COLUMNS);
        half = std::min(half, FSEMU_SMOOTHNESS_PLACE_COLUMNS / 2 - 1);
        for (int x = middle - half; x <= middle + half; x++) {
            fsemu_smoothness_put(pixels, x, FSEMU_SMOOTHNESS_RISK_COLOR);
        }
    }
    fsemu_smoothness_put(pixels, middle, FSEMU_SMOOTHNESS_REFRESH_COLOR);
    double place = frame->place + 0.5 < 1.0 ? frame->place + 0.5 : frame->place - 0.5;
    int x = FSEMU_SMOOTHNESS_PLACE_COLUMN + (int)(place * FSEMU_SMOOTHNESS_PLACE_COLUMNS);
    fsemu_smoothness_put(pixels, x, FSEMU_SMOOTHNESS_SWAP_COLOR);
    fsemu_smoothness_put(pixels, x > FSEMU_SMOOTHNESS_PLACE_COLUMN ? x - 1 : x + 1,
                         FSEMU_SMOOTHNESS_SWAP_COLOR);
}
