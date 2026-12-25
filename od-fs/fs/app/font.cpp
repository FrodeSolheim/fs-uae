/*
 * Fonts: loading them and drawing text, also from Python (_fsapp_font).
 *
 * Copyright (c) 2025-2026 Frode Solheim
 */

#include <Python.h>

#include "fs/app/font.h"

#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_DRIVER_H
#include FT_MODULE_H
#include FT_MULTIPLE_MASTERS_H
#include FT_OUTLINE_H
#include FT_TRUETYPE_TABLES_H
#include <hb.h>

#include <unordered_map>
#include <vector>

#include "fs/app/pythonthread.h"
#include "fs/app/refable.h"
#include "fs/app/surface.h"
#include "fs/app/util.h"

// Text is shaped by HarfBuzz, from the font's own metrics without hinting, so glyphs keep their
// fractional advances and kerning, and drawn by FreeType at the nearest quarter pixel, with light
// hinting (fitted to the pixel grid only vertically) and stem darkening (thin strokes at small
// sizes get a little heavier). Text looks as browsers draw it: whole-pixel positions would move
// glyphs up to a pixel each, so that the spacing between letters varies.

// The glyph positions are rounded to a quarter pixel: a glyph has at most four images.
#define FSAPP_FONT_PHASES 4
#define FSAPP_FONT_PHASE_UNITS (64 / FSAPP_FONT_PHASES)

// FreeType's 26.6 fixed point numbers to pixels.
#define FSAPP_FONT_FLOOR(x) ((int)((x) >> 6))
#define FSAPP_FONT_CEIL(x) ((int)(((x) + 63) >> 6))
#define FSAPP_FONT_ROUND(x) ((int)(((x) + 32) >> 6))

// ----------------------------------------------------------------------------

namespace
{

// A glyph's image at one phase: coverage from 0 to 255, placed relative to the pen position on
// the baseline (rounded down to whole pixels).
struct glyph_image {
    int left;
    int top;
    int width;
    int height;
    std::vector<uint8_t> coverage;
};

// A glyph of shaped text, its pen position in 26.6 relative to the start of the line on the
// baseline, y up.
struct glyph_position {
    unsigned int index;
    FT_Pos x;
    FT_Pos y;
};

struct glyph_cache {
    // By glyph index and phase (index * FSAPP_FONT_PHASES + phase).
    std::unordered_map<uint64_t, glyph_image> images;
};

// A line of wrapped text: its byte offset and length in the text.
struct text_line {
    size_t offset;
    size_t length;
};

} // namespace

struct fsapp_font {
    FSAPP_REFABLE;

    // The font file's contents, which the FreeType face and the HarfBuzz font read from.
    void *data;
    FT_Face face;
    hb_font_t *hb_font;
    // In pixels, from the font's metrics rounded up: the baseline below the top of a line, the
    // height of one line of text (to the font's descender), and the distance between the tops of
    // wrapped lines.
    int ascent;
    int height;
    int lineskip;
    // Added to the advance between characters (26.6).
    FT_Pos letter_spacing;
    // Light hinting, or none.
    bool hinting;
    glyph_cache *cache;
};

// ----------------------------------------------------------------------------

// Fonts are loaded and drawn on the UI thread, but the drawing functions let other Python threads
// run, and FreeType's library and faces may be used by one thread at a time.
static SDL_Mutex *fsapp_font_mutex;
static FT_Library fsapp_font_library;

// ----------------------------------------------------------------------------

int fsapp_font_log_level = SDL_LOG_PRIORITY_INFO;

#define fsapp_font_log(format, ...)                                                                \
    FS_LOG_INFO(fsapp_font_log_level, "[GUI] [FNT]", format, ##__VA_ARGS__)

#define fsapp_font_log_debug(format, ...)                                                          \
    FS_LOG_DEBUG(fsapp_font_log_level, "[GUI] [FNT]", format, ##__VA_ARGS__)

#define fsapp_font_log_error(format, ...)                                                          \
    FS_LOG_ERROR(fsapp_font_log_level, "[GUI] [FNT]", format, ##__VA_ARGS__)

// ----------------------------------------------------------------------------

void fsapp_font_ref(fsapp_font_t *font)
{
    fsapp_refable_ref(&font->refable);
}

void fsapp_font_unref(fsapp_font_t *font)
{
    fsapp_refable_unref(&font->refable);
}

static void fsapp_font_finalize(void *object)
{
    fsapp_font_t *font = (fsapp_font_t *)object;
    fsapp_font_log_debug("Finalizing font %p\n", font);
    SDL_LockMutex(fsapp_font_mutex);
    delete font->cache;
    if (font->hb_font) {
        hb_font_destroy(font->hb_font);
    }
    if (font->face) {
        FT_Done_Face(font->face);
    }
    SDL_UnlockMutex(fsapp_font_mutex);
    SDL_free(font->data);
    free(font);
}

// ----------------------------------------------------------------------------

// For a variable font, sets the weight and optical size axes (the others keep their defaults) on
// FreeType's face and HarfBuzz's font; 0 leaves an axis at its default. Holds the font mutex.
static void fsapp_font_set_variations(fsapp_font_t *font, int weight, float optical_size)
{
    if (!FT_HAS_MULTIPLE_MASTERS(font->face)) {
        return;
    }
    FT_MM_Var *mm_var;
    if (FT_Get_MM_Var(font->face, &mm_var) != 0) {
        return;
    }
    std::vector<FT_Fixed> coordinates(mm_var->num_axis);
    std::vector<hb_variation_t> variations(mm_var->num_axis);
    for (FT_UInt i = 0; i < mm_var->num_axis; i++) {
        const FT_Var_Axis &axis = mm_var->axis[i];
        FT_Fixed value = axis.def;
        if (axis.tag == FT_MAKE_TAG('w', 'g', 'h', 't') && weight > 0) {
            value = (FT_Fixed)weight * 65536;
        } else if (axis.tag == FT_MAKE_TAG('o', 'p', 's', 'z') && optical_size > 0) {
            value = (FT_Fixed)SDL_lroundf(optical_size * 65536);
        }
        value = SDL_clamp(value, axis.minimum, axis.maximum);
        coordinates[i] = value;
        variations[i] = {(hb_tag_t)axis.tag, (float)value / 65536};
    }
    FT_Set_Var_Design_Coordinates(font->face, mm_var->num_axis, coordinates.data());
    hb_font_set_variations(font->hb_font, variations.data(), mm_var->num_axis);
    FT_Done_MM_Var(fsapp_font_library, mm_var);
}

fsapp_font_t *fsapp_font_load(const char *name, int size, int weight, float optical_size,
                              float letter_spacing, bool hinting)
{
    fsapp_font_t *font = FSAPP_UTIL_MALLOC0(fsapp_font_t);
    fsapp_refable_init_with_finalizer(&font->refable, fsapp_font_finalize);

    // Read with SDL, which takes UTF-8 paths on all platforms (FreeType's FT_New_Face does not on
    // Windows).
    size_t data_size;
    font->data = SDL_LoadFile(name, &data_size);
    if (font->data == NULL) {
        fsapp_font_log_error("Could not read %s: %s\n", name, SDL_GetError());
        fsapp_font_unref(font);
        return NULL;
    }

    SDL_LockMutex(fsapp_font_mutex);
    FT_Error error = FT_New_Memory_Face(fsapp_font_library, (const FT_Byte *)font->data,
                                        (FT_Long)data_size, 0, &font->face);
    if (error != 0 || !FT_IS_SCALABLE(font->face)) {
        SDL_UnlockMutex(fsapp_font_mutex);
        SDL_SetError("FreeType error %d, or not a scalable font", error);
        fsapp_font_log_error("Could not load %s: %s\n", name, SDL_GetError());
        fsapp_font_unref(font);
        return NULL;
    }

    hb_blob_t *blob = hb_blob_create((const char *)font->data, (unsigned int)data_size,
                                     HB_MEMORY_MODE_READONLY, NULL, NULL);
    hb_face_t *hb_face = hb_face_create(blob, 0);
    font->hb_font = hb_font_create(hb_face);
    hb_face_destroy(hb_face);
    hb_blob_destroy(blob);
    // Positions in 26.6, as FreeType's.
    hb_font_set_scale(font->hb_font, size * 64, size * 64);
    fsapp_font_set_variations(font, weight, optical_size);
    // After the variations, which can change the metrics.
    FT_Set_Pixel_Sizes(font->face, 0, size);

    FT_Face face = font->face;
    FT_Fixed scale = face->size->metrics.y_scale;
    font->ascent = FSAPP_FONT_CEIL(FT_MulFix(face->ascender, scale));
    font->height = FSAPP_FONT_CEIL(FT_MulFix(face->ascender - face->descender, scale));
    font->lineskip = FSAPP_FONT_CEIL(FT_MulFix(face->height, scale));
    font->letter_spacing = (FT_Pos)SDL_lroundf(letter_spacing * 64);
    font->hinting = hinting;
    font->cache = new glyph_cache;
    SDL_UnlockMutex(fsapp_font_mutex);

    if (FT_HAS_MULTIPLE_MASTERS(font->face)) {
        fsapp_font_log("Loaded %s (%d, weight %d, optical size %g, letter spacing %g)\n", name,
                       size, weight, optical_size, letter_spacing);
    } else {
        fsapp_font_log("Loaded %s (%d, letter spacing %g)\n", name, size, letter_spacing);
    }
    return font;
}

// ----------------------------------------------------------------------------

// Optional ligatures, turned off for letter-spaced text (as browsers do): spaced out, they would
// look like single letters.
static const hb_feature_t fsapp_font_no_ligatures[] = {
    {HB_TAG('l', 'i', 'g', 'a'), 0, HB_FEATURE_GLOBAL_START, HB_FEATURE_GLOBAL_END},
    {HB_TAG('c', 'l', 'i', 'g'), 0, HB_FEATURE_GLOBAL_START, HB_FEATURE_GLOBAL_END},
    {HB_TAG('d', 'l', 'i', 'g'), 0, HB_FEATURE_GLOBAL_START, HB_FEATURE_GLOBAL_END},
};

// Shapes the text; the advance is the pen position after the last glyph. The font's letter spacing
// is added after each cluster (a character with its marks, or a ligature) but the last, so that
// the glyphs of a cluster stay together and the text ends at its last glyph. Holds the font mutex.
static FT_Pos fsapp_font_shape(fsapp_font_t *font, const char *text, size_t length,
                               std::vector<glyph_position> &glyphs)
{
    glyphs.clear();
    if (length == 0) {
        return 0;
    }
    hb_buffer_t *buffer = hb_buffer_create();
    hb_buffer_add_utf8(buffer, text, (int)length, 0, (int)length);
    hb_buffer_guess_segment_properties(buffer);
    FT_Pos spacing = font->letter_spacing;
    if (spacing != 0) {
        hb_shape(font->hb_font, buffer, fsapp_font_no_ligatures,
                 SDL_arraysize(fsapp_font_no_ligatures));
    } else {
        hb_shape(font->hb_font, buffer, NULL, 0);
    }

    unsigned int count;
    hb_glyph_info_t *infos = hb_buffer_get_glyph_infos(buffer, &count);
    hb_glyph_position_t *positions = hb_buffer_get_glyph_positions(buffer, &count);
    FT_Pos x = 0, y = 0;
    glyphs.reserve(count);
    for (unsigned int i = 0; i < count; i++) {
        glyphs.push_back(
            {infos[i].codepoint, x + positions[i].x_offset, y + positions[i].y_offset});
        x += positions[i].x_advance;
        y += positions[i].y_advance;
        if (spacing != 0 && i + 1 < count && infos[i + 1].cluster != infos[i].cluster) {
            x += spacing;
        }
    }
    hb_buffer_destroy(buffer);
    return x;
}

// The pen position x (26.6) as a whole pixel and a phase.
static void fsapp_font_split_x(FT_Pos x, int *pixel, int *phase)
{
    FT_Pos rounded = (x + FSAPP_FONT_PHASE_UNITS / 2) & ~(FT_Pos)(FSAPP_FONT_PHASE_UNITS - 1);
    *pixel = FSAPP_FONT_FLOOR(rounded);
    *phase = (int)((rounded & 63) / FSAPP_FONT_PHASE_UNITS);
}

// The glyph's image at the phase, rendered the first time. Holds the font mutex.
static const glyph_image &fsapp_font_glyph_image(fsapp_font_t *font, unsigned int index, int phase)
{
    uint64_t key = (uint64_t)index * FSAPP_FONT_PHASES + phase;
    auto found = font->cache->images.find(key);
    if (found != font->cache->images.end()) {
        return found->second;
    }
    glyph_image &image = font->cache->images[key];
    image = {};

    FT_Face face = font->face;
    // Outlines only (no embedded bitmaps), so that they can be moved to the phase.
    FT_Int32 hinting = font->hinting ? FT_LOAD_TARGET_LIGHT : FT_LOAD_NO_HINTING;
    if (FT_Load_Glyph(face, index, hinting | FT_LOAD_NO_BITMAP) != 0) {
        return image;
    }
    FT_GlyphSlot slot = face->glyph;
    if (slot->format != FT_GLYPH_FORMAT_OUTLINE) {
        return image;
    }
    FT_Outline_Translate(&slot->outline, phase * FSAPP_FONT_PHASE_UNITS, 0);
    if (FT_Render_Glyph(slot, FT_RENDER_MODE_NORMAL) != 0) {
        return image;
    }
    const FT_Bitmap &bitmap = slot->bitmap;
    if (bitmap.pixel_mode != FT_PIXEL_MODE_GRAY) {
        return image;
    }
    image.left = slot->bitmap_left;
    image.top = slot->bitmap_top;
    image.width = (int)bitmap.width;
    image.height = (int)bitmap.rows;
    image.coverage.resize((size_t)image.width * image.height);
    for (int row = 0; row < image.height; row++) {
        const uint8_t *source =
            bitmap.pitch >= 0 ? bitmap.buffer + (size_t)row * bitmap.pitch
                              : bitmap.buffer + (size_t)(image.height - 1 - row) * -bitmap.pitch;
        SDL_memcpy(&image.coverage[(size_t)row * image.width], source, image.width);
    }
    return image;
}

// The width of the glyphs in pixels, from the leftmost pixel (or the start, if no glyph reaches
// left of it) to the rightmost pixel or the end of the last advance. Holds the font mutex.
static int fsapp_font_glyphs_width(fsapp_font_t *font, const std::vector<glyph_position> &glyphs,
                                   FT_Pos advance)
{
    int min_x = 0;
    int max_x = FSAPP_FONT_CEIL(advance);
    for (const glyph_position &glyph : glyphs) {
        int pixel, phase;
        fsapp_font_split_x(glyph.x, &pixel, &phase);
        const glyph_image &image = fsapp_font_glyph_image(font, glyph.index, phase);
        if (image.width > 0) {
            min_x = SDL_min(min_x, pixel + image.left);
            max_x = SDL_max(max_x, pixel + image.left + image.width);
        }
    }
    return max_x - min_x;
}

// The width of the text on one line in pixels. Holds the font mutex.
static int fsapp_font_line_width(fsapp_font_t *font, const char *text, size_t length)
{
    std::vector<glyph_position> glyphs;
    FT_Pos advance = fsapp_font_shape(font, text, length, glyphs);
    return fsapp_font_glyphs_width(font, glyphs, advance);
}

static bool fsapp_font_is_space(char c)
{
    return c == ' ' || c == '\t';
}

// The text wrapped at wrap_width pixels: at newlines, and at the last space
// or tab that leaves the line no wider than wrap_width, or inside a word too long for a line of its
// own. Lines leave out the spaces they are wrapped at. Holds the font mutex.
static std::vector<text_line> fsapp_font_wrap(fsapp_font_t *font, const char *text, int wrap_width)
{
    std::vector<text_line> lines;
    size_t text_length = SDL_strlen(text);
    auto width = [&](size_t start, size_t end) {
        return fsapp_font_line_width(font, text + start, end - start);
    };
    auto add_line = [&](size_t start, size_t end) {
        while (end > start && (fsapp_font_is_space(text[end - 1]) || text[end - 1] == '\r')) {
            end--;
        }
        lines.push_back({start, end - start});
    };

    size_t paragraph = 0;
    while (true) {
        const char *newline = SDL_strchr(text + paragraph, '\n');
        size_t paragraph_end = newline ? (size_t)(newline - text) : text_length;
        size_t start = paragraph;
        while (true) {
            if (start > paragraph) {
                while (start < paragraph_end && fsapp_font_is_space(text[start])) {
                    start++;
                }
            }
            if (wrap_width <= 0 || width(start, paragraph_end) <= wrap_width) {
                add_line(start, paragraph_end);
                break;
            }
            // The last space or tab with the words before it no wider than wrap_width.
            size_t space = 0;
            for (size_t i = start + 1; i < paragraph_end; i++) {
                if (fsapp_font_is_space(text[i]) && !fsapp_font_is_space(text[i - 1])) {
                    if (width(start, i) > wrap_width) {
                        break;
                    }
                    space = i;
                }
            }
            if (space > 0) {
                add_line(start, space);
                start = space;
                continue;
            }
            // A word too long for a line: as many characters as fit, at least one.
            const char *next = text + start;
            size_t left = paragraph_end - start;
            SDL_StepUTF8(&next, &left);
            size_t end = (size_t)(next - text);
            while (end < paragraph_end) {
                SDL_StepUTF8(&next, &left);
                size_t candidate = (size_t)(next - text);
                if (width(start, candidate) > wrap_width) {
                    break;
                }
                end = candidate;
            }
            add_line(start, end);
            start = end;
        }
        if (newline == NULL) {
            break;
        }
        paragraph = paragraph_end + 1;
    }
    return lines;
}

// Draws the glyph's image with its pen position at x, y (the baseline) in the colour, blending as
// SDL_BLENDMODE_BLEND does into the surface's premultiplied buffer: src * srcA + dst * (1 - srcA)
// for colour and srcA + dstA * (1 - srcA) for alpha, srcA being the coverage times the colour's
// alpha.
static void fsapp_font_blend(fsapp_surface_t *surface, const SDL_Rect &clip,
                             const glyph_image &image, int x, int y, const int colour[4])
{
    int left = x + image.left;
    int top = y - image.top;
    int x1 = SDL_max(left, clip.x);
    int y1 = SDL_max(top, clip.y);
    int x2 = SDL_min(left + image.width, clip.x + clip.w);
    int y2 = SDL_min(top + image.height, clip.y + clip.h);
    uint32_t *pixels = (uint32_t *)surface->data;
    int stride = surface->state.width;
    for (int py = y1; py < y2; py++) {
        const uint8_t *coverage = &image.coverage[(size_t)(py - top) * image.width];
        uint32_t *row = pixels + (size_t)py * stride;
        for (int px = x1; px < x2; px++) {
            int alpha = (coverage[px - left] * colour[3] + 127) / 255;
            if (alpha == 0) {
                continue;
            }
            uint32_t dst = row[px];
            int inverse = 255 - alpha;
            int b = (colour[2] * alpha + (int)(dst & 0xff) * inverse + 127) / 255;
            int g = (colour[1] * alpha + (int)((dst >> 8) & 0xff) * inverse + 127) / 255;
            int r = (colour[0] * alpha + (int)((dst >> 16) & 0xff) * inverse + 127) / 255;
            int a = alpha + ((int)(dst >> 24) * inverse + 127) / 255;
            row[px] = ((uint32_t)a << 24) | ((uint32_t)r << 16) | ((uint32_t)g << 8) | (uint32_t)b;
        }
    }
}

// Draws one line of text with its top left at x, y. Holds the font mutex.
static void fsapp_font_draw_line(fsapp_font_t *font, fsapp_surface_t *surface, const SDL_Rect &clip,
                                 const char *text, size_t length, int x, int y, const int colour[4])
{
    std::vector<glyph_position> glyphs;
    fsapp_font_shape(font, text, length, glyphs);
    int baseline = y + font->ascent;
    for (const glyph_position &glyph : glyphs) {
        int pixel, phase;
        fsapp_font_split_x(glyph.x, &pixel, &phase);
        const glyph_image &image = fsapp_font_glyph_image(font, glyph.index, phase);
        if (image.width > 0) {
            fsapp_font_blend(surface, clip, image, x + pixel, baseline - FSAPP_FONT_ROUND(glyph.y),
                             colour);
        }
    }
}

// The surface's clip rectangle (the whole surface when clip is not set), or false when the surface
// has no buffer.
static bool fsapp_font_clip_rect(fsapp_surface_t *surface, const fsapp_surface_clip_t *clip,
                                 SDL_Rect *rect)
{
    if (surface->sdl == NULL || surface->data == NULL) {
        return false;
    }
    fsapp_surface_begin_clip(surface, clip);
    SDL_GetSurfaceClipRect(surface->sdl, rect);
    fsapp_surface_end_clip(surface);
    return true;
}

// ----------------------------------------------------------------------------

// The capsule holds the font's reference from fsapp_font_load, released on the UI thread, where the
// font was loaded and is drawn with. Dropped on another thread, the font is left unfreed.
// REVIEW: Nothing draws with a freed font: every drawing call takes the capsule, which a handle
// (fsapp.api.surface.v1.Font, fsgui's font cache) keeps alive while it may draw.
static void fsapp_font_python_destructor(PyObject *font_capsule)
{
    fsapp_font_t *font = (fsapp_font_t *)PyCapsule_GetPointer(font_capsule, "fsapp_font_t");
    if (font == NULL) {
        return;
    }
    if (!fsapp_pythonthread_can_free_ui_objects()) {
        fsapp_font_log_debug("Font %p dropped off the UI thread: not freed\n", font);
        return;
    }
    fsapp_font_unref(font);
}

// ----------------------------------------------------------------------------

static PyObject *fsapp_font_python_load(PyObject *self, PyObject *args)
{
    const char *name;
    int size;
    int weight = 0;
    float optical_size = 0;
    float letter_spacing = 0;
    int hinting = 1;
    if (!PyArg_ParseTuple(args, "si|iffp:load", &name, &size, &weight, &optical_size,
                          &letter_spacing, &hinting)) {
        return NULL;
    }

    fsapp_font_t *font =
        fsapp_font_load(name, size, weight, optical_size, letter_spacing, hinting != 0);
    if (font == NULL) {
        SDL_LogError(SDL_LOG_CATEGORY_ERROR, "Could not load font %s at size %d: %s", name, size,
                     SDL_GetError());
        PyErr_Format(PyExc_RuntimeError, "Could not load font %s at size %d: %s", name, size,
                     SDL_GetError());
        return NULL;
    }

    PyObject *capsule = PyCapsule_New(font, "fsapp_font_t", fsapp_font_python_destructor);
    return capsule;
}

// ----------------------------------------------------------------------------

static PyObject *fsapp_font_python_measure_text(PyObject *self, PyObject *args)
{
    PyObject *font_capsule;
    const char *string;
    if (!PyArg_ParseTuple(args, "Os:measure_text", &font_capsule, &string)) {
        return NULL;
    }
    fsapp_font_t *font = (fsapp_font_t *)PyCapsule_GetPointer(font_capsule, "fsapp_font_t");
    if (font == NULL) {
        return NULL;
    }
    int w, h;

    Py_BEGIN_ALLOW_THREADS;
    SDL_LockMutex(fsapp_font_mutex);
    w = fsapp_font_line_width(font, string, SDL_strlen(string));
    h = font->height;
    SDL_UnlockMutex(fsapp_font_mutex);
    Py_END_ALLOW_THREADS;

    return Py_BuildValue("(ii)", w, h);
}

// ----------------------------------------------------------------------------

static PyObject *fsapp_font_python_vertical_metrics(PyObject *self, PyObject *args)
{
    PyObject *font_capsule;
    if (!PyArg_ParseTuple(args, "O:vertical_metrics", &font_capsule)) {
        return NULL;
    }
    fsapp_font_t *font = (fsapp_font_t *)PyCapsule_GetPointer(font_capsule, "fsapp_font_t");
    if (font == NULL) {
        return NULL;
    }
    SDL_LockMutex(fsapp_font_mutex);
    // The capitals' height as drawn: H's top above the baseline (hinting fits it to the pixel
    // grid), or else the font's cap height.
    int cap_height = 0;
    FT_UInt index = FT_Get_Char_Index(font->face, 'H');
    if (index != 0) {
        cap_height = fsapp_font_glyph_image(font, index, 0).top;
    }
    if (cap_height <= 0) {
        FT_Face face = font->face;
        TT_OS2 *os2 = (TT_OS2 *)FT_Get_Sfnt_Table(face, FT_SFNT_OS2);
        FT_Short units = os2 != NULL && os2->version >= 2 ? os2->sCapHeight
                                                          : (FT_Short)(face->ascender * 7 / 10);
        cap_height = FSAPP_FONT_ROUND(FT_MulFix(units, face->size->metrics.y_scale));
    }
    int baseline = font->ascent;
    SDL_UnlockMutex(fsapp_font_mutex);
    return Py_BuildValue("(ii)", cap_height, baseline);
}

// ----------------------------------------------------------------------------

// The top of wrapped line index below the top of the text: lines line_height pixels apart, each
// line's text centred in its line_height as CSS's line-height centres it (half the difference above
// it), or with line_height 0 the font's own lineskip apart. Holds the font mutex.
static int fsapp_font_wrapped_line_top(fsapp_font_t *font, int index, int line_height)
{
    if (line_height <= 0) {
        return index * font->lineskip;
    }
    return index * line_height + (line_height - font->height) / 2;
}

// _fsapp_font.measure_text_wrapped(font, text, wrap_width, line_height=0): the widest line and the
// lines' height (line_height for each line, or the font's own height and lineskip with 0).
static PyObject *fsapp_font_python_measure_text_wrapped(PyObject *self, PyObject *args)
{
    PyObject *font_capsule;
    const char *string;
    int wrap_width;
    int line_height = 0;
    if (!PyArg_ParseTuple(args, "Osi|i:measure_text_wrapped", &font_capsule, &string, &wrap_width,
                          &line_height)) {
        return NULL;
    }
    fsapp_font_t *font = (fsapp_font_t *)PyCapsule_GetPointer(font_capsule, "fsapp_font_t");
    if (font == NULL) {
        return NULL;
    }
    int w = 0, h = 0;

    Py_BEGIN_ALLOW_THREADS;
    SDL_LockMutex(fsapp_font_mutex);
    // The widest line (wrap_width, when the text is wrapped), and the lines' height.
    if (string[0] != '\0') {
        std::vector<text_line> lines = fsapp_font_wrap(font, string, wrap_width);
        int count = (int)lines.size();
        for (const text_line &line : lines) {
            w = SDL_max(w, fsapp_font_line_width(font, string + line.offset, line.length));
        }
        if (wrap_width > 0) {
            w = count > 1 ? wrap_width : SDL_min(w, wrap_width);
        }
        h = line_height > 0 ? line_height * count : font->height + font->lineskip * (count - 1);
    }
    SDL_UnlockMutex(fsapp_font_mutex);
    Py_END_ALLOW_THREADS;

    return Py_BuildValue("(ii)", w, h);
}

// ----------------------------------------------------------------------------

static PyObject *fsapp_font_python_draw_text(PyObject *self, PyObject *args)
{
    PyObject *font_capsule, *surface_capsule;
    const char *string;
    int x, y;
    int colour[4];
    fsapp_surface_clip_t clip = {};
    if (!PyArg_ParseTuple(args, "OOs(ii)(iiii)|O&:draw_text", &font_capsule, &surface_capsule,
                          &string, &x, &y, &colour[0], &colour[1], &colour[2], &colour[3],
                          fsapp_surface_convert_python_clip, &clip)) {
        return NULL;
    }

    fsapp_font_t *font = (fsapp_font_t *)PyCapsule_GetPointer(font_capsule, "fsapp_font_t");
    if (font == NULL) {
        return NULL;
    }

    fsapp_surface_t *surface =
        (fsapp_surface_t *)PyCapsule_GetPointer(surface_capsule, "fsapp_surface_t");
    if (surface == NULL) {
        return NULL;
    }

    Py_BEGIN_ALLOW_THREADS;
    SDL_Rect rect;
    if (fsapp_font_clip_rect(surface, &clip, &rect)) {
        SDL_LockMutex(fsapp_font_mutex);
        fsapp_font_draw_line(font, surface, rect, string, SDL_strlen(string), x, y, colour);
        SDL_UnlockMutex(fsapp_font_mutex);
    }
    Py_END_ALLOW_THREADS;
    Py_RETURN_NONE;
}

// ----------------------------------------------------------------------------

// _fsapp_font.draw_text_wrapped(font, surface, text, (x, y), wrap_width, colour, clip=None,
// line_height=0): the text wrapped at wrap_width pixels with its top left at x, y, its lines
// line_height pixels apart (fsapp_font_wrapped_line_top).
static PyObject *fsapp_font_python_draw_text_wrapped(PyObject *self, PyObject *args)
{
    PyObject *font_capsule, *surface_capsule;
    const char *string;
    int x, y, wrap_width;
    int colour[4] = {0, 0, 0, 255};
    fsapp_surface_clip_t clip = {};
    int line_height = 0;
    if (!PyArg_ParseTuple(args, "OOs(ii)i|(iiii)O&i:draw_text_wrapped", &font_capsule,
                          &surface_capsule, &string, &x, &y, &wrap_width, &colour[0], &colour[1],
                          &colour[2], &colour[3], fsapp_surface_convert_python_clip, &clip,
                          &line_height)) {
        return NULL;
    }

    fsapp_font_t *font = (fsapp_font_t *)PyCapsule_GetPointer(font_capsule, "fsapp_font_t");
    if (font == NULL) {
        return NULL;
    }

    fsapp_surface_t *surface =
        (fsapp_surface_t *)PyCapsule_GetPointer(surface_capsule, "fsapp_surface_t");
    if (surface == NULL) {
        return NULL;
    }

    Py_BEGIN_ALLOW_THREADS;
    SDL_Rect rect;
    if (fsapp_font_clip_rect(surface, &clip, &rect)) {
        SDL_LockMutex(fsapp_font_mutex);
        std::vector<text_line> lines = fsapp_font_wrap(font, string, wrap_width);
        for (size_t i = 0; i < lines.size(); i++) {
            fsapp_font_draw_line(font, surface, rect, string + lines[i].offset, lines[i].length, x,
                                 y + fsapp_font_wrapped_line_top(font, (int)i, line_height),
                                 colour);
        }
        SDL_UnlockMutex(fsapp_font_mutex);
    }
    Py_END_ALLOW_THREADS;
    Py_RETURN_NONE;
}

// ----------------------------------------------------------------------------

static PyMethodDef fsapp_font_python_methods[] = {
    {"load", fsapp_font_python_load, METH_VARARGS, "..."},
    {"measure_text", fsapp_font_python_measure_text, METH_VARARGS, "..."},
    {"measure_text_wrapped", fsapp_font_python_measure_text_wrapped, METH_VARARGS, "..."},
    {"vertical_metrics", fsapp_font_python_vertical_metrics, METH_VARARGS, "..."},
    {"draw_text", fsapp_font_python_draw_text, METH_VARARGS, "..."},
    {"draw_text_wrapped", fsapp_font_python_draw_text_wrapped, METH_VARARGS, "..."},
    {NULL, NULL, 0, NULL}};

static PyModuleDef fsapp_font_python_module = {PyModuleDef_HEAD_INIT,
                                               "_fsapp_font",
                                               NULL,
                                               -1,
                                               fsapp_font_python_methods,
                                               NULL,
                                               NULL,
                                               NULL,
                                               NULL};

static PyObject *fsapp_font_python_initfunc(void)
{
    return PyModule_Create(&fsapp_font_python_module);
}

// ----------------------------------------------------------------------------

void fsapp_font_init(void)
{
    static bool initialized;
    if (initialized) {
        return;
    }
    initialized = true;

    fsapp_font_log("Initializing font module\n");

    fsapp_font_mutex = SDL_CreateMutex();
    FT_Error error = FT_Init_FreeType(&fsapp_font_library);
    if (error != 0) {
        SDL_LogError(SDL_LOG_CATEGORY_ERROR, "Couldn't initialize FreeType: error %d", error);
    } else {
        // Stem darkening, which the auto-hinter (used by light hinting) applies.
        FT_Bool no_stem_darkening = false;
        FT_Property_Set(fsapp_font_library, "autofitter", "no-stem-darkening", &no_stem_darkening);
        FT_Int major, minor, patch;
        FT_Library_Version(fsapp_font_library, &major, &minor, &patch);
        fsapp_font_log("FreeType %d.%d.%d, HarfBuzz %s\n", major, minor, patch,
                       hb_version_string());
    }

    PyImport_AppendInittab("_fsapp_font", &fsapp_font_python_initfunc);
}
