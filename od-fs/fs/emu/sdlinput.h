#ifndef FSEMU_SDLINPUT_H
#define FSEMU_SDLINPUT_H

#include <SDL3/SDL.h>

#include "fs/emu/common.h"
#include "fs/emu/sdl.h"

#ifdef __cplusplus
extern "C" {
#endif

void fsemu_sdlinput_init(void);
void fsemu_sdlinput_work(void);

bool fsemu_sdlinput_handle_event(SDL_Event *event);

// Whether gamepads and joysticks work while none of the program's windows has keyboard focus:
// FSEMU_SDLINPUT_BACKGROUND_DEFAULT is as SDL's environment variable
// SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS says (they do not when it is not set), and the others come
// before the variable.
typedef enum {
    FSEMU_SDLINPUT_BACKGROUND_DEFAULT = -1,
    FSEMU_SDLINPUT_BACKGROUND_OFF = 0,
    FSEMU_SDLINPUT_BACKGROUND_ON = 1,
} fsemu_sdlinput_background_t;

// Applies at once, also before fsemu_sdlinput_init. Any thread.
void fsemu_sdlinput_set_controllers_in_background(fsemu_sdlinput_background_t in_background);

// What FSEMU_SDLINPUT_BACKGROUND_DEFAULT stands for, whatever is set. Any thread.
bool fsemu_sdlinput_get_default_controllers_in_background(void);

void fsemu_sdlinput_add_controller(SDL_Gamepad *sdl_controller);

#ifdef __cplusplus
}
#endif

#endif /* FSEMU_SDLINPUT_H */
