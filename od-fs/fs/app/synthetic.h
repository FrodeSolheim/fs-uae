/*
 * Synthetic input (GLOSSARY.md): SDL events built as SDL sends them for real devices and pushed
 * into SDL's queue (SDL_PushEvent), so that they go the real way through the main thread's event
 * handling (the shortcuts, routing, focus, navigation and the emulation's input). Shared by the
 * test input (FSAPP_TEST_INPUT, fs/app/testaids.h) and the automation channel's sdl commands
 * (fs/app/automation-input.h).
 *
 * Pushed events do not change SDL's own state (SDL_GetModState, SDL_GetMouseState), so nothing that
 * synthetic input must reach may poll it. The functions keep no state of their own but the host
 * window's ID: the caller keeps which keys it holds down (the modifiers), and the mouse's position,
 * buttons and clicks, on one thread. Any thread.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSAPP_SYNTHETIC_H
#define FSAPP_SYNTHETIC_H

#include <SDL3/SDL.h>
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

// The host window's ID, which the events carry (windowID), as real ones do: set on the main thread
// when the window has been made (0 before), read on any thread.
void fsapp_synthetic_set_host_window_id(SDL_WindowID window_id);
SDL_WindowID fsapp_synthetic_get_host_window_id(void);

// The modifier bit of a modifier key (SDL_KMOD_LSHIFT for SDL_SCANCODE_LSHIFT), or SDL_KMOD_NONE.
SDL_Keymod fsapp_synthetic_get_modifier(SDL_Scancode scancode);

// Pushes a key's press or release (SDL_EVENT_KEY_DOWN or SDL_EVENT_KEY_UP), for the host window:
// the keycode from the scancode (SDL_GetKeyFromScancode, unmodified), and the modifiers the caller
// holds down (*modifiers), which are updated first, as SDL does, so that a modifier's press has its
// own bit and its release does not. Returns false when SDL could not push it.
bool fsapp_synthetic_push_key(SDL_Scancode scancode, bool down, SDL_Keymod *modifiers);

// Pushes text typed (SDL_EVENT_TEXT_INPUT), for the host window, as SDL sends it while text input
// is on, in one event (SDL3's text events have no size limit). SDL copies the event, not the text:
// the text must stay valid until the main thread has handled the event. Returns false when SDL
// could not push it.
bool fsapp_synthetic_push_text(const char *text);

// Pushes the input method's composition (SDL_EVENT_TEXT_EDITING; empty when it ends), with its
// cursor at its end, as fsapp_synthetic_push_text does text.
bool fsapp_synthetic_push_text_editing(const char *text);

// Pushes the mouse's motion (SDL_EVENT_MOUSE_MOTION) for the host window: to a position in window
// coordinates (as SDL gives real ones; fsapp converts them to pixels when it handles the event),
// with the relative motion (xrel, yrel: what the emulation's mouse takes) and the buttons held
// (SDL_BUTTON_MASK bits). which is 0 (SDL_GLOBAL_MOUSE_ID), as for a real mouse outside relative
// mouse mode; nothing filters on it. Returns false when SDL could not push it.
bool fsapp_synthetic_push_mouse_motion(float x, float y, float xrel, float yrel,
                                       SDL_MouseButtonFlags state);

// Pushes a mouse button's press or release (SDL_EVENT_MOUSE_BUTTON_DOWN or _UP) for the host
// window, at a position in window coordinates, with its click count (1, or 2 for a double click;
// fs/app/clicks.h counts them as SDL does). Returns false when SDL could not push it.
bool fsapp_synthetic_push_mouse_button(Uint8 button, bool down, Uint8 clicks, float x, float y);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_SYNTHETIC_H */
