/*
 * Synthetic input: SDL events built as SDL sends them (see fs/app/synthetic.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/app/synthetic.h"

#include <SDL3/SDL.h>

// The host window's ID (an SDL_WindowID), set on the main thread and read on any.
static SDL_AtomicU32 g_host_window_id;

void fsapp_synthetic_set_host_window_id(SDL_WindowID window_id)
{
    SDL_SetAtomicU32(&g_host_window_id, window_id);
}

SDL_WindowID fsapp_synthetic_get_host_window_id(void)
{
    return SDL_GetAtomicU32(&g_host_window_id);
}

SDL_Keymod fsapp_synthetic_get_modifier(SDL_Scancode scancode)
{
    switch (scancode) {
    case SDL_SCANCODE_LSHIFT:
        return SDL_KMOD_LSHIFT;
    case SDL_SCANCODE_RSHIFT:
        return SDL_KMOD_RSHIFT;
    case SDL_SCANCODE_LCTRL:
        return SDL_KMOD_LCTRL;
    case SDL_SCANCODE_RCTRL:
        return SDL_KMOD_RCTRL;
    case SDL_SCANCODE_LALT:
        return SDL_KMOD_LALT;
    case SDL_SCANCODE_RALT:
        return SDL_KMOD_RALT;
    case SDL_SCANCODE_LGUI:
        return SDL_KMOD_LGUI;
    case SDL_SCANCODE_RGUI:
        return SDL_KMOD_RGUI;
    default:
        return SDL_KMOD_NONE;
    }
}

bool fsapp_synthetic_push_key(SDL_Scancode scancode, bool down, SDL_Keymod *modifiers)
{
    SDL_Keymod modifier = fsapp_synthetic_get_modifier(scancode);
    if (down) {
        *modifiers |= modifier;
    } else {
        *modifiers &= ~modifier;
    }
    SDL_Event event;
    SDL_zero(event);
    event.type = down ? SDL_EVENT_KEY_DOWN : SDL_EVENT_KEY_UP;
    event.key.timestamp = SDL_GetTicksNS();
    event.key.windowID = fsapp_synthetic_get_host_window_id();
    event.key.scancode = scancode;
    event.key.key = SDL_GetKeyFromScancode(scancode, SDL_KMOD_NONE, false);
    event.key.mod = *modifiers;
    event.key.down = down;
    return SDL_PushEvent(&event);
}

bool fsapp_synthetic_push_text(const char *text)
{
    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_EVENT_TEXT_INPUT;
    event.text.timestamp = SDL_GetTicksNS();
    event.text.windowID = fsapp_synthetic_get_host_window_id();
    event.text.text = text;
    return SDL_PushEvent(&event);
}

bool fsapp_synthetic_push_text_editing(const char *text)
{
    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_EVENT_TEXT_EDITING;
    event.edit.timestamp = SDL_GetTicksNS();
    event.edit.windowID = fsapp_synthetic_get_host_window_id();
    event.edit.text = text;
    event.edit.start = (Sint32)SDL_utf8strlen(text);
    event.edit.length = 0;
    return SDL_PushEvent(&event);
}

bool fsapp_synthetic_push_mouse_motion(float x, float y, float xrel, float yrel,
                                       SDL_MouseButtonFlags state)
{
    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_EVENT_MOUSE_MOTION;
    event.motion.timestamp = SDL_GetTicksNS();
    event.motion.windowID = fsapp_synthetic_get_host_window_id();
    event.motion.state = state;
    event.motion.x = x;
    event.motion.y = y;
    event.motion.xrel = xrel;
    event.motion.yrel = yrel;
    return SDL_PushEvent(&event);
}

bool fsapp_synthetic_push_mouse_button(Uint8 button, bool down, Uint8 clicks, float x, float y)
{
    SDL_Event event;
    SDL_zero(event);
    event.type = down ? SDL_EVENT_MOUSE_BUTTON_DOWN : SDL_EVENT_MOUSE_BUTTON_UP;
    event.button.timestamp = SDL_GetTicksNS();
    event.button.windowID = fsapp_synthetic_get_host_window_id();
    event.button.button = button;
    event.button.down = down;
    event.button.clicks = clicks;
    event.button.x = x;
    event.button.y = y;
    return SDL_PushEvent(&event);
}
