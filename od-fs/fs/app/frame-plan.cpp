/*
 * The frame plan (fs/app/frame-plan.h, which describes the rules and the steps).
 *
 * Copyright (c) 2026 Frode Solheim
 */

#include "fs/app/frame-plan.h"

#include <algorithm>
#include <cmath>
#include <vector>

// An adornment attached to a surface.
struct attachment {
    // The surface's index in the input.
    int surface;
    // Whether it is attached behind the surface.
    bool behind;
    // The adornment's index in the input.
    int adornment;
};

// An entry in the frame's list.
struct list_item {
    fsapp_frame_plan_entry_t entry;
    bool translucent;
};

struct fsapp_frame_plan {
    // The adornments attached to a surface in the input, by the surface's index, those behind it
    // first, and then in creation order.
    std::vector<attachment> attachments;
    // The frame's list, from back to front.
    std::vector<list_item> list;
    // The steps.
    std::vector<fsapp_frame_plan_entry_t> opaque;
    std::vector<fsapp_frame_plan_entry_t> translucent_below;
    std::vector<fsapp_frame_plan_entry_t> translucent_above;
    fsapp_frame_plan_entry_t emulation;
};

fsapp_frame_plan_t *fsapp_frame_plan_create(void)
{
    return new fsapp_frame_plan;
}

void fsapp_frame_plan_destroy(fsapp_frame_plan_t *plan)
{
    delete plan;
}

static bool is_empty(const fsapp_frame_plan_rectangle_t *rectangle)
{
    return rectangle->width <= 0 || rectangle->height <= 0;
}

static list_item make_surface_item(const fsapp_frame_plan_input_t *input, int index)
{
    const fsapp_frame_plan_surface_t *surface = &input->surfaces[index];
    list_item item = {};
    item.entry.kind = FSAPP_FRAME_PLAN_SURFACE;
    item.entry.index = index;
    item.entry.id = surface->id;
    item.entry.rectangle = surface->rectangle;
    item.translucent = surface->translucent;
    return item;
}

static list_item make_shadow_item(const fsapp_frame_plan_input_t *input, int index)
{
    const fsapp_frame_plan_surface_t *surface = &input->surfaces[index];
    list_item item = {};
    item.entry.kind = FSAPP_FRAME_PLAN_SHADOW;
    item.entry.index = index;
    item.entry.id = surface->id;
    item.entry.rectangle = surface->shadow;
    item.translucent = true;
    return item;
}

static list_item make_adornment_item(const fsapp_frame_plan_input_t *input, int index)
{
    const fsapp_frame_plan_adornment_t *adornment = &input->adornments[index];
    list_item item = {};
    item.entry.kind = FSAPP_FRAME_PLAN_ADORNMENT;
    item.entry.index = index;
    item.entry.id = adornment->id;
    item.entry.rectangle = adornment->rectangle;
    item.translucent = adornment->translucent;
    return item;
}

// The index of the emulation surface in the input, or -1: the frontmost surface with streamed
// content that is the paced surface while a pacer is set.
static int find_emulation_surface(const fsapp_frame_plan_input_t *input)
{
    for (int i = input->surface_count - 1; i >= 0; i--) {
        const fsapp_frame_plan_surface_t *surface = &input->surfaces[i];
        if (!surface->streamed || is_empty(&surface->rectangle)) {
            continue;
        }
        if (!input->pacer_set || surface->id == input->paced_surface) {
            return i;
        }
    }
    return -1;
}

int fsapp_frame_plan_find_surface(const fsapp_frame_plan_surface_t *surfaces, int count,
                                  const void *id)
{
    for (int i = 0; i < count; i++) {
        if (surfaces[i].id == id) {
            return i;
        }
    }
    return -1;
}

// Finds the adornments attached to a surface in the input, and sorts them by the surface's index,
// those behind it first, and then in creation order.
static void find_attachments(fsapp_frame_plan_t *plan, const fsapp_frame_plan_input_t *input)
{
    plan->attachments.clear();
    for (int i = 0; i < input->adornment_count; i++) {
        const fsapp_frame_plan_adornment_t *adornment = &input->adornments[i];
        if (adornment->surface == nullptr || is_empty(&adornment->rectangle)) {
            continue;
        }
        // A linear search for each adornment attached to a surface: there are a few of them (the
        // performance graph's sidebars).
        int surface = fsapp_frame_plan_find_surface(input->surfaces, input->surface_count,
                                                    adornment->surface);
        if (surface != -1) {
            plan->attachments.push_back({surface, adornment->behind, i});
        }
    }
    // std::sort sorts in place, with no allocation.
    std::sort(plan->attachments.begin(), plan->attachments.end(),
              [](const attachment &a, const attachment &b) {
                  if (a.surface != b.surface) {
                      return a.surface < b.surface;
                  }
                  if (a.behind != b.behind) {
                      return a.behind;
                  }
                  return a.adornment < b.adornment;
              });
}

// Adds the emulation surface's entry in step 1 at its place: one fill entry over its whole
// rectangle when it has no content and is filled while empty, else nothing. It draws only its
// picture, in step 4, so what is behind it is drawn in its bars, and under the picture, which
// covers it.
static void add_emulation_entries(fsapp_frame_plan_t *plan, const fsapp_frame_plan_input_t *input,
                                  const fsapp_frame_plan_entry_t &entry)
{
    const fsapp_frame_plan_surface_t *surface = &input->surfaces[entry.index];
    // REVIEW: What is behind the picture is drawn too (no depth-only entry over it any more, which
    // a picture changed in the wait would have left unfilled). In FS-UAE that is the opaque
    // backdrop, which hides the rest; not measured on a Raspberry Pi.
    if (surface->has_content || !surface->filled_while_empty) {
        return;
    }
    fsapp_frame_plan_entry_t fill = entry;
    fill.kind = FSAPP_FRAME_PLAN_FILL;
    plan->opaque.push_back(fill);
}

void fsapp_frame_plan_update(fsapp_frame_plan_t *plan, const fsapp_frame_plan_input_t *input,
                             fsapp_frame_plan_steps_t *steps)
{
    plan->list.clear();
    plan->opaque.clear();
    plan->translucent_below.clear();
    plan->translucent_above.clear();

    // The frame's list, back to front: the surfaces, each after its shadow and the adornments
    // attached behind it and followed by those attached in front of it, and then the adornments in
    // front of everything.
    find_attachments(plan, input);
    int emulation_surface = find_emulation_surface(input);
    // The emulation surface's index in the list, or -1.
    int emulation = -1;
    // The next attachment to look at.
    size_t next = 0;
    for (int i = 0; i < input->surface_count; i++) {
        const fsapp_frame_plan_surface_t *surface = &input->surfaces[i];
        bool in_list =
            i == emulation_surface || (!surface->streamed && !is_empty(&surface->rectangle));
        if (in_list && surface->has_shadow && !is_empty(&surface->shadow)) {
            plan->list.push_back(make_shadow_item(input, i));
        }
        for (; next < plan->attachments.size() && plan->attachments[next].surface == i &&
               plan->attachments[next].behind;
             next++) {
            if (in_list) {
                plan->list.push_back(make_adornment_item(input, plan->attachments[next].adornment));
            }
        }
        if (i == emulation_surface) {
            emulation = (int)plan->list.size();
            list_item item = make_surface_item(input, i);
            item.translucent = false;
            plan->list.push_back(item);
        } else if (in_list) {
            plan->list.push_back(make_surface_item(input, i));
        }
        for (; next < plan->attachments.size() && plan->attachments[next].surface == i; next++) {
            if (in_list) {
                plan->list.push_back(make_adornment_item(input, plan->attachments[next].adornment));
            }
        }
    }
    for (int i = 0; i < input->adornment_count; i++) {
        const fsapp_frame_plan_adornment_t *adornment = &input->adornments[i];
        if (adornment->surface == nullptr && !is_empty(&adornment->rectangle)) {
            plan->list.push_back(make_adornment_item(input, i));
        }
    }

    // A list longer than there are places drops the entries at the back: the list starts at first.
    int count = (int)plan->list.size();
    int first = count > FSAPP_FRAME_PLAN_PLACE_COUNT ? count - FSAPP_FRAME_PLAN_PLACE_COUNT : 0;
    if (emulation < first) {
        emulation = -1;
    }

    // Places, counted from the front.
    for (int i = first; i < count; i++) {
        plan->list[i].entry.place = count - 1 - i;
    }

    // Step 1, front to back.
    for (int i = count - 1; i >= first; i--) {
        if (i == emulation) {
            add_emulation_entries(plan, input, plan->list[i].entry);
        } else if (!plan->list[i].translucent) {
            plan->opaque.push_back(plan->list[i].entry);
        }
    }
    // Steps 2 and 5, back to front.
    for (int i = first; i < count; i++) {
        if (plan->list[i].translucent) {
            if (emulation != -1 && i > emulation) {
                plan->translucent_above.push_back(plan->list[i].entry);
            } else {
                plan->translucent_below.push_back(plan->list[i].entry);
            }
        }
    }
    // Step 4.
    if (emulation != -1) {
        plan->emulation = plan->list[emulation].entry;
    }

    *steps = {};
    steps->opaque = plan->opaque.data();
    steps->opaque_count = (int)plan->opaque.size();
    steps->translucent_below = plan->translucent_below.data();
    steps->translucent_below_count = (int)plan->translucent_below.size();
    steps->emulation = emulation != -1 ? &plan->emulation : nullptr;
    steps->translucent_above = plan->translucent_above.data();
    steps->translucent_above_count = (int)plan->translucent_above.size();
    steps->dropped_count = first;
}

bool fsapp_frame_plan_clip_picture(const fsapp_frame_plan_rectangle_t *surface,
                                   const fsapp_frame_plan_rectangle_t *picture,
                                   const fsapp_frame_plan_source_t *source,
                                   fsapp_frame_plan_rectangle_t *clipped_picture,
                                   fsapp_frame_plan_source_t *clipped_source)
{
    if (is_empty(surface) || is_empty(picture)) {
        return false;
    }
    int left = std::max(surface->x, picture->x);
    int top = std::max(surface->y, picture->y);
    int right = std::min(surface->x + surface->width, picture->x + picture->width);
    int bottom = std::min(surface->y + surface->height, picture->y + picture->height);
    if (right <= left || bottom <= top) {
        return false;
    }
    *clipped_picture = {left, top, right - left, bottom - top};
    if (source != nullptr) {
        // Source texels per window pixel, across and down.
        double scale_x = source->width / picture->width;
        double scale_y = source->height / picture->height;
        clipped_source->x = source->x + (left - picture->x) * scale_x;
        clipped_source->y = source->y + (top - picture->y) * scale_y;
        clipped_source->width = (right - left) * scale_x;
        clipped_source->height = (bottom - top) * scale_y;
    }
    return true;
}

int fsapp_frame_plan_round_edge(double edge)
{
    return (int)std::ceil(edge - 0.5);
}

// Maps a part (cut, with cut_source shown in it when source is not NULL) onto the drawn rectangle,
// cuts it to the clip and rounds it to the pixels whose centres it covers
// (fsapp_frame_plan_place_part, after its cut to the surface's rectangle).
static bool place(const fsapp_frame_plan_placement_t *placement,
                  const fsapp_frame_plan_rectangle_t &cut, const fsapp_frame_plan_source_t *source,
                  const fsapp_frame_plan_source_t &cut_source, fsapp_frame_plan_rectangle_t *pixels,
                  fsapp_frame_plan_source_t *pixels_source)
{
    const fsapp_frame_plan_rectangle_t *rectangle = &placement->rectangle;
    const fsapp_frame_plan_area_t *drawn = &placement->drawn;
    double scale_x = drawn->width / rectangle->width;
    double scale_y = drawn->height / rectangle->height;
    double left = drawn->x + (cut.x - rectangle->x) * scale_x;
    double top = drawn->y + (cut.y - rectangle->y) * scale_y;
    double width = cut.width * scale_x;
    double height = cut.height * scale_y;
    double right = left + width;
    double bottom = top + height;
    // Where the cut source shows, before the clip and the rounding.
    double mapped_left = left;
    double mapped_top = top;
    if (placement->clipped) {
        const fsapp_frame_plan_area_t *clip = &placement->clip;
        left = std::max(left, clip->x);
        top = std::max(top, clip->y);
        right = std::min(right, clip->x + clip->width);
        bottom = std::min(bottom, clip->y + clip->height);
    }
    int pixel_left = fsapp_frame_plan_round_edge(left);
    int pixel_top = fsapp_frame_plan_round_edge(top);
    int pixel_right = fsapp_frame_plan_round_edge(right);
    int pixel_bottom = fsapp_frame_plan_round_edge(bottom);
    if (pixel_right <= pixel_left || pixel_bottom <= pixel_top) {
        return false;
    }
    *pixels = {pixel_left, pixel_top, pixel_right - pixel_left, pixel_bottom - pixel_top};
    if (source != nullptr) {
        double source_x = cut_source.width / width;
        double source_y = cut_source.height / height;
        pixels_source->x = cut_source.x + (pixel_left - mapped_left) * source_x;
        pixels_source->y = cut_source.y + (pixel_top - mapped_top) * source_y;
        pixels_source->width = pixels->width * source_x;
        pixels_source->height = pixels->height * source_y;
    }
    return true;
}

bool fsapp_frame_plan_place_part(const fsapp_frame_plan_placement_t *placement,
                                 const fsapp_frame_plan_rectangle_t *part,
                                 const fsapp_frame_plan_source_t *source,
                                 fsapp_frame_plan_rectangle_t *pixels,
                                 fsapp_frame_plan_source_t *pixels_source)
{
    fsapp_frame_plan_rectangle_t cut;
    fsapp_frame_plan_source_t cut_source = {};
    if (!fsapp_frame_plan_clip_picture(&placement->rectangle, part, source, &cut,
                                       source != nullptr ? &cut_source : nullptr)) {
        return false;
    }
    return place(placement, cut, source, cut_source, pixels, pixels_source);
}

bool fsapp_frame_plan_place_attached(const fsapp_frame_plan_placement_t *placement,
                                     const fsapp_frame_plan_rectangle_t *part,
                                     const fsapp_frame_plan_source_t *source,
                                     fsapp_frame_plan_rectangle_t *pixels,
                                     fsapp_frame_plan_source_t *pixels_source)
{
    if (is_empty(&placement->rectangle) || is_empty(part)) {
        return false;
    }
    fsapp_frame_plan_source_t whole = source != nullptr ? *source : fsapp_frame_plan_source_t{};
    return place(placement, *part, source, whole, pixels, pixels_source);
}

// The size of a texture in one direction for a region of the given size, as
// fsapp_frame_plan_grow_texture says.
static int grow_texture_size(int texture, int region, int max_size)
{
    // REVIEW: A multiple of 64 (a choice, not anything GL asks for), so that a texture is not
    // created again for every few rows or columns that auto-crop or an RTG mode adds.
    const int multiple = 64;
    int rounded = (region + multiple - 1) / multiple * multiple;
    return std::min(std::max(texture, rounded), max_size);
}

bool fsapp_frame_plan_grow_texture(fsapp_frame_plan_size_t *texture,
                                   fsapp_frame_plan_size_t *region, int max_size)
{
    // REVIEW: A region larger than the GPU allows is cut to it, so that the part that fits is
    // shown; whether something better can be done with such a region is open.
    region->width = std::min(region->width, max_size);
    region->height = std::min(region->height, max_size);
    fsapp_frame_plan_size_t grown = {
        grow_texture_size(texture->width, region->width, max_size),
        grow_texture_size(texture->height, region->height, max_size),
    };
    bool changed = grown.width != texture->width || grown.height != texture->height;
    *texture = grown;
    return changed;
}
