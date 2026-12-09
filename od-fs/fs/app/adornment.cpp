/*
 * Adornments: rectangles of content that fsapp draws in the host window, taking no input.
 *
 * Copyright (c) 2026 Frode Solheim
 */

#include "fs/app/adornment.h"

#include <vector>

#include "fs/app/frame.h"
#include "fs/app/mainthread.h"
#include "fs/app/pixels.h"
#include "fs/app/snapshot.h"
#include "fs/app/surface.h"
#include "fs/app/time.h"
#include "fs/trace.h"

namespace
{

// Content committed as a copy (fsapp_adornment_commit_copy), owned by its adornment until it is
// taken in.
struct owned_copy {
    owned_copy *next;
    // Which of the adornment's commits it is.
    uint64_t commit;
    void *pixels;
};

// Content committed (fsapp_adornment_commit): the pixels, their size and stride, the damaged rows
// and which of the adornment's commits it is.
struct content {
    const void *pixels;
    int width;
    int height;
    int stride;
    int damage_y;
    int damage_height;
    uint64_t commit;
};

// A change to an adornment, made at once or, for an attached adornment changed inside a UI frame,
// with the UI frame's record (fsapp_adornment_end_ui_frame).
struct change {
    enum kind { CREATE, DESTROY, RECT, OPAQUE, FILTER, COMMIT } kind;
    fsapp_adornment_t *adornment;
    // RECT.
    SDL_Rect rect;
    bool relative;
    // OPAQUE.
    bool opaque;
    // FILTER.
    fsapp_adornment_filter_t filter;
    // COMMIT.
    content committed;
};

} // namespace

// The changes of one UI frame, handed over with its record.
struct fsapp_adornment_changes {
    std::vector<change> changes;
};

struct fsapp_adornment {
    // All fields are behind g_adornments_lock.
    fsapp_adornment_place_t place;
    // The surface it is attached to, for FSAPP_ADORNMENT_IN_FRONT_OF_SURFACE and
    // FSAPP_ADORNMENT_BEHIND_SURFACE.
    const void *surface;
    // The rectangle: in pixels, or relative to the surface in its buffer pixels.
    SDL_Rect rect;
    bool relative;
    bool opaque;
    fsapp_adornment_filter_t filter;
    // Destroyed by its owner: left out of the next snapshot, and handed to the drawing side as
    // destroyed with it.
    bool destroyed;
    // Content committed since the previous snapshot (pixels NULL: none), with the damaged rows of
    // all the commits since then combined into one span (damage_height 0: none).
    content pending;
    // The commits counted (when they are made, also those that go with a record), and the last one
    // taken in (uploaded).
    uint64_t committed;
    uint64_t taken;
    // The copies it owns, newest first.
    owned_copy *copies;
};

// The adornments, guarded by the lock: created and not yet handed over as destroyed, in the order
// they were created, and whether one changed since the previous snapshot. The calls come from any
// thread and hold the lock only briefly.
static SDL_SpinLock g_adornments_lock;
static std::vector<fsapp_adornment_t *> g_adornments;
static bool g_adornments_changed;

// The changes of the current UI frame that go with its record (the UI thread's).
static std::vector<change> g_ui_frame_changes;

// The storage of the snapshot's arrays (host window side).
static std::vector<fsapp_snapshot_adornment_t> g_snapshot_adornments;
static std::vector<fsapp_adornment_t *> g_snapshot_destroyed;

// Combines the damaged rows of older content, not yet taken in, into those of newer content that
// replaces it: when the older had another size, its damaged rows do not say what changed in the
// newer, so all of it counts as damaged; else the damaged rows of both are combined into one span,
// from the first damaged row to the last.
static void combine_damage(const content &older, content *newer)
{
    if (older.width != newer->width || older.height != newer->height) {
        newer->damage_y = 0;
        newer->damage_height = newer->height;
    } else if (older.damage_height > 0) {
        if (newer->damage_height == 0) {
            newer->damage_y = older.damage_y;
            newer->damage_height = older.damage_height;
        } else {
            int top = SDL_min(newer->damage_y, older.damage_y);
            int bottom = SDL_max(newer->damage_y + newer->damage_height,
                                 older.damage_y + older.damage_height);
            newer->damage_y = top;
            newer->damage_height = bottom - top;
        }
    }
}

// Applies a change, with the lock held; returns whether it changed something.
static bool apply_locked(const change &change)
{
    fsapp_adornment_t *adornment = change.adornment;
    switch (change.kind) {
    case change::CREATE:
        g_adornments.push_back(adornment);
        return true;
    case change::DESTROY:
        SDL_assert(!adornment->destroyed);
        adornment->destroyed = true;
        adornment->pending.pixels = NULL;
        return true;
    case change::RECT:
        if (SDL_RectsEqual(&change.rect, &adornment->rect) &&
            adornment->relative == change.relative) {
            return false;
        }
        adornment->rect = change.rect;
        adornment->relative = change.relative;
        return true;
    case change::OPAQUE:
        if (adornment->opaque == change.opaque) {
            return false;
        }
        adornment->opaque = change.opaque;
        return true;
    case change::FILTER:
        if (adornment->filter == change.filter) {
            return false;
        }
        adornment->filter = change.filter;
        return true;
    case change::COMMIT: {
        content committed = change.committed;
        if (adornment->pending.pixels != NULL) {
            // Several commits before a snapshot takes them: the newest content, with the damaged
            // rows of all of them.
            combine_damage(adornment->pending, &committed);
        }
        adornment->pending = committed;
        return true;
    }
    }
    return false;
}

// Makes a change: with the current UI frame's record for an attached adornment changed inside a UI
// frame (applied when the host window side takes the record), else at once. A change made at once
// is marked, so the next snapshot reports it and a frame is needed, and the main loop is woken
// (with the lock released) to take it in.
static void make(const change &change)
{
    if (change.adornment->surface != NULL && fsapp_surface_is_in_ui_frame()) {
        g_ui_frame_changes.push_back(change);
        return;
    }
    SDL_LockSpinlock(&g_adornments_lock);
    bool changed = apply_locked(change);
    g_adornments_changed = g_adornments_changed || changed;
    SDL_UnlockSpinlock(&g_adornments_lock);
    if (changed) {
        fsapp_frame_wake();
    }
}

static fsapp_adornment_t *create(fsapp_adornment_place_t place, const void *surface)
{
    // A plain struct: SDL_calloc zeroes it, and free_adornment frees it with SDL_free.
    fsapp_adornment_t *adornment = (fsapp_adornment_t *)SDL_calloc(1, sizeof(fsapp_adornment_t));
    adornment->place = place;
    adornment->surface = surface;
    adornment->opaque = true;
    adornment->filter = FSAPP_ADORNMENT_FILTER_LINEAR;
    make({change::CREATE, adornment});
    return adornment;
}

fsapp_adornment_t *fsapp_adornment_create_in_front(void)
{
    return create(FSAPP_ADORNMENT_IN_FRONT_OF_EVERYTHING, NULL);
}

fsapp_adornment_t *fsapp_adornment_create_in_front_of(struct fsapp_surface *surface)
{
    SDL_assert(surface);
    // The layout identifies a surface by its address (fsapp_snapshot_surface_t.id).
    return create(FSAPP_ADORNMENT_IN_FRONT_OF_SURFACE, surface);
}

fsapp_adornment_t *fsapp_adornment_create_behind(struct fsapp_surface *surface)
{
    SDL_assert(surface);
    return create(FSAPP_ADORNMENT_BEHIND_SURFACE, surface);
}

fsapp_adornment_t *fsapp_adornment_create_attached(struct fsapp_surface *surface, bool behind)
{
    return behind ? fsapp_adornment_create_behind(surface)
                  : fsapp_adornment_create_in_front_of(surface);
}

// Frees a list of copies (detached from their adornment, with the lock released).
static void free_copies(owned_copy *copy)
{
    while (copy != NULL) {
        owned_copy *next = copy->next;
        SDL_free(copy->pixels);
        SDL_free(copy);
        copy = next;
    }
}

// Detaches the adornment's copies that are taken in (their commit, or a newer one, has been
// uploaded, so no snapshot hands them over any more) and returns them, for free_copies once the
// lock is released. With the lock held.
static owned_copy *detach_taken_copies(fsapp_adornment_t *adornment)
{
    // Newest first: the first one taken and all after it are.
    owned_copy **link = &adornment->copies;
    while (*link != NULL && (*link)->commit > adornment->taken) {
        link = &(*link)->next;
    }
    owned_copy *taken = *link;
    *link = NULL;
    return taken;
}

// Frees the adornment and the copies it owns (no snapshot hands it over any more).
static void free_adornment(fsapp_adornment_t *adornment)
{
    free_copies(adornment->copies);
    SDL_free(adornment);
}

void fsapp_adornment_destroy(fsapp_adornment_t *adornment)
{
    if (adornment == NULL) {
        return;
    }
    make({change::DESTROY, adornment});
}

static void set_rect(fsapp_adornment_t *adornment, const SDL_Rect &rect, bool relative)
{
    change change = {change::RECT, adornment};
    change.rect = rect;
    change.relative = relative;
    make(change);
}

void fsapp_adornment_set_rect(fsapp_adornment_t *adornment, int x, int y, int width, int height)
{
    set_rect(adornment, {x, y, width, height}, false);
}

void fsapp_adornment_set_relative_rect(fsapp_adornment_t *adornment, int x, int y, int width,
                                       int height)
{
    SDL_assert(adornment->surface != NULL);
    set_rect(adornment, {x, y, width, height}, true);
}

void fsapp_adornment_set_opaque(fsapp_adornment_t *adornment, bool opaque)
{
    change change = {change::OPAQUE, adornment};
    change.opaque = opaque;
    make(change);
}

void fsapp_adornment_set_filter(fsapp_adornment_t *adornment, fsapp_adornment_filter_t filter)
{
    change change = {change::FILTER, adornment};
    change.filter = filter;
    make(change);
}

// Counts a commit of the content, and gives the adornment the copy (when it is one), which it owns
// from then on, and makes it.
static void commit(fsapp_adornment_t *adornment, content committed, owned_copy *copy)
{
    SDL_LockSpinlock(&g_adornments_lock);
    committed.commit = ++adornment->committed;
    owned_copy *taken = NULL;
    if (copy != NULL) {
        taken = detach_taken_copies(adornment);
        copy->commit = committed.commit;
        copy->next = adornment->copies;
        adornment->copies = copy;
    }
    SDL_UnlockSpinlock(&g_adornments_lock);
    free_copies(taken);
    change change = {change::COMMIT, adornment};
    change.committed = committed;
    make(change);
}

void fsapp_adornment_commit(fsapp_adornment_t *adornment, const void *pixels, int width, int height,
                            int stride, int damage_y, int damage_height)
{
    SDL_assert(pixels && width > 0 && height > 0);
    SDL_assert(stride >= width * 4 && stride % 4 == 0);
    SDL_assert(damage_y >= 0 && damage_height >= 0 && damage_y + damage_height <= height);
    commit(adornment, {pixels, width, height, stride, damage_y, damage_height, 0}, NULL);
}

void fsapp_adornment_commit_copy(fsapp_adornment_t *adornment, const void *pixels, int width,
                                 int height, int stride, fsapp_adornment_format_t format,
                                 int damage_y, int damage_height)
{
    SDL_assert(pixels && width > 0 && height > 0);
    SDL_assert(stride >= width * 4 && stride % 4 == 0);
    SDL_assert(damage_y >= 0 && damage_height >= 0 && damage_y + damage_height <= height);
    // Rows of width * 4 bytes, RGBA.
    owned_copy *copy = (owned_copy *)SDL_calloc(1, sizeof(owned_copy));
    copy->pixels = SDL_malloc((size_t)width * height * 4);
    uint8_t *to = (uint8_t *)copy->pixels;
    for (int y = 0; y < height; y++) {
        const uint8_t *from = (const uint8_t *)pixels + (size_t)y * stride;
        if (format == FSAPP_ADORNMENT_FORMAT_RGBA) {
            SDL_memcpy(to, from, (size_t)width * 4);
            to += (size_t)width * 4;
            continue;
        }
        for (int x = 0; x < width; x++, from += 4, to += 4) {
            to[0] = from[2];
            to[1] = from[1];
            to[2] = from[0];
            to[3] = from[3];
        }
    }
    commit(adornment, {copy->pixels, width, height, width * 4, damage_y, damage_height, 0}, copy);
}

bool fsapp_adornment_is_content_taken(fsapp_adornment_t *adornment)
{
    SDL_LockSpinlock(&g_adornments_lock);
    bool taken = adornment->taken == adornment->committed;
    SDL_UnlockSpinlock(&g_adornments_lock);
    return taken;
}

// ----------------------------------------------------------------------------

fsapp_adornment_changes_t *fsapp_adornment_end_ui_frame(void)
{
    if (g_ui_frame_changes.empty()) {
        return NULL;
    }
    fsapp_adornment_changes_t *changes = new fsapp_adornment_changes_t();
    changes->changes.swap(g_ui_frame_changes);
    return changes;
}

void fsapp_adornment_apply_changes(fsapp_adornment_changes_t *changes)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    if (changes == NULL) {
        return;
    }
    SDL_LockSpinlock(&g_adornments_lock);
    for (const change &change : changes->changes) {
        g_adornments_changed = apply_locked(change) || g_adornments_changed;
    }
    SDL_UnlockSpinlock(&g_adornments_lock);
    delete changes;
}

bool fsapp_adornment_has_changed(void)
{
    SDL_LockSpinlock(&g_adornments_lock);
    bool changed = g_adornments_changed;
    SDL_UnlockSpinlock(&g_adornments_lock);
    return changed;
}

// The new content of the adornment in an untaken snapshot's adornments (see
// fsapp_adornment_write_snapshot), or NULL when it has none there.
static const fsapp_snapshot_adornment_t *
find_untaken_content(const fsapp_snapshot_adornments_t *untaken, const fsapp_adornment_t *adornment)
{
    for (int i = 0; untaken != NULL && i < untaken->count; i++) {
        const fsapp_snapshot_adornment_t *entry = &untaken->adornments[i];
        if (entry->id == adornment) {
            return entry->content ? entry : NULL;
        }
    }
    return NULL;
}

// A snapshot entry's new content.
static content get_snapshot_content(const fsapp_snapshot_adornment_t *entry)
{
    return {entry->content,        entry->content_width,    entry->content_height,
            entry->content_stride, entry->content_damage_y, entry->content_damage_height,
            entry->content_commit};
}

static void set_snapshot_content(fsapp_snapshot_adornment_t *entry, const content &content)
{
    entry->content = content.pixels;
    entry->content_width = content.width;
    entry->content_height = content.height;
    entry->content_stride = content.stride;
    entry->content_damage_y = content.damage_y;
    entry->content_damage_height = content.damage_height;
    entry->content_commit = content.commit;
}

// Carries the new content of an adornment in an untaken snapshot over into its entry in the one
// being written (copy): kept when the entry has none newer, else combined with it (combine_damage).
static void carry_over_content(fsapp_snapshot_adornment_t *copy,
                               const fsapp_snapshot_adornment_t *older)
{
    content newer = get_snapshot_content(older);
    if (copy->content != NULL) {
        newer = get_snapshot_content(copy);
        combine_damage(get_snapshot_content(older), &newer);
    }
    set_snapshot_content(copy, newer);
}

// The surface in the layout's flat list, or NULL.
static const fsapp_snapshot_surface_t *find_surface(const fsapp_snapshot_layout_t *layout,
                                                    const void *id)
{
    for (int i = 0; i < layout->surface_count; i++) {
        if (layout->surfaces[i].id == id) {
            return &layout->surfaces[i];
        }
    }
    return NULL;
}

// The adornment's rectangle in pixels: a relative one turned into pixels with its surface in the
// layout (empty when the surface is not in its flat list).
static SDL_Rect get_rect(const fsapp_adornment_t *adornment, const fsapp_snapshot_layout_t *layout)
{
    if (!adornment->relative) {
        return adornment->rect;
    }
    // A linear search for each relative adornment: there are a few of them.
    const fsapp_snapshot_surface_t *surface = find_surface(layout, adornment->surface);
    if (surface == NULL) {
        return {0, 0, 0, 0};
    }
    const SDL_Rect &r = adornment->rect;
    fsapp_pixels_rectangle_t relative = {r.x, r.y, r.w, r.h};
    fsapp_pixels_rectangle_t device;
    // REVIEW: The relative rectangle's edges are rounded on their own, added to the surface's
    // rounded position, so at a fractional ratio an edge may be a pixel off the surface's buffer
    // pixel there (none at ratio 1, as every fsgui surface has).
    fsapp_pixels_get_device_rectangle(&relative, surface->ratio, &device);
    return {surface->x + device.x, surface->y + device.y, device.width, device.height};
}

void fsapp_adornment_write_snapshot(fsapp_snapshot_adornments_t *adornments,
                                    const fsapp_snapshot_layout_t *layout,
                                    const fsapp_snapshot_adornments_t *untaken)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    g_snapshot_adornments.clear();
    g_snapshot_destroyed.clear();
    // What an untaken snapshot hands over only once is carried over into this one (render thread
    // mode): its destroyed adornments first (each is handed over, and freed, once), and below its
    // new content and its change. This module owns these rules, as it owns combining commits.
    if (untaken != NULL) {
        g_snapshot_destroyed.assign(untaken->destroyed,
                                    untaken->destroyed + untaken->destroyed_count);
    }
    SDL_LockSpinlock(&g_adornments_lock);
    size_t kept = 0;
    for (fsapp_adornment_t *adornment : g_adornments) {
        if (adornment->destroyed) {
            // The drawing side deletes its texture and frees it (fsapp_adornment_on_uploaded).
            g_snapshot_destroyed.push_back(adornment);
            continue;
        }
        g_adornments[kept++] = adornment;
        fsapp_snapshot_adornment_t copy = {};
        copy.id = adornment;
        copy.place = adornment->place;
        copy.surface = adornment->surface;
        SDL_Rect rect = get_rect(adornment, layout);
        copy.x = rect.x;
        copy.y = rect.y;
        copy.width = rect.w;
        copy.height = rect.h;
        copy.opaque = adornment->opaque;
        copy.filter = adornment->filter;
        if (adornment->pending.pixels != NULL) {
            set_snapshot_content(&copy, adornment->pending);
            adornment->pending.pixels = NULL;
        }
        const fsapp_snapshot_adornment_t *older = find_untaken_content(untaken, adornment);
        if (older != NULL) {
            carry_over_content(&copy, older);
        }
        g_snapshot_adornments.push_back(copy);
    }
    g_adornments.resize(kept);
    adornments->changed = g_adornments_changed || (untaken != NULL && untaken->changed);
    g_adornments_changed = false;
    SDL_UnlockSpinlock(&g_adornments_lock);

    adornments->adornments = g_snapshot_adornments.data();
    adornments->count = (int)g_snapshot_adornments.size();
    adornments->destroyed = g_snapshot_destroyed.data();
    adornments->destroyed_count = (int)g_snapshot_destroyed.size();
}

void fsapp_adornment_on_uploaded(const fsapp_snapshot_adornments_t *adornments)
{
    FSAPP_MAINTHREAD_ASSERT_DRAWING_SIDE();
    int64_t now_ns = FS_IsTraceEnabled() ? (int64_t)SDL_GetTicksNS() : 0;
    // The copies taken in, freed once the lock is released.
    owned_copy *taken = NULL;
    SDL_LockSpinlock(&g_adornments_lock);
    // An adornment destroyed since this snapshot is still alive (it is freed only after a later
    // snapshot has handed it over as destroyed), so its content can still be marked taken. The
    // commit is the snapshot's, not the adornment's latest: with a render thread, a newer commit
    // may already be in the next snapshot, not taken in yet.
    for (int i = 0; i < adornments->count; i++) {
        const fsapp_snapshot_adornment_t *adornment = &adornments->adornments[i];
        if (adornment->content && adornment->content_commit > adornment->id->taken) {
            adornment->id->taken = adornment->content_commit;
            owned_copy *copies = detach_taken_copies(adornment->id);
            if (copies != NULL) {
                owned_copy *last = copies;
                while (last->next != NULL) {
                    last = last->next;
                }
                last->next = taken;
                taken = copies;
            }
        }
        if (adornment->content && now_ns != 0) {
            FS_TraceValue values[] = {{"commit", (int64_t)adornment->content_commit},
                                      {"rows", adornment->content_damage_height}};
            FS_AddTraceInstantWithValues("adornment content taken in", now_ns, FS_TRACE_NO_FRAME,
                                         values, 2);
        }
    }
    SDL_UnlockSpinlock(&g_adornments_lock);
    free_copies(taken);
    // The destroyed adornments are handed over once, with the snapshot of the frame that follows
    // (carried over by fsapp_adornment_write_snapshot while the drawing side has not taken it).
    for (int i = 0; i < adornments->destroyed_count; i++) {
        free_adornment(adornments->destroyed[i]);
    }
}

void fsapp_adornment_quit(const fsapp_snapshot_adornments_t *untaken)
{
    FSAPP_MAINTHREAD_ASSERT_HOST_WINDOW_SIDE();
    // REVIEW: The owners keep their pointers to the adornments freed here (fsemu's performance
    // graph does, until its next frame hook, which never comes); nothing uses them after the main
    // loop has ended today. An owner that outlives the loop would need to be told.
    // The ones handed over as destroyed with a snapshot that the drawing side took have been freed
    // by it (fsapp_adornment_on_uploaded); those in a snapshot it never took (render thread mode)
    // are freed here.
    int untaken_count = untaken != NULL ? untaken->destroyed_count : 0;
    for (int i = 0; i < untaken_count; i++) {
        free_adornment(untaken->destroyed[i]);
    }
    g_snapshot_adornments.clear();
    g_snapshot_destroyed.clear();
    SDL_LockSpinlock(&g_adornments_lock);
    int count = (int)g_adornments.size();
    for (fsapp_adornment_t *adornment : g_adornments) {
        free_adornment(adornment);
    }
    g_adornments.clear();
    g_adornments_changed = false;
    SDL_UnlockSpinlock(&g_adornments_lock);
    if (count + untaken_count > 0) {
        SDL_Log("Freed %d adornment(s) left when the main loop ended", count + untaken_count);
    }
}
