#define FSEMU_INTERNAL
#include "fs/emu/layout.h"

#include <SDL3/SDL.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "fs/emu/common.h"
#include "fs/emu/fit.h"
#include "fs/emu/option.h"

static int fsemu_layout_log_level = SDL_LOG_PRIORITY_INFO;

#define fsemu_layout_log_debug(format, ...)                                                        \
    FS_LOG_DEBUG(fsemu_layout_log_level, "[FSE] [LAY]", format, ##__VA_ARGS__)

#define fsemu_layout_log_warning(format, ...)                                                      \
    FS_LOG_WARNING(fsemu_layout_log_level, "[FSE] [LAY]", format, ##__VA_ARGS__)

/*
 * FIXME: TOOD: When performance GUI is enabled, the video display area
 * must be shrunkfrom the sides so the performance GUI is visible without
 * overlaying the game display?
 */

static struct {
    int width;
    int height;
    int video_width;
    int video_height;
    // The source's pixel aspect ratio (a pixel's width divided by its height; 0: square).
    double pixel_aspect_ratio;
    bool half_steps;
    int stretch_mode;
    // Atomic, as fsemu_layout_fit_picture reads it on any thread.
    SDL_AtomicInt zoom_mode;
    // The picture policies (fsemu_layout_crop_policy_t, fsemu_layout_fit_policy_t,
    // fsemu_layout_filter_t), set from any thread (fsemu's shortcuts: Mod+S, Mod+Z, Mod+I) and read
    // by the emulation thread (the crop) and the drawing side (the fit and the filter), so they are
    // atomic.
    SDL_AtomicInt crop_policy;
    SDL_AtomicInt fit_policy;
    SDL_AtomicInt filter;
    // The monitor knobs (fsemu_layout_monitor_knobs_t): the positions, each standard's sizes and
    // the standard the shortcuts change, set from any thread and read by the emulation thread.
    SDL_AtomicInt monitor_h_position;
    SDL_AtomicInt monitor_v_position;
    SDL_AtomicInt monitor_h_size[FSEMU_LAYOUT_VIDEO_STANDARD_COUNT];
    SDL_AtomicInt monitor_v_size[FSEMU_LAYOUT_VIDEO_STANDARD_COUNT];
    SDL_AtomicInt monitor_standard;
    // The area fit's integer scaling (fsemu_layout_get_integer_scaling).
    SDL_AtomicInt integer_scaling;
    // FIXME: Not currently used
    int client_margins[4];
    // The emulation surface's rectangle in the host window (pixels).
    fsemu_rect_t client_area;
} fsemu_layout;

enum {
    FSEMU_ZOOM_MODE_NONE,
    FSEMU_ZOOM_MODE_1,
    FSEMU_ZOOM_MODE_2,
    FSEMU_ZOOM_MODE_3,
    FSEMU_ZOOM_MODE_MAX,
};

static void fsemu_layout_read_options(void)
{
    int stretch_mode;
    if (fsemu_option_read_int(FSEMU_OPTION_STRETCH_MODE, &stretch_mode)) {
        fsemu_layout_set_stretch_mode(stretch_mode);
    }
    int zoom_mode;
    if (fsemu_option_read_int(FSEMU_OPTION_ZOOM_MODE, &zoom_mode)) {
        fsemu_layout_set_zoom_mode(zoom_mode);
    }
}

// The area fit's pictures (fsemu_layout_set_area_pictures), set from any thread (the UI thread)
// and read by the emulation thread, under the lock.
static struct {
    SDL_SpinLock lock;
    fsemu_layout_area_picture_t pictures[FSEMU_LAYOUT_VIDEO_STANDARD_COUNT];
} fsemu_layout_area;

void fsemu_layout_init(void)
{
    fsemu_return_if_already_initialized();

    SDL_SetAtomicInt(&fsemu_layout.integer_scaling, 1);

    fsemu_layout_set_filter(FSEMU_LAYOUT_FILTER_SHARP);
    // Default to zoom mode 1 for now
    SDL_SetAtomicInt(&fsemu_layout.zoom_mode, 1);
    fsemu_layout_read_options();
}

void fsemu_layout_set_size(fsemu_size_t *size)
{
    fsemu_layout_set_size_2(size->w, size->h);
}

void fsemu_layout_set_size_2(int width, int height)
{
    fsemu_layout.width = width;
    fsemu_layout.height = height;
}

void fsemu_layout_set_client_margins(int margins[4])
{
    for (int i = 0; i < 4; i++) {
        fsemu_layout.client_margins[0] = margins[0];
    }
}

void fsemu_layout_set_video_size(int width, int height)
{
    if (width == 0 || height == 0) {
        fsemu_layout_log_warning("Zero layout video size %dx%d\n", width, height);
        width = 4;
        height = 3;
    }
    // fsapp_assert(width > 0);
    // fsapp_assert(height > 0);

    fsemu_layout.video_width = width;
    fsemu_layout.video_height = height;
}

int fsemu_layout_stretch_mode(void)
{
    if (fsemu_layout_get_fit_policy() == FSEMU_LAYOUT_FIT_POLICY_STRETCH) {
        return FSEMU_STRETCH_MODE_FILL_SCREEN;
    }
    return fsemu_layout.stretch_mode;
}

void fsemu_layout_set_stretch_mode(int stretch_mode)
{
    if (stretch_mode < 0 || stretch_mode >= FSEMU_STRETCH_MODE_MAX) {
        fsemu_layout_log_warning("Invalid stretch mode");
        return;
    }
    if (stretch_mode == FSEMU_STRETCH_MODE_FILL_SCREEN) {
        fsemu_layout_set_fit_policy(FSEMU_LAYOUT_FIT_POLICY_STRETCH);
        fsemu_layout.stretch_mode = FSEMU_STRETCH_MODE_CORRECT_ASPECT;
    } else {
        if (fsemu_layout_get_fit_policy() == FSEMU_LAYOUT_FIT_POLICY_STRETCH) {
            fsemu_layout_set_fit_policy(FSEMU_LAYOUT_FIT_POLICY_FIT);
        }
        fsemu_layout.stretch_mode = stretch_mode;
    }
}

int fsemu_layout_zoom_mode(void)
{
    return SDL_GetAtomicInt(&fsemu_layout.zoom_mode);
}

int fsemu_layout_cycle_zoom_mode(void)
{
    int zoom_mode = SDL_GetAtomicInt(&fsemu_layout.zoom_mode) + 1;
    if (zoom_mode == FSEMU_ZOOM_MODE_MAX) {
        zoom_mode = 0;
    }
    SDL_SetAtomicInt(&fsemu_layout.zoom_mode, zoom_mode);
    SDL_Log("zoom_mode %d\n", zoom_mode);
    return zoom_mode;
}

void fsemu_layout_set_zoom_mode(int zoom_mode)
{
    if (zoom_mode < 0 || zoom_mode >= FSEMU_ZOOM_MODE_MAX) {
        fsemu_error("Invalid zoom mode in %s\n", __func__);
        return;
    }
    SDL_SetAtomicInt(&fsemu_layout.zoom_mode, zoom_mode);
}

#if 0
void fsemu_layout_set_video_aspect(double aspect)
{
    fsemu_layout.video_aspect = aspect;
}
#endif

void fsemu_layout_set_pixel_aspect_ratio(double pixel_aspect_ratio)
{
    fsemu_layout.pixel_aspect_ratio = pixel_aspect_ratio;
}

void fsemu_layout_set_half_steps(bool half_steps)
{
    fsemu_layout.half_steps = half_steps;
}

fsemu_layout_crop_policy_t fsemu_layout_get_crop_policy(void)
{
    return (fsemu_layout_crop_policy_t)SDL_GetAtomicInt(&fsemu_layout.crop_policy);
}

void fsemu_layout_set_crop_policy(fsemu_layout_crop_policy_t policy)
{
    SDL_SetAtomicInt(&fsemu_layout.crop_policy, policy);
}

fsemu_layout_fit_policy_t fsemu_layout_get_fit_policy(void)
{
    return (fsemu_layout_fit_policy_t)SDL_GetAtomicInt(&fsemu_layout.fit_policy);
}

void fsemu_layout_set_fit_policy(fsemu_layout_fit_policy_t policy)
{
    SDL_SetAtomicInt(&fsemu_layout.fit_policy, policy);
}

fsemu_layout_filter_t fsemu_layout_get_filter(void)
{
    return (fsemu_layout_filter_t)SDL_GetAtomicInt(&fsemu_layout.filter);
}

void fsemu_layout_set_filter(fsemu_layout_filter_t filter)
{
    SDL_SetAtomicInt(&fsemu_layout.filter, filter);
}

static int fsemu_layout_clamp_monitor_knob(int value)
{
    return SDL_clamp(value, FSEMU_LAYOUT_MONITOR_KNOB_MIN, FSEMU_LAYOUT_MONITOR_KNOB_MAX);
}

static int fsemu_layout_monitor_standard_index(fsemu_layout_video_standard_t standard)
{
    return standard == FSEMU_LAYOUT_VIDEO_STANDARD_NTSC ? FSEMU_LAYOUT_VIDEO_STANDARD_NTSC
                                                        : FSEMU_LAYOUT_VIDEO_STANDARD_PAL;
}

void fsemu_layout_get_monitor_knobs(fsemu_layout_video_standard_t standard,
                                    fsemu_layout_monitor_knobs_t *knobs)
{
    int index = fsemu_layout_monitor_standard_index(standard);
    knobs->h_position = SDL_GetAtomicInt(&fsemu_layout.monitor_h_position);
    knobs->v_position = SDL_GetAtomicInt(&fsemu_layout.monitor_v_position);
    knobs->h_size = SDL_GetAtomicInt(&fsemu_layout.monitor_h_size[index]);
    knobs->v_size = SDL_GetAtomicInt(&fsemu_layout.monitor_v_size[index]);
}

void fsemu_layout_set_monitor_position(int h_position, int v_position)
{
    SDL_SetAtomicInt(&fsemu_layout.monitor_h_position, fsemu_layout_clamp_monitor_knob(h_position));
    SDL_SetAtomicInt(&fsemu_layout.monitor_v_position, fsemu_layout_clamp_monitor_knob(v_position));
}

void fsemu_layout_set_monitor_size(fsemu_layout_video_standard_t standard, int h_size, int v_size)
{
    int index = fsemu_layout_monitor_standard_index(standard);
    SDL_SetAtomicInt(&fsemu_layout.monitor_h_size[index], fsemu_layout_clamp_monitor_knob(h_size));
    SDL_SetAtomicInt(&fsemu_layout.monitor_v_size[index], fsemu_layout_clamp_monitor_knob(v_size));
}

fsemu_layout_video_standard_t fsemu_layout_get_monitor_standard(void)
{
    return (fsemu_layout_video_standard_t)SDL_GetAtomicInt(&fsemu_layout.monitor_standard);
}

void fsemu_layout_set_monitor_standard(fsemu_layout_video_standard_t standard)
{
    SDL_SetAtomicInt(&fsemu_layout.monitor_standard, fsemu_layout_monitor_standard_index(standard));
}

void fsemu_layout_set_area_pictures(const fsemu_layout_area_picture_t *pal,
                                    const fsemu_layout_area_picture_t *ntsc)
{
    fsemu_layout_area_picture_t none = {};
    SDL_LockSpinlock(&fsemu_layout_area.lock);
    fsemu_layout_area.pictures[FSEMU_LAYOUT_VIDEO_STANDARD_PAL] = pal ? *pal : none;
    fsemu_layout_area.pictures[FSEMU_LAYOUT_VIDEO_STANDARD_NTSC] = ntsc ? *ntsc : none;
    SDL_UnlockSpinlock(&fsemu_layout_area.lock);
}

bool fsemu_layout_get_area_picture(fsemu_layout_video_standard_t standard,
                                   fsemu_layout_area_picture_t *picture)
{
    SDL_LockSpinlock(&fsemu_layout_area.lock);
    *picture = fsemu_layout_area.pictures[fsemu_layout_monitor_standard_index(standard)];
    bool on = fsemu_layout_area.pictures[FSEMU_LAYOUT_VIDEO_STANDARD_PAL].set ||
              fsemu_layout_area.pictures[FSEMU_LAYOUT_VIDEO_STANDARD_NTSC].set;
    SDL_UnlockSpinlock(&fsemu_layout_area.lock);
    return on;
}

bool fsemu_layout_get_integer_scaling(void)
{
    return SDL_GetAtomicInt(&fsemu_layout.integer_scaling) != 0;
}

void fsemu_layout_set_integer_scaling(bool integer_scaling)
{
    SDL_SetAtomicInt(&fsemu_layout.integer_scaling, integer_scaling ? 1 : 0);
}

void fsemu_layout_set_client_area(const fsemu_rect_t *rect)
{
    fsemu_layout.client_area = *rect;
}

void fsemu_layout_client_area(fsemu_rect_t *rect)
{
    *rect = fsemu_layout.client_area;
}

void fsemu_layout_client_offset_scale(double *ox, double *oy, double *sx, double *sy)
{
    fsemu_rect_t rect;
    fsemu_layout_client_rect(&rect);
    // printf("client rect %d %d %d %d (%d %d)\n", rect.x, rect.y, rect.w,
    // rect.h, fsemu_layout.width, fsemu_layout.height);
    *ox = (double)rect.x / fsemu_layout.width;
    *oy = -(double)rect.y / fsemu_layout.height;
    *sx = (double)rect.w / fsemu_layout.width;
    *sy = (double)rect.h / fsemu_layout.height;
}

// The area the picture is fitted in: the client area, less the margins of zoom mode 0.
static void video_area_from_client_area(const fsemu_rect_t *client_area, int zoom_mode,
                                        fsemu_rect_t *rect)
{
    *rect = *client_area;

    // fsemu_drect_t temp_drect;
    // temp_drect.x = client_area.x;
    // temp_drect.y = client_area.y;
    // temp_drect.w = client_area.w;
    // temp_drect.h = client_area.h;

    int ttop, tright, tbottom, tleft;
    if (zoom_mode == 0) {
        // The margins of the removed fsemu theme module, in 1080p coordinates: scaled by the area's
        // height in pixels.
        ttop = 60;
        tright = 60;
        tbottom = 60;
        tleft = 60;
    } else {
        ttop = 0;
        tright = 0;
        tbottom = 0;
        tleft = 0;
    }

    // double margin_scale = video_area.h / 1080.0;
    double margin_scale = rect->h / 1080.0;

    ttop = ttop * margin_scale + 0.5;
    tright = tright * margin_scale + 0.5;
    tbottom = tbottom * margin_scale + 0.5;
    tleft = tleft * margin_scale + 0.5;

    // video_area.x += tleft;
    // video_area.w -= tleft + tright;
    // video_area.y += ttop;
    // video_area.h -= ttop + tbottom;
    rect->x += tleft;
    rect->w -= tleft + tright;
    rect->y += ttop;
    rect->h -= ttop + tbottom;

    // // FIXME: 1080 coordinates
    // // temp_drect.x += tleft; // FIXME
    // temp_drect.y += ttop * client_rect.h / 1080.0;
    // // temp_drect.w -= tleft + tright;  // FIXME
    // temp_drect.h -= (ttop + tbottom) * client_rect.h / 1080.0;

    // temp_drect.x += tleft * client_area.w / 1080.0;
    // temp_drect.w += (tleft + tright) * client_area.w / 1080.0;
#if 0
    printf("------ layoyt video area %d %d %d %d\n",
           rect->x,
           rect->y,
           rect->w,
           rect->h);
#endif
    // printf("temp drect %f %f %f %f\n",
    //        temp_drect.x,
    //        temp_drect.y,
    //        temp_drect.w,
    //        temp_drect.h);
}

void fsemu_layout_video_area(fsemu_rect_t *rect)
{
    video_area_from_client_area(&fsemu_layout.client_area, fsemu_layout_zoom_mode(), rect);
}

static void dst_rect_from_dst_crop(fsemu_rect_t *src_rect, fsemu_rect_t *src_crop,
                                   fsemu_rect_t *dst_crop, fsemu_rect_t *dst_rect)
{
    if (src_rect->w == 0 || src_rect->h == 0) {
        fsemu_layout_log_debug("src rect is 0\n");
        *dst_rect = *dst_crop;
        return;
    }
    if (src_crop->w == 0 || src_crop->h == 0) {
        fsemu_layout_log_debug("src crop is 0\n");
        *dst_rect = *dst_crop;
        return;
    }

    double scale_x = (double)src_rect->w / src_crop->w;
    double scale_y = (double)src_rect->h / src_crop->h;
    fsemu_layout_log_debug("src_rect->w %d / src_crop->w %d = scale_x %0.2f\n", src_rect->w,
                           src_crop->w, scale_x);
    // printf("src_rect->h %d / src_crop->h %d = scale_y %0.2f\n",
    //        src_rect->h,
    //        src_crop->h,
    //        scale_y);

    dst_rect->w = dst_crop->w * scale_x;
    dst_rect->h = dst_crop->h * scale_y;
    dst_rect->x = dst_crop->x - dst_rect->w * src_crop->x / src_rect->w;
    dst_rect->y = dst_crop->y - dst_rect->h * src_crop->y / src_rect->h;

    // printf(
    //     "dst_crop->h = %d --> dst_rect->h = %d\n",
    //     dst_crop->h, dst_rect->h);
}

void fsemu_layout_fit_picture(const fsemu_rect_t *area, int source_width, int source_height,
                              double pixel_aspect_ratio, bool half_steps, fsemu_rect_t *picture)
{
    // Read once, so that the whole layout follows one mode when another thread changes it.
    int zoom_mode = fsemu_layout_zoom_mode();
    fsemu_rect_t video_area;
    video_area_from_client_area(area, zoom_mode, &video_area);

    if (source_width <= 0 || source_height <= 0) {
        source_width = 4;
        source_height = 3;
    }
    // The square pixels stretch mode (FSEMU_STRETCH_MODE, set at startup) overrides the source's.
    if (fsemu_layout.stretch_mode == FSEMU_STRETCH_MODE_SQUARE_PIXELS) {
        pixel_aspect_ratio = 1.0;
    }

    fsemu_rect_t src_crop;
    // C64
    src_crop.x = (768 - 640) / 2;
    src_crop.y = 70; // not (544 - 400) / 2;
    src_crop.w = 640;
    src_crop.h = 400;
    if (zoom_mode == 2) {
        src_crop.x -= 16;
        src_crop.y -= 16;
        src_crop.w += 16 * 2;
        src_crop.h += 16 * 2;
    }

    // Zoom modes 2 and 3 fit the crop above, then grow the picture so that the crop lands there.
    int fit_width = zoom_mode >= 2 ? src_crop.w : source_width;
    int fit_height = zoom_mode >= 2 ? src_crop.h : source_height;

    fsemu_fit_policy_t policy;
    switch (fsemu_layout_get_fit_policy()) {
    case FSEMU_LAYOUT_FIT_POLICY_LINES:
        policy = FSEMU_FIT_POLICY_LINES;
        break;
    case FSEMU_LAYOUT_FIT_POLICY_INTEGER:
        policy = FSEMU_FIT_POLICY_INTEGER;
        break;
    case FSEMU_LAYOUT_FIT_POLICY_STRETCH:
        policy = FSEMU_FIT_POLICY_STRETCH;
        break;
    default:
        policy = FSEMU_FIT_POLICY_FIT;
        break;
    }
    fsemu_fit_rect_t fit_area = {video_area.x, video_area.y, video_area.w, video_area.h};
    fsemu_fit_rect_t fitted;
    fsemu_fit_picture(&fit_area, fit_width, fit_height, pixel_aspect_ratio, half_steps, policy,
                      &fitted);
    picture->x = fitted.x;
    picture->y = fitted.y;
    picture->w = fitted.w;
    picture->h = fitted.h;

    if (zoom_mode >= 2) {
        fsemu_rect_t src_rect;
        src_rect.x = 0;
        src_rect.y = 0;
        src_rect.w = source_width;
        src_rect.h = source_height;
        fsemu_rect_t dst_rect;
        dst_rect_from_dst_crop(&src_rect, &src_crop, picture, &dst_rect);

        *picture = dst_rect;

        // FIXME: We probably want to output two different rects here:
        // - a video rect which is a sub-rectangle of video_area
        // - a crop rect which specifies what part of the emulation video
        //   to render
        // Right now we just increase the video rect so that the crop is
        // sized and positioned correctly, but that means that the video
        // can go outside the video_area, and also that we get bleed
        // effects from "border" pixels.
    }
}

void fsemu_layout_video_rect(fsemu_rect_t *rect)
{
    fsemu_layout_fit_picture(&fsemu_layout.client_area, fsemu_layout.video_width,
                             fsemu_layout.video_height, fsemu_layout.pixel_aspect_ratio,
                             fsemu_layout.half_steps, rect);
}

int fsemu_scale_mode(void)
{
    return FSEMU_MAX_SCALING;
}

bool fsemu_custom_frame(void)
{
    static bool custom_frame = false;
    static int initialized = 0;
    if (!initialized) {
        if (getenv("FSE_CUSTOM_FRAME")) {
            if (getenv("FSE_CUSTOM_FRAME")[0] == '1') {
                custom_frame = 1;
            }
        }
    }
    return custom_frame;
}

int fsemu_stretch_clamp(void)
{
    return 10;
}
