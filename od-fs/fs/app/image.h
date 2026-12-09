/*
 * Images for the UI: loading, sizing SVG images and tinting, also from Python (_fsapp_image).
 *
 * Copyright (c) 2025-2026 Frode Solheim
 */

#ifndef FSAPP_IMAGE_H
#define FSAPP_IMAGE_H

#include "fs/app/config.h"

#include "fs/log.h"
#include "fs/app/refable.h"

struct fsapp_image;
typedef struct fsapp_image fsapp_image_t;

#ifdef __cplusplus
extern "C" {
#endif

void fsapp_image_init(void);

void fsapp_image_ref(fsapp_image_t *font);

void fsapp_image_unref(fsapp_image_t *font);

fsapp_image_t *fsapp_image_load(const char *name);

fsapp_image_t *fsapp_image_load_sized_svg(const char *name, int width, int height);

// The image file's data in memory (PNG and the other formats SDL_image reads), decoded into a new
// image, with one reference for the caller, or NULL if it cannot be decoded (SDL's error is set).
fsapp_image_t *fsapp_image_create_from_data(const void *data, size_t size);

// Tints the image's own pixels: every pixel that is not transparent gets the colour, its alpha
// multiplied by the colour's alpha.
void fsapp_image_tint(fsapp_image_t *image, uint8_t r, uint8_t g, uint8_t b, uint8_t a);

// A tinted copy of the image (as fsapp_image_tint), with one reference for the caller, or NULL on
// failure (SDL's error is set).
fsapp_image_t *fsapp_image_create_tinted(fsapp_image_t *image, uint8_t r, uint8_t g, uint8_t b,
                                         uint8_t a);

// A copy of the image with each pixel's alpha multiplied by opacity (0 to 1, clamped), with one
// reference for the caller, or NULL on failure (SDL's error is set).
fsapp_image_t *fsapp_image_create_faded(fsapp_image_t *image, float opacity);

// An image of width by height pixels from premultiplied BGRA pixels (bytes B, G, R, A, rows of
// width * 4 bytes from the top, as fsapp_image's get_pixels gives them), with one reference for
// the caller, or NULL on failure (SDL's error is set).
fsapp_image_t *fsapp_image_create_from_pixels(int width, int height, const uint8_t *pixels);

// Copies the image's pixels into pixels (width * height * 4 bytes) as bytes R, G, B, A with
// straight alpha, as a file has them, rows of width * 4 bytes from the top. Returns false on
// failure (SDL's error is set).
bool fsapp_image_copy_rgba_pixels(fsapp_image_t *image, void *pixels);

#include <SDL3_image/SDL_image.h>

struct fsapp_image {
    FSAPP_REFABLE;

    SDL_Surface *surface;
};

#ifdef __cplusplus
}
#endif

#endif /* FSAPP_IMAGE_H */
