/*
 * fsemu's video: the emulated frames, from the emulation thread to fsapp.
 *
 * The emulation thread posts each emulated frame in slices to a queue (fsemu_video_post_frame).
 * On the main loop's drawing side, fsemu's pacer takes them in from its wait hook
 * (fsemu_video_work) and hands them to fsapp as the emulation surface's streamed content
 * (fs/app/surface.h, "Streamed content"): a frame is begun with its upload region, each slice is
 * uploaded, and at frame ready the frame is committed with its source rectangle (the crop) and its
 * picture rectangle, which fsemu's layout code works out from the crop and fit policies
 * (fs/emu/layout.h). fsapp draws only the picture: what is behind the surface (the program's
 * backdrop) shows in the bars around it. fsemu makes no GL calls.
 *
 * Copyright (c) 2019-2026 Frode Solheim
 */

#ifndef FSEMU_VIDEO_H
#define FSEMU_VIDEO_H

#include "fs/log.h"
#include "fs/app/util.h"
#include "fs/emu/common.h"
#include "fs/emu/config.h"
#include "fs/emu/layout.h"
#include "fs/emu/types.h"

// ----------------------------------------------------------------------------
// Types
// ----------------------------------------------------------------------------

typedef enum {
    FSEMU_VIDEO_FORMAT_UNKNOWN,
    FSEMU_VIDEO_FORMAT_BGRA,
    FSEMU_VIDEO_FORMAT_RGB565
} fsemu_video_format_t;

struct fsemu_video_frame_t;

typedef struct fsemu_video_frame_t {
    int layer;
    uint8_t *buffer;
    int stride;
    int depth;
    int width;
    int height;
    int partial; // how much of the height is valid
    double frequency;
    fsemu_rect_t limits;
    // The pixel aspect ratio the picture is shown at: a pixel's width divided by its height (0:
    // square), set by the client, which knows the video standard and the mode.
    double pixel_aspect_ratio;
    // How many rows of the picture make one line (2 when the client draws each line twice; 0
    // counts as 1), set by the client: fsemu commits it with the frame, for a pass chain
    // (fsapp_surface_commit_streamed_frame). The last slice's counts.
    int rows_per_line;
    // Whether two pixels of the picture, across and down, are one pixel of the emulated machine's
    // lowest resolution, so that the picture is scaled by half steps (fs/emu/fit.h), set by the
    // client. Also for the frames that use the higher resolution (hires or interlaced), so that
    // the picture keeps its size when that changes.
    bool half_steps;
    // Whether the frame is shown with the area fit (fs/emu/layout.h), and its area in the frame's
    // pixels, set by the client (fsemu_video_get_frame_area_picture): the upload region is then the
    // frame's limits (the whole frame), and the part of it shown, and where, follows the window
    // (fsemu_fit_area). The last slice's count.
    bool area_fit;
    fsemu_rect_t area;
    int flags;
    // An optional patch over the picture (fsemu_video_set_frame_patch): pixels in the frame's
    // format, placed over the frame's own at patch_rect (in the frame's pixels) when the frame is
    // uploaded, before it is committed, and in screenshots, so that what is drawn over the picture
    // (an RTG card's hardware sprite) is part of it without changing the client's buffer. Owned by
    // the frame (freed with it). Only a frame's last slice's patch is used.
    fsemu_rect_t patch_rect;
    uint8_t *patch;
    int patch_stride;
    // The emulated frame whose lines the picture has, set by the client before posting it
    // (fsemu_video_get_posting_frame_number).
    int number;

    void (*finalize)(struct fsemu_video_frame_t *frame);
    void *finalize_data;
} fsemu_video_frame_t;

// FIXME: Move to fsemu-frame?
#define FSEMU_FRAME_FLAG_TURBO (1 << 0)
// The frame was cropped under the auto crop policy (fsemu_video_get_frame_crop_policy). Set by
// fsemu_video_post_frame, not by the client.
#define FSEMU_FRAME_FLAG_AUTO_CROP (1 << 1)

#ifdef __cplusplus
extern "C" {
#endif

// ----------------------------------------------------------------------------
// Pre-initialization
// ----------------------------------------------------------------------------

fsemu_video_format_t fsemu_video_format(void);

// This can be specified before fsemu_video_init.
void fsemu_video_set_format(fsemu_video_format_t format);

// ----------------------------------------------------------------------------
// Initialization functions
// ----------------------------------------------------------------------------

// Can be called before fsemu_video_init and fsemu_window_init.
void fsemu_video_disallow_vsync(int disallow_vsync);

// Can be called before fsemu_video_init and fsemu_window_init.
void fsemu_video_set_vsync(int vsync);

// Reads the options the video setup uses, with the modules it sets up first that read options of
// their own (the layout, the frame and the screenshots), once, on the main thread, where fsemu's
// options are read (fs/emu/option.h). fsemu_video_init calls it first; in render thread mode, where
// fsemu_video_init runs on the render thread (fsemu's drawing hook), the frame hook calls it
// before. Can safely be called more than once.
void fsemu_video_read_options(void);

// Initialize the video subsystem. Can safely be called more than once.
void fsemu_video_init(void);

// ----------------------------------------------------------------------------
// Other/unsorted...
// ----------------------------------------------------------------------------

void fsemu_video_drawable_size(fsemu_size_t *size);

void fsemu_video_set_drawable_size(fsemu_size_t *size);

// ----------------------------------------------------------------------------

void fsemu_video_set_size_2(int width, int height, int drawable_width, int drawable_height);

int fsemu_video_vsync(void);
void fsemu_video_toggle_vsync(void);
bool fsemu_video_vsync_prevented(void);

// The measured host refresh interval in nanoseconds, rounded down to a whole nanosecond
// (fsemu_video_get_host_refresh_interval_ns), and the host refresh rate it gives in whole Hz.
int64_t fsemu_video_get_vsync_interval_ns(void);

// Measures the host refresh interval afresh (not known until then), when the swap interval has
// changed. Any thread.
void fsemu_video_restart_vsync_interval(void);
int fsemu_video_vsync_frequency(void);

// The measured host refresh interval in nanoseconds: the trimmed mean of the intervals between the
// host vertical blanks of swapped emulated frames (fsemu_video_set_frame_vsync), unrounded, or 0
// before it is measured. Written on the drawing side, read on any thread.
double fsemu_video_get_host_refresh_interval_ns(void);

// Takes in the next slice of an emulated frame, waiting up to timeout_ms milliseconds for one (0:
// only if one has come), and hands it to fsapp as the emulation surface's streamed content: at the
// first slice of a frame not begun, the frame is begun with the upload region (the crop with a
// fixed crop policy, the whole frame with auto-crop, the frame's crop policy as its first slice is
// marked); each slice's rows of the region are uploaded; at the last slice (frame ready) the frame
// is committed with its source rectangle and picture rectangle. Returns true if it took one in.
// Drawing side (fsemu's pacer's wait hook).
bool fsemu_video_work(int32_t timeout_ms);
// The app event (fs/app/events.h; Python's fsemu.FIRST_FRAME_EVENT) the UI thread gets when a
// frame is committed to an emulation surface with no content (a session's first frame).
#define FSEMU_VIDEO_FIRST_FRAME_EVENT "FSEMU_FIRST_FRAME"

// The picture rectangle last given to fsapp and the emulation surface's rectangle it is in, in
// pixels in the host window; false while the surface has no picture. Any thread (for tests).
bool fsemu_video_get_picture_rectangle(SDL_Rect *surface, SDL_Rect *picture);

// The picture in this frame, from fsemu's drawing hook (drawing side, before drawing below):
// refits the content shown to the emulation surface's rectangle in this frame under the fit
// policy (also while paused), places the performance graph's sidebars, passes on the filter, and
// drops the content when the session has stopped (and commits no frame while it is).
void fsemu_video_update_picture(bool session_stopped);

// The session has ended at frame `frame_number`, the last frame it began
// (fsemu_frame_on_session_ended): the slices of that frame and the frames before it that are still
// in the queue, or posted later, are dropped, so that the next session's picture never starts from
// this session's. Emulation thread.
void fsemu_video_on_session_ended(int frame_number);

// True once fsemu_video_init has been called (on the main thread).
bool fsemu_video_initialized(void);

// Frame ready: the slices of an emulated frame have all been taken in.
bool fsemu_video_ready(void);
void fsemu_video_set_ready(bool ready);

// Takes the ready emulated frame (frame ready, already committed to fsapp, which draws it until the
// next one). Called by fsemu's pacer.
void fsemu_video_take_frame(void);

// void fsemu_video_set_frame_began_at(int frame, int64_t began_at);

// Rendering finished and the swap's return for the frame, from the frame record of the swap that
// first presented it (drawing side), in nanoseconds.
void fsemu_video_set_frame_rendered(int frame, int64_t rendered_ns);
void fsemu_video_set_frame_swapped(int frame, int64_t swapped_ns);
// The frame's host vertical blank (or the swap's return when it is not known), and the predicted
// host vertical blank nearest it (0 when the prediction has not settled), in nanoseconds, for the
// start gate of the frame two later (drawing side).
void fsemu_video_set_frame_vsync(int frame, int64_t vsync_ns, int64_t vsync_predicted_ns);

// From the main thread (the drawing side). Waits up to timeout_ms milliseconds for a slice (0: only
// if one has come; -1: until one comes).

fsemu_video_frame_t *fsemu_video_get_frame(int32_t timeout_ms);

// These functions can be called from other threads (i.e. emulation threads)

static inline fsemu_video_frame_t *fsemu_video_alloc_frame(void)
{
    return FSAPP_UTIL_MALLOC0(fsemu_video_frame_t);
    // return (fsemu_video_frame_t *) malloc(sizeof(fsemu_video_frame_t));
}

// static inline void fsemu_video_free_frame(fsemu_video_frame_t *frame)
// {
//     free(frame);
// }

void fsemu_video_finalize_and_free_frame(fsemu_video_frame_t *frame);

// Sets the frame's patch (fsemu_video_frame_t): a copy of rect's width x height pixels, rows stride
// bytes apart, replacing any patch set before. Small patches only (it is copied for each frame).
// Emulation thread, before the frame is posted.
void fsemu_video_set_frame_patch(fsemu_video_frame_t *frame, const fsemu_rect_t *rect,
                                 const void *pixels, int stride);

// The frame number (fsemu_frame_get_emulated_frame_number) of the emulated frame whose picture the
// emulation surface shows in the frame being drawn, or -1 while it shows none (no picture yet, or
// dropped when the session stopped, or the surface is not in the frame). Drawing side.
int64_t fsemu_video_get_shown_emulated_frame_number(void);

// The emulated frame whose lines a picture posted now has, which the client tags it with
// (frame->number): the frame being emulated (fsemu_frame_number_began) for a picture posted while
// that frame's lines are drawn, in slices up to the last one at the end of its lines, or with
// after_frame_end, the frame before, for a picture posted whole after that frame's end (a few
// lines into the next frame, at the display's vertical sync). With vsync on, the start gate of
// frame N waits for the host vertical blank that shows picture N - 2 (fs/emu/frame.cpp), the one
// posted at the end of frame N - 2's lines. Emulation thread.
int fsemu_video_get_posting_frame_number(bool after_frame_end);

// The crop policy of emulated frame `number` (fsemu_video_get_posting_frame_number), by which the
// emulation thread chooses the frame's crop (its limits): read at the frame's first slice (the
// first call for a frame number not seen before) and the same for all its later slices, so that a
// frame is cropped and uploaded under one policy even when the policy changes halfway; a change
// takes effect at the next frame. fsemu_video_post_frame marks each slice with it
// (FSEMU_FRAME_FLAG_AUTO_CROP), and the drawing side decides the frame's upload region by its first
// slice's mark. Emulation thread.
fsemu_layout_crop_policy_t fsemu_video_get_frame_crop_policy(int number);

// The monitor knobs (fs/emu/layout.h) of emulated frame `number` in its video standard, by which
// the emulation thread chooses the frame's crop: read at the frame's first slice and the same for
// all its later slices, as the crop policy. Makes the standard the one the shortcuts change.
// Emulation thread.
void fsemu_video_get_frame_monitor_knobs(int number, fsemu_layout_video_standard_t standard,
                                         fsemu_layout_monitor_knobs_t *knobs);

// Whether emulated frame `number` is shown with the area fit, and its picture in its video
// standard (fsemu_layout_get_area_picture): read at the frame's first slice and the same for all
// its later slices, as the monitor knobs. Emulation thread.
bool fsemu_video_get_frame_area_picture(int number, fsemu_layout_video_standard_t standard,
                                        fsemu_layout_area_picture_t *picture);

// Posts a slice of emulated frame frame->number (frame->partial is the rows drawn so far, the
// frame's height for its last slice, or 0 for a whole frame at once) to fsemu's queue, from the
// emulation thread, and wakes the main loop's frame wait so fsemu's pacer takes it in. Each slice
// of a frame must have more rows than the one before. Never blocks: when the main thread falls
// behind, the queue drops the older frames.
void fsemu_video_post_frame(fsemu_video_frame_t *frame);

// The emulated frame whose picture was last posted whole (its last slice, or the whole picture at
// once), -1 before the first. A picture whose last rows are drawn only in the next frame's first
// lines (short frames) is posted whole from the next frame's WinUAE framewait. Emulation thread.
int fsemu_video_get_last_whole_posted_frame(void);

#ifdef FSEMU_INTERNAL

/**
 * Called from fsemu_frame_end (from emulation thread).
 */
void fsemu_video_end_frame(void);

// void fsemu_video_fix_right_edge(uint8_t *pixels, int vy, int vw, int vh, int
// tw, int wh); void fsemu_video_fix_bottom_edge(uint8_t *pixels, int vw, int
// vh, int tw, int wh);

bool fsemu_video_can_skip_rendering_this_frame(void);

void fsemu_video_must_render_frame(void);
void fsemu_video_must_render_frame_until(int64_t until_ns);

// ----------------------------------------------------------------------------
// Logging
// ----------------------------------------------------------------------------

extern int fsemu_video_log_level;

#define fsemu_video_log(format, ...)                                                               \
    FS_LOG_INFO(fsemu_video_log_level, "[FSE] [VID]", format, ##__VA_ARGS__)

#define fsemu_video_log_debug(format, ...)                                                         \
    FS_LOG_DEBUG(fsemu_video_log_level, "[FSE] [VID]", format, ##__VA_ARGS__)

#define fsemu_video_log_error(format, ...)                                                         \
    FS_LOG_ERROR(fsemu_video_log_level, "[FSE] [VID]", format, ##__VA_ARGS__)

#define fsemu_video_log_info(format, ...)                                                          \
    FS_LOG_INFO(fsemu_video_log_level, "[FSE] [VID]", format, ##__VA_ARGS__)

#define fsemu_video_log_trace(format, ...)                                                         \
    FS_LOG_TRACE(fsemu_video_log_level, "[FSE] [VID]", format, ##__VA_ARGS__)

#define fsemu_video_log_warning(format, ...)                                                       \
    FS_LOG_WARNING(fsemu_video_log_level, "[FSE] [VID]", format, ##__VA_ARGS__)

// ----------------------------------------------------------------------------

#endif // FSEMU_INTERNAL

#ifdef __cplusplus
}
#endif

#endif /* FSEMU_VIDEO_H */
