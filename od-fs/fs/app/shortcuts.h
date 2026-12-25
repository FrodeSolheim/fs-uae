/*
 * The shortcut registry: FS-UAE's shortcuts, looked up for each key event before routing
 * (fs/app/routing.h), so that a shortcut is consumed and reaches neither a surface nor the Amiga.
 *
 * A pure unit with no SDL, clock, thread or other module, so that its tests (od-fs/tests/fsapp)
 * compile its source file alone. Keys are SDL3's keycodes (SDL_Keycode) and modifiers SDL3's
 * modifier bits (SDL_Keymod). The caller keeps what a shortcut does (a callback) as the data of its
 * registration.
 *
 * The rules:
 *
 * - A press hits a registration with its key whose modifiers are all down; other modifiers are
 *   ignored. Of several, the one with the most modifiers wins.
 * - The press, its repeats and its release are consumed. A key whose press was not consumed is not
 *   consumed until it is released, also when its modifiers come down meanwhile.
 * - The press activates the shortcut; its repeats do too when it repeats (FSAPP_SHORTCUTS_REPEATS).
 * - A shortcut for the emulation (FSAPP_SHORTCUTS_EMULATION_INPUT) is only looked for while the
 *   emulation has the input (fsapp_shortcuts_handle_key's emulation_input), so that its key goes
 *   where it would without it otherwise (Cmd+Left to a text field on macOS).
 * - A modifier key (F12, fsapp_shortcuts_set_modifier_key) adds its modifiers (Mod) while it is
 *   held, so F12+G is Mod+G. Every key pressed while it is held is consumed, shortcut or not. Its
 *   own shortcut (the key with no modifiers) is activated on its release, and only when no other
 *   key was pressed while it was held. The modifier key, its repeats and its release are consumed.
 * - Ignored modifiers (fsapp_shortcuts_set_ignored_modifiers: Mod, in full keyboard emulation) are
 *   taken as up, so their keys reach the Amiga and the modifier key is the only way to a shortcut.
 *
 * Copyright (c) 2026 Frode Solheim
 */

#ifndef FSAPP_SHORTCUTS_H
#define FSAPP_SHORTCUTS_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct fsapp_shortcuts fsapp_shortcuts_t;

// What a key event hit.
typedef struct fsapp_shortcuts_hit {
    // The key event belongs to a shortcut and goes nowhere else.
    bool consumed;
    // The shortcut's press, or a repeat of a shortcut that repeats (not the release): run it.
    bool activated;
    // The registration and its data (0 and NULL if it was removed while the key was down).
    int id;
    void *data;
} fsapp_shortcuts_hit_t;

// Creates an empty registry.
fsapp_shortcuts_t *fsapp_shortcuts_create(void);

void fsapp_shortcuts_destroy(fsapp_shortcuts_t *shortcuts);

// Registers a shortcut: the key with the modifiers that must be down (Mod is decided by the caller:
// Left Alt, or Left GUI on macOS). Returns its id (above 0), or 0 when the key is already
// registered with the same modifiers.
int fsapp_shortcuts_add(fsapp_shortcuts_t *shortcuts, uint32_t key, uint16_t modifiers, void *data);

// A registration's flags (fsapp_shortcuts_set_flags).
enum {
    // The key's repeats activate the shortcut again.
    FSAPP_SHORTCUTS_REPEATS = 1 << 0,
    // Only while the emulation has the input.
    FSAPP_SHORTCUTS_EMULATION_INPUT = 1 << 1,
};

// Sets a registration's flags (none until set). Returns false for an unknown id.
bool fsapp_shortcuts_set_flags(fsapp_shortcuts_t *shortcuts, int id, unsigned flags);

// Makes key a modifier key that adds modifiers while it is held (the rules above), or none for key
// 0 (the default).
void fsapp_shortcuts_set_modifier_key(fsapp_shortcuts_t *shortcuts, uint32_t key,
                                      uint16_t modifiers);

// The modifiers taken as up when a press is looked up (0, the default, for none).
void fsapp_shortcuts_set_ignored_modifiers(fsapp_shortcuts_t *shortcuts, uint16_t modifiers);

// Unregisters a shortcut; its key, if down, stays consumed until released. Returns false for an
// unknown id.
bool fsapp_shortcuts_remove(fsapp_shortcuts_t *shortcuts, int id);

// Looks up a key event (pressed, with repeat for the host's key repeat, or released) with the
// modifiers down, while the emulation has the input or not, and writes what it hit to hit.
void fsapp_shortcuts_handle_key(fsapp_shortcuts_t *shortcuts, uint32_t key, uint16_t modifiers,
                                bool down, bool repeat, bool emulation_input,
                                fsapp_shortcuts_hit_t *hit);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_SHORTCUTS_H */
