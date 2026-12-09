/*
 * fsapp's OpenGL: the context it asks for, what it logs about the context it got, and the loader of
 * the GL functions it uses beyond GL 1.1. See od-fs/Docs/Development/OpenGL context.md.
 *
 * Copyright (c) 2026 Frode Solheim
 */

#include "fs/app/gl.h"

#include <string>

#include "fs/app/mainthread.h"

fsapp_gl_functions_t fsapp_gl;
bool fsapp_gl_core;
bool fsapp_gl_has_framebuffers;
bool fsapp_gl_has_float_framebuffers;
bool fsapp_gl_has_srgb_framebuffers;

// macOS has OpenGL above 2.1 (and GLSL above 1.20) only in its core profile, which shaders that
// need GLSL 1.30 or later run in. Elsewhere the compatibility profiles of Mesa and the vendors
// have the later versions too (at most 3.1, GLSL 1.40, on the Raspberry Pi).
#ifdef SDL_PLATFORM_MACOS
#define DEFAULT_PROFILE FSAPP_GL_PROFILE_CORE
#else
#define DEFAULT_PROFILE FSAPP_GL_PROFILE_COMPATIBILITY
#endif

fsapp_gl_profile_t fsapp_gl_get_wanted_profile(void)
{
    SDL_assert(SDL_IsMainThread());
    const char *value = SDL_getenv("FSAPP_GL_PROFILE");
    if (value && SDL_strcmp(value, "core") == 0) {
        SDL_Log("OpenGL profile wanted: core (FSAPP_GL_PROFILE=%s)", value);
        return FSAPP_GL_PROFILE_CORE;
    }
    if (value && SDL_strcmp(value, "compatibility") == 0) {
        SDL_Log("OpenGL profile wanted: compatibility (FSAPP_GL_PROFILE=%s)", value);
        return FSAPP_GL_PROFILE_COMPATIBILITY;
    }
    SDL_Log("OpenGL profile wanted: %s (the default%s)",
            DEFAULT_PROFILE == FSAPP_GL_PROFILE_CORE ? "core" : "compatibility",
            value ? ", FSAPP_GL_PROFILE is neither core nor compatibility" : "");
    return DEFAULT_PROFILE;
}

// The depth buffer is for the compositor's depth order (16 bits is SDL's default, and the depth
// values used are exact in 16 bits; more is fine). The back buffer's alpha is left at SDL's default
// of 8 bits. A core request gives 3.3 or 4.1 on macOS (SDL asks for its 3.2 core profile), and
// the newest core version elsewhere; macOS's core profile is always forward-compatible, and the
// flag is set everywhere so that the core path elsewhere is the same.
void fsapp_gl_set_context_attributes(fsapp_gl_profile_t profile)
{
    SDL_assert(SDL_IsMainThread());
    if (profile == FSAPP_GL_PROFILE_CORE) {
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 3);
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 2);
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_CORE);
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_FLAGS, SDL_GL_CONTEXT_FORWARD_COMPATIBLE_FLAG);
    } else {
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 2);
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 1);
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, 0);
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_FLAGS, 0);
    }
    SDL_GL_SetAttribute(SDL_GL_DOUBLEBUFFER, 1);
    SDL_GL_SetAttribute(SDL_GL_DEPTH_SIZE, 16);
    SDL_Log("OpenGL context requested: %s, double buffered, depth size 16",
            profile == FSAPP_GL_PROFILE_CORE ? "version 3.2, core profile, forward-compatible"
                                             : "version 2.1, no profile");
}

// The major.minor at the start of GL_VERSION ("<major>.<minor>[.<release>][ <vendor's
// information>]"), or 0.0 when it cannot be read. An OpenGL ES context (which fsapp does not ask
// for) has "OpenGL ES " in front, and is taken as one of unknown version.
static const char *get_version(int *major, int *minor)
{
    const char *version = (const char *)glGetString(GL_VERSION);
    if (version == NULL || SDL_sscanf(version, "%d.%d", major, minor) != 2) {
        *major = 0;
        *minor = 0;
    }
    return version;
}

// The profile mask is in OpenGL 3.2 and later; before that, there is no core profile.
void fsapp_gl_read_profile(void)
{
    FSAPP_MAINTHREAD_ASSERT_DRAWING_SIDE();
    int major;
    int minor;
    get_version(&major, &minor);
    GLint mask = 0;
    if (major > 3 || (major == 3 && minor >= 2)) {
        glGetIntegerv(GL_CONTEXT_PROFILE_MASK, &mask);
    }
    fsapp_gl_core = (mask & GL_CONTEXT_CORE_PROFILE_BIT) != 0;
    SDL_Log("OpenGL profile: %s", fsapp_gl_core ? "core" : "compatibility");
}

// A core context has no GL_EXTENSIONS string: the extensions are read one by one (glGetStringi,
// OpenGL 3.0), and logged as one line as in a compatibility context.
static void log_extensions(void)
{
    if (!fsapp_gl_core) {
        const char *str = (const char *)glGetString(GL_EXTENSIONS);
        if (str) {
            SDL_Log("OpenGL extensions: %s\n", str);
        }
        return;
    }
    auto get_stringi = (PFNGLGETSTRINGIPROC)SDL_GL_GetProcAddress("glGetStringi");
    if (get_stringi == NULL) {
        return;
    }
    GLint count = 0;
    glGetIntegerv(GL_NUM_EXTENSIONS, &count);
    std::string extensions;
    for (GLint i = 0; i < count; i++) {
        const char *name = (const char *)get_stringi(GL_EXTENSIONS, (GLuint)i);
        if (name) {
            if (!extensions.empty()) {
                extensions += ' ';
            }
            extensions += name;
        }
    }
    SDL_Log("OpenGL extensions: %s\n", extensions.c_str());
}

static void log_attribute(const char *name, SDL_GLAttr attribute)
{
    int value = 0;
    if (SDL_GL_GetAttribute(attribute, &value)) {
        SDL_Log("OpenGL %s: %d", name, value);
    } else {
        SDL_Log("OpenGL %s: unknown (%s)", name, SDL_GetError());
    }
}

void fsapp_gl_log_information(void)
{
    const char *str;
    str = (const char *)glGetString(GL_VENDOR);
    if (str) {
        SDL_Log("OpenGL vendor: %s\n", str);
    }
    str = (const char *)glGetString(GL_RENDERER);
    if (str) {
        SDL_Log("OpenGL renderer: %s\n", str);
    }
    str = (const char *)glGetString(GL_VERSION);
    if (str) {
        SDL_Log("OpenGL version: %s\n", str);
    }
    str = (const char *)glGetString(GL_SHADING_LANGUAGE_VERSION);
    if (str) {
        SDL_Log("OpenGL shading language version: %s\n", str);
    }
    log_extensions();
    int max_texture_size;
    glGetIntegerv(GL_MAX_TEXTURE_SIZE, &max_texture_size);
    SDL_Log("OpenGL reported max texture size: %dx%d\n", max_texture_size, max_texture_size);
    // What was obtained, which can differ from what was asked for (more depth bits are fine).
    log_attribute("depth size", SDL_GL_DEPTH_SIZE);
    log_attribute("alpha size", SDL_GL_ALPHA_SIZE);
}

// The version fsapp draws with.
#define NEEDED_MAJOR_VERSION 2
#define NEEDED_MINOR_VERSION 1

char *fsapp_gl_check_version(void)
{
    FSAPP_MAINTHREAD_ASSERT_DRAWING_SIDE();
    int major;
    int minor;
    const char *version = get_version(&major, &minor);
    if (major > NEEDED_MAJOR_VERSION ||
        (major == NEEDED_MAJOR_VERSION && minor >= NEEDED_MINOR_VERSION)) {
        return NULL;
    }
    char *message = NULL;
    if (SDL_asprintf(&message, "OpenGL %d.%d is needed, but the OpenGL version is %s",
                     NEEDED_MAJOR_VERSION, NEEDED_MINOR_VERSION,
                     version ? version : "unknown") < 0) {
        return SDL_strdup("OpenGL 2.1 is needed");
    }
    return message;
}

// Whether the context has a feature of OpenGL 3.0, by its version or as an extension (or the other
// one, when not NULL).
static bool has_gl_3_feature(const char *extension, const char *other_extension)
{
    int major;
    int minor;
    get_version(&major, &minor);
    return major >= 3 || SDL_GL_ExtensionSupported(extension) ||
           (other_extension != NULL && SDL_GL_ExtensionSupported(other_extension));
}

// REVIEW: With Mesa (GLX or EGL), SDL_GL_GetProcAddress returns a dispatch stub for any name that
// starts with gl, also one the driver does not have, so a missing function is only found where the
// platform returns NULL for it: WGL on Windows (where an old driver, or Microsoft's GDI renderer
// with GL 1.1, lacks them) and macOS. Elsewhere the version check (fsapp_gl_check_version) is the
// guard.
const char *fsapp_gl_load_functions(void)
{
    FSAPP_MAINTHREAD_ASSERT_DRAWING_SIDE();
    fsapp_gl_functions_t functions;
#define FSAPP_GL_LOAD_FUNCTION(type, name)                                                         \
    functions.name = (type)SDL_GL_GetProcAddress("gl" #name);                                      \
    if (functions.name == NULL) {                                                                  \
        return "gl" #name;                                                                         \
    }
    FSAPP_GL_FUNCTIONS(FSAPP_GL_LOAD_FUNCTION)
    if (fsapp_gl_core) {
        FSAPP_GL_CORE_FUNCTIONS(FSAPP_GL_LOAD_FUNCTION)
    } else {
#define FSAPP_GL_CLEAR_FUNCTION(type, name) functions.name = NULL;
        FSAPP_GL_CORE_FUNCTIONS(FSAPP_GL_CLEAR_FUNCTION)
#undef FSAPP_GL_CLEAR_FUNCTION
    }
#undef FSAPP_GL_LOAD_FUNCTION
    // ARB_framebuffer_object has the same functions as 3.0 (the older EXT one's have other names).
    bool has_framebuffers = has_gl_3_feature("GL_ARB_framebuffer_object", NULL);
#define FSAPP_GL_LOAD_OPTIONAL_FUNCTION(type, name)                                                \
    functions.name = (type)SDL_GL_GetProcAddress("gl" #name);                                      \
    has_framebuffers = has_framebuffers && functions.name != NULL;
    FSAPP_GL_FRAMEBUFFER_FUNCTIONS(FSAPP_GL_LOAD_OPTIONAL_FUNCTION)
#undef FSAPP_GL_LOAD_OPTIONAL_FUNCTION
    fsapp_gl = functions;
    fsapp_gl_has_framebuffers = has_framebuffers;
    // Float textures (GL_RGBA32F); whether a framebuffer of one is complete is the driver's, which
    // the chain checks.
    fsapp_gl_has_float_framebuffers =
        has_framebuffers && has_gl_3_feature("GL_ARB_texture_float", NULL);
    // sRGB textures are in OpenGL 2.1, which fsapp needs; drawing into one with conversion
    // (GL_FRAMEBUFFER_SRGB) is in 3.0 or either extension (the same enum).
    fsapp_gl_has_srgb_framebuffers =
        has_framebuffers && has_gl_3_feature("GL_ARB_framebuffer_sRGB", "GL_EXT_framebuffer_sRGB");
    SDL_Log("OpenGL framebuffer objects: %s (float: %s, sRGB: %s)", has_framebuffers ? "yes" : "no",
            fsapp_gl_has_float_framebuffers ? "yes" : "no",
            fsapp_gl_has_srgb_framebuffers ? "yes" : "no");
#define FSAPP_GL_COUNT_FUNCTION(type, name) +1
    int count = 0 FSAPP_GL_FUNCTIONS(FSAPP_GL_COUNT_FUNCTION);
    if (fsapp_gl_core) {
        count += 0 FSAPP_GL_CORE_FUNCTIONS(FSAPP_GL_COUNT_FUNCTION);
    }
#undef FSAPP_GL_COUNT_FUNCTION
    SDL_Log("OpenGL functions loaded (%d)", count);
    return NULL;
}
