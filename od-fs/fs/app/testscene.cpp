/*
 * The test scene (see fs/app/testscene.h).
 *
 * Copyright (c) 2026 Frode Solheim
 */

#include "fs/app/testscene.h"

#include <SDL3/SDL.h>
#include <stdint.h>
#include <stdlib.h>

#include <string>
#include <vector>

#include "fs/app/adornment.h"
#include "fs/app/chain.h"
#include "fs/app/frame.h"
#include "fs/app/image.h"
#include "fs/app/main.h"
#include "fs/app/mainthread.h"
#include "fs/path.h"
#include "fs/trace.h"
#include "fs/app/pythonthread.h"
#include "fs/app/surface.h"
#include "fs/app/time.h"

// The GL grab takes at most this many swaps (fsapp_mainthread_set_gl_grab).
#define MAX_GRABS 32

// The size of an adornment's content, which is stretched to its rectangle (one colour).
#define ADORNMENT_CONTENT_SIZE 4

// How long the stand-in UI thread's first UI frame takes at least (see
// fsapp_testscene_run_ui_frame).
#define FIRST_UI_FRAME_DELAY_NS SDL_MS_TO_NS(50)

// A generated frame is uploaded in this many slices unless the frame line says otherwise.
#define DEFAULT_SLICES 4

// The pixels after each row of a generated frame, so that its rows are further apart than the
// upload region is wide (the slices' stride), and the colour of those pixels, which never shows.
#define ROW_PADDING 3
#define ROW_PADDING_COLOR SDL_Color{255, 0, 255, 255}

// How long the stand-in pacer's wait waits when it has nothing to do: about a host refresh period.
#define PACER_WAIT_NS SDL_US_TO_NS(16667)

namespace
{

struct scene_surface {
    bool emulation;
    SDL_Rect rect;
    SDL_Color color;
    bool translucent;
    // "1 only" (fsapp's default) unless the line says scale any.
    fsapp_pixels_scale_support_t scale_support;
    // Its place in the stacking order: its role, its parent's index (a child or popup), its band,
    // and whether it is raised when created.
    fsapp_stacking_role_t role;
    int parent;
    fsapp_stacking_band_t band;
    bool raised;
    // For the emulation surface: the streamed content's filter (nearest or sharp, else linear) and
    // format (RGB565, else BGRA).
    bool nearest;
    bool sharp;
    bool rgb565;
    // For the emulation surface: whether it is filled while empty.
    bool filled_while_empty;
    // Whether a delete line before the one being read deletes it (while reading the file).
    bool deleted;
};

struct scene_adornment {
    // The index of the surface it is attached to, or -1 for in front of everything.
    int surface;
    SDL_Rect rect;
    SDL_Color color;
    bool translucent;
    // Attached behind its surface, else in front of it.
    bool behind;
    // Its rectangle relative to its surface (fsapp_adornment_set_relative_rect).
    bool relative;
    // Committed as a copy of BGRA content (fsapp_adornment_commit_copy).
    bool copy;
    // Created by the group of the at line before it, else in the first UI frame.
    bool in_group;
    // Whether an adornment-delete line before the one being read deletes it (while reading the
    // file).
    bool deleted;
    // Its content: premultiplied RGBA (BGRA with copy), kept for as long as the adornment lives.
    std::vector<uint8_t> content;
    // The adornment once the stand-in UI thread has created it, NULL once deleted.
    fsapp_adornment_t *live;
};

// A change that the stand-in UI thread makes in a later UI frame, to the surface with an index.
struct scene_change {
    enum kind {
        MOVE,
        SHOW,
        HIDE,
        RAISE,
        TRANSLUCENT,
        DRAW,
        COMMIT,
        RESIZE,
        DESTROY,
        DRAWN,
        CLIP,
        FILLED_WHILE_EMPTY,
        OPACITY,
        SHADOW,
        ADORNMENT_CREATE,
        ADORNMENT_MOVE,
        ADORNMENT_COLOUR,
        ADORNMENT_TRANSLUCENT,
        ADORNMENT_DELETE,
        SLEEP,
        CHAIN_SET
    } kind;
    int surface;
    // CHAIN_SET: the chain's index, or -1 for none.
    int chain;
    // ADORNMENT_*: the adornment's index.
    int adornment;
    // SLEEP: how long, in milliseconds.
    int sleep_ms;
    // MOVE: the new position. ADORNMENT_MOVE: the new rectangle is in rect.
    int x;
    int y;
    // TRANSLUCENT, FILLED_WHILE_EMPTY, ADORNMENT_TRANSLUCENT: on or off.
    bool on;
    // DRAW: the rectangle (surface pixels) and its colour (straight RGBA). RESIZE: the new size
    // (w, h) and the colour to fill the new buffer with. ADORNMENT_COLOUR: the new colour.
    SDL_Rect rect;
    SDL_Color color;
    // COMMIT: the damaged rectangles (none: the whole surface).
    std::vector<SDL_Rect> damage;
    // DRAWN, CLIP: the rectangle, or none (on false).
    SDL_FRect area;
    // OPACITY: the opacity.
    float opacity;
    // SHADOW: the shadow, or none (on false).
    fsapp_surface_shadow_t shadow;
};

// The change instructions, and the kinds of change they make.
const struct {
    const char *instruction;
    enum scene_change::kind kind;
} g_change_instructions[] = {
    {"move", scene_change::MOVE},
    {"show", scene_change::SHOW},
    {"hide", scene_change::HIDE},
    {"raise", scene_change::RAISE},
    {"translucent", scene_change::TRANSLUCENT},
    {"draw", scene_change::DRAW},
    {"commit", scene_change::COMMIT},
    {"resize", scene_change::RESIZE},
    {"delete", scene_change::DESTROY},
    {"drawn", scene_change::DRAWN},
    {"clip", scene_change::CLIP},
    {"filled-while-empty", scene_change::FILLED_WHILE_EMPTY},
    {"opacity", scene_change::OPACITY},
    {"shadow", scene_change::SHADOW},
};

// The change instructions for an adornment.
const struct {
    const char *instruction;
    enum scene_change::kind kind;
} g_adornment_change_instructions[] = {
    {"adornment-move", scene_change::ADORNMENT_MOVE},
    {"adornment-colour", scene_change::ADORNMENT_COLOUR},
    {"adornment-translucent", scene_change::ADORNMENT_TRANSLUCENT},
    {"adornment-delete", scene_change::ADORNMENT_DELETE},
};

// A binding of a chain-bind line: its name, and the rest (binding.name is set when the chain is
// built).
struct scene_binding {
    std::string name;
    fsapp_chain_binding_t binding;
};

// A pass of a chain description (chain-pass), with its sources read from its files, and the
// bindings of the chain-bind lines after it.
struct scene_chain_pass {
    std::string vertex_source;
    std::string fragment_source;
    int version;
    fsapp_chain_filter_t filter;
    fsapp_chain_scale_t scale_x;
    fsapp_chain_scale_t scale_y;
    fsapp_chain_wrap_t wrap;
    int frame_count_mod;
    fsapp_chain_format_t format;
    bool mipmap;
    std::vector<scene_binding> bindings;
};

// A lookup texture of a chain description (chain-texture), with its pixels decoded from its file
// (straight RGBA8, rows from the top).
struct scene_lookup_texture {
    int width;
    int height;
    std::vector<Uint8> pixels;
    fsapp_chain_filter_t filter;
    fsapp_chain_wrap_t wrap;
    bool mipmap;
};

// A chain description (chain-begin), set by chain-set lines.
struct scene_chain {
    std::vector<scene_chain_pass> passes;
    // The parameters' values (chain-parameter), by index.
    std::vector<float> parameters;
    // The lookup textures (chain-texture), by index.
    std::vector<scene_lookup_texture> lookup_textures;
};

// The changes of an at line: made in the stand-in UI thread's first UI frame after the swap.
struct scene_group {
    int swap;
    std::vector<scene_change> changes;
};

// A stream instruction of an at line: carried out in the first frame after the swap, on the drawing
// side by the stand-in pacer's wait (FRAME) or by the scene's drawing hook before drawing below
// (PICTURE, DROP), or on the host window side by the scene's frame hook, which clears and sets the
// stand-in pacer (PAUSE, RESUME).
struct scene_stream {
    enum kind { FRAME, PICTURE, DROP, PAUSE, RESUME } kind;
    int swap;
    // FRAME: the upload region's size, the crop in it (the source rectangle) and the picture
    // rectangle (the emulation surface's coordinates), the colours (alternating rows in the crop,
    // or its halves), the number of slices, how many of them are uploaded before it is left
    // uncommitted (-1: all, and committed), and the rows per line it is committed with. PICTURE:
    // the picture rectangle.
    int width;
    int height;
    SDL_Rect crop;
    SDL_Rect picture;
    SDL_Color outside;
    SDL_Color top;
    SDL_Color bottom;
    bool alternate;
    int slices;
    int stop;
    int rows_per_line;
};

} // namespace

struct fsapp_testscene {
    std::string path;
    int width = 640;
    int height = 480;
    SDL_Color background = {0, 0, 0, 255};
    SDL_Color fill = {0, 0, 0, 255};
    std::vector<scene_surface> surfaces;
    bool has_emulation = false;
    std::vector<scene_adornment> adornments;
    std::vector<int> grabs;
    // How long the scene keeps running after its last grab (idle), or 0 to quit at once.
    int idle_ms = 0;
    std::vector<scene_group> groups;
    // The chain descriptions, in the order of the file (the last is the one chain lines add to),
    // and the chain-set lines before the first at line, made in the first UI frame.
    std::vector<scene_chain> chains;
    std::vector<scene_change> first_changes;
    // The stream instructions, in the order of the file.
    std::vector<scene_stream> stream;
    // Whether the first UI frame has made the scene, and the surfaces it made, NULL once deleted
    // (the stand-in UI thread's).
    bool created = false;
    std::vector<fsapp_surface_t *> live_surfaces;
    // The next group of changes to make (an index into groups).
    size_t next_group = 0;
    // The emulation surface once the stand-in UI thread has made it (for the stand-in pacer).
    void *emulation_surface = nullptr;
    // The next stream instruction for the host window side, the stand-in pacer's wait and the
    // drawing hook to look at, whether the stand-in pacer is set and is to be (not paused), and
    // whether the drawing side has set the content's filter.
    size_t next_host_stream = 0;
    size_t next_drawing_stream = 0;
    size_t next_drawing_hook_stream = 0;
    bool pacer_set = false;
    bool paused = false;
    bool filter_set = false;
    // The pause instruction (an index into stream) that the stand-in pacer's wait has woken the
    // main loop for, so it wakes it once per pause (drawing side).
    size_t pause_woken = SIZE_MAX;
};

// -------------------------------------------------------------------------------------------------
// Reading the scene.

namespace
{

// Reads one line's instructions; sets error (what is wrong) and returns false if it is not valid.
class line_parser
{
  public:
    line_parser(fsapp_testscene_t *scene, const std::vector<std::string> &words)
        : scene(scene), words(words)
    {
    }

    bool parse(std::string &error);

  private:
    bool parse_window(std::string &error);
    bool parse_background(std::string &error);
    bool parse_fill(std::string &error);
    bool parse_surface(bool emulation, std::string &error);
    bool parse_adornment(std::string &error);
    bool parse_grab(std::string &error);
    bool parse_at(std::string &error);
    bool parse_idle(std::string &error);
    bool parse_change(enum scene_change::kind kind, std::string &error);
    bool parse_adornment_change(enum scene_change::kind kind, std::string &error);
    bool parse_sleep(std::string &error);
    bool add_change(const scene_change &change, std::string &error);
    bool parse_stream(enum scene_stream::kind kind, std::string &error);
    bool parse_chain_begin(std::string &error);
    bool parse_chain_pass(std::string &error);
    bool parse_chain_bind(std::string &error);
    bool parse_chain_parameter(std::string &error);
    bool parse_chain_texture(std::string &error);
    bool parse_chain_set(std::string &error);
    std::string get_file_path(size_t index);
    bool read_shader(size_t index, std::string *source, std::string &error);
    bool read_image(size_t index, scene_lookup_texture *texture, std::string &error);
    bool chain_scale(size_t index, fsapp_chain_scale_t *scale, std::string &error);
    bool chain_filter(size_t index, fsapp_chain_filter_t *filter, std::string &error);
    bool chain_wrap(size_t index, fsapp_chain_wrap_t *wrap, std::string &error);

    bool surface_index(size_t index, int *value, std::string &error);
    bool integer(size_t index, int *value, std::string &error);
    bool real(size_t index, float *value, std::string &error);
    bool size(size_t index, int *value, std::string &error);
    bool chain_index(size_t index, int *value, std::string &error);
    bool color(size_t index, int count, SDL_Color *color, std::string &error);
    bool rect(size_t index, SDL_Rect *rect, std::string &error);
    bool area(size_t index, SDL_FRect *area, std::string &error);
    bool shadow_edges(size_t index, int *edges, std::string &error);
    bool count(size_t minimum, size_t maximum, std::string &error);

    fsapp_testscene_t *scene;
    const std::vector<std::string> &words;
};

bool line_parser::integer(size_t index, int *value, std::string &error)
{
    const char *text = words[index].c_str();
    char *end = NULL;
    long result = SDL_strtol(text, &end, 10);
    if (end == text || *end != '\0' || result < INT32_MIN || result > INT32_MAX) {
        error = "not a number: " + words[index];
        return false;
    }
    *value = (int)result;
    return true;
}

bool line_parser::real(size_t index, float *value, std::string &error)
{
    const char *text = words[index].c_str();
    char *end = NULL;
    double result = SDL_strtod(text, &end);
    if (end == text || *end != '\0') {
        error = "not a number: " + words[index];
        return false;
    }
    *value = (float)result;
    return true;
}

bool line_parser::size(size_t index, int *value, std::string &error)
{
    if (!integer(index, value, error)) {
        return false;
    }
    if (*value <= 0) {
        error = "not a size (above 0): " + words[index];
        return false;
    }
    return true;
}

// An index of a chain-bind line: 0 or more.
bool line_parser::chain_index(size_t index, int *value, std::string &error)
{
    if (!integer(index, value, error)) {
        return false;
    }
    if (*value < 0) {
        error = "not an index (0 or more): " + words[index];
        return false;
    }
    return true;
}

bool line_parser::color(size_t index, int count, SDL_Color *color, std::string &error)
{
    Uint8 *components[] = {&color->r, &color->g, &color->b, &color->a};
    for (int i = 0; i < count; i++) {
        int value;
        if (!integer(index + i, &value, error)) {
            return false;
        }
        if (value < 0 || value > 255) {
            error = "not a colour component (0 to 255): " + words[index + i];
            return false;
        }
        *components[i] = (Uint8)value;
    }
    return true;
}

bool line_parser::rect(size_t index, SDL_Rect *rect, std::string &error)
{
    return integer(index, &rect->x, error) && integer(index + 1, &rect->y, error) &&
           size(index + 2, &rect->w, error) && size(index + 3, &rect->h, error);
}

// The edges named at index (top,left), or all four when the line ends before it.
bool line_parser::shadow_edges(size_t index, int *edges, std::string &error)
{
    if (index >= words.size()) {
        *edges = FSAPP_SURFACE_SHADOW_ALL_EDGES;
        return true;
    }
    static const struct {
        const char *name;
        int edge;
    } names[] = {
        {"top", FSAPP_SURFACE_SHADOW_TOP},
        {"right", FSAPP_SURFACE_SHADOW_RIGHT},
        {"bottom", FSAPP_SURFACE_SHADOW_BOTTOM},
        {"left", FSAPP_SURFACE_SHADOW_LEFT},
    };
    *edges = 0;
    const std::string &text = words[index];
    size_t start = 0;
    while (true) {
        size_t end = text.find(',', start);
        std::string name = text.substr(start, end == std::string::npos ? end : end - start);
        int edge = 0;
        for (const auto &entry : names) {
            if (name == entry.name) {
                edge = entry.edge;
            }
        }
        if (edge == 0 || (*edges & edge) != 0) {
            error = "not edges (top, right, bottom and left, with commas): " + text;
            return false;
        }
        *edges |= edge;
        if (end == std::string::npos) {
            return true;
        }
        start = end + 1;
    }
}

bool line_parser::area(size_t index, SDL_FRect *area, std::string &error)
{
    float *values[] = {&area->x, &area->y, &area->w, &area->h};
    for (size_t i = 0; i < SDL_arraysize(values); i++) {
        const char *text = words[index + i].c_str();
        char *end = NULL;
        double value = SDL_strtod(text, &end);
        if (end == text || *end != '\0' || (i >= 2 && value < 0)) {
            error = "not a number: " + words[index + i];
            return false;
        }
        *values[i] = (float)value;
    }
    return true;
}

bool line_parser::surface_index(size_t index, int *value, std::string &error)
{
    if (!integer(index, value, error)) {
        return false;
    }
    if (*value < 0 || *value >= (int)scene->surfaces.size()) {
        error = "no surface " + words[index] + " earlier in the file";
        return false;
    }
    return true;
}

bool line_parser::count(size_t minimum, size_t maximum, std::string &error)
{
    if (words.size() < minimum || words.size() > maximum) {
        error = "wrong number of arguments";
        return false;
    }
    return true;
}

bool line_parser::parse_window(std::string &error)
{
    return count(3, 3, error) && size(1, &scene->width, error) && size(2, &scene->height, error);
}

bool line_parser::parse_background(std::string &error)
{
    SDL_Color color = {0, 0, 0, 255};
    if (!count(4, 5, error) || !this->color(1, (int)words.size() - 1, &color, error)) {
        return false;
    }
    scene->background = color;
    return true;
}

bool line_parser::parse_fill(std::string &error)
{
    SDL_Color color = {0, 0, 0, 255};
    if (!count(4, 4, error) || !this->color(1, 3, &color, error)) {
        return false;
    }
    scene->fill = color;
    return true;
}

bool line_parser::parse_surface(bool emulation, std::string &error)
{
    scene_surface surface = {};
    surface.emulation = emulation;
    surface.role = FSAPP_STACKING_ROLE_TOP_LEVEL;
    surface.parent = -1;
    surface.band = FSAPP_STACKING_BAND_NORMAL;
    size_t index = 1;
    if (words.size() < index + 4 || !rect(index, &surface.rect, error)) {
        error = error.empty() ? "wrong number of arguments" : error;
        return false;
    }
    index += 4;
    if (!emulation) {
        if (words.size() < index + 4 || !color(index, 4, &surface.color, error)) {
            error = error.empty() ? "wrong number of arguments" : error;
            return false;
        }
        index += 4;
    } else if (scene->has_emulation) {
        error = "a second emulation surface";
        return false;
    }
    while (index < words.size()) {
        if (!emulation && words[index] == "translucent") {
            surface.translucent = true;
            index += 1;
        } else if (!emulation && words[index] == "scale" && index + 1 < words.size()) {
            const std::string &support = words[index + 1];
            if (support != "one" && support != "any") {
                error = "not a scale support: " + support;
                return false;
            }
            surface.scale_support =
                support == "any" ? FSAPP_PIXELS_SCALE_ANY : FSAPP_PIXELS_SCALE_ONE;
            index += 2;
        } else if (emulation && (words[index] == "nearest" || words[index] == "linear" ||
                                 words[index] == "sharp")) {
            surface.nearest = words[index] == "nearest";
            surface.sharp = words[index] == "sharp";
            index += 1;
        } else if (emulation && words[index] == "rgb565") {
            surface.rgb565 = true;
            index += 1;
        } else if (emulation && words[index] == "filled-while-empty") {
            surface.filled_while_empty = true;
            index += 1;
        } else if (words[index] == "band" && index + 1 < words.size()) {
            const std::string &band = words[index + 1];
            if (band == "background") {
                surface.band = FSAPP_STACKING_BAND_BACKGROUND;
            } else if (band == "normal") {
                surface.band = FSAPP_STACKING_BAND_NORMAL;
            } else if (band == "panel") {
                surface.band = FSAPP_STACKING_BAND_PANEL;
            } else {
                error = "not a band: " + band;
                return false;
            }
            index += 2;
        } else if ((words[index] == "child" || words[index] == "popup") &&
                   index + 1 < words.size()) {
            surface.role =
                words[index] == "child" ? FSAPP_STACKING_ROLE_CHILD : FSAPP_STACKING_ROLE_POPUP;
            if (!surface_index(index + 1, &surface.parent, error)) {
                return false;
            }
            index += 2;
        } else if (words[index] == "overlay") {
            surface.role = FSAPP_STACKING_ROLE_OVERLAY;
            index += 1;
        } else if (words[index] == "raise") {
            surface.raised = true;
            index += 1;
        } else {
            error = "unknown option: " + words[index];
            return false;
        }
    }
    scene->surfaces.push_back(surface);
    scene->has_emulation = scene->has_emulation || emulation;
    return true;
}

bool line_parser::parse_adornment(std::string &error)
{
    scene_adornment adornment = {};
    if (!count(10, 14, error)) {
        return false;
    }
    if (words[1] == "all") {
        adornment.surface = -1;
    } else {
        if (!surface_index(1, &adornment.surface, error)) {
            return false;
        }
    }
    if (!rect(2, &adornment.rect, error) || !color(6, 4, &adornment.color, error)) {
        return false;
    }
    for (size_t i = 10; i < words.size(); i++) {
        if (words[i] == "translucent") {
            adornment.translucent = true;
        } else if (words[i] == "behind" && adornment.surface >= 0) {
            adornment.behind = true;
        } else if (words[i] == "relative" && adornment.surface >= 0) {
            adornment.relative = true;
        } else if (words[i] == "copy") {
            adornment.copy = true;
        } else {
            error = "unknown option: " + words[i];
            return false;
        }
    }
    if (!scene->groups.empty()) {
        adornment.in_group = true;
        scene_change change = {};
        change.kind = scene_change::ADORNMENT_CREATE;
        change.adornment = (int)scene->adornments.size();
        scene->groups.back().changes.push_back(change);
    }
    scene->adornments.push_back(adornment);
    return true;
}

bool line_parser::parse_grab(std::string &error)
{
    if (words.size() < 2) {
        error = "no swap to grab";
        return false;
    }
    for (size_t i = 1; i < words.size(); i++) {
        int swap;
        if (!size(i, &swap, error)) {
            return false;
        }
        if (!scene->grabs.empty() && swap <= scene->grabs.back()) {
            error = "swaps not in increasing order: " + words[i];
            return false;
        }
        if (scene->grabs.size() >= MAX_GRABS) {
            error = "more than " + std::to_string(MAX_GRABS) + " swaps to grab";
            return false;
        }
        scene->grabs.push_back(swap);
    }
    return true;
}

bool line_parser::parse_at(std::string &error)
{
    scene_group group = {};
    if (!count(2, 2, error) || !integer(1, &group.swap, error)) {
        return false;
    }
    if (group.swap < 0) {
        error = "not a swap (0 or above): " + words[1];
        return false;
    }
    if (!scene->groups.empty() && group.swap <= scene->groups.back().swap) {
        error = "swap not after the last at line's: " + words[1];
        return false;
    }
    scene->groups.push_back(group);
    return true;
}

bool line_parser::parse_idle(std::string &error)
{
    return count(2, 2, error) && size(1, &scene->idle_ms, error);
}

bool line_parser::parse_change(enum scene_change::kind kind, std::string &error)
{
    scene_change change = {};
    change.kind = kind;
    switch (kind) {
    case scene_change::MOVE:
        if (!count(4, 4, error) || !integer(2, &change.x, error) || !integer(3, &change.y, error)) {
            return false;
        }
        break;
    case scene_change::TRANSLUCENT:
    case scene_change::FILLED_WHILE_EMPTY:
        if (!count(3, 3, error)) {
            return false;
        }
        if (words[2] != "on" && words[2] != "off") {
            error = "not on or off: " + words[2];
            return false;
        }
        change.on = words[2] == "on";
        break;
    case scene_change::DRAW:
        if (!count(10, 10, error) || !rect(2, &change.rect, error) ||
            !color(6, 4, &change.color, error)) {
            return false;
        }
        break;
    case scene_change::COMMIT:
        if (words.size() < 2 || (words.size() - 2) % 4 != 0) {
            error = "wrong number of arguments";
            return false;
        }
        // Any rectangle, also empty or outside the surface (fsapp clips them).
        for (size_t i = 2; i < words.size(); i += 4) {
            SDL_Rect damage;
            if (!integer(i, &damage.x, error) || !integer(i + 1, &damage.y, error) ||
                !integer(i + 2, &damage.w, error) || !integer(i + 3, &damage.h, error)) {
                return false;
            }
            change.damage.push_back(damage);
        }
        break;
    case scene_change::RESIZE:
        if (!count(8, 8, error) || !size(2, &change.rect.w, error) ||
            !size(3, &change.rect.h, error) || !color(4, 4, &change.color, error)) {
            return false;
        }
        break;
    case scene_change::DRAWN:
    case scene_change::CLIP:
        if (words.size() == 3 && words[2] == "none") {
            change.on = false;
        } else if (count(6, 6, error) && area(2, &change.area, error)) {
            change.on = true;
        } else {
            return false;
        }
        break;
    case scene_change::OPACITY: {
        if (!count(3, 3, error)) {
            return false;
        }
        const char *text = words[2].c_str();
        char *end = NULL;
        double value = SDL_strtod(text, &end);
        if (end == text || *end != '\0' || value < 0.0 || value > 1.0) {
            error = "not an opacity (0 to 1): " + words[2];
            return false;
        }
        change.opacity = (float)value;
        break;
    }
    case scene_change::SHADOW: {
        if (words.size() == 3 && words[2] == "none") {
            change.on = false;
            break;
        }
        if (!count(10, 11, error) || !color(6, 4, &change.shadow.colour, error) ||
            !shadow_edges(10, &change.shadow.edges, error)) {
            return false;
        }
        float *values[] = {&change.shadow.offset_x, &change.shadow.offset_y, &change.shadow.blur,
                           &change.shadow.corner_radius};
        for (size_t i = 0; i < SDL_arraysize(values); i++) {
            const char *text = words[2 + i].c_str();
            char *end = NULL;
            double value = SDL_strtod(text, &end);
            if (end == text || *end != '\0') {
                error = "not a number: " + words[2 + i];
                return false;
            }
            // The blur and the corner radius.
            if (i >= 2 && value < 0.0) {
                error = "not a length (0 or above): " + words[2 + i];
                return false;
            }
            *values[i] = (float)value;
        }
        change.on = true;
        break;
    }
    case scene_change::SHOW:
    case scene_change::HIDE:
    case scene_change::RAISE:
    case scene_change::DESTROY:
        if (!count(2, 2, error)) {
            return false;
        }
        break;
    default:
        // Not a change to a surface (parse_adornment_change, parse_sleep).
        SDL_assert(false);
        return false;
    }
    if (!surface_index(1, &change.surface, error)) {
        return false;
    }
    if ((change.kind == scene_change::DRAW || change.kind == scene_change::COMMIT) &&
        scene->surfaces[change.surface].emulation) {
        error = "the emulation surface has no buffer";
        return false;
    }
    if (change.kind == scene_change::FILLED_WHILE_EMPTY &&
        !scene->surfaces[change.surface].emulation) {
        error = "not the emulation surface";
        return false;
    }
    scene_surface &item = scene->surfaces[change.surface];
    if (item.deleted) {
        error = "surface " + words[1] + " is deleted earlier in the file";
        return false;
    }
    if (change.kind == scene_change::DESTROY) {
        item.deleted = true;
    }
    return add_change(change, error);
}

bool line_parser::add_change(const scene_change &change, std::string &error)
{
    if (scene->groups.empty()) {
        error = "a change before the first at line";
        return false;
    }
    scene->groups.back().changes.push_back(change);
    return true;
}

bool line_parser::parse_adornment_change(enum scene_change::kind kind, std::string &error)
{
    scene_change change = {};
    change.kind = kind;
    switch (kind) {
    case scene_change::ADORNMENT_MOVE:
        if (!count(6, 6, error) || !rect(2, &change.rect, error)) {
            return false;
        }
        break;
    case scene_change::ADORNMENT_COLOUR:
        if (!count(6, 6, error) || !color(2, 4, &change.color, error)) {
            return false;
        }
        break;
    case scene_change::ADORNMENT_TRANSLUCENT:
        if (!count(3, 3, error)) {
            return false;
        }
        if (words[2] != "on" && words[2] != "off") {
            error = "not on or off: " + words[2];
            return false;
        }
        change.on = words[2] == "on";
        break;
    default:
        if (!count(2, 2, error)) {
            return false;
        }
        break;
    }
    if (!integer(1, &change.adornment, error)) {
        return false;
    }
    if (change.adornment < 0 || change.adornment >= (int)scene->adornments.size()) {
        error = "no adornment " + words[1] + " earlier in the file";
        return false;
    }
    scene_adornment &item = scene->adornments[change.adornment];
    if (item.deleted) {
        error = "adornment " + words[1] + " is deleted earlier in the file";
        return false;
    }
    if (kind == scene_change::ADORNMENT_DELETE) {
        item.deleted = true;
    }
    return add_change(change, error);
}

bool line_parser::parse_sleep(std::string &error)
{
    scene_change change = {};
    change.kind = scene_change::SLEEP;
    return count(2, 2, error) && size(1, &change.sleep_ms, error) && add_change(change, error);
}

bool line_parser::parse_stream(enum scene_stream::kind kind, std::string &error)
{
    scene_stream stream = {};
    stream.kind = kind;
    stream.slices = DEFAULT_SLICES;
    stream.stop = -1;
    stream.rows_per_line = 1;
    if (kind == scene_stream::FRAME) {
        // frame <w> <h> crop <x> <y> <w> <h> picture <x> <y> <w> <h> <outside r g b>
        // <top r g b> <bottom r g b> [slices <n>] [stop <k>] [pattern halves|alternate]
        // [rows <r>]
        if (words.size() < 22 || words[3] != "crop" || words[8] != "picture") {
            error = "wrong number of arguments";
            return false;
        }
        if (!size(1, &stream.width, error) || !size(2, &stream.height, error) ||
            !rect(4, &stream.crop, error) || !rect(9, &stream.picture, error)) {
            return false;
        }
        stream.outside.a = stream.top.a = stream.bottom.a = 255;
        if (!color(13, 3, &stream.outside, error) || !color(16, 3, &stream.top, error) ||
            !color(19, 3, &stream.bottom, error)) {
            return false;
        }
        const SDL_Rect &crop = stream.crop;
        if (crop.x < 0 || crop.y < 0 || crop.x + crop.w > stream.width ||
            crop.y + crop.h > stream.height) {
            error = "the crop is not inside the frame";
            return false;
        }
        for (size_t index = 22; index < words.size(); index += 2) {
            if (index + 1 >= words.size()) {
                error = "unknown option: " + words[index];
                return false;
            }
            if (words[index] == "slices") {
                if (!size(index + 1, &stream.slices, error)) {
                    return false;
                }
            } else if (words[index] == "stop") {
                if (!integer(index + 1, &stream.stop, error)) {
                    return false;
                }
                if (stream.stop < 0) {
                    error = "not a number of slices (0 or above): " + words[index + 1];
                    return false;
                }
            } else if (words[index] == "pattern") {
                if (words[index + 1] != "halves" && words[index + 1] != "alternate") {
                    error = "not a pattern (halves or alternate): " + words[index + 1];
                    return false;
                }
                stream.alternate = words[index + 1] == "alternate";
            } else if (words[index] == "rows") {
                if (!size(index + 1, &stream.rows_per_line, error)) {
                    return false;
                }
            } else {
                error = "unknown option: " + words[index];
                return false;
            }
        }
        if (stream.slices > stream.height) {
            error = "more slices than rows";
            return false;
        }
    } else if (kind == scene_stream::PICTURE) {
        // picture <x> <y> <w> <h>
        if (!count(5, 5, error) || !rect(1, &stream.picture, error)) {
            return false;
        }
    } else if (!count(1, 1, error)) {
        return false;
    }
    if (!scene->has_emulation) {
        error = "no emulation surface earlier in the file";
        return false;
    }
    if (scene->groups.empty()) {
        error = "a change before the first at line";
        return false;
    }
    stream.swap = scene->groups.back().swap;
    scene->stream.push_back(stream);
    return true;
}

bool line_parser::parse_chain_begin(std::string &error)
{
    if (!count(1, 1, error)) {
        return false;
    }
    scene->chains.emplace_back();
    return true;
}

// The path of the file the word names, relative to the scene file.
std::string line_parser::get_file_path(size_t index)
{
    char *dir = FS_GetParentPath(scene->path.c_str());
    char *path = FS_JoinPath(dir ? dir : "", words[index].c_str());
    SDL_free(dir);
    std::string result = path ? path : words[index];
    SDL_free(path);
    return result;
}

// Reads the shader file the word names, relative to the scene file.
bool line_parser::read_shader(size_t index, std::string *source, std::string &error)
{
    size_t length = 0;
    char *data = (char *)SDL_LoadFile(get_file_path(index).c_str(), &length);
    if (data == NULL) {
        error = "cannot read " + words[index] + ": " + SDL_GetError();
        return false;
    }
    source->assign(data, length);
    SDL_free(data);
    return true;
}

// Decodes the image file the word names, relative to the scene file, into the texture's straight
// RGBA8 pixels.
bool line_parser::read_image(size_t index, scene_lookup_texture *texture, std::string &error)
{
    fsapp_image_t *image = fsapp_image_load(get_file_path(index).c_str());
    bool decoded = image != NULL;
    if (decoded) {
        texture->width = image->surface->w;
        texture->height = image->surface->h;
        texture->pixels.resize((size_t)texture->width * texture->height * 4);
        decoded = fsapp_image_copy_rgba_pixels(image, texture->pixels.data());
        fsapp_image_unref(image);
    }
    if (!decoded) {
        error = "cannot decode " + words[index] + ": " + SDL_GetError();
    }
    return decoded;
}

// A scale rule of a chain-pass line: the type and the factor (the size for absolute).
bool line_parser::chain_scale(size_t index, fsapp_chain_scale_t *scale, std::string &error)
{
    static const struct {
        const char *word;
        fsapp_chain_scale_type_t type;
    } types[] = {
        {"source", FSAPP_CHAIN_SCALE_SOURCE},
        {"viewport", FSAPP_CHAIN_SCALE_VIEWPORT},
        {"original", FSAPP_CHAIN_SCALE_ORIGINAL},
        {"absolute", FSAPP_CHAIN_SCALE_ABSOLUTE},
    };
    *scale = {};
    bool found = false;
    for (const auto &type : types) {
        if (words[index] == type.word) {
            scale->type = type.type;
            found = true;
        }
    }
    if (!found) {
        error = "unknown scale type: " + words[index];
        return false;
    }
    if (scale->type == FSAPP_CHAIN_SCALE_ABSOLUTE) {
        return size(index + 1, &scale->size, error);
    }
    return real(index + 1, &scale->factor, error);
}

bool line_parser::parse_chain_pass(std::string &error)
{
    // chain-pass <vertex file> <fragment file> [<option> <value>...]
    if (scene->chains.empty()) {
        error = "no chain-begin earlier in the file";
        return false;
    }
    if (words.size() < 3) {
        error = "wrong number of arguments";
        return false;
    }
    static const struct {
        const char *word;
        fsapp_chain_format_t format;
    } formats[] = {
        {"rgba8", FSAPP_CHAIN_FORMAT_RGBA8},
        {"float", FSAPP_CHAIN_FORMAT_FLOAT},
        {"srgb", FSAPP_CHAIN_FORMAT_SRGB},
    };
    scene_chain_pass pass = {};
    pass.filter = FSAPP_CHAIN_FILTER_LINEAR;
    pass.wrap = FSAPP_CHAIN_WRAP_BORDER;
    pass.format = FSAPP_CHAIN_FORMAT_RGBA8;
    pass.scale_x = {FSAPP_CHAIN_SCALE_VIEWPORT, 1.0f, 0};
    pass.scale_y = {FSAPP_CHAIN_SCALE_VIEWPORT, 1.0f, 0};
    if (!read_shader(1, &pass.vertex_source, error) ||
        !read_shader(2, &pass.fragment_source, error)) {
        return false;
    }
    size_t index = 3;
    while (index < words.size()) {
        const std::string &option = words[index];
        // The number of values the option takes.
        size_t values = option == "scale-x" || option == "scale-y" ? 2 : option == "mipmap" ? 0 : 1;
        if (index + values >= words.size()) {
            error = "no value for " + option;
            return false;
        }
        if (option == "version") {
            if (!size(index + 1, &pass.version, error)) {
                return false;
            }
        } else if (option == "filter") {
            if (!chain_filter(index + 1, &pass.filter, error)) {
                return false;
            }
        } else if (option == "scale-x") {
            if (!chain_scale(index + 1, &pass.scale_x, error)) {
                return false;
            }
        } else if (option == "scale-y") {
            if (!chain_scale(index + 1, &pass.scale_y, error)) {
                return false;
            }
        } else if (option == "modulus") {
            if (!size(index + 1, &pass.frame_count_mod, error)) {
                return false;
            }
        } else if (option == "format") {
            bool found = false;
            for (const auto &format : formats) {
                if (words[index + 1] == format.word) {
                    pass.format = format.format;
                    found = true;
                }
            }
            if (!found) {
                error = "unknown format: " + words[index + 1];
                return false;
            }
        } else if (option == "mipmap") {
            pass.mipmap = true;
        } else if (option == "wrap") {
            if (!chain_wrap(index + 1, &pass.wrap, error)) {
                return false;
            }
        } else {
            error = "unknown option: " + option;
            return false;
        }
        index += 1 + values;
    }
    scene->chains.back().passes.push_back(std::move(pass));
    return true;
}

bool line_parser::parse_chain_bind(std::string &error)
{
    // chain-bind <name> <kind> <meaning> [<texture> [<index>]]
    static const struct {
        const char *word;
        fsapp_chain_kind_t kind;
    } kinds[] = {
        {"sampler", FSAPP_CHAIN_KIND_SAMPLER},     {"vec2", FSAPP_CHAIN_KIND_VEC2},
        {"attribute", FSAPP_CHAIN_KIND_ATTRIBUTE}, {"mat4", FSAPP_CHAIN_KIND_MAT4},
        {"float", FSAPP_CHAIN_KIND_FLOAT},         {"int", FSAPP_CHAIN_KIND_INT},
    };
    // The meanings, and whether each is about a texture.
    static const struct {
        const char *word;
        fsapp_chain_meaning_t meaning;
        bool texture;
    } meanings[] = {
        {"texture", FSAPP_CHAIN_MEANING_TEXTURE, true},
        {"texture-size", FSAPP_CHAIN_MEANING_TEXTURE_SIZE, true},
        {"input-size", FSAPP_CHAIN_MEANING_INPUT_SIZE, true},
        {"tex-coord", FSAPP_CHAIN_MEANING_TEX_COORD, true},
        {"output-size", FSAPP_CHAIN_MEANING_OUTPUT_SIZE, false},
        {"mvp", FSAPP_CHAIN_MEANING_MVP, false},
        {"vertex-coord", FSAPP_CHAIN_MEANING_VERTEX_COORD, false},
        {"colour", FSAPP_CHAIN_MEANING_COLOUR, false},
        {"frame-count", FSAPP_CHAIN_MEANING_FRAME_COUNT, false},
        {"frame-direction", FSAPP_CHAIN_MEANING_FRAME_DIRECTION, false},
        {"parameter", FSAPP_CHAIN_MEANING_PARAMETER, false},
    };
    // The textures, and whether each takes an index.
    static const struct {
        const char *word;
        fsapp_chain_texture_t texture;
        bool indexed;
    } textures[] = {
        {"source", FSAPP_CHAIN_TEXTURE_SOURCE, false},
        {"original", FSAPP_CHAIN_TEXTURE_ORIGINAL, false},
        {"pass", FSAPP_CHAIN_TEXTURE_PASS, true},
        {"prev", FSAPP_CHAIN_TEXTURE_EARLIER_FRAME, true},
        {"lookup", FSAPP_CHAIN_TEXTURE_LOOKUP, true},
    };
    if (scene->chains.empty() || scene->chains.back().passes.empty()) {
        error = "no chain-pass earlier in the file";
        return false;
    }
    if (!count(4, 6, error)) {
        return false;
    }
    scene_binding binding = {};
    binding.name = words[1];
    bool found = false;
    for (const auto &kind : kinds) {
        if (words[2] == kind.word) {
            binding.binding.kind = kind.kind;
            found = true;
        }
    }
    if (!found) {
        error = "unknown kind: " + words[2];
        return false;
    }
    found = false;
    bool about_texture = false;
    for (const auto &meaning : meanings) {
        if (words[3] == meaning.word) {
            binding.binding.meaning = meaning.meaning;
            about_texture = meaning.texture;
            found = true;
        }
    }
    if (!found) {
        error = "unknown meaning: " + words[3];
        return false;
    }
    size_t next = 4;
    if (about_texture) {
        found = false;
        bool indexed = false;
        for (const auto &texture : textures) {
            if (words.size() > 4 && words[4] == texture.word) {
                binding.binding.texture = texture.texture;
                indexed = texture.indexed;
                found = true;
            }
        }
        if (!found) {
            error = words.size() > 4 ? "unknown texture: " + words[4] : "no texture";
            return false;
        }
        next = 5;
        if (indexed) {
            if (words.size() < 6 || !chain_index(5, &binding.binding.index, error)) {
                error = error.empty() ? "no index" : error;
                return false;
            }
            next = 6;
        }
    } else if (binding.binding.meaning == FSAPP_CHAIN_MEANING_PARAMETER) {
        if (words.size() < 5 || !chain_index(4, &binding.binding.index, error)) {
            error = error.empty() ? "no index" : error;
            return false;
        }
        next = 5;
    }
    if (words.size() != next) {
        error = "wrong number of arguments";
        return false;
    }
    scene->chains.back().passes.back().bindings.push_back(binding);
    return true;
}

bool line_parser::parse_chain_parameter(std::string &error)
{
    // chain-parameter <value>
    if (scene->chains.empty()) {
        error = "no chain-begin earlier in the file";
        return false;
    }
    float value;
    if (!count(2, 2, error) || !real(1, &value, error)) {
        return false;
    }
    scene->chains.back().parameters.push_back(value);
    return true;
}

// A filter of a chain-pass or chain-texture line.
bool line_parser::chain_filter(size_t index, fsapp_chain_filter_t *filter, std::string &error)
{
    if (words[index] == "linear") {
        *filter = FSAPP_CHAIN_FILTER_LINEAR;
    } else if (words[index] == "nearest") {
        *filter = FSAPP_CHAIN_FILTER_NEAREST;
    } else {
        error = "not linear or nearest: " + words[index];
        return false;
    }
    return true;
}

// A wrap mode of a chain-pass or chain-texture line.
bool line_parser::chain_wrap(size_t index, fsapp_chain_wrap_t *wrap, std::string &error)
{
    static const struct {
        const char *word;
        fsapp_chain_wrap_t wrap;
    } wraps[] = {
        {"border", FSAPP_CHAIN_WRAP_BORDER},
        {"edge", FSAPP_CHAIN_WRAP_EDGE},
        {"repeat", FSAPP_CHAIN_WRAP_REPEAT},
        {"mirrored-repeat", FSAPP_CHAIN_WRAP_MIRRORED_REPEAT},
    };
    for (const auto &item : wraps) {
        if (words[index] == item.word) {
            *wrap = item.wrap;
            return true;
        }
    }
    error = "unknown wrap mode: " + words[index];
    return false;
}

bool line_parser::parse_chain_texture(std::string &error)
{
    // chain-texture <image file> [filter linear|nearest] [wrap <mode>] [mipmap]
    if (scene->chains.empty()) {
        error = "no chain-begin earlier in the file";
        return false;
    }
    if (words.size() < 2) {
        error = "wrong number of arguments";
        return false;
    }
    scene_lookup_texture texture = {};
    texture.filter = FSAPP_CHAIN_FILTER_LINEAR;
    texture.wrap = FSAPP_CHAIN_WRAP_BORDER;
    if (!read_image(1, &texture, error)) {
        return false;
    }
    size_t index = 2;
    while (index < words.size()) {
        const std::string &option = words[index];
        if (option == "mipmap") {
            texture.mipmap = true;
            index += 1;
            continue;
        }
        if (index + 1 >= words.size()) {
            error = "no value for " + option;
            return false;
        }
        if (option == "filter") {
            if (!chain_filter(index + 1, &texture.filter, error)) {
                return false;
            }
        } else if (option == "wrap") {
            if (!chain_wrap(index + 1, &texture.wrap, error)) {
                return false;
            }
        } else {
            error = "unknown option: " + option;
            return false;
        }
        index += 2;
    }
    scene->chains.back().lookup_textures.push_back(std::move(texture));
    return true;
}

bool line_parser::parse_chain_set(std::string &error)
{
    // chain-set [none]
    if (!count(1, 2, error)) {
        return false;
    }
    scene_change change = {};
    change.kind = scene_change::CHAIN_SET;
    change.chain = -1;
    if (words.size() == 2) {
        if (words[1] != "none") {
            error = "not none: " + words[1];
            return false;
        }
    } else if (scene->chains.empty()) {
        error = "no chain-begin earlier in the file";
        return false;
    } else {
        change.chain = (int)scene->chains.size() - 1;
    }
    if (!scene->has_emulation) {
        error = "no emulation surface earlier in the file";
        return false;
    }
    if (scene->groups.empty()) {
        scene->first_changes.push_back(change);
        return true;
    }
    return add_change(change, error);
}

bool line_parser::parse(std::string &error)
{
    const std::string &instruction = words[0];
    if (instruction == "window") {
        return parse_window(error);
    } else if (instruction == "background") {
        return parse_background(error);
    } else if (instruction == "fill") {
        return parse_fill(error);
    } else if (instruction == "surface") {
        return parse_surface(false, error);
    } else if (instruction == "emulation") {
        return parse_surface(true, error);
    } else if (instruction == "adornment") {
        return parse_adornment(error);
    } else if (instruction == "grab") {
        return parse_grab(error);
    } else if (instruction == "at") {
        return parse_at(error);
    } else if (instruction == "idle") {
        return parse_idle(error);
    } else if (instruction == "sleep") {
        return parse_sleep(error);
    } else if (instruction == "frame") {
        return parse_stream(scene_stream::FRAME, error);
    } else if (instruction == "picture") {
        return parse_stream(scene_stream::PICTURE, error);
    } else if (instruction == "drop") {
        return parse_stream(scene_stream::DROP, error);
    } else if (instruction == "pause") {
        return parse_stream(scene_stream::PAUSE, error);
    } else if (instruction == "resume") {
        return parse_stream(scene_stream::RESUME, error);
    } else if (instruction == "chain-begin") {
        return parse_chain_begin(error);
    } else if (instruction == "chain-pass") {
        return parse_chain_pass(error);
    } else if (instruction == "chain-bind") {
        return parse_chain_bind(error);
    } else if (instruction == "chain-parameter") {
        return parse_chain_parameter(error);
    } else if (instruction == "chain-texture") {
        return parse_chain_texture(error);
    } else if (instruction == "chain-set") {
        return parse_chain_set(error);
    }
    for (const auto &change : g_change_instructions) {
        if (instruction == change.instruction) {
            return parse_change(change.kind, error);
        }
    }
    for (const auto &change : g_adornment_change_instructions) {
        if (instruction == change.instruction) {
            return parse_adornment_change(change.kind, error);
        }
    }
    error = "unknown instruction";
    return false;
}

// The words of a line, split at spaces and tabs.
std::vector<std::string> split_words(const std::string &line)
{
    std::vector<std::string> words;
    size_t pos = 0;
    while (true) {
        pos = line.find_first_not_of(" \t", pos);
        if (pos == std::string::npos) {
            break;
        }
        size_t end = line.find_first_of(" \t", pos);
        words.push_back(line.substr(pos, end == std::string::npos ? end : end - pos));
        pos = end;
    }
    return words;
}

char *format_error(const std::string &message)
{
    return SDL_strdup(message.c_str());
}

} // namespace

fsapp_testscene_t *fsapp_testscene_load(const char *path, char **error)
{
    size_t length = 0;
    char *data = (char *)SDL_LoadFile(path, &length);
    if (data == NULL) {
        *error = format_error(std::string("The test scene ") + path +
                              " cannot be read: " + SDL_GetError());
        return NULL;
    }
    std::string text(data, length);
    SDL_free(data);

    fsapp_testscene_t *scene = new fsapp_testscene_t();
    scene->path = path;
    size_t start = 0;
    int line_number = 0;
    while (start < text.size()) {
        size_t end = text.find('\n', start);
        if (end == std::string::npos) {
            end = text.size();
        }
        std::string line = text.substr(start, end - start);
        start = end + 1;
        line_number += 1;
        if (!line.empty() && line.back() == '\r') {
            line.pop_back();
        }
        std::vector<std::string> words = split_words(line);
        if (words.empty() || words[0][0] == '#') {
            continue;
        }
        std::string message;
        line_parser parser(scene, words);
        if (!parser.parse(message)) {
            *error =
                format_error(std::string("The test scene ") + path + ", line " +
                             std::to_string(line_number) + ": " + message + ": \"" + line + "\"");
            delete scene;
            return NULL;
        }
    }
    SDL_Log("Test scene %s: %d surfaces, %d adornments, %d grabs, %d groups of changes, %d stream "
            "instructions",
            path, (int)scene->surfaces.size(), (int)scene->adornments.size(),
            (int)scene->grabs.size(), (int)scene->groups.size(), (int)scene->stream.size());
    return scene;
}

void fsapp_testscene_set_up_gl_grab(const fsapp_testscene_t *scene)
{
    if (scene->grabs.empty()) {
        return;
    }
    std::string swaps;
    for (int swap : scene->grabs) {
        if (!swaps.empty()) {
            swaps += ",";
        }
        swaps += std::to_string(swap);
    }
    char *dir = FS_GetParentPath(scene->path.c_str());
    fsapp_mainthread_set_gl_grab(swaps.c_str(), dir);
    SDL_free(dir);
    // The scene file gives milliseconds.
    fsapp_mainthread_set_quit_after_gl_grab(true, (int64_t)SDL_MS_TO_NS(scene->idle_ms));
}

// -------------------------------------------------------------------------------------------------
// The stand-in UI thread.

// Creates a surface; a child's or popup's parent is among the surfaces created before it.
static fsapp_surface_t *create_surface(const fsapp_testscene_t *scene, const scene_surface *item)
{
    fsapp_surface_t *surface;
    if (item->emulation) {
        surface = fsapp_surface_create(item->rect.w, item->rect.h, true);
        // No content until the stand-in pacer commits a frame.
        fsapp_surface_attach_streamed_content(surface, item->rgb565 ? FSAPP_SURFACE_STREAM_RGB565
                                                                    : FSAPP_SURFACE_STREAM_BGRA);
        fsapp_surface_set_fill_color(surface, scene->fill);
        fsapp_surface_set_filled_while_empty(surface, item->filled_while_empty);
        fsapp_surface_set_scale_support(surface, FSAPP_PIXELS_SCALE_ANY);
    } else {
        surface = fsapp_surface_create(item->rect.w, item->rect.h, false);
        SDL_Rect whole = {0, 0, item->rect.w, item->rect.h};
        fsapp_surface_draw_filled_rectangle(surface, &whole, item->color);
        fsapp_surface_set_translucent(surface, item->translucent);
        fsapp_surface_set_scale_support(surface, item->scale_support);
    }
    fsapp_surface_set_position(surface, item->rect.x, item->rect.y);
    fsapp_surface_set_role(surface, item->role,
                           item->parent >= 0 ? scene->live_surfaces[item->parent] : NULL);
    fsapp_surface_set_band(surface, item->band);
    fsapp_surface_set_visible(surface, true);
    if (item->raised) {
        fsapp_surface_raise(surface);
    }
    return surface;
}

// The colour component premultiplied by alpha, rounded.
static uint8_t premultiply(uint8_t component, uint8_t alpha)
{
    return (uint8_t)((component * alpha + 127) / 255);
}

// Fills the content with one colour (straight RGBA), premultiplied, in BGRA when the adornment is
// committed as a copy, else RGBA.
static void fill_content(const scene_adornment *item, SDL_Color c, std::vector<uint8_t> *content)
{
    uint8_t red = premultiply(c.r, c.a);
    uint8_t blue = premultiply(c.b, c.a);
    const uint8_t pixel[4] = {item->copy ? blue : red, premultiply(c.g, c.a),
                              item->copy ? red : blue, c.a};
    content->clear();
    for (int i = 0; i < ADORNMENT_CONTENT_SIZE * ADORNMENT_CONTENT_SIZE; i++) {
        content->insert(content->end(), pixel, pixel + 4);
    }
}

static void set_adornment_rect(const scene_adornment *item, const SDL_Rect &r)
{
    if (item->relative) {
        fsapp_adornment_set_relative_rect(item->live, r.x, r.y, r.w, r.h);
    } else {
        fsapp_adornment_set_rect(item->live, r.x, r.y, r.w, r.h);
    }
}

static void create_adornment(scene_adornment *item, const std::vector<fsapp_surface_t *> &surfaces)
{
    if (item->surface < 0) {
        item->live = fsapp_adornment_create_in_front();
    } else {
        item->live = fsapp_adornment_create_attached(surfaces[item->surface], item->behind);
    }
    set_adornment_rect(item, item->rect);
    fsapp_adornment_set_opaque(item->live, !item->translucent);
    fill_content(item, item->color, &item->content);
    if (item->copy) {
        // fsapp keeps a copy: the scene's content could be changed at once.
        fsapp_adornment_commit_copy(item->live, item->content.data(), ADORNMENT_CONTENT_SIZE,
                                    ADORNMENT_CONTENT_SIZE, ADORNMENT_CONTENT_SIZE * 4,
                                    FSAPP_ADORNMENT_FORMAT_BGRA, 0, ADORNMENT_CONTENT_SIZE);
        return;
    }
    // The adornment lives until it is deleted or the main loop ends (fsapp_adornment_quit frees
    // it), and its content with the scene.
    fsapp_adornment_commit(item->live, item->content.data(), ADORNMENT_CONTENT_SIZE,
                           ADORNMENT_CONTENT_SIZE, ADORNMENT_CONTENT_SIZE * 4, 0,
                           ADORNMENT_CONTENT_SIZE);
}

// Makes a change to an adornment, with fsapp's adornment calls.
static void make_adornment_change(fsapp_testscene_t *scene, const scene_change &change)
{
    scene_adornment *item = &scene->adornments[change.adornment];
    switch (change.kind) {
    case scene_change::ADORNMENT_CREATE:
        create_adornment(item, scene->live_surfaces);
        break;
    case scene_change::ADORNMENT_MOVE:
        set_adornment_rect(item, change.rect);
        break;
    case scene_change::ADORNMENT_COLOUR: {
        // As a copy: the content committed before may not be taken in yet.
        std::vector<uint8_t> content;
        fill_content(item, change.color, &content);
        fsapp_adornment_commit_copy(item->live, content.data(), ADORNMENT_CONTENT_SIZE,
                                    ADORNMENT_CONTENT_SIZE, ADORNMENT_CONTENT_SIZE * 4,
                                    item->copy ? FSAPP_ADORNMENT_FORMAT_BGRA
                                               : FSAPP_ADORNMENT_FORMAT_RGBA,
                                    0, ADORNMENT_CONTENT_SIZE);
        break;
    }
    case scene_change::ADORNMENT_TRANSLUCENT:
        fsapp_adornment_set_opaque(item->live, !change.on);
        break;
    case scene_change::ADORNMENT_DELETE:
        fsapp_adornment_destroy(item->live);
        item->live = NULL;
        break;
    default:
        break;
    }
}

void fsapp_testscene_start(fsapp_testscene_t *scene)
{
    SDL_Log("Test scene: the stand-in UI thread starts");
    fsapp_window_t *window =
        fsapp_main_create_window("FS-UAE test scene", scene->width, scene->height, false, false);
    fsapp_main_set_window_background_color(window, scene->background);
}

// Builds the chain description with that index (or none for -1) with fsapp's builder, and sets it
// on the emulation surface.
static void set_chain(fsapp_testscene_t *scene, int index)
{
    fsapp_surface_t *surface = (fsapp_surface_t *)SDL_GetAtomicPointer(&scene->emulation_surface);
    fsapp_chain_t *chain = NULL;
    if (index >= 0) {
        chain = fsapp_chain_create();
        for (float value : scene->chains[index].parameters) {
            fsapp_chain_add_parameter(chain, value);
        }
        for (const scene_lookup_texture &item : scene->chains[index].lookup_textures) {
            fsapp_chain_lookup_texture_t texture = {};
            texture.width = item.width;
            texture.height = item.height;
            texture.pixels = item.pixels.data();
            texture.filter = item.filter;
            texture.wrap = item.wrap;
            texture.mipmap = item.mipmap;
            fsapp_chain_add_lookup_texture(chain, &texture);
        }
        for (const scene_chain_pass &item : scene->chains[index].passes) {
            fsapp_chain_pass_t pass = {};
            pass.vertex_source = item.vertex_source.c_str();
            pass.vertex_version = item.version;
            pass.fragment_source = item.fragment_source.c_str();
            pass.fragment_version = item.version;
            pass.scale_x = item.scale_x;
            pass.scale_y = item.scale_y;
            pass.filter = item.filter;
            pass.wrap = item.wrap;
            pass.frame_count_mod = item.frame_count_mod;
            pass.format = item.format;
            pass.mipmap = item.mipmap;
            int pass_index = fsapp_chain_add_pass(chain, &pass);
            for (const scene_binding &binding : item.bindings) {
                fsapp_chain_binding_t copy = binding.binding;
                copy.name = binding.name.c_str();
                fsapp_chain_bind(chain, pass_index, &copy);
            }
        }
    }
    SDL_Log("Test scene: chain %d set", index);
    fsapp_chain_set_streamed(surface, chain);
}

// Makes a change with the same calls as fsgui.
static void make_change(fsapp_testscene_t *scene, const scene_change &change)
{
    switch (change.kind) {
    case scene_change::ADORNMENT_CREATE:
    case scene_change::ADORNMENT_MOVE:
    case scene_change::ADORNMENT_COLOUR:
    case scene_change::ADORNMENT_TRANSLUCENT:
    case scene_change::ADORNMENT_DELETE:
        make_adornment_change(scene, change);
        return;
    case scene_change::SLEEP:
        SDL_Log("Test scene: the UI frame sleeps for %d ms", change.sleep_ms);
        SDL_Delay((Uint32)change.sleep_ms);
        return;
    case scene_change::CHAIN_SET:
        set_chain(scene, change.chain);
        return;
    default:
        break;
    }
    fsapp_surface_t *surface = scene->live_surfaces[change.surface];
    switch (change.kind) {
    case scene_change::MOVE:
        fsapp_surface_set_position(surface, change.x, change.y);
        break;
    case scene_change::SHOW:
        fsapp_surface_set_visible(surface, true);
        break;
    case scene_change::HIDE:
        fsapp_surface_set_visible(surface, false);
        break;
    case scene_change::RAISE:
        fsapp_surface_raise(surface);
        break;
    case scene_change::TRANSLUCENT:
        fsapp_surface_set_translucent(surface, change.on);
        break;
    case scene_change::FILLED_WHILE_EMPTY:
        fsapp_surface_set_filled_while_empty(surface, change.on);
        break;
    case scene_change::OPACITY:
        fsapp_surface_set_opacity(surface, change.opacity);
        break;
    case scene_change::DRAW:
        fsapp_surface_draw_filled_rectangle(surface, &change.rect, change.color);
        break;
    case scene_change::COMMIT:
        fsapp_surface_commit(surface, change.damage.data(), (int)change.damage.size());
        break;
    case scene_change::RESIZE:
        fsapp_surface_resize(surface, change.rect.w, change.rect.h);
        if (!scene->surfaces[change.surface].emulation) {
            // The new buffer, filled; it shows once committed.
            SDL_Rect whole = {0, 0, change.rect.w, change.rect.h};
            fsapp_surface_draw_filled_rectangle(surface, &whole, change.color);
        }
        break;
    case scene_change::DRAWN:
        fsapp_surface_set_drawn_rectangle(surface, change.on ? &change.area : NULL);
        break;
    case scene_change::CLIP:
        fsapp_surface_set_clip_rectangle(surface, change.on ? &change.area : NULL);
        break;
    case scene_change::SHADOW:
        fsapp_surface_set_shadow(surface, change.on ? &change.shadow : NULL);
        break;
    case scene_change::DESTROY:
        // The scene's reference goes with it.
        fsapp_surface_destroy(surface);
        scene->live_surfaces[change.surface] = NULL;
        break;
    default:
        break;
    }
}

// Makes the changes of the groups whose swap has been made.
static void make_due_changes(fsapp_testscene_t *scene)
{
    int swaps = fsapp_mainthread_get_swap_count();
    while (scene->next_group < scene->groups.size() &&
           scene->groups[scene->next_group].swap <= swaps) {
        const scene_group &group = scene->groups[scene->next_group];
        SDL_Log("Test scene: the changes at swap %d, after swap %d", group.swap, swaps);
        for (const scene_change &change : group.changes) {
            make_change(scene, change);
        }
        scene->next_group += 1;
    }
}

void fsapp_testscene_run_ui_frame(fsapp_testscene_t *scene)
{
    if (!scene->created) {
        // The whole scene is made in the first UI frame, so the first swap shows all of it. The
        // first UI frame takes a while, as the Python UI's start-up does, so that a frame drawn
        // before the first record is taken in would show (the compositor test's first swap case).
        SDL_DelayNS(FIRST_UI_FRAME_DELAY_NS);
        scene->created = true;
        for (const scene_surface &item : scene->surfaces) {
            fsapp_surface_t *surface = create_surface(scene, &item);
            // Committed whole: what the first UI frame drew.
            fsapp_surface_commit(surface, NULL, 0);
            scene->live_surfaces.push_back(surface);
            if (item.emulation) {
                // Before the record that brings it: the stand-in pacer can name it from then on.
                SDL_SetAtomicPointer(&scene->emulation_surface, surface);
            }
        }
        for (scene_adornment &item : scene->adornments) {
            if (!item.in_group) {
                create_adornment(&item, scene->live_surfaces);
            }
        }
        for (const scene_change &change : scene->first_changes) {
            make_change(scene, change);
        }
    }
    // Later UI frames commit only what the scene's commit lines say.
    make_due_changes(scene);
    // The stand-in UI thread sleeps between UI frames: it requests a UI frame for each host window
    // frame until it has made the last group of changes, so that it sees each group's swap.
    if (scene->next_group < scene->groups.size()) {
        fsapp_pythonthread_request_ui_frame();
    }
}

// -------------------------------------------------------------------------------------------------
// The stand-in pacer.

// The scene whose stand-in pacer is set up (the hooks take no data).
static fsapp_testscene_t *g_pacer_scene;

// The next stream instruction due (its at line's swap made, by the swaps made) that a hook has not
// carried out yet, by the hook's own position in the scene's stream, which it moves past it; or
// NULL when none is due.
static const scene_stream *take_due_step(fsapp_testscene_t *scene, size_t *next, int swaps)
{
    if (*next >= scene->stream.size() || scene->stream[*next].swap > swaps) {
        return nullptr;
    }
    return &scene->stream[(*next)++];
}

// Writes a pixel of a straight colour in the content's format (BGRA: bytes B, G, R, A; RGB565: a
// native 16-bit value, the components cut to 5, 6 and 5 bits) at the pixel's bytes.
static void write_pixel(uint8_t *pixel, fsapp_surface_stream_format_t format, SDL_Color color)
{
    if (format == FSAPP_SURFACE_STREAM_RGB565) {
        uint16_t value =
            (uint16_t)(((color.r >> 3) << 11) | ((color.g >> 2) << 5) | (color.b >> 3));
        SDL_memcpy(pixel, &value, sizeof(value));
    } else {
        uint32_t value =
            0xff000000u | ((uint32_t)color.r << 16) | ((uint32_t)color.g << 8) | color.b;
        SDL_memcpy(pixel, &value, sizeof(value));
    }
}

// Carries out a frame instruction with fsapp's calls for streamed content: generates the frame,
// begins it, uploads its slices (all, or the first stop of them) and commits it (unless stopped).
// Returns whether it committed.
static bool stream_frame(fsapp_surface_t *surface, const scene_stream &frame)
{
    fsapp_surface_stream_format_t format = surface->stream_format;
    int pixel_size = fsapp_surface_get_stream_pixel_size(format);
    int stride = (frame.width + ROW_PADDING) * pixel_size;
    std::vector<uint8_t> pixels((size_t)stride * frame.height);
    const SDL_Rect &crop = frame.crop;
    for (int y = 0; y < frame.height; y++) {
        uint8_t *row = pixels.data() + (size_t)y * stride;
        for (int x = 0; x < frame.width + ROW_PADDING; x++) {
            SDL_Color color = frame.outside;
            if (x >= frame.width) {
                color = ROW_PADDING_COLOR;
            } else if (y >= crop.y && y < crop.y + crop.h && x >= crop.x && x < crop.x + crop.w) {
                // Alternating rows from the top colour, or the crop's top half (its first h / 2
                // rows) and bottom half.
                bool top = frame.alternate ? (y - crop.y) % 2 == 0 : y < crop.y + crop.h / 2;
                color = top ? frame.top : frame.bottom;
            }
            write_pixel(row + (size_t)x * pixel_size, format, color);
        }
    }
    fsapp_surface_begin_streamed_frame(surface, frame.width, frame.height);
    for (int i = 0; i < frame.slices; i++) {
        if (frame.stop >= 0 && i >= frame.stop) {
            SDL_Log("Test scene: a frame left after %d of %d slices", i, frame.slices);
            return false;
        }
        int first = i * frame.height / frame.slices;
        int end = (i + 1) * frame.height / frame.slices;
        fsapp_surface_upload_streamed_slice(surface, first, end - first,
                                            pixels.data() + (size_t)first * stride, stride);
    }
    fsapp_surface_commit_streamed_frame(surface, &frame.crop, &frame.picture, frame.rows_per_line,
                                        FS_TRACE_NO_FRAME);
    return true;
}

// Whether the resume after a pause instruction is due by swaps (any thread: the stream does not
// change once the scene is read).
static bool is_resume_due(const fsapp_testscene_t *scene, const scene_stream *pause, int swaps)
{
    for (size_t i = (size_t)(pause - scene->stream.data()) + 1; i < scene->stream.size(); i++) {
        if (scene->stream[i].kind == scene_stream::RESUME) {
            return scene->stream[i].swap <= swaps;
        }
    }
    return false;
}

// The stand-in pacer's wait (drawing side): carries out the frame instructions due, and returns
// new content after a commit; otherwise waits about a host refresh period in the frame wait. A
// frame after a pause instruction that is due waits until the resume is due.
static fsapp_pacer_wait_result_t pacer_wait(void)
{
    fsapp_testscene_t *scene = g_pacer_scene;
    fsapp_surface_t *surface = (fsapp_surface_t *)SDL_GetAtomicPointer(&scene->emulation_surface);
    if (!scene->filter_set) {
        scene->filter_set = true;
        fsapp_surface_stream_filter_t filter = FSAPP_SURFACE_STREAM_FILTER_LINEAR;
        for (const scene_surface &item : scene->surfaces) {
            if (item.emulation && item.nearest) {
                filter = FSAPP_SURFACE_STREAM_FILTER_NEAREST;
            } else if (item.emulation && item.sharp) {
                filter = FSAPP_SURFACE_STREAM_FILTER_SHARP;
            }
        }
        fsapp_surface_set_streamed_filter(surface, filter);
    }
    int swaps = fsapp_mainthread_get_swap_count();
    bool committed = false;
    while (const scene_stream *step = take_due_step(scene, &scene->next_drawing_stream, swaps)) {
        if (step->kind == scene_stream::PAUSE && !is_resume_due(scene, step, swaps)) {
            // Paused, as fsemu's wait sees at once that its pacer is no longer wanted: no frame
            // after the pause is taken in until the resume is due, also when the frame hook (host
            // window side) has not cleared the pacer yet (in render thread mode the main loop
            // runs no pass per swap). The main loop is woken once, so that it clears the pacer.
            scene->next_drawing_stream--;
            if (scene->pause_woken != scene->next_drawing_stream) {
                scene->pause_woken = scene->next_drawing_stream;
                fsapp_frame_wake();
            }
            break;
        }
        if (step->kind == scene_stream::FRAME) {
            SDL_Log("Test scene: a frame at swap %d, after swap %d", step->swap, swaps);
            committed = stream_frame(surface, *step) || committed;
        }
    }
    // Frames committed before a pause are new content, as fsemu takes in what was posted before
    // it pauses.
    if (committed) {
        return FSAPP_PACER_NEW_CONTENT;
    }
    if (fsapp_frame_wait((int64_t)SDL_GetTicksNS() + (int64_t)PACER_WAIT_NS) ==
        FSAPP_FRAME_WAIT_QUIT) {
        return FSAPP_PACER_QUIT;
    }
    return FSAPP_PACER_NO_NEW_CONTENT;
}

// The scene's frame hook (host window side): carries out the pause and resume instructions due,
// and sets the stand-in pacer for the emulation surface once it exists, unless paused, or clears
// it while paused, as fsemu sets and clears its pacer.
static void pacer_frame_hook(void)
{
    fsapp_testscene_t *scene = g_pacer_scene;
    fsapp_surface_t *surface = (fsapp_surface_t *)SDL_GetAtomicPointer(&scene->emulation_surface);
    if (surface == NULL) {
        return;
    }
    int swaps = fsapp_mainthread_get_swap_count();
    while (const scene_stream *step = take_due_step(scene, &scene->next_host_stream, swaps)) {
        if (step->kind == scene_stream::PAUSE || step->kind == scene_stream::RESUME) {
            SDL_Log("Test scene: %s at swap %d, after swap %d",
                    step->kind == scene_stream::PAUSE ? "pause" : "resume", step->swap, swaps);
            scene->paused = step->kind == scene_stream::PAUSE;
        }
    }
    if (scene->paused && scene->pacer_set) {
        fsapp_mainthread_set_pacer(NULL);
        scene->pacer_set = false;
    } else if (!scene->paused && !scene->pacer_set) {
        fsapp_pacer_t pacer = {};
        pacer.wait = pacer_wait;
        pacer.surface = surface;
        // The stand-in pacer paces the loop in its wait.
        pacer.swap_interval = 0;
        fsapp_mainthread_set_pacer(&pacer);
        scene->pacer_set = true;
    }
}

// The scene's drawing hook (drawing side, before drawing below, also while paused): carries out the
// picture and drop instructions due, as fsemu refits and drops its content in its drawing hook.
static void pacer_drawing_hook(const struct fsapp_snapshot_window *window)
{
    (void)window;
    fsapp_testscene_t *scene = g_pacer_scene;
    fsapp_surface_t *surface = (fsapp_surface_t *)SDL_GetAtomicPointer(&scene->emulation_surface);
    if (surface == NULL) {
        return;
    }
    int swaps = fsapp_mainthread_get_swap_count();
    while (const scene_stream *step =
               take_due_step(scene, &scene->next_drawing_hook_stream, swaps)) {
        if (step->kind == scene_stream::PICTURE) {
            // The surface's rectangle in this frame, as fsemu fits its picture to it.
            SDL_Rect rect = {};
            if (fsapp_surface_get_frame_rectangle(surface, &rect)) {
                SDL_Log("Test scene: picture at swap %d, after swap %d, surface at %d, %d, %d x %d",
                        step->swap, swaps, rect.x, rect.y, rect.w, rect.h);
            } else {
                SDL_Log("Test scene: picture at swap %d, after swap %d, surface not in the frame",
                        step->swap, swaps);
            }
            fsapp_surface_set_streamed_picture(surface, &step->picture);
        } else if (step->kind == scene_stream::DROP) {
            SDL_Log("Test scene: drop at swap %d, after swap %d", step->swap, swaps);
            fsapp_surface_drop_streamed_content(surface);
        }
    }
}

void fsapp_testscene_set_up_pacer(fsapp_testscene_t *scene)
{
    if (scene->stream.empty()) {
        return;
    }
    g_pacer_scene = scene;
    fsapp_mainthread_add_frame_hook(pacer_frame_hook);
    fsapp_mainthread_add_drawing_hook(pacer_drawing_hook);
}
