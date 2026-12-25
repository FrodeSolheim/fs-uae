// ----------------------------------------------------------------------------
// FSEMU library; Copyright (c) 2011-2021 Frode Solheim. See the file COPYING.
// ----------------------------------------------------------------------------

#define FSEMU_INTERNAL
#include "fs/emu/perfgui.h"

#include <stdint.h>
#include <string.h>

#include "fs/app/adornment.h"
#include "fs/app/color.h"
#include "fs/app/events.h"
#include "fs/app/main.h"
#include "fs/app/mainthread.h"
#include "fs/app/time.h"
#include "fs/trace.h"
#include "fs/emu/audio.h"
#include "fs/emu/audioring.h"
#include "fs/emu/audiostrip.h"
#include "fs/emu/frame.h"
#include "fs/emu/frameinfo.h"
#include "fs/emu/graphrows.h"
#include "fs/emu/mainloop.h"
#include "fs/emu/module.h"
#include "fs/emu/option.h"
#include "fs/emu/smoothness.h"
#include "fs/emu/stripe.h"
#include "fs/emu/video.h"

// The graph is one 480 x 360 image: the left half is the video part (the rows, fs/emu/graphrows.h,
// one row per emulated frame), the right half the audio strip, with each frame's audio in the same
// row as its video. Each half is the content of an adornment (fs/app/adornment.h), drawn by fsapp
// from its own texture, so the halves do not blend into each other with the linear filter.
//
// The image is premultiplied, since the detailed graph's adornments are translucent. The sidebars'
// adornments are opaque, and fsapp ignores their alpha: the sidebars' premultiplied white with
// alpha a is then the grey a, which is how FS-UAE 4 drew them (blended over its black bars), and
// transparent is black.

#define FSEMU_PERFGUI_IMAGE_WIDTH (2 * FSEMU_GRAPHROWS_WIDTH)
#define FSEMU_PERFGUI_IMAGE_HEIGHT FSEMU_GRAPHROWS_HEIGHT
#define FSEMU_PERFGUI_STRIDE (FSEMU_PERFGUI_IMAGE_WIDTH * 4)

static_assert(FSEMU_AUDIOSTRIP_WIDTH == FSEMU_GRAPHROWS_WIDTH,
              "the audio strip is the image's half");
static_assert(FSEMU_SMOOTHNESS_WIDTH == FSEMU_GRAPHROWS_WIDTH,
              "the simple view's right half is the image's half");

// The simple view's numbers: a box above each strip with lines of label and value, in SDL's debug
// font (8 x 8 pixels a character) scaled by whole steps of the strip's width, so that they are
// sharp at any size (the strips' image is stretched). Drawn again this often.
#define FSEMU_PERFGUI_NUMBERS_LINES 5
#define FSEMU_PERFGUI_NUMBERS_LENGTH 21
#define FSEMU_PERFGUI_NUMBERS_LINE_HEIGHT 12
#define FSEMU_PERFGUI_NUMBERS_PADDING 6
#define FSEMU_PERFGUI_NUMBERS_HEIGHT                                                               \
    (FSEMU_PERFGUI_NUMBERS_LINES * FSEMU_PERFGUI_NUMBERS_LINE_HEIGHT +                             \
     2 * FSEMU_PERFGUI_NUMBERS_PADDING)
#define FSEMU_PERFGUI_NUMBERS_PERIOD_NS (SDL_NS_PER_SECOND / 2)

// When a swap is taken in for the display, after the refresh: the windowing system then decides at
// which refresh the frame is shown, where that is estimated from the refreshes.
// REVIEW: Measured on one Mac at 60 Hz in a window (od-fs/Docs/Development/macOS rendering
// notes.md, The edge).
#ifdef __APPLE__
#define FSEMU_PERFGUI_TAKEN_IN_NS 450000
#else
#define FSEMU_PERFGUI_TAKEN_IN_NS 0
#endif

// The swaps before the newest whose time on screen can still change, so that their rows are drawn
// again (presentations are reported a few swaps later).
#define FSEMU_PERFGUI_UNSETTLED_ROWS 6

// The detailed graph, where it lies over the picture, is scaled by whole steps of the window's
// height in pixels (1 at 1080p, 2 at 4K), the image's columns one pixel wide at 1080p.
#define FSEMU_PERFGUI_STEP_HEIGHT 1080

// The mode when the performance_gui option does not set one.
#define FSEMU_PERFGUI_DEFAULT_MODE FSEMU_PERFGUI_MODE_OFF

// No last frame fed to the rows yet (since the graph was turned on).
#define FSEMU_PERFGUI_NO_FRAME INT32_MIN

// ----------------------------------------------------------------------------

int fsemu_perfgui_log_level = SDL_LOG_PRIORITY_INFO;

// The mode (fsemu_perfgui_mode_t), changed from any thread (the Mod+O shortcut, the UI
// thread's config), and read on the main loop's two sides.
static SDL_AtomicInt fsemu_perfgui_mode_value;

// The graph's adornments (left: video, right: audio), created, destroyed and committed to by the
// frame hook (host window side), behind the lock.
static SDL_Mutex *fsemu_perfgui_lock;
static fsapp_adornment_t *fsemu_perfgui_adornments[2];
// The simple view's numbers above them (NULL in the other modes).
static fsapp_adornment_t *fsemu_perfgui_numbers[2];
// The mode the adornments were created for, behind the lock.
static fsemu_perfgui_mode_t fsemu_perfgui_adornments_mode;

// The graph's state, behind the lock: the swapped hook (drawing side) feeds the rows, and the frame
// hook (host window side) draws the changed rows into the image and commits them. The commit is on
// the host window side, since fsapp takes committed content in with the next snapshot, which the
// host window side writes after its frame hooks: in render thread mode, content committed by the
// swapped hook would reach only the snapshot after the one the render thread takes at once after
// its swap, so it would be taken in a frame later, and the graph could commit only every other
// frame (until it was taken in, the image must not change).
static struct {
    bool initialized;
    // The audio strip's palette (fs/emu/audiostrip.h) for the mode, NULL before the first.
    const fsemu_audiostrip_palette_t *audio_palette;
    // The rate feed-forward the audio strip's header shows (in tenths of a ppm, as it is shown),
    // INT64_MIN when the header has not been drawn.
    int64_t header_tenths;

    // The image (the content of both adornments) and the video part's rows.
    uint8_t image[FSEMU_PERFGUI_IMAGE_HEIGHT * FSEMU_PERFGUI_STRIDE];
    fsemu_graphrows_t rows;
    // Whether the rows are fed (the graph is on), whether they have been since the process started,
    // and whether they started then (with the session's first frames).
    bool active;
    bool started;
    bool from_session_start;
    // The newest frame fed to the rows, and whether the rows were told of a pause.
    int last_frame;
    bool paused;
    // The next frame whose stripe (fs/emu/stripe.h) is given to its row, and room for its spans.
    int next_stripe_frame;
    fsemu_stripe_span_t stripe_spans[FSEMU_STRIPE_MAX_SPANS];
    // Set when new adornments are created: the whole image is committed to them.
    bool commit_all;

    // The simple view: how the frames were shown, the display's refresh rate as its mode has it,
    // and when the numbers were last drawn (0 for never), for which width.
    fsemu_smoothness_t smoothness;
    double refresh_rate_hz;
    int64_t numbers_drawn_ns;
    int numbers_width;
} fsemu_perfgui;

// Sets the rows' and the audio strip's palettes for the mode. Changing them draws all rows again.
static void fsemu_perfgui_set_colors(int color_set)
{
    bool sidebars = color_set == FSEMU_PERFGUI_MODE_SIDEBARS;
    fsemu_graphrows_set_palette(&fsemu_perfgui.rows, sidebars ? &fsemu_graphrows_sidebars_palette
                                                              : &fsemu_graphrows_detailed_palette);
    const fsemu_audiostrip_palette_t *audio_palette =
        sidebars ? &fsemu_audiostrip_sidebars_palette : &fsemu_audiostrip_detailed_palette;
    if (fsemu_perfgui.audio_palette != audio_palette) {
        fsemu_perfgui.audio_palette = audio_palette;
        fsemu_perfgui.header_tenths = INT64_MIN;
    }
}

// ----------------------------------------------------------------------------
// The audio strip.

static void fsemu_perfgui_fill_audio_row(uint8_t *row, const void *color)
{
    for (int x = 0; x < FSEMU_GRAPHROWS_WIDTH; x++) {
        memcpy(row + x * 4, color, 4);
    }
}

// Draws the audio row of frame into row (the start of the image row's right half) from the frame's
// audio statistics (fs/emu/audiostrip.h).
static void fsemu_perfgui_draw_audio_row(int frame, uint8_t *row)
{
    fsemu_audio_frame_stats_t stats;
    fsemu_audio_frame_stats(frame, &stats);

    fsemu_audiostrip_frame_t strip = {};
    if (fsemu_audio_frequency()) {
        // The newly written part includes what the emulator has not written to the audio ring
        // buffer yet (Paula's partly filled buffer).
        strip.newly_written_ns = fsemu_audio_bytes_to_ns(stats.recent_bytes + stats.pending_bytes);
        strip.ring_buffer_ns = fsemu_audio_bytes_to_ns(stats.buffer_bytes - stats.recent_bytes);
        strip.in_flight_ns = fsemu_audio_bytes_to_ns(stats.in_flight_bytes);
        strip.minimum_ns = fsemu_audio_bytes_to_ns(stats.min_buffer_bytes);
        strip.average_ns = stats.avg_latency_ns;
        strip.target_ns = stats.target_latency_ns;
        strip.ceiling_ns = stats.target_latency_ns * FSEMU_AUDIORING_CEILING_FACTOR;
    }
    strip.drift_correction_ppb = stats.drift_correction_ppb;
    strip.frozen = stats.rate_adjustment_frozen;
    strip.underruns = stats.underruns;
    strip.overruns = stats.overruns;
    fsemu_audiostrip_draw_row(fsemu_perfgui.audio_palette, &strip, row);
}

// Draws the right half's row of the simple view: how the frame was shown.
static void fsemu_perfgui_draw_smoothness_row(int frame, uint8_t *row)
{
    fsemu_smoothness_frame_t shown = {};
    shown.place = -1.0;
    if (!FSEMU_FRAMEINFO(frame).frame_warp) {
        fsemu_smoothness_get_frame(&fsemu_perfgui.smoothness, frame, &shown);
    }
    fsemu_smoothness_draw_row(&fsemu_perfgui.smoothness, &shown, !fsemu_video_vsync(), row);
}

// Draws the audio half of count image rows from first, wrapping from the last row to the first:
// each frame's audio in its video row (in the simple view, how the frame was shown instead), the
// cursor after the newest row, and nothing in the others.
// The header's rows (at the top) are drawn too, and the header must then be drawn over them. The
// audio statistics are kept for the last 256 frames, so older rows (drawn again after a palette
// change) get none.
static void fsemu_perfgui_draw_audio_rows(int first, int count)
{
    fsemu_graphrows_t *rows = &fsemu_perfgui.rows;
    bool simple = fsemu_perfgui_adornments_mode == FSEMU_PERFGUI_MODE_SIMPLE;
    int newest_row = fsemu_graphrows_get_newest_row(rows);
    int newest_frame = fsemu_graphrows_get_row_frame(rows, newest_row);
    int cursor_row = newest_row >= 0 ? (newest_row + 1) % FSEMU_PERFGUI_IMAGE_HEIGHT : -1;
    for (int i = 0; i < count; i++) {
        int y = (first + i) % FSEMU_PERFGUI_IMAGE_HEIGHT;
        uint8_t *row = fsemu_perfgui.image + y * FSEMU_PERFGUI_STRIDE + FSEMU_GRAPHROWS_WIDTH * 4;
        int frame = fsemu_graphrows_get_row_frame(rows, y);
        if (frame >= 0 && frame > newest_frame - (FSEMU_FRAMEINFO_COUNT - 16)) {
            if (simple) {
                fsemu_perfgui_draw_smoothness_row(frame, row);
            } else {
                fsemu_perfgui_draw_audio_row(frame, row);
            }
        } else if (frame >= 0) {
            fsemu_perfgui_fill_audio_row(row, &fsemu_perfgui.audio_palette->background);
        } else if (y == cursor_row) {
            fsemu_perfgui_fill_audio_row(row, &rows->palette->cursor);
        } else {
            static const uint8_t transparent[4] = {0, 0, 0, 0};
            fsemu_perfgui_fill_audio_row(row, transparent);
        }
    }
}

// The audio strip's header shows the rate feed-forward of the newest frame, over the audio of the
// image's top rows: draws those rows and it again when what it shows has changed (or when forced:
// after those rows were drawn), and returns whether it did.
static bool fsemu_perfgui_draw_audio_header(bool force)
{
    fsemu_graphrows_t *rows = &fsemu_perfgui.rows;
    int newest_frame = fsemu_graphrows_get_row_frame(rows, fsemu_graphrows_get_newest_row(rows));
    int ppb = 0;
    if (newest_frame >= 0) {
        fsemu_audio_frame_stats_t stats;
        fsemu_audio_frame_stats(newest_frame, &stats);
        ppb = stats.rate_feed_forward_ppb;
    }
    int64_t tenths = fsemu_audiostrip_get_rate_feed_forward_tenths(ppb);
    if (!force && tenths == fsemu_perfgui.header_tenths) {
        return false;
    }
    // The rows first: a shorter text's box leaves part of a longer one's.
    fsemu_perfgui_draw_audio_rows(0, FSEMU_AUDIOSTRIP_HEADER_HEIGHT);
    fsemu_audiostrip_draw_header(fsemu_perfgui.audio_palette, ppb,
                                 fsemu_perfgui.image + FSEMU_GRAPHROWS_WIDTH * 4,
                                 FSEMU_PERFGUI_STRIDE);
    fsemu_perfgui.header_tenths = tenths;
    return true;
}

// ----------------------------------------------------------------------------
// Feeding the rows.

// The axis for the rows written at this swap: the predicted host vertical blank with vsync on.
static void fsemu_perfgui_set_axis(const fsapp_frame_record_t *record, int frame)
{
    fsemu_graphrows_axis_t axis = {};
    if (fsemu_video_vsync()) {
        double interval_ns = fsemu_mainloop_get_predicted_host_refresh_interval_ns();
        if (interval_ns > 0.0) {
            axis.vertical_blank_ns =
                fsemu_mainloop_get_predicted_host_vertical_blank_ns(record->swap_ns);
            axis.interval_ns = interval_ns;
            axis.settled = fsemu_mainloop_is_predicted_host_vertical_blank_settled();
        }
    } else {
        // Without vsync, an axis of emulated frame periods through the presented frame's origin
        // (each row's x = 0 is its own frame's origin).
        double hz = fsemu_frame_rate_hz();
        int64_t origin_ns = FSEMU_FRAMEINFO(frame).origin_ns;
        if (hz >= 1.0 && origin_ns != 0) {
            axis.vertical_blank_ns = origin_ns;
            axis.interval_ns = (double)SDL_NS_PER_SECOND / hz;
            axis.settled = true;
        }
    }
    fsemu_graphrows_set_axis(&fsemu_perfgui.rows, &axis);
}

// Adds emulated frame n to the rows, with the events the emulation thread recorded for it.
static void fsemu_perfgui_add_frame(int n)
{
    fsemu_graphrows_t *rows = &fsemu_perfgui.rows;
    const fsemu_frameinfo_t *info = &FSEMU_FRAMEINFO(n);
    if (info->session_start) {
        fsemu_graphrows_on_session_start(rows);
    }
    if (info->paused) {
        // A frame number used up by a pause, with no picture.
        if (!fsemu_perfgui.paused) {
            fsemu_graphrows_on_pause(rows);
            fsemu_smoothness_on_restart(&fsemu_perfgui.smoothness);
            fsemu_perfgui.paused = true;
        }
        return;
    }
    if (fsemu_perfgui.paused) {
        fsemu_graphrows_on_resume(rows);
        fsemu_perfgui.paused = false;
    }
    if (info->timeline_reset) {
        fsemu_graphrows_on_timeline_reset(rows);
    }
    fsemu_graphrows_frame_t frame = {};
    frame.number = n;
    frame.warp = info->frame_warp;
    frame.origin_ns = info->origin_ns;
    frame.planned_start_ns = info->planned_start_ns;
    frame.slot_start_ns = info->slot_started_ns;
    frame.planned_end_ns = info->ends_ns;
    frame.last_slice_posted_ns = info->last_slice_posted_ns;
    frame.frame_ready_ns = info->frame_ready_ns;
    frame.deadline_ns = info->deadline_ns;
    frame.slot_margin_ns = info->slot_margin_ns;
    double hz = fsemu_frame_rate_hz();
    frame.period_ns = hz >= 1.0 ? (int64_t)((double)SDL_NS_PER_SECOND / hz) : 0;
    if (info->session_start || info->timeline_reset || info->frame_warp) {
        fsemu_smoothness_on_restart(&fsemu_perfgui.smoothness);
    }
    fsemu_graphrows_add_frame(rows, &frame);
}

// Feeds the rows the frames since the last swap up to frame, and the swap that presented it.
static void fsemu_perfgui_feed(const fsapp_frame_record_t *record, int frame)
{
    fsemu_graphrows_t *rows = &fsemu_perfgui.rows;
    // Frames older than this have left the frame info.
    int oldest = frame - (FSEMU_FRAMEINFO_COUNT - 16);
    if (fsemu_perfgui.last_frame == FSEMU_PERFGUI_NO_FRAME) {
        // From the session's first frame when the graph was on from the start, else from this one.
        fsemu_perfgui.last_frame = fsemu_perfgui.from_session_start && oldest < 0 ? -1 : frame - 1;
    }
    fsemu_perfgui_set_axis(record, frame);
    for (int n = fsemu_perfgui.last_frame + 1; n <= frame; n++) {
        if (n < oldest) {
            // Left the frame info (a long warp between two swaps): a row without marks.
            fsemu_graphrows_frame_t bare = {};
            bare.number = n;
            fsemu_graphrows_add_frame(rows, &bare);
        } else {
            fsemu_perfgui_add_frame(n);
        }
    }
    if (frame > fsemu_perfgui.last_frame) {
        fsemu_perfgui.last_frame = frame;
    }
    fsemu_graphrows_swap_t swap = {};
    swap.swap_number = record->swap_number;
    // The event pump (the graph's mark and flag) only in one-thread mode: in render thread mode
    // the main thread pumps events all the time, also during the swap, and the record's events
    // phase is only when it wrote the snapshot this swap drew.
    if (!fsapp_mainthread_has_render_thread()) {
        swap.events_ns = record->phase_ns[FSAPP_FRAME_PHASE_EVENTS];
    }
    swap.drawing_paced_ns = record->phase_ns[FSAPP_FRAME_PHASE_DRAWING_PACED];
    swap.rendering_wait_ns = record->phase_ns[FSAPP_FRAME_PHASE_RENDERING_FINISHED];
    swap.rendering_finished_ns = record->rendering_finished_ns;
    swap.swap_wait_ns = record->phase_ns[FSAPP_FRAME_PHASE_SWAP];
    swap.swap_ns = record->swap_ns;
    if (record->host_vertical_blank != FSAPP_FRAME_HOST_VERTICAL_BLANK_UNKNOWN) {
        swap.host_vertical_blank_ns = record->host_vertical_blank_ns;
    }
    // The display's refreshes reported since the swap before (all before this swap's return), for
    // the rows written and the row this swap writes.
    fsemu_smoothness_t *smoothness = &fsemu_perfgui.smoothness;
    fsemu_smoothness_set_rates(smoothness, fsemu_frame_rate_hz(), fsemu_perfgui.refresh_rate_hz);
    for (int i = 0; i < record->display_refresh_count; i++) {
        const fsapp_frame_display_refresh_t *refresh = &record->display_refreshes[i];
        fsemu_graphrows_on_display_refresh(rows, refresh->refresh_ns);
        fsemu_smoothness_on_refresh(smoothness, refresh->refresh_ns + FSEMU_PERFGUI_TAKEN_IN_NS,
                                    refresh->period_ns);
    }
    fsemu_graphrows_on_swapped(rows, frame, &swap);
    if (!FSEMU_FRAMEINFO(frame).frame_warp) {
        // The swap's call, which can wait for the windowing system when it comes just too late.
        // With vsync its return, since the call waits for the display first.
        int64_t swapped_ns =
            fsemu_video_vsync() ? record->swap_ns : record->phase_ns[FSAPP_FRAME_PHASE_SWAP];
        fsemu_smoothness_on_swap(smoothness, frame, record->swap_number, swapped_ns,
                                 FSEMU_FRAMEINFO(frame).origin_ns);
    }
    // The presentations of earlier swaps (or this one) reported since the swap before.
    for (int i = 0; i < record->presented_count; i++) {
        const fsapp_frame_presented_t *presented = &record->presented[i];
        if (presented->presented_ns != 0) {
            fsemu_graphrows_on_presented(rows, presented->swap_number, presented->presented_ns);
            fsemu_smoothness_on_presented(smoothness, presented->swap_number,
                                          presented->presented_ns, presented->refresh_ns);
        }
    }
    if (fsemu_perfgui_mode() == FSEMU_PERFGUI_MODE_SIMPLE) {
        fsemu_graphrows_damage_newest(rows, FSEMU_PERFGUI_UNSETTLED_ROWS);
    }
}

// Gives the written rows the stripes (and emulation done) of their frames that have ended. A
// frame's row is written at its swap, which can come before the frame has ended (its end wait); its
// stripe then amends the row at a later swap. The recorder keeps as many frames' stripes as the
// frame info keeps frames (fewer only when they are long), so also the frames that warp makes
// between two swaps get theirs.
static void fsemu_perfgui_add_stripes(void)
{
    fsemu_graphrows_t *rows = &fsemu_perfgui.rows;
    int newest = fsemu_graphrows_get_row_frame(rows, fsemu_graphrows_get_newest_row(rows));
    int last = SDL_min(newest, fsemu_stripe_get_ended_frame());
    // Older ones have left the recorder (and the frame info) anyway.
    int first = SDL_max(fsemu_perfgui.next_stripe_frame, last - FSEMU_FRAMEINFO_COUNT);
    for (int n = first; n <= last; n++) {
        fsemu_stripe_frame_t ended;
        if (fsemu_stripe_read(n, fsemu_perfgui.stripe_spans, FSEMU_STRIPE_MAX_SPANS, &ended)) {
            fsemu_graphrows_on_frame_ended(rows, n, &ended);
        }
    }
    if (last >= fsemu_perfgui.next_stripe_frame) {
        fsemu_perfgui.next_stripe_frame = last + 1;
    }
}

// ----------------------------------------------------------------------------

static const char *fsemu_perfgui_mode_name(int mode)
{
    switch (mode) {
    case FSEMU_PERFGUI_MODE_SIDEBARS:
        return "sidebars";
    case FSEMU_PERFGUI_MODE_DETAILED:
        return "detailed";
    case FSEMU_PERFGUI_MODE_SIMPLE:
        return "simple";
    default:
        return "off";
    }
}

int fsemu_perfgui_toggle_mode(void)
{
    // Off, simple, detailed (which has the audio), and off again. The sidebars are left out of it
    // for now (only performance_gui=sidebars turns them on), and go to off.
    int mode;
    int old_mode;
    do {
        old_mode = SDL_GetAtomicInt(&fsemu_perfgui_mode_value);
        mode = old_mode == FSEMU_PERFGUI_MODE_OFF      ? FSEMU_PERFGUI_MODE_SIMPLE
               : old_mode == FSEMU_PERFGUI_MODE_SIMPLE ? FSEMU_PERFGUI_MODE_DETAILED
                                                       : FSEMU_PERFGUI_MODE_OFF;
    } while (!SDL_CompareAndSwapAtomicInt(&fsemu_perfgui_mode_value, old_mode, mode));
    fsemu_perfgui_log("Performance graph: %s\n", fsemu_perfgui_mode_name(mode));
    fsapp_events_push_string(FSEMU_PERFGUI_TOGGLED_EVENT, fsemu_perfgui_mode_name(mode));
    return mode;
}

fsemu_perfgui_mode_t fsemu_perfgui_mode(void)
{
    return (fsemu_perfgui_mode_t)SDL_GetAtomicInt(&fsemu_perfgui_mode_value);
}

bool fsemu_perfgui_set_mode_from_string(const char *value)
{
    int mode;
    if (SDL_strcasecmp(value, "off") == 0 || SDL_strcmp(value, "0") == 0) {
        mode = FSEMU_PERFGUI_MODE_OFF;
    } else if (SDL_strcasecmp(value, "sidebars") == 0 || SDL_strcmp(value, "1") == 0) {
        mode = FSEMU_PERFGUI_MODE_SIDEBARS;
    } else if (SDL_strcasecmp(value, "detailed") == 0 || SDL_strcmp(value, "2") == 0) {
        mode = FSEMU_PERFGUI_MODE_DETAILED;
    } else if (SDL_strcasecmp(value, "simple") == 0 || SDL_strcmp(value, "3") == 0) {
        mode = FSEMU_PERFGUI_MODE_SIMPLE;
    } else {
        fsemu_perfgui_log("WARNING: Invalid value for " FSEMU_OPTION_PERFORMANCE_GUI
                          ": %s (off, simple, detailed or sidebars)\n",
                          value);
        return false;
    }
    SDL_SetAtomicInt(&fsemu_perfgui_mode_value, mode);
    fsemu_perfgui_log(FSEMU_OPTION_PERFORMANCE_GUI " = %s\n", fsemu_perfgui_mode_name(mode));
    return true;
}

// ----------------------------------------------------------------------------
// The adornments.

// Whether fsapp has taken in the content last committed to both adornments (also true before the
// first commit), so that the image may change again.
static bool fsemu_perfgui_is_content_taken(void)
{
    return fsapp_adornment_is_content_taken(fsemu_perfgui_adornments[0]) &&
           fsapp_adornment_is_content_taken(fsemu_perfgui_adornments[1]);
}

// From the frame hook (host window side), with the lock held: draws the rows changed since the last
// commit and commits them to both adornments of the mode, once fsapp has taken in the previous
// content (it uploads it in the UI upload of the frame whose snapshot has it; the content must not
// change until then), and only when something changed. In one-thread mode that is once per frame
// (the content is taken in by the frame of the same pass); in render thread mode, where the frame
// hook runs in every pass of the host window side (several per frame), it is once per swap too:
// the rows change at each swap, and the content committed after the swap before is taken in by the
// render thread's next frame, early in it. The rows changed meanwhile are drawn next time.
static void fsemu_perfgui_commit(fsemu_perfgui_mode_t mode)
{
    if (!fsemu_perfgui.active || fsemu_perfgui_adornments[0] == NULL ||
        fsemu_perfgui_adornments_mode != mode || !fsemu_perfgui_is_content_taken()) {
        return;
    }
    fsemu_perfgui_set_colors(fsemu_perfgui_adornments_mode);
    bool simple = fsemu_perfgui_adornments_mode == FSEMU_PERFGUI_MODE_SIMPLE;
    fsemu_graphrows_set_simple(&fsemu_perfgui.rows, simple);
    int damage_y, damage_height;
    bool changed = fsemu_graphrows_draw(&fsemu_perfgui.rows, &damage_y, &damage_height);
    bool commit_all = fsemu_perfgui.commit_all;
    if (commit_all) {
        changed = true;
        damage_y = 0;
        damage_height = FSEMU_PERFGUI_IMAGE_HEIGHT;
        fsemu_perfgui.commit_all = false;
    }
    // The header's rows were drawn again when the damage covers them (it may wrap to the top).
    bool header_rows_drawn = false;
    if (changed) {
        fsemu_perfgui_draw_audio_rows(damage_y, damage_height);
        header_rows_drawn = damage_y < FSEMU_AUDIOSTRIP_HEADER_HEIGHT ||
                            damage_y + damage_height > FSEMU_PERFGUI_IMAGE_HEIGHT;
    }
    // The audio strip's header, when what it shows changed (it then joins the audio half's
    // damage), and whenever its rows were drawn again.
    bool header_changed = !simple && fsemu_perfgui_draw_audio_header(header_rows_drawn);
    if (!changed && !header_changed) {
        return;
    }
    if (damage_y + damage_height > FSEMU_PERFGUI_IMAGE_HEIGHT) {
        // The rows wrap from the last row to the first: one span for the commit, the whole image.
        // REVIEW: Once every 360 frames; two commits would be combined into one span by fsapp.
        damage_y = 0;
        damage_height = FSEMU_PERFGUI_IMAGE_HEIGHT;
    }
    if (FS_IsTraceEnabled()) {
        fsemu_graphrows_t *rows = &fsemu_perfgui.rows;
        FS_TraceValue values[] = {{"first_row", changed ? damage_y : 0},
                                  {"rows", changed ? damage_height : 0},
                                  {"header", header_changed ? 1 : 0}};
        FS_AddTraceInstantWithValues(
            "performance graph committed", (int64_t)SDL_GetTicksNS(),
            fsemu_graphrows_get_row_frame(rows, fsemu_graphrows_get_newest_row(rows)), values, 3);
    }
    // Both halves change in the same rows; fsapp uploads only those (the whole image into a new
    // adornment's texture). The audio half's header is a commit of its own, which fsapp combines
    // with the rows' into one span.
    for (int i = 0; i < 2; i++) {
        uint8_t *pixels = fsemu_perfgui.image + i * FSEMU_GRAPHROWS_WIDTH * 4;
        if (changed) {
            fsapp_adornment_commit(fsemu_perfgui_adornments[i], pixels, FSEMU_GRAPHROWS_WIDTH,
                                   FSEMU_PERFGUI_IMAGE_HEIGHT, FSEMU_PERFGUI_STRIDE, damage_y,
                                   damage_height);
        }
        if (i == 1 && header_changed) {
            fsapp_adornment_commit(fsemu_perfgui_adornments[i], pixels, FSEMU_GRAPHROWS_WIDTH,
                                   FSEMU_PERFGUI_IMAGE_HEIGHT, FSEMU_PERFGUI_STRIDE, 0,
                                   FSEMU_AUDIOSTRIP_HEADER_HEIGHT);
        }
    }
}

// The width of a detailed strip beside the picture: the bar's, which the image's columns are scaled
// to. Where there is no bar to speak of (narrower than half the image's half, 120 pixels), the
// strip lies over the picture's edge instead, 240 pixels wide at 1080p and scaled by whole steps of
// the window's height (2x at 4K).
static int fsemu_perfgui_detailed_width(int bar, int surface_width)
{
    if (bar >= FSEMU_GRAPHROWS_WIDTH / 2) {
        return bar;
    }
    int pixel_width, pixel_height;
    fsapp_main_get_window_size_in_pixels(&pixel_width, &pixel_height);
    int step = SDL_max(1, pixel_height / FSEMU_PERFGUI_STEP_HEIGHT);
    return SDL_min(FSEMU_GRAPHROWS_WIDTH * step, surface_width);
}

// ----------------------------------------------------------------------------
// The simple view's numbers.

static int fsemu_perfgui_numbers_scale(int width)
{
    return SDL_max(1, width / (FSEMU_PERFGUI_NUMBERS_LENGTH * SDL_DEBUG_TEXT_FONT_CHARACTER_SIZE));
}

// A line of the numbers: a label and a value, in a colour (0xRRGGBB). Empty without a label.
typedef struct {
    const char *label;
    char value[32];
    uint32_t color;
} fsemu_perfgui_number_t;

#define FSEMU_PERFGUI_NUMBERS_WHITE 0xffffffu
#define FSEMU_PERFGUI_NUMBERS_GOOD 0x5adc78u
#define FSEMU_PERFGUI_NUMBERS_WARNING 0xffb020u
#define FSEMU_PERFGUI_NUMBERS_BAD 0xff5050u

// Draws the lines into a box of width x height pixels, and commits it.
static void fsemu_perfgui_draw_numbers(fsapp_adornment_t *adornment, int width, int height,
                                       int scale, const fsemu_perfgui_number_t *numbers)
{
    SDL_Surface *surface = SDL_CreateSurface(width, height, SDL_PIXELFORMAT_RGBA32);
    SDL_Renderer *renderer = surface != NULL ? SDL_CreateSoftwareRenderer(surface) : NULL;
    if (renderer != NULL) {
        SDL_SetRenderDrawColor(renderer, 0x1c, 0x1c, 0x1c, 0xff);
        SDL_RenderClear(renderer);
        SDL_SetRenderScale(renderer, (float)scale, (float)scale);
        const float padding = FSEMU_PERFGUI_NUMBERS_PADDING;
        for (int i = 0; i < FSEMU_PERFGUI_NUMBERS_LINES; i++) {
            if (numbers[i].label == NULL) {
                continue;
            }
            float y = padding + (float)(i * FSEMU_PERFGUI_NUMBERS_LINE_HEIGHT);
            SDL_SetRenderDrawColor(renderer, 0x9a, 0x9a, 0x9a, 0xff);
            SDL_RenderDebugText(renderer, padding, y, numbers[i].label);
            uint32_t color = numbers[i].color;
            SDL_SetRenderDrawColor(renderer, (uint8_t)(color >> 16), (uint8_t)(color >> 8),
                                   (uint8_t)color, 0xff);
            SDL_RenderDebugText(renderer, padding + 9 * SDL_DEBUG_TEXT_FONT_CHARACTER_SIZE, y,
                                numbers[i].value);
        }
        SDL_RenderPresent(renderer);
        // A copy, so that the surface can go at once.
        fsapp_adornment_commit_copy(adornment, surface->pixels, width, height, surface->pitch,
                                    FSAPP_ADORNMENT_FORMAT_RGBA, 0, height);
    }
    SDL_DestroyRenderer(renderer);
    SDL_DestroySurface(surface);
}

static void fsemu_perfgui_get_timeline_numbers(fsemu_perfgui_number_t *numbers)
{
    fsemu_graphrows_summary_t summary;
    fsemu_graphrows_get_summary(&fsemu_perfgui.rows, &summary);
    double hz = fsemu_frame_rate_hz();
    const double ms = SDL_NS_PER_MS;
    numbers[0] = {"Emulate", "", FSEMU_PERFGUI_NUMBERS_WHITE};
    SDL_snprintf(numbers[0].value, sizeof(numbers[0].value), "%.1fms %.0f%%",
                 (double)summary.average_emulation_ns / ms,
                 (double)summary.average_emulation_ns * hz * 100.0 / (double)SDL_NS_PER_SECOND);
    numbers[1] = {"Longest", "", FSEMU_PERFGUI_NUMBERS_WHITE};
    SDL_snprintf(numbers[1].value, sizeof(numbers[1].value), "%.1fms",
                 (double)summary.longest_emulation_ns / ms);
    numbers[2] = {"Draw", "", FSEMU_PERFGUI_NUMBERS_WHITE};
    SDL_snprintf(numbers[2].value, sizeof(numbers[2].value), "%.1fms",
                 (double)summary.average_drawing_ns / ms);
    numbers[3] = {"Late", "",
                  summary.late_frames > 0 ? FSEMU_PERFGUI_NUMBERS_BAD : FSEMU_PERFGUI_NUMBERS_GOOD};
    SDL_snprintf(numbers[3].value, sizeof(numbers[3].value), "%d", summary.late_frames);
    // The audio has no graph here: how often it ran dry, over the frames whose statistics are kept.
    int underruns = 0;
    int newest = fsemu_graphrows_get_row_frame(&fsemu_perfgui.rows,
                                               fsemu_graphrows_get_newest_row(&fsemu_perfgui.rows));
    for (int frame = SDL_max(0, newest - (FSEMU_FRAMEINFO_COUNT - 16)); frame <= newest; frame++) {
        fsemu_audio_frame_stats_t stats;
        fsemu_audio_frame_stats(frame, &stats);
        underruns += stats.underruns;
    }
    numbers[4] = {"Sound", "",
                  underruns > 0 ? FSEMU_PERFGUI_NUMBERS_BAD : FSEMU_PERFGUI_NUMBERS_GOOD};
    if (underruns > 0) {
        SDL_snprintf(numbers[4].value, sizeof(numbers[4].value), "%d gaps", underruns);
    } else {
        SDL_strlcpy(numbers[4].value, "OK", sizeof(numbers[4].value));
    }
}

static void fsemu_perfgui_get_smoothness_numbers(fsemu_perfgui_number_t *numbers)
{
    fsemu_smoothness_summary_t summary;
    fsemu_smoothness_get_summary(&fsemu_perfgui.smoothness, FSEMU_PERFGUI_IMAGE_HEIGHT, &summary);
    double hz = fsemu_frame_rate_hz();
    // The speed it really runs at, which is bad when it is far from the emulated rate.
    bool off = summary.frame_rate_hz > 0.0 && hz > 0.0 &&
               SDL_fabs(summary.frame_rate_hz / hz - 1.0) > FSEMU_SMOOTHNESS_TOLERANCE;
    numbers[0] = {"Game", "", off ? FSEMU_PERFGUI_NUMBERS_BAD : FSEMU_PERFGUI_NUMBERS_WHITE};
    SDL_snprintf(numbers[0].value, sizeof(numbers[0].value), "%.2fHz", summary.frame_rate_hz);
    numbers[1] = {"Display", "?", FSEMU_PERFGUI_NUMBERS_WHITE};
    if (summary.refresh_rate_hz > 0.0) {
        SDL_snprintf(numbers[1].value, sizeof(numbers[1].value), "%.2fHz", summary.refresh_rate_hz);
    }
    numbers[2] = {"Glitches", "?", FSEMU_PERFGUI_NUMBERS_WHITE};
    if (summary.known) {
        numbers[2].color = summary.glitches == 0   ? FSEMU_PERFGUI_NUMBERS_GOOD
                           : summary.glitches <= 2 ? FSEMU_PERFGUI_NUMBERS_WARNING
                                                   : FSEMU_PERFGUI_NUMBERS_BAD;
        SDL_snprintf(numbers[2].value, sizeof(numbers[2].value), "%d in %.0fs", summary.glitches,
                     summary.seconds);
    }
    numbers[3] = {"Jitter", "", FSEMU_PERFGUI_NUMBERS_WHITE};
    SDL_snprintf(numbers[3].value, sizeof(numbers[3].value), "%.1fms",
                 (double)summary.jitter_ns / (double)SDL_NS_PER_MS);
    // How it keeps time; match with a question mark when the display's rate is not close enough, or
    // its refreshes are not known.
    bool matched;
    const char *pacing = fsemu_frame_get_pacing_name(&matched);
    bool unmatched = SDL_strcmp(pacing, "match") == 0 && !matched;
    numbers[4] = {"Pacing", "", FSEMU_PERFGUI_NUMBERS_WHITE};
    SDL_snprintf(numbers[4].value, sizeof(numbers[4].value), "%s%s", pacing, unmatched ? " ?" : "");
}

// Draws the numbers again, every half second or when their size has changed (with the lock held).
static void fsemu_perfgui_update_numbers(int left, int right, int scale, int height)
{
    int64_t now_ns = (int64_t)SDL_GetTicksNS();
    int width = left * 10000 + right;
    if (fsemu_perfgui.numbers_drawn_ns != 0 && fsemu_perfgui.numbers_width == width &&
        now_ns - fsemu_perfgui.numbers_drawn_ns < FSEMU_PERFGUI_NUMBERS_PERIOD_NS) {
        return;
    }
    fsemu_perfgui.numbers_drawn_ns = now_ns;
    fsemu_perfgui.numbers_width = width;
    fsemu_perfgui_number_t numbers[FSEMU_PERFGUI_NUMBERS_LINES] = {};
    fsemu_perfgui_get_timeline_numbers(numbers);
    fsemu_perfgui_draw_numbers(fsemu_perfgui_numbers[0], left, height, scale, numbers);
    fsemu_perfgui_get_smoothness_numbers(numbers);
    fsemu_perfgui_draw_numbers(fsemu_perfgui_numbers[1], right, height, scale, numbers);
}

void fsemu_perfgui_set_refresh_rate(double refresh_rate_hz)
{
    SDL_LockMutex(fsemu_perfgui_lock);
    fsemu_perfgui.refresh_rate_hz = refresh_rate_hz;
    SDL_UnlockMutex(fsemu_perfgui_lock);
}

// Places the detailed and simple strips (with the lock held): at the left and right edges of the
// emulation surface, which fills the window's client area, and as high as it, so the title bar is
// not covered. Not shown until there is a picture. As for the sidebars, the rectangles are the last
// frame's, so the strips follow a resize one frame later.
static void fsemu_perfgui_place_detailed(void)
{
    SDL_Rect surface, picture;
    if (!fsemu_video_get_picture_rectangle(&surface, &picture)) {
        fsapp_adornment_set_rect(fsemu_perfgui_adornments[0], 0, 0, 0, 0);
        fsapp_adornment_set_rect(fsemu_perfgui_adornments[1], 0, 0, 0, 0);
        for (int i = 0; i < 2 && fsemu_perfgui_numbers[i] != NULL; i++) {
            fsapp_adornment_set_rect(fsemu_perfgui_numbers[i], 0, 0, 0, 0);
        }
        return;
    }
    // The simple view's numbers are above the strips.
    int numbers_height = 0;
    int left = fsemu_perfgui_detailed_width(picture.x - surface.x, surface.w);
    int right =
        fsemu_perfgui_detailed_width((surface.x + surface.w) - (picture.x + picture.w), surface.w);
    if (fsemu_perfgui_numbers[0] != NULL) {
        int scale = fsemu_perfgui_numbers_scale(SDL_min(left, right));
        numbers_height = SDL_min(FSEMU_PERFGUI_NUMBERS_HEIGHT * scale, surface.h / 2);
        fsapp_adornment_set_rect(fsemu_perfgui_numbers[0], surface.x, surface.y, left,
                                 numbers_height);
        fsapp_adornment_set_rect(fsemu_perfgui_numbers[1], surface.x + surface.w - right, surface.y,
                                 right, numbers_height);
        fsemu_perfgui_update_numbers(left, right, scale, numbers_height);
    }
    int y = surface.y + numbers_height;
    int height = surface.h - numbers_height;
    fsapp_adornment_set_rect(fsemu_perfgui_adornments[0], surface.x, y, left, height);
    fsapp_adornment_set_rect(fsemu_perfgui_adornments[1], surface.x + surface.w - right, y, right,
                             height);
}

void fsemu_perfgui_update_adornments(bool session)
{
    fsemu_perfgui_mode_t mode = session ? fsemu_perfgui_mode() : FSEMU_PERFGUI_MODE_OFF;
    SDL_LockMutex(fsemu_perfgui_lock);
    if (fsemu_perfgui_adornments[0] != NULL && mode != fsemu_perfgui_adornments_mode &&
        fsemu_perfgui_is_content_taken()) {
        // The graph is off, the session has stopped, or the mode changed (between sidebars and
        // detailed, which are different adornments). Only once fsapp has taken in their content
        // (else a later frame hook does it: in one-thread mode always the next, in render thread
        // mode one after the render thread's next frame has taken it in), since the image is
        // drawn again for new adornments at once, and fsapp could still be reading it for these.
        // REVIEW: Without a pacer (the session has stopped), a pass of the host window side after
        // that frame can be up to the idle wait (100 ms) later in render thread mode, so the graph
        // can stay that long after the session.
        for (int i = 0; i < 2; i++) {
            fsapp_adornment_destroy(fsemu_perfgui_adornments[i]);
            fsemu_perfgui_adornments[i] = NULL;
            if (fsemu_perfgui_numbers[i] != NULL) {
                fsapp_adornment_destroy(fsemu_perfgui_numbers[i]);
                fsemu_perfgui_numbers[i] = NULL;
            }
        }
    }
    if (mode != FSEMU_PERFGUI_MODE_OFF && fsemu_perfgui_adornments[0] == NULL) {
        for (int i = 0; i < 2; i++) {
            // Just in front of the emulation surface, so behind the title bar, the dock and the
            // windows. The sidebars are opaque (the default), and placed by
            // fsemu_perfgui_place_sidebars once the picture's rectangle is known (until then the
            // rectangle is empty and nothing is drawn).
            fsapp_adornment_t *adornment =
                fsapp_adornment_create_in_front_of(fsemu_mainloop_emulation_surface());
            if (mode != FSEMU_PERFGUI_MODE_SIDEBARS) {
                fsapp_adornment_set_opaque(adornment, false);
            }
            // The image is stretched to the strips (the rows to the emulation surface's height, the
            // columns to the bar's width), with the linear filter, so that no column or
            // row comes out one pixel and its neighbour two.
            fsapp_adornment_set_filter(adornment, FSAPP_ADORNMENT_FILTER_LINEAR);
            fsemu_perfgui_adornments[i] = adornment;
            if (mode == FSEMU_PERFGUI_MODE_SIMPLE) {
                fsemu_perfgui_numbers[i] =
                    fsapp_adornment_create_in_front_of(fsemu_mainloop_emulation_surface());
                fsapp_adornment_set_filter(fsemu_perfgui_numbers[i],
                                           FSAPP_ADORNMENT_FILTER_NEAREST);
            }
        }
        fsemu_perfgui_adornments_mode = mode;
        // The whole image is committed with the next commit (once the rows are fed).
        fsemu_perfgui.commit_all = true;
        fsemu_perfgui.numbers_drawn_ns = 0;
    }
    if ((mode == FSEMU_PERFGUI_MODE_DETAILED || mode == FSEMU_PERFGUI_MODE_SIMPLE) &&
        fsemu_perfgui_adornments_mode == mode && fsemu_perfgui_adornments[0] != NULL) {
        fsemu_perfgui_place_detailed();
    }
    // Before the snapshot is written (after the frame hooks), so that a commit is taken in by the
    // drawing side's next frame.
    fsemu_perfgui_commit(mode);
    SDL_UnlockMutex(fsemu_perfgui_lock);
}

void fsemu_perfgui_place_sidebars(const SDL_Rect *surface_rect, const SDL_Rect *picture_rect)
{
    SDL_LockMutex(fsemu_perfgui_lock);
    if (fsemu_perfgui_adornments[0] != NULL &&
        fsemu_perfgui_adornments_mode == FSEMU_PERFGUI_MODE_SIDEBARS) {
        // Each strip fills the bar beside the picture, the surface's full height, and is not shown
        // when its bar is narrower than the image's half (240 pixels), so it never covers the
        // picture.
        // REVIEW: Placed on the drawing side (fsemu's drawing hook, and the commit in the wait),
        // but adornment rectangles are taken in with the next frame's snapshot: the strips follow
        // a change of the picture (resizing, Alt+S, Alt+Z, the emulated video's size) one frame
        // later, so for that frame a strip can be drawn where the picture has grown into its bar
        // (in front of it).
        int min_bar = FSEMU_GRAPHROWS_WIDTH;
        int left_bar = picture_rect->x - surface_rect->x;
        int right_bar = (surface_rect->x + surface_rect->w) - (picture_rect->x + picture_rect->w);
        if (left_bar >= min_bar) {
            fsapp_adornment_set_rect(fsemu_perfgui_adornments[0], surface_rect->x, surface_rect->y,
                                     left_bar, surface_rect->h);
        } else {
            fsapp_adornment_set_rect(fsemu_perfgui_adornments[0], 0, 0, 0, 0);
        }
        if (right_bar >= min_bar) {
            fsapp_adornment_set_rect(fsemu_perfgui_adornments[1], picture_rect->x + picture_rect->w,
                                     surface_rect->y, right_bar, surface_rect->h);
        } else {
            fsapp_adornment_set_rect(fsemu_perfgui_adornments[1], 0, 0, 0, 0);
        }
    }
    SDL_UnlockMutex(fsemu_perfgui_lock);
}

void fsemu_perfgui_on_swapped(const fsapp_frame_record_t *record, int frame)
{
    SDL_LockMutex(fsemu_perfgui_lock);
    if (fsemu_perfgui_mode() == FSEMU_PERFGUI_MODE_OFF) {
        // The rows start afresh when the graph is turned on again.
        fsemu_perfgui.active = false;
        SDL_UnlockMutex(fsemu_perfgui_lock);
        return;
    }
    if (!fsemu_perfgui.active) {
        fsemu_graphrows_init(&fsemu_perfgui.rows, fsemu_perfgui.image, FSEMU_PERFGUI_STRIDE);
        fsemu_smoothness_init(&fsemu_perfgui.smoothness);
        fsemu_perfgui.from_session_start = !fsemu_perfgui.started;
        fsemu_perfgui.last_frame = FSEMU_PERFGUI_NO_FRAME;
        fsemu_perfgui.next_stripe_frame = 0;
        fsemu_perfgui.paused = false;
        fsemu_perfgui.header_tenths = INT64_MIN;
        fsemu_perfgui.active = true;
        fsemu_perfgui.started = true;
    }
    if (frame >= 0) {
        fsemu_perfgui_feed(record, frame);
    }
    fsemu_perfgui_add_stripes();
    // The frame hook draws and commits the changed rows (fsemu_perfgui_commit).
    SDL_UnlockMutex(fsemu_perfgui_lock);
}

// ----------------------------------------------------------------------------

static void fsemu_perfgui_quit(void)
{
}

// ----------------------------------------------------------------------------
// Init
// ----------------------------------------------------------------------------

void fsemu_perfgui_init(void)
{
    if (FSEMU_MODULE_INIT(perfgui)) {
        return;
    }
    fsemu_perfgui_lock = SDL_CreateMutex();

    SDL_SetAtomicInt(&fsemu_perfgui_mode_value, FSEMU_PERFGUI_DEFAULT_MODE);
    const char *value = fsemu_option_const_string(FSEMU_OPTION_PERFORMANCE_GUI);
    if (value) {
        fsemu_perfgui_set_mode_from_string(value);
    }
}
