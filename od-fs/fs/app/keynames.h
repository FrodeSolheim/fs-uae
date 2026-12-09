/*
 * The automation channel's key names (od-fs/Docs/Development/Automation channel.md): SDL3's
 * scancodes by the lowercase suffixes of their SDL_SCANCODE_* names (a, return, lshift, f12,
 * kp_enter), the physical keys, whatever the keyboard layout. SDL's own names ("Return", "Left
 * Shift", "Keypad Enter", SDL_GetScancodeName) are for people and are not these.
 *
 * A pure unit: no SDL or other module (the scancodes are SDL3's values, which are USB HID usage
 * numbers; od-fs/tests/fsapp/test_keynames.py checks them against SDL3's header).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSAPP_KEYNAMES_H
#define FSAPP_KEYNAMES_H

#ifdef __cplusplus
extern "C" {
#endif

// The scancode (an SDL_Scancode) of the key name, looked up without regard to case, or 0
// (SDL_SCANCODE_UNKNOWN) for a name that is not one (and for NULL). Any thread.
int fsapp_keynames_find_scancode(const char *name);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_KEYNAMES_H */
