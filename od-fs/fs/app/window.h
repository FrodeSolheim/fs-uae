/*
 * The host window.
 *
 * Copyright (c) 2025-2026 Frode Solheim
 */

#ifndef FSAPP_WINDOW_H
#define FSAPP_WINDOW_H

#ifdef __cplusplus
extern "C" {
#endif

#include <SDL3/SDL.h>

// Dots drawn on the host window's background colour, where no surface covers it: a grid of round
// dots, antialiased, with centres at (spacing * (i + 0.5), spacing * (j + 0.5)) from the area's top
// left corner. A dot's radius grows from min_radius to max_radius along the area's diagonal: with t
// the dot centre's x + y over the area's width + height (clamped to 0 to 1), the radius is
// min_radius + (max_radius - min_radius) * sin(t * pi / 2). Dots outside the area continue the
// grid at the radius of the nearest end. All in pixels; no dots when spacing is 0.
typedef struct fsapp_background_dots {
    int spacing;
    SDL_Rect area;
    float min_radius;
    float max_radius;
    // Not premultiplied.
    SDL_Color color;
} fsapp_background_dots_t;

struct fsapp_window {
    SDL_Window *window;
    // The size asked for, in pixels, until the window is created; then its size in window
    // coordinates.
    int width;
    int height;

    SDL_Color background_color;
    // Written on the UI thread and read on the host window side, under background_dots_lock.
    fsapp_background_dots_t background_dots;
    SDL_SpinLock background_dots_lock;
    const char *title;
    bool fullscreen;
    // The desktop's own title bar and borders (the window_decorations setting "native") instead of
    // a borderless window with FS-UAE's, drawn by the UI and dragged and resized by the hit test.
    bool native_decorations;
    // bool mousegrab;
    bool relative_mouse;
};

typedef struct fsapp_window fsapp_window_t;

// The host window, once the main thread has created it (NULL before).
extern fsapp_window_t *g_fsapp_window;

#ifdef __cplusplus
}
#endif

#endif /* FSAPP_WINDOW_H */
