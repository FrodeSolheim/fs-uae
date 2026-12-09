/*
 * Paths: shapes filled or stroked with antialiasing (plutovg) in a surface's buffer. See
 * fs/app/path.h.
 *
 * Copyright (c) 2026 Frode Solheim
 */

#include "fs/app/path.h"

#include <plutovg.h>

static void add_command(plutovg_canvas_t *canvas, const fsapp_path_command_t &command)
{
    const float *v = command.values;
    switch (command.op) {
    case FSAPP_PATH_MOVE_TO:
        plutovg_canvas_move_to(canvas, v[0], v[1]);
        break;
    case FSAPP_PATH_LINE_TO:
        plutovg_canvas_line_to(canvas, v[0], v[1]);
        break;
    case FSAPP_PATH_CUBIC_TO:
        plutovg_canvas_cubic_to(canvas, v[0], v[1], v[2], v[3], v[4], v[5]);
        break;
    case FSAPP_PATH_CLOSE:
        plutovg_canvas_close_path(canvas);
        break;
    case FSAPP_PATH_RECTANGLE:
        plutovg_canvas_rect(canvas, v[0], v[1], v[2], v[3]);
        break;
    case FSAPP_PATH_CIRCLE:
        plutovg_canvas_circle(canvas, v[0], v[1], v[2]);
        break;
    }
}

static plutovg_line_cap_t line_cap(fsapp_path_cap_t cap)
{
    switch (cap) {
    case FSAPP_PATH_CAP_ROUND:
        return PLUTOVG_LINE_CAP_ROUND;
    case FSAPP_PATH_CAP_SQUARE:
        return PLUTOVG_LINE_CAP_SQUARE;
    case FSAPP_PATH_CAP_BUTT:
        break;
    }
    return PLUTOVG_LINE_CAP_BUTT;
}

bool fsapp_path_draw(const fsapp_path_target_t *target, const fsapp_path_command_t *commands,
                     size_t count, const fsapp_path_paint_t *paint)
{
    if (target->pixels == nullptr || target->width <= 0 || target->height <= 0 ||
        target->clip_w <= 0 || target->clip_h <= 0 || count == 0) {
        return true;
    }
    plutovg_surface_t *surface =
        plutovg_surface_create_for_data(reinterpret_cast<unsigned char *>(target->pixels),
                                        target->width, target->height, target->width * 4);
    if (surface == nullptr) {
        return false;
    }
    plutovg_canvas_t *canvas = plutovg_canvas_create(surface);
    if (canvas == nullptr) {
        plutovg_surface_destroy(surface);
        return false;
    }

    // The clip is in the buffer's pixels, before the origin's translation.
    plutovg_canvas_clip_rect(canvas, (float)target->clip_x, (float)target->clip_y,
                             (float)target->clip_w, (float)target->clip_h);
    plutovg_canvas_translate(canvas, target->origin_x, target->origin_y);
    for (size_t i = 0; i < count; i++) {
        add_command(canvas, commands[i]);
    }
    plutovg_canvas_set_rgba(canvas, paint->r / 255.0f, paint->g / 255.0f, paint->b / 255.0f,
                            paint->a / 255.0f);
    if (paint->line_width > 0) {
        plutovg_canvas_set_line_width(canvas, paint->line_width);
        plutovg_canvas_set_line_cap(canvas, line_cap(paint->cap));
        plutovg_canvas_stroke(canvas);
    } else {
        plutovg_canvas_fill(canvas);
    }

    plutovg_canvas_destroy(canvas);
    plutovg_surface_destroy(surface);
    return true;
}
