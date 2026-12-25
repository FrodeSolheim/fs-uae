/*
 * The shortcut registry (fs/app/shortcuts.h, which describes the rules).
 *
 * Copyright (c) 2026 Frode Solheim
 */

#include "fs/app/shortcuts.h"

#include <bitset>
#include <vector>

namespace
{

struct registration {
    int id;
    uint32_t key;
    uint16_t modifiers;
    void *data;
    unsigned flags;
};

// A key down as a shortcut, and the registration its press hit.
struct held_key {
    uint32_t key;
    int id;
};

} // namespace

struct fsapp_shortcuts {
    std::vector<registration> registrations;
    std::vector<held_key> held;
    int last_id = 0;
    // The modifier key (0 for none) and the modifiers it adds; whether it is held, and whether
    // another key was pressed while it was.
    uint32_t modifier_key = 0;
    uint16_t modifier_key_modifiers = 0;
    bool modifier_key_down = false;
    bool modifier_key_used = false;
    uint16_t ignored_modifiers = 0;
};

fsapp_shortcuts_t *fsapp_shortcuts_create(void)
{
    return new fsapp_shortcuts;
}

void fsapp_shortcuts_destroy(fsapp_shortcuts_t *shortcuts)
{
    delete shortcuts;
}

int fsapp_shortcuts_add(fsapp_shortcuts_t *shortcuts, uint32_t key, uint16_t modifiers, void *data)
{
    for (const registration &r : shortcuts->registrations) {
        if (r.key == key && r.modifiers == modifiers) {
            return 0;
        }
    }
    int id = ++shortcuts->last_id;
    shortcuts->registrations.push_back({id, key, modifiers, data, 0});
    return id;
}

bool fsapp_shortcuts_set_flags(fsapp_shortcuts_t *shortcuts, int id, unsigned flags)
{
    for (registration &r : shortcuts->registrations) {
        if (r.id == id) {
            r.flags = flags;
            return true;
        }
    }
    return false;
}

void fsapp_shortcuts_set_modifier_key(fsapp_shortcuts_t *shortcuts, uint32_t key,
                                      uint16_t modifiers)
{
    shortcuts->modifier_key = key;
    shortcuts->modifier_key_modifiers = modifiers;
    shortcuts->modifier_key_down = false;
}

void fsapp_shortcuts_set_ignored_modifiers(fsapp_shortcuts_t *shortcuts, uint16_t modifiers)
{
    shortcuts->ignored_modifiers = modifiers;
}

bool fsapp_shortcuts_remove(fsapp_shortcuts_t *shortcuts, int id)
{
    for (size_t i = 0; i < shortcuts->registrations.size(); i++) {
        if (shortcuts->registrations[i].id == id) {
            shortcuts->registrations.erase(shortcuts->registrations.begin() + i);
            return true;
        }
    }
    return false;
}

static const registration *find_registration(const fsapp_shortcuts_t *shortcuts, int id)
{
    for (const registration &r : shortcuts->registrations) {
        if (r.id == id) {
            return &r;
        }
    }
    return nullptr;
}

// The registration a press hits, or NULL.
static const registration *find_match(const fsapp_shortcuts_t *shortcuts, uint32_t key,
                                      uint16_t modifiers, bool emulation_input)
{
    const registration *best = nullptr;
    size_t best_count = 0;
    for (const registration &r : shortcuts->registrations) {
        if (r.key != key || (modifiers & r.modifiers) != r.modifiers) {
            continue;
        }
        if ((r.flags & FSAPP_SHORTCUTS_EMULATION_INPUT) && !emulation_input) {
            continue;
        }
        size_t count = std::bitset<16>(r.modifiers).count();
        if (best == nullptr || count > best_count) {
            best = &r;
            best_count = count;
        }
    }
    return best;
}

static void set_hit(const fsapp_shortcuts_t *shortcuts, int id, bool activated,
                    fsapp_shortcuts_hit_t *hit)
{
    const registration *r = find_registration(shortcuts, id);
    hit->consumed = true;
    hit->activated = activated;
    hit->id = r != nullptr ? r->id : 0;
    hit->data = r != nullptr ? r->data : nullptr;
}

// The modifier key's press, repeats and release: consumed, and its own shortcut activated on the
// release when no other key was pressed while it was held.
static void handle_modifier_key(fsapp_shortcuts_t *shortcuts, bool down, bool repeat,
                                bool emulation_input, fsapp_shortcuts_hit_t *hit)
{
    const registration *own = find_match(shortcuts, shortcuts->modifier_key, 0, emulation_input);
    bool activated = false;
    if (down) {
        if (!repeat) {
            shortcuts->modifier_key_down = true;
            shortcuts->modifier_key_used = false;
        }
    } else {
        activated = shortcuts->modifier_key_down && !shortcuts->modifier_key_used && own;
        shortcuts->modifier_key_down = false;
    }
    set_hit(shortcuts, own != nullptr ? own->id : 0, activated, hit);
}

void fsapp_shortcuts_handle_key(fsapp_shortcuts_t *shortcuts, uint32_t key, uint16_t modifiers,
                                bool down, bool repeat, bool emulation_input,
                                fsapp_shortcuts_hit_t *hit)
{
    *hit = {};
    if (shortcuts->modifier_key != 0 && key == shortcuts->modifier_key) {
        handle_modifier_key(shortcuts, down, repeat, emulation_input, hit);
        return;
    }
    modifiers &= (uint16_t)~shortcuts->ignored_modifiers;
    if (shortcuts->modifier_key_down) {
        modifiers |= shortcuts->modifier_key_modifiers;
    }
    for (size_t i = 0; i < shortcuts->held.size(); i++) {
        if (shortcuts->held[i].key == key) {
            // REVIEW: A guess: the release (and repeats) of a shortcut's key are consumed too, so
            // that neither the Amiga nor a surface sees a release without its press.
            const registration *r = find_registration(shortcuts, shortcuts->held[i].id);
            bool repeats = r != nullptr && (r->flags & FSAPP_SHORTCUTS_REPEATS);
            set_hit(shortcuts, shortcuts->held[i].id, down && repeat && repeats, hit);
            if (!down) {
                shortcuts->held.erase(shortcuts->held.begin() + i);
            }
            return;
        }
    }
    if (!down || repeat) {
        return;
    }
    const registration *r = find_match(shortcuts, key, modifiers, emulation_input);
    if (r != nullptr) {
        shortcuts->held.push_back({key, r->id});
        set_hit(shortcuts, r->id, true, hit);
    } else if (shortcuts->modifier_key_down) {
        // With the modifier key held, a key that is no shortcut goes nowhere either.
        shortcuts->held.push_back({key, 0});
        set_hit(shortcuts, 0, false, hit);
    }
    if (shortcuts->modifier_key_down) {
        shortcuts->modifier_key_used = true;
    }
}
