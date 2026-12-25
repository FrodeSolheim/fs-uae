/*
 * The compositor's GL drawing: small GLSL programs and one static vertex buffer with a unit quad,
 * with which every rectangle is drawn.
 *
 * Copyright (c) 2026 Frode Solheim
 */

#include "fs/app/gldraw.h"

#include <string>

#include "fs/app/gl.h"
#include "fs/app/mainthread.h"

// The attribute location of the unit quad's corners, bound before linking.
#define POSITION_LOCATION 0

// The shaders below are GLSL 1.20, without their #version line: compiled after this header. In a
// compatibility context they are GLSL 1.20 as they are. In a core context they are GLSL 1.50, which
// has none of the four words of GLSL 1.20 that they use: the header maps them (the colour output to
// an out variable of its own, which is the only one, so at location 0).
static const char *g_compatibility_header = "#version 120\n";
static const char *g_core_vertex_header = "#version 150\n"
                                          "#define attribute in\n"
                                          "#define varying out\n";
static const char *g_core_fragment_header = "#version 150\n"
                                            "#define varying in\n"
                                            "#define texture2D texture\n"
                                            "out vec4 fsapp_frag_color;\n"
                                            "#define gl_FragColor fsapp_frag_color\n";

// The unit quad, as a triangle fan from its bottom left corner (y up, as in normalized device
// coordinates): the vertex shader stretches it to the rectangle.
static const GLfloat g_unit_quad[] = {0.0f, 0.0f, 1.0f, 0.0f, 1.0f, 1.0f, 0.0f, 1.0f};

// The rows of the content are from the top, so the texture coordinate t is at the top of the
// rectangle at its smallest. u_texrect is the part of the texture drawn into the rectangle (s and t
// of its top left corner, and its size): the whole texture (0, 0, 1, 1) unless the drawing says
// otherwise (a part given to fsapp_gldraw_draw_texture, or fsapp_gldraw_draw_texture_part). The
// quad is at z = 0: its depth is the depth range's (see set_depth).
static const char *g_vertex_shader = R"(attribute vec2 a_position;
uniform vec4 u_rect;
uniform vec4 u_texrect;
varying vec2 v_texcoord;
void main()
{
    v_texcoord = u_texrect.xy + vec2(a_position.x, 1.0 - a_position.y) * u_texrect.zw;
    gl_Position = vec4(u_rect.xy + a_position * u_rect.zw, 0.0, 1.0);
}
)";

static const char *g_texture_opaque_shader = R"(uniform sampler2D u_texture;
varying vec2 v_texcoord;
void main()
{
    gl_FragColor = vec4(texture2D(u_texture, v_texcoord).rgb, 1.0);
}
)";

// u_opaque is 1 to take the content's alpha as 1 (an opaque surface drawn at an opacity), else 0.
static const char *g_texture_translucent_shader = R"(uniform sampler2D u_texture;
uniform float u_opacity;
uniform float u_opaque;
varying vec2 v_texcoord;
void main()
{
    vec4 color = texture2D(u_texture, v_texcoord);
    gl_FragColor = vec4(color.rgb, max(color.a, u_opaque)) * u_opacity;
}
)";

// The streamed-content program: draws the front texture of streamed content (the emulated
// picture) into its picture rectangle, opaque (alpha 1; the content's fourth byte is ignored),
// sampled with the content's filter (set on the texture). The texture coordinates are clamped to
// u_clamp (s and t of the top left corner, then of the bottom right corner): the whole source
// rectangle inset by half a texel on every side, also when the picture is clipped, so that linear
// filtering never blends the picture's edges with what lies outside the source rectangle (other
// pixels of the upload region, or what the texture held before). The mapping of the source to the
// picture is unchanged (only the outer half of each edge texel samples the edge texel's centre);
// with nearest filtering the clamp changes nothing. A pass chain (fs/app/chain.h) runs between the
// content's texture and this draw: its copy pass draws with this program too, and this draws its
// output into the picture rectangle.
static const char *g_streamed_shader = R"(uniform sampler2D u_texture;
uniform vec4 u_clamp;
varying vec2 v_texcoord;
void main()
{
    vec2 texcoord = clamp(v_texcoord, u_clamp.xy, u_clamp.zw);
    gl_FragColor = vec4(texture2D(u_texture, texcoord).rgb, 1.0);
}
)";

// The streamed-content program with the sharp filter: the colour of a pixel is what a box one pixel
// large covers of the texture's texels, each a flat square. At a scale of at least 1 the box spans
// at most two texels each way, so one sample with linear filtering gives it: at the seam between
// the two, moved by the pixel's distance to it in pixels, at most half a texel (the centres of the
// texels, where the box is within one). Below 1 it is plain linear filtering. u_size is the
// texture's size in texels, u_scale the scale (at least 1) and u_clamp as above.
static const char *g_streamed_sharp_shader = R"(uniform sampler2D u_texture;
uniform vec4 u_clamp;
uniform vec2 u_size;
uniform vec2 u_scale;
varying vec2 v_texcoord;
void main()
{
    vec2 texel = v_texcoord * u_size;
    vec2 seam = floor(texel + 0.5);
    texel = seam + clamp((texel - seam) * u_scale, -0.5, 0.5);
    vec2 texcoord = clamp(texel / u_size, u_clamp.xy, u_clamp.zw);
    gl_FragColor = vec4(texture2D(u_texture, texcoord).rgb, 1.0);
}
)";

static const char *g_fill_shader = R"(uniform vec4 u_color;
void main()
{
    gl_FragColor = u_color;
}
)";

// The background dots: the pixel's position in the dots' area (gl_FragCoord with y down; pixel
// centres are at half pixels, never on a cell's edge, since the spacing is whole pixels), the
// nearest dot's centre (its cell's), the radius there, and the part of the pixel the dot covers,
// with a one-pixel smooth edge centred on the radius. u_area is the area's top left corner, its
// width + height and the drawable's height; u_dots the spacing, the smallest radius and how much
// it grows.
static const char *g_dots_shader = R"(uniform vec4 u_color;
uniform vec4 u_area;
uniform vec4 u_dots;
void main()
{
    vec2 position = vec2(gl_FragCoord.x, u_area.w - gl_FragCoord.y) - u_area.xy;
    vec2 centre = (floor(position / u_dots.x) + 0.5) * u_dots.x;
    float t = clamp((centre.x + centre.y) / u_area.z, 0.0, 1.0);
    float radius = u_dots.y + u_dots.z * sin(t * 1.5707963);
    float coverage = 1.0 - smoothstep(radius - 0.5, radius + 0.5, distance(position, centre));
    gl_FragColor = u_color * coverage;
}
)";

// A shadow, as CSS's box-shadow: the part of a Gaussian centred on the pixel that lies in the
// shadow's box. With square corners it is exact, the product of the part across and the part down
// (each 0.5 * (erf((p - edge0) / (sigma * sqrt(2))) - erf((p - edge1) / (sigma * sqrt(2))))).
// With rounded corners it is integrated down only, as browsers and GPU UI toolkits do: the box's
// rows within three standard deviations of the pixel, in eight steps, each row's part across exact
// (its width where the corners round it) times the Gaussian down. erf is approximated after
// Abramowitz and Stegun 7.1.27 (an error below 5e-4). Pixels whose centres are inside the surface's
// box (as GL rasterises a rectangle's edges, with its corners rounded by u_inside_radii) are
// discarded: nothing of the shadow shows through it. u_box is the shadow's box (left, top, right,
// bottom; pixels, y down), u_inside the surface's box alike, u_inside_radii its corners' radii
// (top left, top right, bottom right, bottom left), u_erf_scale 1 / (sigma * sqrt(2)) and
// u_height the drawable's height.
static const char *g_shadow_shader = R"(uniform vec4 u_color;
uniform vec4 u_box;
uniform vec4 u_inside;
uniform vec4 u_inside_radii;
uniform float u_sigma;
uniform float u_erf_scale;
uniform float u_corner_radius;
uniform float u_height;
vec4 erf4(vec4 x)
{
    vec4 s = sign(x);
    vec4 a = abs(x);
    vec4 d = 1.0 + a * (0.278393 + a * (0.230389 + a * (0.000972 + a * 0.078108)));
    d *= d;
    return s - s / (d * d);
}
bool in_box(vec2 p, vec4 box, vec4 radii)
{
    if (any(lessThan(p, box.xy)) || any(greaterThanEqual(p, box.zw))) {
        return false;
    }
    vec2 half_size = 0.5 * (box.zw - box.xy);
    vec2 c = p - box.xy - half_size;
    float radius = c.y < 0.0 ? (c.x < 0.0 ? radii.x : radii.y) : (c.x < 0.0 ? radii.w : radii.z);
    float r = min(radius, min(half_size.x, half_size.y));
    vec2 q = abs(c) - (half_size - r);
    return q.x <= 0.0 || q.y <= 0.0 || dot(q, q) <= r * r;
}
float rounded_coverage(vec2 p)
{
    vec2 half_size = 0.5 * (u_box.zw - u_box.xy);
    vec2 q = p - u_box.xy - half_size;
    float r = min(u_corner_radius, min(half_size.x, half_size.y));
    float k = u_erf_scale;
    // The rows, as offsets up from the pixel, from three sigma below it to three above, in the box.
    float start = clamp(-3.0 * u_sigma, q.y - half_size.y, q.y + half_size.y);
    float end = clamp(3.0 * u_sigma, q.y - half_size.y, q.y + half_size.y);
    float step = (end - start) / 8.0;
    float value = 0.0;
    for (int i = 0; i < 4; i++) {
        // Two rows at a time: how far each is into a corner, and the box's half width there.
        vec2 y = start + step * (2.0 * float(i) + vec2(0.5, 1.5));
        vec2 d = min(half_size.y - r - abs(q.y - y), 0.0);
        vec2 curved = half_size.x - r + sqrt(max(r * r - d * d, 0.0));
        vec4 e = erf4((q.x + vec4(curved, -curved)) * k);
        value += dot(0.5 * (e.xy - e.zw), exp(-(y * k) * (y * k)));
    }
    // The Gaussian down is exp(-(y k)^2) * k / sqrt(pi).
    return value * step * k * 0.5641896;
}
void main()
{
    vec2 position = vec2(gl_FragCoord.x, u_height - gl_FragCoord.y);
    if (in_box(position, u_inside, u_inside_radii)) {
        discard;
    }
    float coverage;
    if (u_corner_radius > 0.0) {
        coverage = rounded_coverage(position);
    } else {
        vec4 e = erf4((position.xyxy - u_box) * u_erf_scale);
        vec2 part = 0.5 * (e.xy - e.zw);
        coverage = part.x * part.y;
    }
    gl_FragColor = u_color * coverage;
}
)";

typedef struct {
    const char *name;
    const char *fragment_shader;
} program_source_t;

// By fsapp_gldraw_program_t.
static const program_source_t g_program_sources[FSAPP_GLDRAW_PROGRAM_COUNT] = {
    {"texture opaque", g_texture_opaque_shader},
    {"texture translucent", g_texture_translucent_shader},
    {"fill", g_fill_shader},
    {"streamed content", g_streamed_shader},
    {"sharp streamed content", g_streamed_sharp_shader},
    {"dots", g_dots_shader},
    {"shadow", g_shadow_shader},
};

typedef struct {
    GLuint program;
    // The uniforms' locations (-1 for one the program does not have).
    GLint rect;
    GLint texrect;
    GLint texture;
    GLint color;
    GLint clamp;
    GLint size;
    GLint scale;
    GLint opacity;
    GLint opaque;
    GLint area;
    GLint dots;
    GLint box;
    GLint inside;
    GLint inside_radii;
    GLint sigma;
    GLint erf_scale;
    GLint corner_radius;
    GLint height;
} program_t;

static struct {
    program_t programs[FSAPP_GLDRAW_PROGRAM_COUNT];
    GLuint vertex_buffer;
    // The vertex array object that a core context needs (0 in a compatibility context, which uses
    // the default one).
    GLuint vertex_array;
    // While a program is begun: it, and the drawable size in pixels that rectangles are given in.
    const program_t *current;
    int pixel_width;
    int pixel_height;
} gldraw;

// -------------------------------------------------------------------------------------------------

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

static char g_error_message[256];

// Compiles the shader (described as what, for the log); on failure logs its info log, deletes it
// and returns 0.
static GLuint compile_shader(GLenum type, const char *source, const char *what)
{
    GLuint shader = fsapp_gl.CreateShader(type);
    const char *sources[2] = {
        fsapp_gl_core ? (type == GL_VERTEX_SHADER ? g_core_vertex_header : g_core_fragment_header)
                      : g_compatibility_header,
        source};
    fsapp_gl.ShaderSource(shader, 2, sources, NULL);
    fsapp_gl.CompileShader(shader);
    GLint compiled = GL_FALSE;
    fsapp_gl.GetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (!compiled) {
        SDL_Log("The compositor's OpenGL %s does not compile:\n%s", what,
                get_shader_info_log(shader).c_str());
        SDL_snprintf(g_error_message, sizeof(g_error_message),
                     "The compositor's OpenGL %s does not compile (see the log)", what);
        fsapp_gl.DeleteShader(shader);
        return 0;
    }
    return shader;
}

// Links the program from the shared vertex shader and its fragment shader, with the attribute
// location bound before linking, and looks up its uniforms. On failure logs the info log and
// returns false.
static bool make_program(program_t *program, GLuint vertex_shader, const program_source_t *source)
{
    std::string what = std::string(source->name) + " fragment shader";
    GLuint fragment_shader =
        compile_shader(GL_FRAGMENT_SHADER, source->fragment_shader, what.c_str());
    if (fragment_shader == 0) {
        return false;
    }
    GLuint handle = fsapp_gl.CreateProgram();
    fsapp_gl.AttachShader(handle, vertex_shader);
    fsapp_gl.AttachShader(handle, fragment_shader);
    fsapp_gl.BindAttribLocation(handle, POSITION_LOCATION, "a_position");
    fsapp_gl.LinkProgram(handle);
    // Flagged for deletion, and deleted with the program.
    fsapp_gl.DeleteShader(fragment_shader);
    GLint linked = GL_FALSE;
    fsapp_gl.GetProgramiv(handle, GL_LINK_STATUS, &linked);
    if (!linked) {
        SDL_Log("The compositor's OpenGL %s program does not link:\n%s", source->name,
                get_program_info_log(handle).c_str());
        SDL_snprintf(g_error_message, sizeof(g_error_message),
                     "The compositor's OpenGL %s program does not link (see the log)",
                     source->name);
        fsapp_gl.DeleteProgram(handle);
        return false;
    }
    program->program = handle;
    program->rect = fsapp_gl.GetUniformLocation(handle, "u_rect");
    program->texrect = fsapp_gl.GetUniformLocation(handle, "u_texrect");
    program->texture = fsapp_gl.GetUniformLocation(handle, "u_texture");
    program->color = fsapp_gl.GetUniformLocation(handle, "u_color");
    program->clamp = fsapp_gl.GetUniformLocation(handle, "u_clamp");
    program->size = fsapp_gl.GetUniformLocation(handle, "u_size");
    program->scale = fsapp_gl.GetUniformLocation(handle, "u_scale");
    program->opacity = fsapp_gl.GetUniformLocation(handle, "u_opacity");
    program->opaque = fsapp_gl.GetUniformLocation(handle, "u_opaque");
    program->area = fsapp_gl.GetUniformLocation(handle, "u_area");
    program->dots = fsapp_gl.GetUniformLocation(handle, "u_dots");
    program->box = fsapp_gl.GetUniformLocation(handle, "u_box");
    program->inside = fsapp_gl.GetUniformLocation(handle, "u_inside");
    program->inside_radii = fsapp_gl.GetUniformLocation(handle, "u_inside_radii");
    program->sigma = fsapp_gl.GetUniformLocation(handle, "u_sigma");
    program->erf_scale = fsapp_gl.GetUniformLocation(handle, "u_erf_scale");
    program->corner_radius = fsapp_gl.GetUniformLocation(handle, "u_corner_radius");
    program->height = fsapp_gl.GetUniformLocation(handle, "u_height");
    fsapp_gl.UseProgram(handle);
    if (program->texture >= 0) {
        // The texture is always on texture unit 0.
        fsapp_gl.Uniform1i(program->texture, 0);
    }
    if (program->texrect >= 0) {
        // The whole texture, unless a draw says otherwise (fsapp_gldraw_draw_texture_part).
        fsapp_gl.Uniform4f(program->texrect, 0.0f, 0.0f, 1.0f, 1.0f);
    }
    fsapp_gl.UseProgram(0);
    return true;
}

const char *fsapp_gldraw_init(void)
{
    FSAPP_MAINTHREAD_ASSERT_DRAWING_SIDE();
    GLuint vertex_shader = compile_shader(GL_VERTEX_SHADER, g_vertex_shader, "vertex shader");
    if (vertex_shader == 0) {
        return g_error_message;
    }
    for (int i = 0; i < FSAPP_GLDRAW_PROGRAM_COUNT; i++) {
        if (!make_program(&gldraw.programs[i], vertex_shader, &g_program_sources[i])) {
            fsapp_gl.DeleteShader(vertex_shader);
            return g_error_message;
        }
    }
    fsapp_gl.DeleteShader(vertex_shader);

    fsapp_gl.GenBuffers(1, &gldraw.vertex_buffer);
    fsapp_gl.BindBuffer(GL_ARRAY_BUFFER, gldraw.vertex_buffer);
    fsapp_gl.BufferData(GL_ARRAY_BUFFER, sizeof(g_unit_quad), g_unit_quad, GL_STATIC_DRAW);
    fsapp_gl.BindBuffer(GL_ARRAY_BUFFER, 0);
    if (fsapp_gl_core) {
        fsapp_gl.GenVertexArrays(1, &gldraw.vertex_array);
    }
    SDL_Log("OpenGL programs and vertex buffer made (%d programs)", FSAPP_GLDRAW_PROGRAM_COUNT);
    return NULL;
}

// -------------------------------------------------------------------------------------------------

void fsapp_gldraw_begin_program(fsapp_gldraw_program_t program, int pixel_width, int pixel_height)
{
    SDL_assert(program >= 0 && program < FSAPP_GLDRAW_PROGRAM_COUNT);
    SDL_assert(gldraw.current == NULL);
    gldraw.current = &gldraw.programs[program];
    gldraw.pixel_width = pixel_width;
    gldraw.pixel_height = pixel_height;
    fsapp_gl.UseProgram(gldraw.current->program);
    fsapp_gl.ActiveTexture(GL_TEXTURE0);
    if (gldraw.vertex_array != 0) {
        fsapp_gl.BindVertexArray(gldraw.vertex_array);
    }
    fsapp_gl.BindBuffer(GL_ARRAY_BUFFER, gldraw.vertex_buffer);
    fsapp_gl.VertexAttribPointer(POSITION_LOCATION, 2, GL_FLOAT, GL_FALSE, 0, NULL);
    fsapp_gl.EnableVertexAttribArray(POSITION_LOCATION);
    if (gldraw.current->opacity >= 0) {
        fsapp_gldraw_set_opacity(1.0f, false);
    }
}

void fsapp_gldraw_set_opacity(float opacity, bool opaque_content)
{
    SDL_assert(gldraw.current != NULL && gldraw.current->opacity >= 0 &&
               gldraw.current->opaque >= 0);
    fsapp_gl.Uniform1f(gldraw.current->opacity, opacity);
    fsapp_gl.Uniform1f(gldraw.current->opaque, opaque_content ? 1.0f : 0.0f);
}

// Sets the rectangle (pixels, y down) uniform. The rectangle goes to the shader in
// normalized device coordinates as its bottom left corner and its size, computed as the
// compositor's immediate mode computed its corners.
static void set_rect(const SDL_FRect *rect)
{
    const double pixel_width = gldraw.pixel_width;
    const double pixel_height = gldraw.pixel_height;
    fsapp_gl.Uniform4f(gldraw.current->rect, (float)(-1.0 + 2.0 * rect->x / pixel_width),
                       (float)(-1.0 + 2.0 * (pixel_height - rect->h - rect->y) / pixel_height),
                       (float)(2.0 * rect->w / pixel_width), (float)(2.0 * rect->h / pixel_height));
}

// Places the quad (at z = 0) at the window depth: with the depth range collapsed to it, every
// fragment gets exactly that depth, so the emulation surface's fill and its streamed content store
// the same value.
static void set_depth(double depth)
{
    glDepthRange(depth, depth);
}

void fsapp_gldraw_draw_texture(GLuint texture, const SDL_FRect *rect, double depth,
                               const SDL_FRect *part)
{
    SDL_assert(gldraw.current != NULL && gldraw.current->texture >= 0 &&
               gldraw.current->texrect >= 0);
    static const SDL_FRect whole = {0.0f, 0.0f, 1.0f, 1.0f};
    if (part == NULL) {
        part = &whole;
    }
    glBindTexture(GL_TEXTURE_2D, texture);
    fsapp_gl.Uniform4f(gldraw.current->texrect, part->x, part->y, part->w, part->h);
    set_rect(rect);
    set_depth(depth);
    glDrawArrays(GL_TRIANGLE_FAN, 0, 4);
}

void fsapp_gldraw_draw_texture_part(GLuint texture, const SDL_FRect *rect, double depth,
                                    const SDL_FRect *part, const SDL_FRect *clamp)
{
    SDL_assert(gldraw.current != NULL && gldraw.current->texture >= 0 &&
               gldraw.current->texrect >= 0 && gldraw.current->clamp >= 0);
    glBindTexture(GL_TEXTURE_2D, texture);
    fsapp_gl.Uniform4f(gldraw.current->texrect, part->x, part->y, part->w, part->h);
    fsapp_gl.Uniform4f(gldraw.current->clamp, clamp->x, clamp->y, clamp->x + clamp->w,
                       clamp->y + clamp->h);
    set_rect(rect);
    set_depth(depth);
    glDrawArrays(GL_TRIANGLE_FAN, 0, 4);
}

void fsapp_gldraw_set_texture_scale(int texture_width, int texture_height, float scale_x,
                                    float scale_y)
{
    SDL_assert(gldraw.current != NULL && gldraw.current->size >= 0 && gldraw.current->scale >= 0);
    fsapp_gl.Uniform2f(gldraw.current->size, (float)texture_width, (float)texture_height);
    fsapp_gl.Uniform2f(gldraw.current->scale, SDL_max(scale_x, 1.0f), SDL_max(scale_y, 1.0f));
}

void fsapp_gldraw_fill_rectangle(const SDL_FRect *rect, double depth, float r, float g, float b,
                                 float a)
{
    SDL_assert(gldraw.current != NULL && gldraw.current->color >= 0);
    fsapp_gl.Uniform4f(gldraw.current->color, r, g, b, a);
    set_rect(rect);
    set_depth(depth);
    glDrawArrays(GL_TRIANGLE_FAN, 0, 4);
}

void fsapp_gldraw_draw_dots(const SDL_FRect *rect, double depth,
                            const fsapp_background_dots_t *dots)
{
    SDL_assert(gldraw.current != NULL && gldraw.current->area >= 0 && gldraw.current->dots >= 0 &&
               gldraw.current->color >= 0);
    SDL_assert(dots->spacing >= 1);
    float alpha = dots->color.a / 255.0f;
    fsapp_gl.Uniform4f(gldraw.current->color, dots->color.r / 255.0f * alpha,
                       dots->color.g / 255.0f * alpha, dots->color.b / 255.0f * alpha, alpha);
    // At least 1, so that the shader never divides by 0.
    float diagonal = (float)SDL_max(dots->area.w + dots->area.h, 1);
    fsapp_gl.Uniform4f(gldraw.current->area, (float)dots->area.x, (float)dots->area.y, diagonal,
                       (float)gldraw.pixel_height);
    fsapp_gl.Uniform4f(gldraw.current->dots, (float)dots->spacing, dots->min_radius,
                       dots->max_radius - dots->min_radius, 0.0f);
    set_rect(rect);
    set_depth(depth);
    glDrawArrays(GL_TRIANGLE_FAN, 0, 4);
}

void fsapp_gldraw_draw_shadow(const SDL_FRect *rect, double depth,
                              const fsapp_gldraw_shadow_t *shadow)
{
    const program_t *program = gldraw.current;
    SDL_assert(program != NULL && program->box >= 0 && program->inside >= 0 &&
               program->inside_radii >= 0 && program->sigma >= 0 && program->erf_scale >= 0 &&
               program->corner_radius >= 0 && program->height >= 0 && program->color >= 0);
    const float *colour = shadow->colour;
    fsapp_gl.Uniform4f(program->color, colour[0], colour[1], colour[2], colour[3]);
    const SDL_FRect &box = shadow->box;
    fsapp_gl.Uniform4f(program->box, box.x, box.y, box.x + box.w, box.y + box.h);
    const SDL_FRect &inside = shadow->inside;
    fsapp_gl.Uniform4f(program->inside, inside.x, inside.y, inside.x + inside.w,
                       inside.y + inside.h);
    const float *radii = shadow->inside_radii;
    fsapp_gl.Uniform4f(program->inside_radii, SDL_max(radii[0], 0.0f), SDL_max(radii[1], 0.0f),
                       SDL_max(radii[2], 0.0f), SDL_max(radii[3], 0.0f));
    // A blur of 0 is a hard edge: a tiny sigma, never a division by 0.
    float sigma = SDL_max(shadow->sigma, 0.001f);
    fsapp_gl.Uniform1f(program->sigma, sigma);
    fsapp_gl.Uniform1f(program->erf_scale, 1.0f / (sigma * 1.41421356f));
    fsapp_gl.Uniform1f(program->corner_radius, SDL_max(shadow->corner_radius, 0.0f));
    fsapp_gl.Uniform1f(program->height, (float)gldraw.pixel_height);
    set_rect(rect);
    set_depth(depth);
    glDrawArrays(GL_TRIANGLE_FAN, 0, 4);
}

void fsapp_gldraw_end_program(void)
{
    SDL_assert(gldraw.current != NULL);
    glDepthRange(0.0, 1.0);
    fsapp_gl.DisableVertexAttribArray(POSITION_LOCATION);
    fsapp_gl.BindBuffer(GL_ARRAY_BUFFER, 0);
    if (gldraw.vertex_array != 0) {
        fsapp_gl.BindVertexArray(0);
    }
    fsapp_gl.UseProgram(0);
    gldraw.current = NULL;
}

// -------------------------------------------------------------------------------------------------

void fsapp_gldraw_check_errors(const char *step)
{
#if SDL_ASSERT_LEVEL >= 2
    // At most a few: a lost context can report an error for ever.
    for (int i = 0; i < 8; i++) {
        GLenum error = glGetError();
        if (error == GL_NO_ERROR) {
            break;
        }
        SDL_Log("OpenGL error 0x%04x after %s", error, step);
    }
#else
    (void)step;
#endif
}
