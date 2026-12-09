/*
 * The click count of synthetic mouse buttons (see fs/app/clicks.h), as SDL_mouse.c counts.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/app/clicks.h"

#include <cmath>

int fsapp_clicks_press(fsapp_clicks_t *clicks, int64_t now_ns, float x, float y,
                       int64_t double_click_ns, float radius)
{
    if (now_ns >= clicks->last_press_ns + double_click_ns ||
        std::fabs(x - clicks->last_x) > radius || std::fabs(y - clicks->last_y) > radius) {
        clicks->count = 0;
    }
    clicks->last_press_ns = now_ns;
    clicks->last_x = x;
    clicks->last_y = y;
    if (clicks->count < 255) {
        clicks->count++;
    }
    return clicks->count;
}
