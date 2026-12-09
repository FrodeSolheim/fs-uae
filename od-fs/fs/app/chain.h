/*
 * Pass chains on streamed content: the builder of a chain description (GLSL passes with their
 * names bound to meanings fsapp knows), which loaders of preset formats use, and the call that sets
 * a chain on a surface's streamed content. How fsapp compiles and runs a chain, and when it fails,
 * is in od-fs/Docs/Development/Pass chains.md; the drawing side's calls are in
 * fs/app/chain-runner.h.
 *
 * Unstable, like the other calls for streamed content (fs/app/surface.h).
 *
 * Copyright (c) 2026 Frode Solheim
 */

#ifndef FSAPP_CHAIN_H
#define FSAPP_CHAIN_H

#include <SDL3/SDL.h>
#include <stdbool.h>

#include "fs/app/surface.h"

#ifdef __cplusplus
extern "C" {
#endif

// The app event queued when the drawing side drops a chain that failed, with a short reason as
// strdata (fsapp_events_push).
#define FSAPP_STREAMED_CHAIN_FAILED_EVENT "FSAPP_STREAMED_CHAIN_FAILED"

typedef struct fsapp_chain fsapp_chain_t;

// What a pass's size is relative to, per axis: its input (the source), the chain's output (the
// picture rectangle's size), the original, or a size in pixels.
typedef enum fsapp_chain_scale_type {
    FSAPP_CHAIN_SCALE_SOURCE,
    FSAPP_CHAIN_SCALE_VIEWPORT,
    FSAPP_CHAIN_SCALE_ORIGINAL,
    FSAPP_CHAIN_SCALE_ABSOLUTE,
} fsapp_chain_scale_type_t;

typedef struct fsapp_chain_scale {
    fsapp_chain_scale_type_t type;
    // The factor (relative types) or the size in pixels (FSAPP_CHAIN_SCALE_ABSOLUTE).
    float factor;
    int size;
} fsapp_chain_scale_t;

typedef enum fsapp_chain_filter {
    FSAPP_CHAIN_FILTER_LINEAR,
    FSAPP_CHAIN_FILTER_NEAREST,
} fsapp_chain_filter_t;

typedef enum fsapp_chain_wrap {
    // Clamp to the border, which is transparent black.
    FSAPP_CHAIN_WRAP_BORDER,
    FSAPP_CHAIN_WRAP_EDGE,
    FSAPP_CHAIN_WRAP_REPEAT,
    FSAPP_CHAIN_WRAP_MIRRORED_REPEAT,
} fsapp_chain_wrap_t;

typedef enum fsapp_chain_format {
    FSAPP_CHAIN_FORMAT_RGBA8,
    FSAPP_CHAIN_FORMAT_FLOAT,
    FSAPP_CHAIN_FORMAT_SRGB,
} fsapp_chain_format_t;

// A pass, as given to fsapp_chain_add_pass. The sources have no #version line: their versions are
// apart (0 for none), and fsapp writes the line.
typedef struct fsapp_chain_pass {
    const char *vertex_source;
    int vertex_version;
    const char *fragment_source;
    int fragment_version;
    // The size of the framebuffer the pass draws into, per axis (not used for the last pass).
    fsapp_chain_scale_t scale_x;
    fsapp_chain_scale_t scale_y;
    // How the pass's input is sampled.
    fsapp_chain_filter_t filter;
    fsapp_chain_wrap_t wrap;
    // The format of the framebuffer the pass draws into (not used for the last pass).
    fsapp_chain_format_t format;
    // Whether the pass's input is mipmapped (for the first pass, the original).
    bool mipmap;
    // The frame count is taken modulo this (0: not).
    int frame_count_mod;
} fsapp_chain_pass_t;

// How a binding's value is given to the GLSL: a sampler, a vec2, an attribute, a mat4, a float or
// an int uniform.
typedef enum fsapp_chain_kind {
    FSAPP_CHAIN_KIND_SAMPLER,
    FSAPP_CHAIN_KIND_VEC2,
    FSAPP_CHAIN_KIND_ATTRIBUTE,
    FSAPP_CHAIN_KIND_MAT4,
    FSAPP_CHAIN_KIND_FLOAT,
    FSAPP_CHAIN_KIND_INT,
} fsapp_chain_kind_t;

// What a binding is. The first four are about a texture (fsapp_chain_texture_t).
typedef enum fsapp_chain_meaning {
    // The texture (a sampler).
    FSAPP_CHAIN_MEANING_TEXTURE,
    // Its texture size and its input size (vec2, in texels; the same, as every texture is exactly
    // its picture's size).
    FSAPP_CHAIN_MEANING_TEXTURE_SIZE,
    FSAPP_CHAIN_MEANING_INPUT_SIZE,
    // Its texture coordinate (an attribute): the quad's, 0 to 1, whatever the texture, so it needs
    // no texture to exist.
    FSAPP_CHAIN_MEANING_TEX_COORD,
    // The size of what the pass draws into (vec2).
    FSAPP_CHAIN_MEANING_OUTPUT_SIZE,
    // The MVP matrix (mat4).
    FSAPP_CHAIN_MEANING_MVP,
    // The vertex coordinate and the vertex colour (attributes; the colour is white).
    FSAPP_CHAIN_MEANING_VERTEX_COORD,
    FSAPP_CHAIN_MEANING_COLOUR,
    // The number of commits since the chain's first run (modulo the pass's modulus), and the frame
    // direction (always 1); ints or floats by the binding's kind.
    FSAPP_CHAIN_MEANING_FRAME_COUNT,
    FSAPP_CHAIN_MEANING_FRAME_DIRECTION,
    // A parameter's value (fsapp_chain_add_parameter), by its index.
    FSAPP_CHAIN_MEANING_PARAMETER,
} fsapp_chain_meaning_t;

// Which texture a meaning about a texture is about.
typedef enum fsapp_chain_texture {
    // The pass's own input: the original for the first pass, else the output of the pass before.
    FSAPP_CHAIN_TEXTURE_SOURCE,
    FSAPP_CHAIN_TEXTURE_ORIGINAL,
    // The output of pass N (absolute, from 1 for the first pass, which fsapp_chain_add_pass gives
    // index 0; 0 is the original). A pass reads only the outputs of the passes before it.
    FSAPP_CHAIN_TEXTURE_PASS,
    // Earlier frame N (0 is the current original), at most 7.
    FSAPP_CHAIN_TEXTURE_EARLIER_FRAME,
    // Lookup texture N (fsapp_chain_add_lookup_texture), from 0.
    FSAPP_CHAIN_TEXTURE_LOOKUP,
} fsapp_chain_texture_t;

// A lookup texture, as given to fsapp_chain_add_lookup_texture: width x height pixels of 8-bit
// RGBA (bytes R, G, B, A, straight alpha, rows of width * 4 bytes from the top), sampled with the
// filter and the wrap mode, mipmapped or not.
typedef struct fsapp_chain_lookup_texture {
    int width;
    int height;
    const void *pixels;
    fsapp_chain_filter_t filter;
    fsapp_chain_wrap_t wrap;
    bool mipmap;
} fsapp_chain_lookup_texture_t;

typedef struct fsapp_chain_binding {
    // The name in the pass's GLSL.
    const char *name;
    fsapp_chain_kind_t kind;
    fsapp_chain_meaning_t meaning;
    // For the meanings about a texture: which, and its index where it needs one.
    fsapp_chain_texture_t texture;
    int index;
} fsapp_chain_binding_t;

// An empty chain description. Any thread, one thread at a time for a description. The builder
// copies what it is given, so the caller's memory can go once a call returns.
fsapp_chain_t *fsapp_chain_create(void);

// Frees a description that was never handed to fsapp_chain_set_streamed.
void fsapp_chain_destroy(fsapp_chain_t *chain);

// Adds a pass after the others; returns its index. The last pass draws into the chain's output.
int fsapp_chain_add_pass(fsapp_chain_t *chain, const fsapp_chain_pass_t *pass);

// Adds a parameter with its value after the others; returns its index, for bindings of
// FSAPP_CHAIN_MEANING_PARAMETER.
int fsapp_chain_add_parameter(fsapp_chain_t *chain, float value);

// Adds a lookup texture after the others; returns its index, for bindings of
// FSAPP_CHAIN_TEXTURE_LOOKUP. A texture without pixels (a size below 1) is 1 x 1 transparent
// black.
int fsapp_chain_add_lookup_texture(fsapp_chain_t *chain,
                                   const fsapp_chain_lookup_texture_t *texture);

// Binds a name in the GLSL of the pass with that index to a meaning. A name the pass's program
// does not use costs nothing, so a loader binds every name its format offers.
void fsapp_chain_bind(fsapp_chain_t *chain, int pass, const fsapp_chain_binding_t *binding);

// Sets the chain on the surface's streamed content, taking the description, or with NULL removes
// the chain. Any thread. The drawing side takes the newest when it next begins a frame, and a
// chain set before the content's first commit waits for it.
void fsapp_chain_set_streamed(fsapp_surface_t *surface, fsapp_chain_t *chain);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_CHAIN_H */
