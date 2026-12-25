/*
 * The picture's fit into the emulation surface (fs/emu/fit.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/emu/fit.h"

#include <math.h>

#include <algorithm>

// The lines and integer policies' size: as many steps as fit vertically, and horizontally the exact
// width for the pixel aspect ratio (lines) or the number of steps closest to it (integer), with
// fewer steps when the width does not fit. A step scales the source by 1, or by 0.5 with
// half_steps. Returns false, with w and h unchanged, when not even one step fits.
static bool fit_steps(int area_w, int area_h, int source_width, int source_height,
                      double pixel_aspect_ratio, bool half_steps, bool whole_columns, int *w,
                      int *h)
{
    int steps_per_pixel = half_steps ? 2 : 1;
    for (int y = area_h * steps_per_pixel / source_height; y > 0; y--) {
        double x = y * pixel_aspect_ratio;
        if (whole_columns) {
            x = std::max(lround(x), 1L);
        }
        int width = (int)lround(source_width * x / steps_per_pixel);
        if (width <= area_w) {
            *w = width;
            *h = source_height * y / steps_per_pixel;
            return true;
        }
    }
    return false;
}

void fsemu_fit_picture(const fsemu_fit_rect_t *area, int source_width, int source_height,
                       double pixel_aspect_ratio, bool half_steps, fsemu_fit_policy_t policy,
                       fsemu_fit_rect_t *picture)
{
    if (source_width <= 0 || source_height <= 0) {
        source_width = 4;
        source_height = 3;
    }
    if (pixel_aspect_ratio <= 0.0) {
        pixel_aspect_ratio = 1.0;
    }
    int w = area->w;
    int h = area->h;
    bool stepped = false;
    if (policy == FSEMU_FIT_POLICY_LINES || policy == FSEMU_FIT_POLICY_INTEGER) {
        stepped = fit_steps(area->w, area->h, source_width, source_height, pixel_aspect_ratio,
                            half_steps, policy == FSEMU_FIT_POLICY_INTEGER, &w, &h);
    }
    if (!stepped && policy != FSEMU_FIT_POLICY_STRETCH && area->w > 0 && area->h > 0) {
        double aspect = (double)source_width / source_height * pixel_aspect_ratio;
        // Rounded, so that a picture meant to fill the area's height exactly (4:3 in 1080 lines)
        // is not one pixel short.
        if (aspect < (double)area->w / area->h) {
            w = (int)lround(area->h * aspect);
        } else {
            h = (int)lround(area->w / aspect);
        }
    }
    picture->w = w;
    picture->h = h;
    picture->x = area->x + (area->w - w) / 2;
    picture->y = area->y + (area->h - h) / 2;
}

// One direction of the area fit: from the area's position on the screen (start, size) and the
// room the window has before and after it, the part of the frame shown (source_start, source_end)
// and where it is drawn (picture_start, picture_end). With a stepped scale, the frame is shown in
// whole steps of unit frame pixels, so that the picture's edges are whole screen pixels.
static void fit_area_span(int window_start, int window_size, int area_frame_start,
                          int area_frame_size, int frame_size, double scale, int area_start,
                          int area_size, int unit, int *source_start, int *source_end,
                          int *picture_start, int *picture_end)
{
    int before = (int)floor((area_start - window_start) / scale);
    int after = (int)floor((window_start + window_size - area_start - area_size) / scale);
    before -= before % unit;
    after -= after % unit;
    int start = std::max(area_frame_start - before, 0);
    int end = std::min(area_frame_start + area_frame_size + after, frame_size);
    if (end < start) {
        end = start;
    }
    *source_start = start;
    *source_end = end;
    *picture_start = area_start + (int)lround((start - area_frame_start) * scale);
    *picture_end = area_start + (int)lround((end - area_frame_start) * scale);
}

void fsemu_fit_area(const fsemu_fit_rect_t *window, int frame_width, int frame_height,
                    const fsemu_fit_rect_t *area, double pixel_aspect_ratio, bool half_steps,
                    bool integer, fsemu_fit_area_t *fit)
{
    *fit = {};
    fit->picture = {window->x, window->y, 0, 0};
    fit->area = fit->picture;
    if (window->w <= 0 || window->h <= 0 || area->w <= 0 || area->h <= 0 || frame_width <= 0 ||
        frame_height <= 0) {
        return;
    }
    if (pixel_aspect_ratio <= 0.0) {
        pixel_aspect_ratio = 1.0;
    }
    int unit = half_steps ? 2 : 1;
    if (integer) {
        // A half rounded up (lround rounds away from zero): 2.5 is 3, so that NTSC at 5/6
        // fills 720 lines as tables of integer scales have it.
        for (int v = window->h * unit / area->h; v > 0; v--) {
            int h = std::max((int)lround(v * pixel_aspect_ratio), 1);
            if ((long long)area->w * h <= (long long)window->w * unit) {
                fit->h_steps = h;
                fit->v_steps = v;
                break;
            }
        }
    }
    double scale_x, scale_y;
    if (fit->v_steps) {
        scale_x = (double)fit->h_steps / unit;
        scale_y = (double)fit->v_steps / unit;
    } else {
        scale_y = std::min((double)window->h / area->h,
                           (double)window->w / (area->w * pixel_aspect_ratio));
        scale_x = scale_y * pixel_aspect_ratio;
        // The normal fit is not stepped: the source's edges need not be whole steps.
        unit = 1;
    }
    int area_w = std::min((int)lround(area->w * scale_x), window->w);
    int area_h = std::min((int)lround(area->h * scale_y), window->h);
    fit->area.x = window->x + (window->w - area_w) / 2;
    fit->area.y = window->y + (window->h - area_h) / 2;
    fit->area.w = area_w;
    fit->area.h = area_h;

    int x0, x1, y0, y1, px0, px1, py0, py1;
    fit_area_span(window->x, window->w, area->x, area->w, frame_width, scale_x, fit->area.x, area_w,
                  unit, &x0, &x1, &px0, &px1);
    fit_area_span(window->y, window->h, area->y, area->h, frame_height, scale_y, fit->area.y,
                  area_h, unit, &y0, &y1, &py0, &py1);
    fit->source = {x0, y0, x1 - x0, y1 - y0};
    fit->picture = {px0, py0, px1 - px0, py1 - py0};
}
