/*
 * Pass chains on the drawing side: taking the chains set (fs/app/chain.h) and running them, for the
 * compositor and streamed content (od-fs/Docs/Development/Pass chains.md). All calls are the main
 * loop's drawing side's.
 *
 * Copyright (c) 2026 Frode Solheim
 */

#ifndef FSAPP_CHAIN_RUNNER_H
#define FSAPP_CHAIN_RUNNER_H

#include <SDL3/SDL.h>
#include <SDL3/SDL_opengl.h>

#ifdef __cplusplus
extern "C" {
#endif

// Takes the chains set since the last frame began: drops each surface's old chain and compiles
// the new one (dropped, with FSAPP_STREAMED_CHAIN_FAILED_EVENT, when it fails). Call when a frame
// begins, before drawing below.
void fsapp_chain_runner_take_new_chains(void);

// What a run of a surface's chain draws from: the front texture and its size, the source rectangle
// in it, which commit it is (a number that changes with each commit), and the size of the
// picture rectangle in pixels.
typedef struct fsapp_chain_runner_input {
    GLuint texture;
    int texture_width;
    int texture_height;
    SDL_Rect source;
    // How many rows of the source make one line (fsapp_surface_commit_streamed_frame): the
    // original has one row of each.
    int rows_per_line;
    Uint64 commit;
    // The commit's frame in the timing trace, or FS_TRACE_NO_FRAME.
    int64_t trace_frame;
    int picture_width;
    int picture_height;
} fsapp_chain_runner_input_t;

// Runs the surface's chain on the input when it must (a new commit, a new picture size or a new
// chain), and returns its output texture (8-bit RGBA, exactly the picture's size, the picture's
// top row at t = 0), or 0 when the surface has no chain (or its chain failed now, and was
// dropped). Sets the GL state it relies on, and leaves the framebuffer binding at the window's,
// texture unit 0 active and the viewport for the caller to set. Step 4 only.
GLuint fsapp_chain_runner_run(const void *id, const fsapp_chain_runner_input_t *input);

// Tells the runner that the surface with that id is destroyed: drops its chain, if it has one,
// with its GL objects, and a chain set on it and not taken yet.
void fsapp_chain_runner_on_surface_destroyed(const void *id);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_CHAIN_RUNNER_H */
