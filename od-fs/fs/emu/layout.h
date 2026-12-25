#ifndef FSEMU_LAYOUT_H
#define FSEMU_LAYOUT_H

#include <stdbool.h>

#include "fs/emu/common.h"
#include "fs/emu/types.h"

#ifdef __cplusplus
extern "C" {
#endif

void fsemu_layout_init(void);

void fsemu_layout_set_size(fsemu_size_t *size);
void fsemu_layout_set_size_2(int width, int height);

void fsemu_layout_set_client_margins(int margins[4]);

void fsemu_layout_set_video_size(int width, int height);
// The video's pixel aspect ratio: a pixel's width divided by its height (0: square).
void fsemu_layout_set_pixel_aspect_ratio(double pixel_aspect_ratio);
// Whether the video is scaled by half steps under the lines and integer policies (fs/emu/fit.h).
void fsemu_layout_set_half_steps(bool half_steps);

// The emulation surface's rectangle in the host window (pixels), where the video is laid out. Set
// on the drawing side when the picture rectangle is worked out (fs/emu/video.cpp).
void fsemu_layout_set_client_area(const fsemu_rect_t *rect);
void fsemu_layout_client_area(fsemu_rect_t *rect);

// FIXME: Deprecated
#define fsemu_layout_client_rect fsemu_layout_client_area

void fsemu_layout_client_offset_scale(double *ox, double *oy, double *sx, double *sy);

void fsemu_layout_video_area(fsemu_rect_t *rect);
void fsemu_layout_video_rect(fsemu_rect_t *rect);
// The picture rectangle that the layout gives for a source of source_width x source_height pixels
// at a pixel aspect ratio (a pixel's width divided by its height, 0: square), with half steps or
// not (fs/emu/fit.h), in an emulation surface at area, under the picture policies, as
// fsemu_layout_video_rect gives it while drawing. Any thread: it reads no state the drawing side
// writes.
void fsemu_layout_fit_picture(const fsemu_rect_t *area, int source_width, int source_height,
                              double pixel_aspect_ratio, bool half_steps, fsemu_rect_t *picture);

// The stretch mode option (FSEMU_STRETCH_MODE_*). FILL_SCREEN sets the fit policy to stretch, and
// SQUARE_PIXELS replaces the source's pixel aspect ratio with 1.
int fsemu_layout_stretch_mode(void);
void fsemu_layout_set_stretch_mode(int stretch_mode);

int fsemu_layout_zoom_mode(void);
int fsemu_layout_cycle_zoom_mode(void);
void fsemu_layout_set_zoom_mode(int zoom_mode);

// The picture policies: settings that the top (or fsemu's shortcuts: Mod+Z, Mod+S) changes from
// any thread, atomically, and that fsemu reads where it decides the crop, the fit and the filter.

// Which part of the emulated frame is shown. The emulator reads it when it sets the limits of a
// frame: a fixed area (FIXED, the default) or the area in use (AUTO). Mod+K toggles it.
typedef enum {
    FSEMU_LAYOUT_CROP_POLICY_FIXED,
    FSEMU_LAYOUT_CROP_POLICY_AUTO,
} fsemu_layout_crop_policy_t;

fsemu_layout_crop_policy_t fsemu_layout_get_crop_policy(void);
void fsemu_layout_set_crop_policy(fsemu_layout_crop_policy_t policy);

// How the picture is fitted into the emulation surface (fs/emu/fit.h): as large as fits at its
// aspect (FIT, the default), with every line the same number of screen pixels high and the exact
// width for the aspect (LINES), with every pixel a whole number of screen pixels in both directions
// and the aspect only close (INTEGER), or filling the surface (STRETCH, the FILL_SCREEN stretch
// mode). Mod+S goes through the first three.
typedef enum {
    FSEMU_LAYOUT_FIT_POLICY_FIT,
    FSEMU_LAYOUT_FIT_POLICY_LINES,
    FSEMU_LAYOUT_FIT_POLICY_INTEGER,
    FSEMU_LAYOUT_FIT_POLICY_STRETCH,
} fsemu_layout_fit_policy_t;

fsemu_layout_fit_policy_t fsemu_layout_get_fit_policy(void);
void fsemu_layout_set_fit_policy(fsemu_layout_fit_policy_t policy);

// How the picture is sampled when it is scaled: SHARP (the default), where every pixel of the
// picture looks equally large, with the screen pixels that two of them share a blend of the two,
// LINEAR or NEAREST. Mod+I goes through them.
typedef enum {
    FSEMU_LAYOUT_FILTER_LINEAR,
    FSEMU_LAYOUT_FILTER_NEAREST,
    FSEMU_LAYOUT_FILTER_SHARP,
} fsemu_layout_filter_t;

fsemu_layout_filter_t fsemu_layout_get_filter(void);
void fsemu_layout_set_filter(fsemu_layout_filter_t filter);

// The monitor scaling mode (the default scaling mode, and so far the only one): the picture is
// shown on a 4:3 "glass", and four knobs, as on a monitor, choose the part of the emulated frame
// that fills it: the horizontal and vertical position move it, and the horizontal and vertical size
// make the picture larger on the glass (a smaller part of the frame) or smaller. fsemu keeps the
// knobs; the emulator reads them where it sets a frame's limits
// (fsemu_video_get_frame_monitor_knobs) and gives the frame the pixel aspect ratio that shows the
// limits at 4:3. The knobs count steps (an emulator's own unit: for FS-UAE, hires pixels and lines
// from the standard screen area). The positions are the same for both video standards, the sizes
// are each standard's own. Set from any thread (the top, at a session's start, and fsemu's
// shortcuts: Mod+arrows, Mod+Shift+arrows).

typedef enum {
    FSEMU_LAYOUT_VIDEO_STANDARD_PAL,
    FSEMU_LAYOUT_VIDEO_STANDARD_NTSC,
    FSEMU_LAYOUT_VIDEO_STANDARD_COUNT,
} fsemu_layout_video_standard_t;

typedef struct {
    // Positive moves the picture right (h) or down (v).
    int h_position;
    int v_position;
    // Positive makes the picture larger: a step takes a pixel (h) or line (v) off each side of the
    // part of the frame shown.
    int h_size;
    int v_size;
} fsemu_layout_monitor_knobs_t;

// The knobs' range: a value set outside it is clamped.
#define FSEMU_LAYOUT_MONITOR_KNOB_MIN -128
#define FSEMU_LAYOUT_MONITOR_KNOB_MAX 128

// The knobs for a video standard.
void fsemu_layout_get_monitor_knobs(fsemu_layout_video_standard_t standard,
                                    fsemu_layout_monitor_knobs_t *knobs);
void fsemu_layout_set_monitor_position(int h_position, int v_position);
void fsemu_layout_set_monitor_size(fsemu_layout_video_standard_t standard, int h_size, int v_size);

// The video standard of the last frame whose knobs the emulator read, whose sizes the shortcuts
// change (PAL until a frame is read).
fsemu_layout_video_standard_t fsemu_layout_get_monitor_standard(void);
void fsemu_layout_set_monitor_standard(fsemu_layout_video_standard_t standard);

// The area fit, a scaling mode beside the monitor mode: a rectangle that must be visible (the area)
// is shown as large as the window allows, centred, at a pixel aspect ratio, with as much of the
// frame around it as the window has room for (fs/emu/fit.h). A picture is set for each video
// standard from any thread (the top: a plugin's set_picture); while one is set for either standard
// the area fit is on, instead of the monitor mode, and a standard without one gets the emulator's
// default area. The area is in the emulator's unit and from its origin, as the monitor knobs (for
// FS-UAE, hires pixels and lines from the standard screen area's top left corner); the emulator
// reads it where it sets a frame's limits (fsemu_video_get_frame_area_picture) and gives the frame
// its area in the frame's pixels.
typedef struct {
    // Whether the standard has a picture.
    bool set;
    int x;
    int y;
    int w;
    int h;
    // The pixel aspect ratio aimed for: a pixel's width divided by its height (0 or less: the
    // emulator's own for the standard).
    double pixel_aspect_ratio;
} fsemu_layout_area_picture_t;

// Set the pictures for PAL and NTSC (NULL, or one not set: none for that standard); with neither
// set, the area fit is off.
void fsemu_layout_set_area_pictures(const fsemu_layout_area_picture_t *pal,
                                    const fsemu_layout_area_picture_t *ntsc);
// Whether the area fit is on; picture gets the standard's (set false when it has none).
bool fsemu_layout_get_area_picture(fsemu_layout_video_standard_t standard,
                                   fsemu_layout_area_picture_t *picture);

// Whether the area fit shows the area in whole steps (on by default): the user's setting, not the
// data's (integer_scaling, set by the top at a session's start). Any thread.
bool fsemu_layout_get_integer_scaling(void);
void fsemu_layout_set_integer_scaling(bool integer_scaling);

int fsemu_scale_mode(void);
void fsemu_set_scale_mode(int scale_mode);

int fsemu_stretch_clamp(void);
bool fsemu_custom_frame(void);

// App events, pushed when a shortcut changes the fit policy or the filter, with the new one's name
// as strdata ("fit", "lines", "integer" or "stretch"; "linear", "nearest" or "sharp").
#define FSEMU_LAYOUT_FIT_POLICY_EVENT "FSEMU_FIT_POLICY"
#define FSEMU_LAYOUT_FILTER_EVENT "FSEMU_FILTER"
// App event, pushed when a shortcut has turned a monitor knob, with the knobs as strdata:
// "position <h> <v>", or "size <pal|ntsc> <h> <v>".
#define FSEMU_LAYOUT_MONITOR_EVENT "FSEMU_MONITOR"

enum { FSEMU_MAX_SCALING };

enum {
    FSEMU_STRETCH_MODE_CORRECT_ASPECT,
    FSEMU_STRETCH_MODE_FILL_SCREEN,
    FSEMU_STRETCH_MODE_SQUARE_PIXELS,
    FSEMU_STRETCH_MODE_MAX // Do not use
};

#ifdef __cplusplus
}
#endif

#endif /* FSEMU_LAYOUT_H */
