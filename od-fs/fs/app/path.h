/*
 * Paths: shapes filled or stroked with antialiasing (plutovg) in a surface's buffer, at float
 * positions and line widths, for what fsapp's other drawing functions (whole pixels, no
 * antialiasing) cannot draw well: circles, diagonal lines, strokes thinner or wider than whole
 * pixels.
 *
 * A pure unit with no SDL or other module (only plutovg, in od-fs/3rdparty/plutovg), so that its
 * tests (od-fs/tests/fsapp) compile it alone with plutovg.
 *
 * The buffer is fsapp's (fs/app/surface.h): premultiplied 0xAARRGGBB pixels in native byte order,
 * which is plutovg's own format, width pixels per row with no padding. Shapes are blended over
 * what is in it (source over). A stroke is centred on the path, as in SVG.
 *
 * Copyright (c) 2026 Frode Solheim
 */

#ifndef FSAPP_PATH_H
#define FSAPP_PATH_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum fsapp_path_op {
    // To x, y (values 0 and 1), starting a new subpath.
    FSAPP_PATH_MOVE_TO,
    // A line to x, y.
    FSAPP_PATH_LINE_TO,
    // A cubic Bézier curve with the control points x1, y1 and x2, y2, to x, y (values 0 to 5).
    FSAPP_PATH_CUBIC_TO,
    // A line back to the subpath's start, closing it.
    FSAPP_PATH_CLOSE,
    // A closed rectangle at x, y with the width and height (values 0 to 3).
    FSAPP_PATH_RECTANGLE,
    // A closed circle around cx, cy with the radius (values 0 to 2).
    FSAPP_PATH_CIRCLE,
} fsapp_path_op_t;

typedef struct fsapp_path_command {
    fsapp_path_op_t op;
    float values[6];
} fsapp_path_command_t;

// The ends of a stroke's open subpaths.
typedef enum fsapp_path_cap {
    FSAPP_PATH_CAP_BUTT,
    FSAPP_PATH_CAP_ROUND,
    FSAPP_PATH_CAP_SQUARE,
} fsapp_path_cap_t;

typedef struct fsapp_path_paint {
    // A straight (not premultiplied) colour.
    uint8_t r, g, b, a;
    // Filled (with the nonzero rule) when the line width is 0, else stroked with that width in
    // pixels and the cap, and mitered corners.
    float line_width;
    fsapp_path_cap_t cap;
} fsapp_path_paint_t;

typedef struct fsapp_path_target {
    uint32_t *pixels;
    int width;
    int height;
    // Drawn only inside this rectangle of the buffer, in pixels.
    int clip_x, clip_y, clip_w, clip_h;
    // Added to every position in the path.
    float origin_x, origin_y;
} fsapp_path_target_t;

// Draws the path's commands in the target with the paint. Does nothing for an empty buffer, clip or
// path. Returns false when plutovg could not allocate what it needs.
bool fsapp_path_draw(const fsapp_path_target_t *target, const fsapp_path_command_t *commands,
                     size_t count, const fsapp_path_paint_t *paint);

#ifdef __cplusplus
}
#endif

#endif // FSAPP_PATH_H
