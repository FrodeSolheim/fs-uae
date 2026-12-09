/*
 * The click count of synthetic mouse buttons (the automation channel's, fs/app/automation-input.h):
 * the count SDL3 gives a real mouse's presses (SDL_MouseButtonEvent.clicks; SDL_mouse.c), 2 for a
 * double click, which fsgui uses. A press counts one more than the button's last press when it
 * comes before the double-click time has passed since that press, and no further than the
 * double-click radius from it along either axis; else it is 1 again. A release has the count of its
 * press.
 *
 * A pure unit: no SDL or other module, so that its tests (od-fs/tests/fsapp/test_clicks.py) compile
 * its source file alone. The caller passes the time and SDL's settings.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSAPP_CLICKS_H
#define FSAPP_CLICKS_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// One button's clicks: the last press's time, position and count. Starts zeroed.
typedef struct fsapp_clicks {
    int64_t last_press_ns;
    float last_x;
    float last_y;
    int count;
} fsapp_clicks_t;

// A press of the button at now_ns (SDL_GetTicksNS) and a position (in window coordinates, SDL's
// for the radius): returns its count, at most 255, and remembers it as the last press. The
// double-click time is in nanoseconds, the radius in window coordinates.
int fsapp_clicks_press(fsapp_clicks_t *clicks, int64_t now_ns, float x, float y,
                       int64_t double_click_ns, float radius);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_CLICKS_H */
