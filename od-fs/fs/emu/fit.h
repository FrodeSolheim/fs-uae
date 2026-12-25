/*
 * The picture's fit into the emulation surface: the picture rectangle for a source of a size and
 * pixel aspect ratio, under a fit policy. Pure, kept apart from fs/emu/layout.cpp (which adds the
 * zoom modes and the policies' state) so that it can be tested alone (od-fs/tests/fsemu).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSEMU_FIT_H
#define FSEMU_FIT_H

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

// A rectangle in pixels, laid out as SDL_Rect.
typedef struct fsemu_fit_rect_t {
    int x;
    int y;
    int w;
    int h;
} fsemu_fit_rect_t;

// FIT: as large as fits at the source's aspect. LINES: a whole number of steps vertically, as many
// as fit, and the width exact for the pixel aspect ratio. INTEGER: a whole number of steps in both
// directions, the horizontal number the closest to the vertical one at the pixel aspect ratio.
// STRETCH: the whole area. LINES and INTEGER are FIT where not even one step fits.
typedef enum {
    FSEMU_FIT_POLICY_FIT,
    FSEMU_FIT_POLICY_LINES,
    FSEMU_FIT_POLICY_INTEGER,
    FSEMU_FIT_POLICY_STRETCH,
} fsemu_fit_policy_t;

// The picture rectangle for a source of source_width x source_height pixels, each
// pixel_aspect_ratio times as wide as it is high (0 or less: square), in area, centred in it. A
// step (LINES and INTEGER) is one screen pixel for each source pixel, or with half_steps one for
// two: for a source where the pixels of the lowest resolution are doubled in both directions (the
// Amiga's, in a hires and line-doubled buffer), so that those get whole screen pixels.
void fsemu_fit_picture(const fsemu_fit_rect_t *area, int source_width, int source_height,
                       double pixel_aspect_ratio, bool half_steps, fsemu_fit_policy_t policy,
                       fsemu_fit_rect_t *picture);

// The area fit's result. The steps are screen pixels for each step of the source (a lores pixel
// and line with half_steps), across and down; both are 0 for the normal fit.
typedef struct fsemu_fit_area_t {
    int h_steps;
    int v_steps;
    // The part of the frame shown (frame pixels), and where it is drawn (window pixels).
    fsemu_fit_rect_t source;
    fsemu_fit_rect_t picture;
    // Where the area is (window pixels), centred in the window; it may reach past the picture
    // where the area reaches past the frame.
    fsemu_fit_rect_t area;
} fsemu_fit_area_t;

// The area fit (fs/emu/layout.h): the area, a rectangle of the frame (frame_width x frame_height
// pixels) that must be visible, as large as the window allows, centred, each pixel
// pixel_aspect_ratio times as wide as it is high (0 or less: square), and as much of the frame
// around it as the window has room for. With integer, in whole steps: vertically the most at which
// the area's height fits the window, horizontally the number closest to that times the pixel
// aspect ratio (a half rounded up), fewer when the width does not fit; with half_steps a step is
// one screen pixel for two frame pixels, as in fsemu_fit_picture. Without integer, or where not
// even one step fits, the normal fit: the area as large as fits at the exact ratio. The window is
// in pixels, never display units.
void fsemu_fit_area(const fsemu_fit_rect_t *window, int frame_width, int frame_height,
                    const fsemu_fit_rect_t *area, double pixel_aspect_ratio, bool half_steps,
                    bool integer, fsemu_fit_area_t *fit);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSEMU_FIT_H */
