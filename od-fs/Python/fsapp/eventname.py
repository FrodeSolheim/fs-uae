from enum import StrEnum


class EventName(StrEnum):
    # A file dropped on the host window, its path as strdata, and a drag's position and end
    # (fs/app/drop.h).
    FSAPP_DROP_FILE = "FSAPP_DROP_FILE"
    FSAPP_DROP_POSITION = "FSAPP_DROP_POSITION"
    FSAPP_DROP_COMPLETE = "FSAPP_DROP_COMPLETE"
    FSAPP_GAMEPAD_NAME = "FSAPP_GAMEPAD_NAME"
    FSAPP_JOYSTICK_NAME = "FSAPP_JOYSTICK_NAME"
    FSAPP_KEYBOARD_NAME = "FSAPP_KEYBOARD_NAME"
    FSAPP_MOUSE_NAME = "FSAPP_MOUSE_NAME"
    # The drawing side dropped the emulation surface's pass chain (shaders) that failed, a short
    # reason as strdata (fs/app/chain.h).
    FSAPP_STREAMED_CHAIN_FAILED = "FSAPP_STREAMED_CHAIN_FAILED"
    # The system's theme changed, the new SDL_SystemTheme as intdata (fsapp/systemtheme.py).
    FSAPP_SYSTEM_THEME_CHANGED = "FSAPP_SYSTEM_THEME_CHANGED"
    SDL_EVENT_GAMEPAD_ADDED = "SDL_EVENT_GAMEPAD_ADDED"
    SDL_EVENT_GAMEPAD_REMAPPED = "SDL_EVENT_GAMEPAD_REMAPPED"
    SDL_EVENT_GAMEPAD_REMOVED = "SDL_EVENT_GAMEPAD_REMOVED"
    SDL_EVENT_JOYSTICK_ADDED = "SDL_EVENT_JOYSTICK_ADDED"
    SDL_EVENT_JOYSTICK_REMOVED = "SDL_EVENT_JOYSTICK_REMOVED"
