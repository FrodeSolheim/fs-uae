/*
 * The picture's fit into the emulation surface (fs/emu/fit.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/emu/fit.h"

#include <math.h>

// The integer policy's size: the source scaled by whole steps of lores pixels (half steps of the
// source, assumed hires and interlaced), vertically as many as fit, and horizontally the closest
// to that at the pixel aspect ratio, both fewer when the horizontal steps do not fit.
// REVIEW: How integer scaling should treat a non-square PAR is an open question in the plan; this
// keeps the old NTSC rule (1.2), generalised to the PAR.
static void fit_integer(int area_w, int area_h, int source_width, int source_height,
                        double pixel_aspect_ratio, int *w, int *h)
{
    int lores_w = source_width / 2 > 0 ? source_width / 2 : 1;
    int lores_h = source_height / 2 > 0 ? source_height / 2 : 1;
    int max_x = area_w / lores_w;
    int scale_y = area_h / lores_h;
    int scale_x = (int)lround(scale_y * pixel_aspect_ratio);
    while (scale_x > max_x && scale_y > 0) {
        scale_y -= 1;
        scale_x = (int)lround(scale_y * pixel_aspect_ratio);
    }
    *w = (int)(source_width * scale_x / 2.0);
    *h = (int)(source_height * scale_y / 2.0);
}

void fsemu_fit_picture(const fsemu_fit_rect_t *area, int source_width, int source_height,
                       double pixel_aspect_ratio, fsemu_fit_policy_t policy,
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
    if (policy == FSEMU_FIT_POLICY_INTEGER) {
        fit_integer(area->w, area->h, source_width, source_height, pixel_aspect_ratio, &w, &h);
    } else if (policy == FSEMU_FIT_POLICY_FIT && area->w > 0 && area->h > 0) {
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
