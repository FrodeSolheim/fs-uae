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

// FIT: as large as fits at the source's aspect. INTEGER: whole steps of lores pixels (half steps
// of a hires or interlaced source), the horizontal step the closest to the vertical one at the
// pixel aspect ratio. STRETCH: the whole area.
typedef enum {
    FSEMU_FIT_POLICY_FIT,
    FSEMU_FIT_POLICY_INTEGER,
    FSEMU_FIT_POLICY_STRETCH,
} fsemu_fit_policy_t;

// The picture rectangle for a source of source_width x source_height pixels, each
// pixel_aspect_ratio times as wide as it is high (0 or less: square), in area, centred in it.
void fsemu_fit_picture(const fsemu_fit_rect_t *area, int source_width, int source_height,
                       double pixel_aspect_ratio, fsemu_fit_policy_t policy,
                       fsemu_fit_rect_t *picture);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSEMU_FIT_H */
