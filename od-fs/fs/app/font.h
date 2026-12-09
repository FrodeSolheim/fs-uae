/*
 * Fonts: loading them and drawing text, also from Python (_fsapp_font).
 *
 * Copyright (c) 2025-2026 Frode Solheim
 */

#ifndef FSAPP_FONT_H
#define FSAPP_FONT_H

#include "fs/app/config.h"

struct fsapp_font;
typedef struct fsapp_font fsapp_font_t;

#ifdef __cplusplus
extern "C" {
#endif

void fsapp_font_init(void);

void fsapp_font_ref(fsapp_font_t *font);

void fsapp_font_unref(fsapp_font_t *font);

// The font file at size pixels. For a variable font, weight (100 to 900, as in CSS) and
// optical_size (the size the text is meant to be read at, in points) set those axes; 0 leaves an
// axis at the font's default, and a static font ignores both. letter_spacing (in pixels, also
// negative) is added between characters, with optional ligatures turned off unless it is 0.
// Without hinting, glyphs keep their outlines' heights instead of being fitted to the pixel grid.
fsapp_font_t *fsapp_font_load(const char *name, int size, int weight, float optical_size,
                              float letter_spacing, bool hinting);

#ifdef __cplusplus
}
#endif

#endif /* FSAPP_FONT_H */
