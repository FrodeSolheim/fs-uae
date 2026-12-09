#ifndef FSEMU_CONTROL_H
#define FSEMU_CONTROL_H

#include <stdbool.h>

#include "fs/log.h"
#include "fs/emu/config.h"

#ifdef __cplusplus
extern "C" {
#endif

void fsemu_control_quit(void);

// Whether the emulation is paused; any thread. False while quitting, so that a pause loop asking it
// ends.
bool fsemu_control_is_paused(void);
// Main thread only.
void fsemu_control_set_paused(bool paused);

// The app event (fs/app/events.h) pushed for the UI thread when the pause state changes, from any
// source (the Mod+P shortcut, the test actions, the UI), with intdata 1 when paused and 0 when not
// (Python's fsemu.pause).
#define FSEMU_CONTROL_PAUSED_EVENT "FSEMU_PAUSED"
void fsemu_control_toggle_paused(void);

bool fsemu_control_warp(void);
void fsemu_control_set_warp(bool warp);
void fsemu_control_toggle_warp(void);

// Alias for function in savestate module.
void fsemu_control_load_state(int slot);

// Alias for function in savestate module.
void fsemu_control_save_state(int slot);

bool fsemu_control_soft_reset_allowed(void);
void fsemu_control_set_soft_reset_allowed(bool allowed);

bool fsemu_control_hard_reset_allowed(void);
void fsemu_control_set_hard_reset_allowed(bool allowed);

#define fsemu_control_log(format, ...) SDL_Log("[FSE] [CTL] " format, ##__VA_ARGS__)

#ifdef FSEMU_INTERNAL

void fsemu_control_set_paused_internal(bool paused);

void fsemu_control_set_warp_internal(bool warping);

#endif

#ifdef __cplusplus
}
#endif

#endif /* FSEMU_CONTROL_H */
