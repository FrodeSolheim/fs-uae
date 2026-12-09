#ifndef FSEMU_EVENTS_H
#define FSEMU_EVENTS_H

#include "fs/emu/common.h"
#include "fs/emu/types.h"

#ifdef __cplusplus
extern "C" {
#endif

bool fsemu_handle_sdl_event(SDL_Event *event);

#ifdef __cplusplus
}
#endif

#endif /* FSEMU_EVENTS_H */
