/*
 * Pass chains on streamed content: the builder (fs/app/chain.h) and the runner
 * (fs/app/chain-runner.h). How a chain is compiled and run: od-fs/Docs/Development/Pass chains.md.
 *
 * Copyright (c) 2026 Frode Solheim
 */

#include "fs/app/chain.h"

#include <SDL3/SDL.h>
#include <SDL3/SDL_opengl.h>

#include <memory>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

#include "fs/trace.h"
#include "fs/app/chain-runner.h"
#include "fs/app/events.h"
#include "fs/app/gl.h"
#include "fs/app/gldraw.h"
#include "fs/app/mainthread.h"

namespace
{

struct binding_description {
    std::string name;
    fsapp_chain_kind_t kind;
    fsapp_chain_meaning_t meaning;
    fsapp_chain_texture_t texture;
    int index;
};

struct pass_description {
    // The pass as given, without its sources (vertex_source and fragment_source are NULL).
    fsapp_chain_pass_t settings;
    std::string vertex_source;
    std::string fragment_source;
    std::vector<binding_description> bindings;
};

struct lookup_texture_description {
    // The texture as given, without its pixels (pixels is NULL).
    fsapp_chain_lookup_texture_t settings;
    std::vector<Uint8> pixels;
};

} // namespace

struct fsapp_chain {
    std::vector<pass_description> passes;
    std::vector<float> parameters;
    std::vector<lookup_texture_description> lookup_textures;
};

fsapp_chain_t *fsapp_chain_create(void)
{
    return new fsapp_chain_t();
}

void fsapp_chain_destroy(fsapp_chain_t *chain)
{
    delete chain;
}

int fsapp_chain_add_pass(fsapp_chain_t *chain, const fsapp_chain_pass_t *pass)
{
    pass_description description = {};
    description.settings = *pass;
    description.settings.vertex_source = NULL;
    description.settings.fragment_source = NULL;
    description.vertex_source = pass->vertex_source ? pass->vertex_source : "";
    description.fragment_source = pass->fragment_source ? pass->fragment_source : "";
    chain->passes.push_back(std::move(description));
    return (int)chain->passes.size() - 1;
}

int fsapp_chain_add_parameter(fsapp_chain_t *chain, float value)
{
    chain->parameters.push_back(value);
    return (int)chain->parameters.size() - 1;
}

int fsapp_chain_add_lookup_texture(fsapp_chain_t *chain,
                                   const fsapp_chain_lookup_texture_t *texture)
{
    lookup_texture_description description = {};
    description.settings = *texture;
    description.settings.pixels = NULL;
    if (texture->width < 1 || texture->height < 1 || texture->pixels == NULL) {
        description.settings.width = 1;
        description.settings.height = 1;
        description.pixels.assign(4, 0);
    } else {
        const Uint8 *pixels = (const Uint8 *)texture->pixels;
        description.pixels.assign(pixels, pixels + (size_t)texture->width * texture->height * 4);
    }
    chain->lookup_textures.push_back(std::move(description));
    return (int)chain->lookup_textures.size() - 1;
}

void fsapp_chain_bind(fsapp_chain_t *chain, int pass, const fsapp_chain_binding_t *binding)
{
    SDL_assert(pass >= 0 && pass < (int)chain->passes.size());
    if (pass < 0 || pass >= (int)chain->passes.size() || binding->name == NULL) {
        return;
    }
    chain->passes[pass].bindings.push_back(
        {binding->name, binding->kind, binding->meaning, binding->texture, binding->index});
}

// -------------------------------------------------------------------------------------------------
// Setting a chain: handed from any thread to the drawing side.

// The chains set and not taken yet, by the surface's id: the newest of each (NULL: none).
static std::mutex g_new_chains_mutex;
static std::unordered_map<const void *, std::unique_ptr<fsapp_chain_t>> g_new_chains;

void fsapp_chain_set_streamed(fsapp_surface_t *surface, fsapp_chain_t *chain)
{
    SDL_assert(surface->streamed);
    std::lock_guard<std::mutex> lock(g_new_chains_mutex);
    // An older chain not taken yet is freed here.
    g_new_chains[surface] = std::unique_ptr<fsapp_chain_t>(chain);
}

// -------------------------------------------------------------------------------------------------
// The drawing side.

namespace
{

struct compiled_binding {
    const binding_description *description;
    GLint location;
};

struct compiled_pass {
    GLuint program;
    std::vector<compiled_binding> bindings;
};

// A texture and the framebuffer that draws into it, of a size (0 x 0 until made) and a format
// (8-bit RGBA unless a pass's own, after the fallbacks).
struct target {
    GLuint texture;
    GLuint framebuffer;
    int width;
    int height;
    fsapp_chain_format_t format;
};

// A surface's chain, compiled.
struct runner {
    std::unique_ptr<fsapp_chain_t> description;
    std::vector<compiled_pass> passes;
    target original;
    // The ring of earlier frames: earlier frame N is earlier[N - 1], each the original of an
    // earlier run at its own size. As deep as the highest earlier frame a pass reads, so empty
    // when none does.
    std::vector<target> earlier;
    // The outputs of the passes but the last, by pass.
    std::vector<target> targets;
    target output;
    // The lookup textures, by index (no framebuffers).
    std::vector<target> lookup_textures;
    // Whether it has run, the commit it ran on, and the commit of its first run, from which the
    // frame count counts.
    bool has_run;
    Uint64 commit;
    Uint64 first_commit;
};

} // namespace

// By the surface's id.
static std::unordered_map<const void *, runner> g_runners;

// The vertex buffer with the quad that every pass draws, and the vertex array a core context
// needs, made with the first chain.
static GLuint g_vertex_buffer;
static GLuint g_vertex_array;

// The quad as a triangle strip, as RetroArch's GL 2 driver draws into framebuffers: the vertex
// coordinates and the texture coordinates are the same (each texture is exactly its picture's
// size), (0, 0) at the framebuffer's first row, where the picture's top row is.
static const GLfloat g_quad[] = {0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f};

// The MVP matrix: an orthographic projection of 0 to 1 on both axes (and -1 to 1 in depth), column
// by column.
static const GLfloat g_mvp[16] = {2.0f, 0.0f, 0.0f,  0.0f, 0.0f,  2.0f,  0.0f, 0.0f,
                                  0.0f, 0.0f, -1.0f, 0.0f, -1.0f, -1.0f, 0.0f, 1.0f};

// The core context's version: GLSL 1.50.
#define CORE_VERSION 150

// The highest earlier frame a pass may read: RetroArch's Prev6, seven frames back.
#define MAX_EARLIER_FRAME 7

static std::string get_shader_info_log(GLuint shader)
{
    GLint length = 0;
    fsapp_gl.GetShaderiv(shader, GL_INFO_LOG_LENGTH, &length);
    std::string log(length > 0 ? length : 1, '\0');
    fsapp_gl.GetShaderInfoLog(shader, (GLsizei)log.size(), NULL, log.data());
    log.resize(SDL_strlen(log.c_str()));
    return log;
}

static std::string get_program_info_log(GLuint program)
{
    GLint length = 0;
    fsapp_gl.GetProgramiv(program, GL_INFO_LOG_LENGTH, &length);
    std::string log(length > 0 ? length : 1, '\0');
    fsapp_gl.GetProgramInfoLog(program, (GLsizei)log.size(), NULL, log.data());
    log.resize(SDL_strlen(log.c_str()));
    return log;
}

// Whether a line of the source starts with an out declaration (after spaces, maybe a layout
// qualifier): a colour output of the shader's own.
// REVIEW: A line-based look, not a parse: an out parameter that starts a line of a function's
// parameter list counts too. libretro's collection declares its output on a line of its own
// (out COMPAT_PRECISION vec4 FragColor;, under #if __VERSION__ >= 130).
static bool declares_output(const std::string &source)
{
    size_t start = 0;
    while (start < source.size()) {
        size_t end = source.find('\n', start);
        if (end == std::string::npos) {
            end = source.size();
        }
        size_t first = source.find_first_not_of(" \t", start);
        if (first < end) {
            if (source.compare(first, 6, "layout") == 0) {
                size_t close = source.find(')', first);
                first = close < end ? source.find_first_not_of(" \t", close + 1) : end;
            }
            if (first < end && source.compare(first, 3, "out") == 0 && first + 3 < end &&
                (source[first + 3] == ' ' || source[first + 3] == '\t')) {
                return true;
            }
        }
        start = end + 1;
    }
    return false;
}

// The lines in front of a stage's source: the #version line and, in a core context, the header
// that maps the words of GLSL 1.10 to 1.20 that 1.50 core lacks: attribute and varying as in or
// out by stage, texture2D as texture, and gl_FragColor as an output of fsapp's own unless the
// shader declares one (a second would not compile).
// REVIEW: Which further words to map (texture2DLod, shadow2D): others fail to compile, which is
// the failure path.
static std::string get_header(GLenum type, int version, const std::string &source)
{
    if (!fsapp_gl_core) {
        return version > 0 ? "#version " + std::to_string(version) + "\n" : "";
    }
    std::string header = "#version " + std::to_string(SDL_max(version, CORE_VERSION)) + "\n";
    if (type == GL_VERTEX_SHADER) {
        header += "#define attribute in\n"
                  "#define varying out\n";
    } else {
        header += "#define varying in\n";
    }
    header += "#define texture2D texture\n";
    if (type == GL_FRAGMENT_SHADER && source.find("gl_FragColor") != std::string::npos &&
        !declares_output(source)) {
        header += "out vec4 fsapp_frag_colour;\n"
                  "#define gl_FragColor fsapp_frag_colour\n";
    }
    return header;
}

// Compiles a stage of the pass; on failure logs the info log, sets the reason and returns 0.
static GLuint compile_stage(GLenum type, const std::string &source, int version, int pass,
                            std::string *reason)
{
    const char *stage = type == GL_VERTEX_SHADER ? "vertex" : "fragment";
    std::string header = get_header(type, version, source);
    GLuint shader = fsapp_gl.CreateShader(type);
    const char *sources[2] = {header.c_str(), source.c_str()};
    fsapp_gl.ShaderSource(shader, 2, sources, NULL);
    fsapp_gl.CompileShader(shader);
    GLint compiled = GL_FALSE;
    fsapp_gl.GetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (!compiled) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "Pass chain: pass %d's %s shader does not compile:\n%s", pass, stage,
                    get_shader_info_log(shader).c_str());
        *reason = "pass " + std::to_string(pass) + "'s " + stage + " shader does not compile";
        fsapp_gl.DeleteShader(shader);
        return 0;
    }
    return shader;
}

// Whether the binding reads a texture (its sampler or a size). A texture coordinate is the quad's
// whatever the texture, and needs none.
static bool reads_texture(const binding_description &binding)
{
    return binding.meaning == FSAPP_CHAIN_MEANING_TEXTURE ||
           binding.meaning == FSAPP_CHAIN_MEANING_TEXTURE_SIZE ||
           binding.meaning == FSAPP_CHAIN_MEANING_INPUT_SIZE;
}

// Why pass index (from 0) cannot have the binding, or "": it reads something the chain does not
// have.
static std::string check_binding(const fsapp_chain_t &chain, int index,
                                 const binding_description &binding)
{
    std::string pass = "pass " + std::to_string(index);
    std::string number = std::to_string(binding.index);
    if (binding.meaning == FSAPP_CHAIN_MEANING_PARAMETER &&
        (binding.index < 0 || binding.index >= (int)chain.parameters.size())) {
        return pass + " binds parameter " + number + ", which the chain does not have";
    }
    if (!reads_texture(binding)) {
        return "";
    }
    // Pass index reads the outputs of passes 1 to index (absolute, from 1).
    if (binding.texture == FSAPP_CHAIN_TEXTURE_PASS &&
        (binding.index < 0 || binding.index > index)) {
        return pass + " reads the output of pass " + number + ", which does not run before it";
    }
    if (binding.texture == FSAPP_CHAIN_TEXTURE_EARLIER_FRAME &&
        (binding.index < 0 || binding.index > MAX_EARLIER_FRAME)) {
        return pass + " reads earlier frame " + number + ", but at most " +
               std::to_string(MAX_EARLIER_FRAME) + " are kept";
    }
    if (binding.texture == FSAPP_CHAIN_TEXTURE_LOOKUP &&
        (binding.index < 0 || binding.index >= (int)chain.lookup_textures.size())) {
        return pass + " binds lookup texture " + number + ", which the chain does not have";
    }
    return "";
}

// Compiles and links the pass, and looks up its bindings' locations. The vertex coordinate's
// names are bound to attribute location 0 before linking: a compatibility context draws nothing
// without an array at location 0.
static bool compile_pass(const fsapp_chain_t &chain, int index, compiled_pass *compiled,
                         std::string *reason)
{
    const pass_description &pass = chain.passes[index];
    GLuint vertex_shader = compile_stage(GL_VERTEX_SHADER, pass.vertex_source,
                                         pass.settings.vertex_version, index, reason);
    if (vertex_shader == 0) {
        return false;
    }
    GLuint fragment_shader = compile_stage(GL_FRAGMENT_SHADER, pass.fragment_source,
                                           pass.settings.fragment_version, index, reason);
    if (fragment_shader == 0) {
        fsapp_gl.DeleteShader(vertex_shader);
        return false;
    }
    GLuint program = fsapp_gl.CreateProgram();
    fsapp_gl.AttachShader(program, vertex_shader);
    fsapp_gl.AttachShader(program, fragment_shader);
    for (const binding_description &binding : pass.bindings) {
        if (binding.meaning == FSAPP_CHAIN_MEANING_VERTEX_COORD) {
            fsapp_gl.BindAttribLocation(program, 0, binding.name.c_str());
        }
    }
    fsapp_gl.LinkProgram(program);
    // Flagged for deletion, and deleted with the program.
    fsapp_gl.DeleteShader(vertex_shader);
    fsapp_gl.DeleteShader(fragment_shader);
    GLint linked = GL_FALSE;
    fsapp_gl.GetProgramiv(program, GL_LINK_STATUS, &linked);
    if (!linked) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "Pass chain: pass %d does not link:\n%s", index,
                    get_program_info_log(program).c_str());
        *reason = "pass " + std::to_string(index) + " does not link";
        fsapp_gl.DeleteProgram(program);
        return false;
    }
    compiled->program = program;
    for (const binding_description &binding : pass.bindings) {
        const char *name = binding.name.c_str();
        GLint location = binding.kind == FSAPP_CHAIN_KIND_ATTRIBUTE
                             ? fsapp_gl.GetAttribLocation(program, name)
                             : fsapp_gl.GetUniformLocation(program, name);
        if (location < 0) {
            continue;
        }
        *reason = check_binding(chain, index, binding);
        if (!reason->empty()) {
            fsapp_gl.DeleteProgram(program);
            return false;
        }
        compiled->bindings.push_back({&binding, location});
    }
    return true;
}

static void delete_target(target *target)
{
    if (target->framebuffer != 0) {
        fsapp_gl.DeleteFramebuffers(1, &target->framebuffer);
    }
    // glDeleteTextures ignores 0.
    glDeleteTextures(1, &target->texture);
    *target = {};
}

static void delete_runner(runner *runner)
{
    for (compiled_pass &pass : runner->passes) {
        fsapp_gl.DeleteProgram(pass.program);
    }
    runner->passes.clear();
    delete_target(&runner->original);
    for (target &target : runner->earlier) {
        delete_target(&target);
    }
    runner->earlier.clear();
    for (target &target : runner->targets) {
        delete_target(&target);
    }
    runner->targets.clear();
    delete_target(&runner->output);
    for (target &texture : runner->lookup_textures) {
        delete_target(&texture);
    }
    runner->lookup_textures.clear();
}

// Drops the surface's runner, if it has one, with its GL objects.
static void drop_runner(const void *id)
{
    auto found = g_runners.find(id);
    if (found != g_runners.end()) {
        delete_runner(&found->second);
        g_runners.erase(found);
    }
}

// Logs the failure, drops the surface's chain and tells the UI thread.
static void fail(const void *id, const std::string &reason)
{
    SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                "Pass chain failed: %s; the picture is drawn without it", reason.c_str());
    drop_runner(id);
    fsapp_events_push_string(FSAPP_STREAMED_CHAIN_FAILED_EVENT, reason.c_str());
}

static void make_vertex_buffer(void)
{
    if (g_vertex_buffer != 0) {
        return;
    }
    fsapp_gl.GenBuffers(1, &g_vertex_buffer);
    fsapp_gl.BindBuffer(GL_ARRAY_BUFFER, g_vertex_buffer);
    fsapp_gl.BufferData(GL_ARRAY_BUFFER, sizeof(g_quad), g_quad, GL_STATIC_DRAW);
    fsapp_gl.BindBuffer(GL_ARRAY_BUFFER, 0);
    if (fsapp_gl_core) {
        fsapp_gl.GenVertexArrays(1, &g_vertex_array);
    }
}

// Logs once per kind that a pass's framebuffer format falls back to 8-bit RGBA, and why.
static void warn_format_fallback(int pass, fsapp_chain_format_t format, const char *why)
{
    static bool float_logged;
    static bool srgb_logged;
    bool is_float = format == FSAPP_CHAIN_FORMAT_FLOAT;
    bool &logged = is_float ? float_logged : srgb_logged;
    if (logged) {
        return;
    }
    logged = true;
    SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                "Pass chain: pass %d's %s framebuffer %s; it draws into 8-bit RGBA (logged once)",
                pass, is_float ? "float" : "sRGB", why);
}

// The format of pass index's framebuffer: its own, or 8-bit RGBA where the context lacks it.
static fsapp_chain_format_t get_supported_format(fsapp_chain_format_t format, int index)
{
    bool supported = format == FSAPP_CHAIN_FORMAT_RGBA8 ||
                     (format == FSAPP_CHAIN_FORMAT_FLOAT && fsapp_gl_has_float_framebuffers) ||
                     (format == FSAPP_CHAIN_FORMAT_SRGB && fsapp_gl_has_srgb_framebuffers);
    if (supported) {
        return format;
    }
    warn_format_fallback(index, format, "is not supported by the OpenGL context");
    return FSAPP_CHAIN_FORMAT_RGBA8;
}

static GLint get_filter(fsapp_chain_filter_t filter)
{
    return filter == FSAPP_CHAIN_FILTER_NEAREST ? GL_NEAREST : GL_LINEAR;
}

// The minifying filter of a texture sampled with the filter: with mipmaps, linear between levels
// for linear filtering and the nearest level for nearest, as RetroArch's GL 2 driver does.
static GLint get_min_filter(fsapp_chain_filter_t filter, bool mipmap)
{
    if (!mipmap) {
        return get_filter(filter);
    }
    return filter == FSAPP_CHAIN_FILTER_NEAREST ? GL_NEAREST_MIPMAP_NEAREST
                                                : GL_LINEAR_MIPMAP_LINEAR;
}

static GLint get_wrap(fsapp_chain_wrap_t wrap)
{
    switch (wrap) {
    case FSAPP_CHAIN_WRAP_BORDER:
        return GL_CLAMP_TO_BORDER;
    case FSAPP_CHAIN_WRAP_EDGE:
        return GL_CLAMP_TO_EDGE;
    case FSAPP_CHAIN_WRAP_REPEAT:
        return GL_REPEAT;
    case FSAPP_CHAIN_WRAP_MIRRORED_REPEAT:
        return GL_MIRRORED_REPEAT;
    }
    return GL_CLAMP_TO_BORDER;
}

// Sets how the bound texture is sampled: the filter, mipmapped or not, and the wrap mode, with a
// transparent black border.
static void set_sampling(fsapp_chain_filter_t filter, fsapp_chain_wrap_t wrap, bool mipmap)
{
    static const GLfloat transparent_black[4] = {0.0f, 0.0f, 0.0f, 0.0f};
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, get_min_filter(filter, mipmap));
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, get_filter(filter));
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, get_wrap(wrap));
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, get_wrap(wrap));
    glTexParameterfv(GL_TEXTURE_2D, GL_TEXTURE_BORDER_COLOR, transparent_black);
}

// Uploads the chain's lookup textures into the runner's, with their sampling, and their mipmaps
// when mipmapped.
static void upload_lookup_textures(runner *runner)
{
    fsapp_gl.ActiveTexture(GL_TEXTURE0);
    // The whole unpack state: rows of width * 4 bytes, from the first pixel (see the streamed
    // content's uploads, which set it too).
    glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
    glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
    glPixelStorei(GL_UNPACK_SKIP_PIXELS, 0);
    glPixelStorei(GL_UNPACK_SKIP_ROWS, 0);
    for (const lookup_texture_description &description : runner->description->lookup_textures) {
        const fsapp_chain_lookup_texture_t &settings = description.settings;
        target texture = {};
        texture.width = settings.width;
        texture.height = settings.height;
        glGenTextures(1, &texture.texture);
        glBindTexture(GL_TEXTURE_2D, texture.texture);
        // Rows from the top: the first row at t = 0, as in every texture of the chain.
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, texture.width, texture.height, 0, GL_RGBA,
                     GL_UNSIGNED_BYTE, description.pixels.data());
        if (settings.mipmap) {
            fsapp_gl.GenerateMipmap(GL_TEXTURE_2D);
        }
        set_sampling(settings.filter, settings.wrap, settings.mipmap);
        runner->lookup_textures.push_back(texture);
    }
    glBindTexture(GL_TEXTURE_2D, 0);
}

// Compiles the chain into the surface's runner; on failure drops it (fail).
static void compile_chain(const void *id, std::unique_ptr<fsapp_chain_t> chain)
{
    int count = (int)chain->passes.size();
    if (!fsapp_gl_has_framebuffers) {
        fail(id, "the OpenGL context has no framebuffer objects");
        return;
    }
    if (count == 0) {
        fail(id, "the chain has no pass");
        return;
    }
    make_vertex_buffer();
    runner &runner = g_runners[id];
    runner.description = std::move(chain);
    for (int i = 0; i < count; i++) {
        compiled_pass compiled = {};
        std::string reason;
        if (!compile_pass(*runner.description, i, &compiled, &reason)) {
            fail(id, reason);
            return;
        }
        runner.passes.push_back(compiled);
    }
    runner.targets.resize(count - 1);
    for (int i = 0; i < count - 1; i++) {
        runner.targets[i].format =
            get_supported_format(runner.description->passes[i].settings.format, i);
    }
    // Checked when compiled: 0 to MAX_EARLIER_FRAME.
    int depth = 0;
    for (const compiled_pass &pass : runner.passes) {
        for (const compiled_binding &compiled : pass.bindings) {
            const binding_description &binding = *compiled.description;
            if (reads_texture(binding) && binding.texture == FSAPP_CHAIN_TEXTURE_EARLIER_FRAME) {
                depth = SDL_max(depth, binding.index);
            }
        }
    }
    runner.earlier.resize(depth);
    upload_lookup_textures(&runner);
    SDL_Log("Pass chain compiled: %d pass%s", count, count == 1 ? "" : "es");
}

void fsapp_chain_runner_take_new_chains(void)
{
    FSAPP_MAINTHREAD_ASSERT_DRAWING_SIDE();
    std::unordered_map<const void *, std::unique_ptr<fsapp_chain_t>> chains;
    {
        std::lock_guard<std::mutex> lock(g_new_chains_mutex);
        if (g_new_chains.empty()) {
            return;
        }
        chains.swap(g_new_chains);
    }
    for (auto &[id, chain] : chains) {
        drop_runner(id);
        if (chain) {
            compile_chain(id, std::move(chain));
        } else {
            SDL_Log("Pass chain removed");
        }
    }
}

// Makes the target's texture and framebuffer (when new), of the size (when it changes) and its
// format. Returns false when the framebuffer is not complete: of a float or sRGB format, the
// target falls back to 8-bit RGBA first (logged once), with the pass's index for the log.
static bool make_target(target *target, int width, int height, int pass = -1)
{
    if (target->framebuffer != 0 && target->width == width && target->height == height) {
        return true;
    }
    if (target->texture == 0) {
        glGenTextures(1, &target->texture);
    }
    fsapp_gl.ActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, target->texture);
    if (target->format == FSAPP_CHAIN_FORMAT_FLOAT) {
        // REVIEW: 32-bit floats as RetroArch's GL 2 driver uses (GL_RGBA16F would be half the
        // memory and enough for the collection's float passes).
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA32F, width, height, 0, GL_RGBA, GL_FLOAT, NULL);
    } else {
        GLint internal = target->format == FSAPP_CHAIN_FORMAT_SRGB ? GL_SRGB8_ALPHA8 : GL_RGBA;
        glTexImage2D(GL_TEXTURE_2D, 0, internal, width, height, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    }
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glBindTexture(GL_TEXTURE_2D, 0);
    if (target->framebuffer == 0) {
        fsapp_gl.GenFramebuffers(1, &target->framebuffer);
    }
    fsapp_gl.BindFramebuffer(GL_FRAMEBUFFER, target->framebuffer);
    fsapp_gl.FramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                                  target->texture, 0);
    target->width = width;
    target->height = height;
    if (fsapp_gl.CheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE) {
        return true;
    }
    if (target->format == FSAPP_CHAIN_FORMAT_RGBA8) {
        return false;
    }
    warn_format_fallback(pass, target->format, "is not complete");
    target->format = FSAPP_CHAIN_FORMAT_RGBA8;
    target->width = 0;
    return make_target(target, width, height, pass);
}

static int get_rows_per_line(const fsapp_chain_runner_input_t *input)
{
    return SDL_max(input->rows_per_line, 1);
}

// The copy pass: the source rectangle of the front texture into the original, with nearest
// filtering at texel centres, the source's top row into the original's first row (t = 0), and of
// each line (rows per line rows) its first row. With the streamed-content program, whose quad has t
// growing downwards in the rectangle: drawn with the part upside down, so that the rectangle's
// bottom (the framebuffer's first row) gets the source's top row.
static void run_copy_pass(const runner &runner, const fsapp_chain_runner_input_t *input)
{
    const target &original = runner.original;
    fsapp_gl.BindFramebuffer(GL_FRAMEBUFFER, original.framebuffer);
    glViewport(0, 0, original.width, original.height);
    fsapp_gl.ActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, input->texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    float width = (float)input->texture_width;
    float height = (float)input->texture_height;
    const SDL_Rect &source = input->source;
    SDL_FRect rect = {0.0f, 0.0f, (float)original.width, (float)original.height};
    // The original's row i (centre i + 0.5) samples the source at row source.y + i * rows, at its
    // centre: the part starts half a row of the original (rows / 2 texels) above it.
    float rows = (float)get_rows_per_line(input);
    float top = source.y + 0.5f - rows / 2.0f;
    float part_height = rows * original.height;
    SDL_FRect part = {source.x / width, (top + part_height) / height, original.width / width,
                      -part_height / height};
    // Nothing outside the source rectangle is sampled anyway (texel centres): the clamp is the
    // whole source rectangle inset by half a texel, which changes nothing.
    SDL_FRect clamp = {(source.x + 0.5f) / width, (source.y + 0.5f) / height,
                       (source.w - 1.0f) / width, (source.h - 1.0f) / height};
    fsapp_gldraw_begin_program(FSAPP_GLDRAW_PROGRAM_STREAMED, original.width, original.height);
    fsapp_gldraw_draw_texture_part(input->texture, &rect, 0.0, &part, &clamp);
    fsapp_gldraw_end_program();
}

// Moves the ring of earlier frames one frame back: the original becomes earlier frame 1, and the
// texture of the oldest earlier frame the next original (make_target sizes it).
static void move_ring(runner *runner)
{
    if (runner->earlier.empty()) {
        return;
    }
    target oldest = runner->earlier.back();
    runner->earlier.pop_back();
    runner->earlier.insert(runner->earlier.begin(), runner->original);
    runner->original = oldest;
}

// The output of pass index (absolute, from 1), or the original for 0.
static const target *get_pass_output(const runner &runner, int index)
{
    return index == 0 ? &runner.original : &runner.targets[index - 1];
}

// The texture a meaning about a texture in pass index (from 0) is about.
static const target *get_binding_target(const runner &runner, int index,
                                        const binding_description &binding)
{
    switch (binding.texture) {
    case FSAPP_CHAIN_TEXTURE_SOURCE:
        return get_pass_output(runner, index);
    case FSAPP_CHAIN_TEXTURE_ORIGINAL:
        return &runner.original;
    case FSAPP_CHAIN_TEXTURE_PASS:
        // Checked when compiled: 0 to index.
        return get_pass_output(runner, binding.index);
    case FSAPP_CHAIN_TEXTURE_EARLIER_FRAME:
        // Checked when compiled, and the ring as deep as the highest.
        return binding.index == 0 ? &runner.original : &runner.earlier[binding.index - 1];
    case FSAPP_CHAIN_TEXTURE_LOOKUP:
        // Checked when compiled: an index of a lookup texture.
        return &runner.lookup_textures[binding.index];
    }
    return NULL;
}

// Sets a number uniform as its binding's kind says: an int, else a float.
static void set_number(const compiled_binding &compiled, double value)
{
    if (compiled.description->kind == FSAPP_CHAIN_KIND_INT) {
        fsapp_gl.Uniform1i(compiled.location, (GLint)value);
    } else {
        fsapp_gl.Uniform1f(compiled.location, (GLfloat)value);
    }
}

// Sets the pass's uniforms and attributes from its bindings, and binds its textures (units from
// 0, in the order of the bindings). Returns the attribute arrays enabled, to disable after.
static std::vector<GLint> set_bindings(const runner &runner, int index, const target &output,
                                       Uint64 frame_count)
{
    const compiled_pass &pass = runner.passes[index];
    std::vector<GLint> arrays;
    int unit = 0;
    for (const compiled_binding &compiled : pass.bindings) {
        const binding_description &binding = *compiled.description;
        GLint location = compiled.location;
        switch (binding.meaning) {
        case FSAPP_CHAIN_MEANING_TEXTURE:
        case FSAPP_CHAIN_MEANING_TEXTURE_SIZE:
        case FSAPP_CHAIN_MEANING_INPUT_SIZE: {
            const target *texture = get_binding_target(runner, index, binding);
            if (texture == NULL) {
                break;
            }
            if (binding.meaning == FSAPP_CHAIN_MEANING_TEXTURE) {
                fsapp_gl.ActiveTexture(GL_TEXTURE0 + unit);
                glBindTexture(GL_TEXTURE_2D, texture->texture);
                fsapp_gl.Uniform1i(location, unit);
                unit += 1;
            } else {
                fsapp_gl.Uniform2f(location, (float)texture->width, (float)texture->height);
            }
            break;
        }
        case FSAPP_CHAIN_MEANING_OUTPUT_SIZE:
            fsapp_gl.Uniform2f(location, (float)output.width, (float)output.height);
            break;
        case FSAPP_CHAIN_MEANING_MVP:
            fsapp_gl.UniformMatrix4fv(location, 1, GL_FALSE, g_mvp);
            break;
        // Every texture's coordinates are the quad's, as the vertex coordinates are.
        case FSAPP_CHAIN_MEANING_TEX_COORD:
        case FSAPP_CHAIN_MEANING_VERTEX_COORD:
            fsapp_gl.VertexAttribPointer(location, 2, GL_FLOAT, GL_FALSE, 0, NULL);
            fsapp_gl.EnableVertexAttribArray(location);
            arrays.push_back(location);
            break;
        case FSAPP_CHAIN_MEANING_COLOUR:
            fsapp_gl.VertexAttrib4f(location, 1.0f, 1.0f, 1.0f, 1.0f);
            break;
        case FSAPP_CHAIN_MEANING_FRAME_COUNT: {
            int modulus = runner.description->passes[index].settings.frame_count_mod;
            Uint64 count = modulus > 0 ? frame_count % (Uint64)modulus : frame_count;
            // As an int uniform: wraps as RetroArch's (an unsigned count given to glUniform1i).
            set_number(compiled, (double)(Sint32)(Uint32)count);
            break;
        }
        case FSAPP_CHAIN_MEANING_FRAME_DIRECTION:
            set_number(compiled, 1.0);
            break;
        case FSAPP_CHAIN_MEANING_PARAMETER:
            // Checked when compiled: an index of a parameter.
            set_number(compiled, runner.description->parameters[binding.index]);
            break;
        }
    }
    return arrays;
}

// Draws pass index into the target, sampling its source with the pass's filter and wrap mode
// (the border transparent black), and with a mipmapped input, mipmaps made from the source as it
// is now. The source keeps them for the passes after it that read it. glGenerateMipmap comes with
// framebuffer objects, which a chain needs, so mipmaps need no fallback of their own. Into an
// sRGB target, the pass's linear colours are converted (GL_FRAMEBUFFER_SRGB), and decoded again
// when a later pass samples it.
static void run_pass(const runner &runner, int index, const target &output, Uint64 frame_count)
{
    const compiled_pass &pass = runner.passes[index];
    const fsapp_chain_pass_t &settings = runner.description->passes[index].settings;
    fsapp_gl.BindFramebuffer(GL_FRAMEBUFFER, output.framebuffer);
    glViewport(0, 0, output.width, output.height);
    fsapp_gl.ActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, get_pass_output(runner, index)->texture);
    if (settings.mipmap) {
        fsapp_gl.GenerateMipmap(GL_TEXTURE_2D);
    }
    set_sampling(settings.filter, settings.wrap, settings.mipmap);
    fsapp_gl.UseProgram(pass.program);
    if (g_vertex_array != 0) {
        fsapp_gl.BindVertexArray(g_vertex_array);
    }
    fsapp_gl.BindBuffer(GL_ARRAY_BUFFER, g_vertex_buffer);
    std::vector<GLint> arrays = set_bindings(runner, index, output, frame_count);
    bool srgb = output.format == FSAPP_CHAIN_FORMAT_SRGB;
    if (srgb) {
        glEnable(GL_FRAMEBUFFER_SRGB);
    }
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
    if (srgb) {
        glDisable(GL_FRAMEBUFFER_SRGB);
    }
    for (GLint location : arrays) {
        fsapp_gl.DisableVertexAttribArray(location);
    }
    fsapp_gl.BindBuffer(GL_ARRAY_BUFFER, 0);
    if (g_vertex_array != 0) {
        fsapp_gl.BindVertexArray(0);
    }
    fsapp_gl.UseProgram(0);
    fsapp_gl.ActiveTexture(GL_TEXTURE0);
}

// The size of a pass's framebuffer on an axis by its scale rule, from the size of its source, of
// the chain's output (the viewport) and of the original, as RetroArch's GL 2 driver works it out:
// the product truncated. At least 1.
static int get_scaled_size(const fsapp_chain_scale_t &scale, int source, int viewport, int original)
{
    int base = source;
    switch (scale.type) {
    case FSAPP_CHAIN_SCALE_SOURCE:
        break;
    case FSAPP_CHAIN_SCALE_VIEWPORT:
        base = viewport;
        break;
    case FSAPP_CHAIN_SCALE_ORIGINAL:
        base = original;
        break;
    case FSAPP_CHAIN_SCALE_ABSOLUTE:
        return SDL_max(scale.size, 1);
    }
    return SDL_max((int)(base * scale.factor), 1);
}

GLuint fsapp_chain_runner_run(const void *id, const fsapp_chain_runner_input_t *input)
{
    FSAPP_MAINTHREAD_ASSERT_DRAWING_SIDE();
    auto found = g_runners.find(id);
    if (found == g_runners.end()) {
        return 0;
    }
    runner &runner = found->second;
    int original_width = input->source.w;
    // REVIEW: An odd height with 2 rows per line loses the source's last row.
    int original_height = input->source.h / get_rows_per_line(input);
    if (original_width <= 0 || original_height <= 0 || input->picture_width <= 0 ||
        input->picture_height <= 0) {
        return 0;
    }
    bool same_sizes = runner.original.width == original_width &&
                      runner.original.height == original_height &&
                      runner.output.width == input->picture_width &&
                      runner.output.height == input->picture_height;
    if (runner.has_run && runner.commit == input->commit && same_sizes) {
        return runner.output.texture;
    }
    int64_t begin_ns = FS_IsTraceEnabled() ? (int64_t)SDL_GetTicksNS() : 0;
    // The window's framebuffer, bound again after the run.
    GLint window_framebuffer = 0;
    glGetIntegerv(GL_FRAMEBUFFER_BINDING, &window_framebuffer);
    bool complete = true;
    if (!runner.has_run) {
        // A new chain: the ring is filled with the current original below.
        for (target &frame : runner.earlier) {
            complete = complete && make_target(&frame, original_width, original_height);
        }
    } else if (runner.commit != input->commit) {
        // Once, also when several commits came since the last run: the ring holds the originals
        // the chain ran on, and the pictures of the commits between were never copied.
        move_ring(&runner);
    }
    complete = complete && make_target(&runner.original, original_width, original_height);
    for (size_t i = 0; complete && i < runner.targets.size(); i++) {
        const fsapp_chain_pass_t &settings = runner.description->passes[i].settings;
        const target &source = *get_pass_output(runner, (int)i);
        int width =
            get_scaled_size(settings.scale_x, source.width, input->picture_width, original_width);
        int height = get_scaled_size(settings.scale_y, source.height, input->picture_height,
                                     original_height);
        complete = make_target(&runner.targets[i], width, height, (int)i);
    }
    complete = complete && make_target(&runner.output, input->picture_width, input->picture_height);
    if (!complete) {
        fsapp_gl.BindFramebuffer(GL_FRAMEBUFFER, (GLuint)window_framebuffer);
        fail(id, "a framebuffer of the chain is not complete");
        return 0;
    }
    glDisable(GL_BLEND);
    glDisable(GL_DEPTH_TEST);
    glDepthMask(GL_FALSE);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    // At a chain's first run, a copy into each texture of the ring too, moving it round once.
    // REVIEW: The earlier frames filled so sample with nearest filtering and clamping to the edge
    // until each has been the original (which has the first pass's filter and wrap mode).
    int copies = runner.has_run ? 1 : 1 + (int)runner.earlier.size();
    for (int i = 0; i < copies; i++) {
        if (i > 0) {
            move_ring(&runner);
        }
        run_copy_pass(runner, input);
    }
    if (!runner.has_run) {
        runner.first_commit = input->commit;
    }
    // The commits since the chain's first run, also those between two runs (whose pictures the
    // ring never saw).
    Uint64 frame_count = input->commit - runner.first_commit;
    int last = (int)runner.passes.size() - 1;
    for (int i = 0; i <= last; i++) {
        run_pass(runner, i, i == last ? runner.output : runner.targets[i], frame_count);
    }
    fsapp_gl.BindFramebuffer(GL_FRAMEBUFFER, (GLuint)window_framebuffer);
    runner.has_run = true;
    runner.commit = input->commit;
    if (FS_IsTraceEnabled()) {
        FS_AddTraceSpan("pass chain", begin_ns, (int64_t)SDL_GetTicksNS(), input->trace_frame,
                        "commit", (int64_t)input->commit);
    }
    return runner.output.texture;
}

void fsapp_chain_runner_on_surface_destroyed(const void *id)
{
    FSAPP_MAINTHREAD_ASSERT_DRAWING_SIDE();
    {
        std::lock_guard<std::mutex> lock(g_new_chains_mutex);
        // REVIEW: A new surface with the id (the address) of a destroyed one could have a chain
        // set before the destruction is taken in, which this drops too.
        g_new_chains.erase(id);
    }
    drop_runner(id);
}
