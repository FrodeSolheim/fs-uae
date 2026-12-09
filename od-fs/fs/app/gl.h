/*
 * fsapp's OpenGL: the context it asks for (a core context on macOS, a compatibility context
 * elsewhere; see od-fs/Docs/Development/OpenGL context.md), what it logs about the context it got,
 * and the loader of the GL functions it uses beyond GL 1.1.
 *
 * The table of functions is fsapp's own: no other module uses it (the graphics calls are to stay in
 * fsapp). GL 1.1 functions are called directly.
 *
 * Copyright (c) 2026 Frode Solheim
 */

#ifndef FSAPP_GL_H
#define FSAPP_GL_H

#include <SDL3/SDL.h>
#include <SDL3/SDL_opengl.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum fsapp_gl_profile {
    // OpenGL 2.1 asked for with no profile: a compatibility context (macOS's legacy 2.1 profile).
    FSAPP_GL_PROFILE_COMPATIBILITY,
    // OpenGL 3.2 core, forward-compatible.
    FSAPP_GL_PROFILE_CORE,
} fsapp_gl_profile_t;

// The profile to ask for first: core on macOS, compatibility elsewhere, unless FSAPP_GL_PROFILE
// (core or compatibility) chooses. Logs the choice. Call on the main thread.
fsapp_gl_profile_t fsapp_gl_get_wanted_profile(void);

// Ask SDL for the context that fsapp draws in, of the profile, double buffered, with a 16-bit depth
// buffer. The alpha size is left at SDL's default of 8 bits. Call on the main thread before the
// host window is created, and again before the other profile's context is tried.
void fsapp_gl_set_context_attributes(fsapp_gl_profile_t profile);

// Whether the current context is a core profile context (OpenGL 3.2 or later, with the core
// profile bit). Read by fsapp_gl_read_profile; only for the main loop's drawing side.
extern bool fsapp_gl_core;

// Read and log the current context's profile into fsapp_gl_core. Call with the context current
// (the main loop's drawing side), first of all.
void fsapp_gl_read_profile(void);

// Log the OpenGL information of the current context: vendor, renderer, version, shading language
// version, extensions, the maximum texture size, and the depth and alpha sizes obtained. Call with
// the context current (the main loop's drawing side).
void fsapp_gl_log_information(void);

// Check that the current context's OpenGL version (the major.minor at the start of GL_VERSION) is
// at least 2.1, the version fsapp draws with. Returns NULL when it is, otherwise the message to
// stop with, which the caller frees with SDL_free. Call with the context current (the main loop's
// drawing side), before fsapp_gl_load_functions: on some platforms (Mesa) every function is found
// whatever the version, so the version is what tells a context that is too old.
char *fsapp_gl_check_version(void);

// The GL functions beyond GL 1.1 that fsapp uses, with their types from SDL's GL extension header
// (SDL_opengl_glext.h), as X(type, name), the name without its gl prefix. To use another one, add
// it here (in alphabetical order); it is then loaded with the others and called as
// fsapp_gl.Name(...). FSAPP_GL_CORE_FUNCTIONS are the ones only a core context needs, loaded only
// in one (NULL otherwise).
#define FSAPP_GL_FUNCTIONS(X)                                                                      \
    X(PFNGLACTIVETEXTUREPROC, ActiveTexture)                                                       \
    X(PFNGLATTACHSHADERPROC, AttachShader)                                                         \
    X(PFNGLBINDATTRIBLOCATIONPROC, BindAttribLocation)                                             \
    X(PFNGLBINDBUFFERPROC, BindBuffer)                                                             \
    X(PFNGLBLENDFUNCSEPARATEPROC, BlendFuncSeparate)                                               \
    X(PFNGLBUFFERDATAPROC, BufferData)                                                             \
    X(PFNGLCOMPILESHADERPROC, CompileShader)                                                       \
    X(PFNGLCREATEPROGRAMPROC, CreateProgram)                                                       \
    X(PFNGLCREATESHADERPROC, CreateShader)                                                         \
    X(PFNGLDELETEBUFFERSPROC, DeleteBuffers)                                                       \
    X(PFNGLDELETEPROGRAMPROC, DeleteProgram)                                                       \
    X(PFNGLDELETESHADERPROC, DeleteShader)                                                         \
    X(PFNGLDISABLEVERTEXATTRIBARRAYPROC, DisableVertexAttribArray)                                 \
    X(PFNGLENABLEVERTEXATTRIBARRAYPROC, EnableVertexAttribArray)                                   \
    X(PFNGLGENBUFFERSPROC, GenBuffers)                                                             \
    X(PFNGLGETATTRIBLOCATIONPROC, GetAttribLocation)                                               \
    X(PFNGLGETPROGRAMINFOLOGPROC, GetProgramInfoLog)                                               \
    X(PFNGLGETPROGRAMIVPROC, GetProgramiv)                                                         \
    X(PFNGLGETSHADERINFOLOGPROC, GetShaderInfoLog)                                                 \
    X(PFNGLGETSHADERIVPROC, GetShaderiv)                                                           \
    X(PFNGLGETUNIFORMLOCATIONPROC, GetUniformLocation)                                             \
    X(PFNGLLINKPROGRAMPROC, LinkProgram)                                                           \
    X(PFNGLSHADERSOURCEPROC, ShaderSource)                                                         \
    X(PFNGLUNIFORM1FPROC, Uniform1f)                                                               \
    X(PFNGLUNIFORM1IPROC, Uniform1i)                                                               \
    X(PFNGLUNIFORM2FPROC, Uniform2f)                                                               \
    X(PFNGLUNIFORM4FPROC, Uniform4f)                                                               \
    X(PFNGLUNIFORMMATRIX4FVPROC, UniformMatrix4fv)                                                 \
    X(PFNGLUSEPROGRAMPROC, UseProgram)                                                             \
    X(PFNGLVERTEXATTRIB4FPROC, VertexAttrib4f)                                                     \
    X(PFNGLVERTEXATTRIBPOINTERPROC, VertexAttribPointer)

#define FSAPP_GL_CORE_FUNCTIONS(X)                                                                 \
    X(PFNGLBINDVERTEXARRAYPROC, BindVertexArray)                                                   \
    X(PFNGLGENVERTEXARRAYSPROC, GenVertexArrays)

// The framebuffer object functions (OpenGL 3.0, or ARB_framebuffer_object, which also has
// glGenerateMipmap), which only pass chains use (fs/app/chain.h): loaded where the context has
// them, and NULL otherwise, so that a context without them still draws everything else
// (fsapp_gl_has_framebuffers).
#define FSAPP_GL_FRAMEBUFFER_FUNCTIONS(X)                                                          \
    X(PFNGLBINDFRAMEBUFFERPROC, BindFramebuffer)                                                   \
    X(PFNGLCHECKFRAMEBUFFERSTATUSPROC, CheckFramebufferStatus)                                     \
    X(PFNGLDELETEFRAMEBUFFERSPROC, DeleteFramebuffers)                                             \
    X(PFNGLFRAMEBUFFERTEXTURE2DPROC, FramebufferTexture2D)                                         \
    X(PFNGLGENERATEMIPMAPPROC, GenerateMipmap)                                                     \
    X(PFNGLGENFRAMEBUFFERSPROC, GenFramebuffers)

typedef struct fsapp_gl_functions {
#define FSAPP_GL_DECLARE_FUNCTION(type, name) type name;
    FSAPP_GL_FUNCTIONS(FSAPP_GL_DECLARE_FUNCTION)
    FSAPP_GL_CORE_FUNCTIONS(FSAPP_GL_DECLARE_FUNCTION)
    FSAPP_GL_FRAMEBUFFER_FUNCTIONS(FSAPP_GL_DECLARE_FUNCTION)
#undef FSAPP_GL_DECLARE_FUNCTION
} fsapp_gl_functions_t;

// The loaded functions (NULL until fsapp_gl_load_functions has loaded them). Only for the main
// loop's drawing side, which loads them when its first frame starts.
extern fsapp_gl_functions_t fsapp_gl;

// Load the functions in the table with SDL_GL_GetProcAddress (on every platform), with the context
// current, the core functions only in a core context (after fsapp_gl_read_profile). Returns NULL
// when all were found, otherwise the name of the first that is missing (with its gl prefix), and
// the table is left as it was. The framebuffer functions are loaded where the context has them
// (fsapp_gl_has_framebuffers), and a context without them is no failure.
const char *fsapp_gl_load_functions(void);

// Whether the context has framebuffer objects (OpenGL 3.0 or ARB_framebuffer_object, and every
// function of FSAPP_GL_FRAMEBUFFER_FUNCTIONS found). Set by fsapp_gl_load_functions; only for the
// main loop's drawing side.
extern bool fsapp_gl_has_framebuffers;

// Whether the context, with framebuffer objects, has float textures (OpenGL 3.0 or
// ARB_texture_float) and sRGB framebuffers (sRGB textures, and GL_FRAMEBUFFER_SRGB in OpenGL 3.0,
// ARB_framebuffer_sRGB or EXT_framebuffer_sRGB), which pass chains fall back from (fs/app/chain.h).
// Set by fsapp_gl_load_functions; only for the main loop's drawing side.
extern bool fsapp_gl_has_float_framebuffers;
extern bool fsapp_gl_has_srgb_framebuffers;

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_GL_H */
