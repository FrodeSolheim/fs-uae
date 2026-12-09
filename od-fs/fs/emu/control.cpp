#define FSEMU_INTERNAL
#include "fs/emu/control.h"

#include "fs/app/events.h"
#include "fs/emu/action.h"
#include "fs/emu/savestate.h"
// FIXME: Merge quit into control module
#include "fs/emu/quit.h"

static struct {
    // Read on any thread (fsemu_control_is_paused); set on the main thread.
    SDL_AtomicInt paused;
    bool warping;
    bool soft_reset_allowed;
    bool hard_reset_allowed;
} fsemu_control;

void fsemu_control_quit(void)
{
    fsemu_quit_maybe();
}

bool fsemu_control_is_paused(void)
{
    if (fsemu_quit_check()) {
        return false;
    }
    return SDL_GetAtomicInt(&fsemu_control.paused) != 0;
}

void fsemu_control_set_paused(bool paused)
{
    if (fsemu_control_warp()) {
        // For now at least, disable warp when pausing, it probably makes
        // sense to resume from pause in normal speed.
        fsemu_action_post_from_main(FSEMU_ACTION_WARP_DISABLE);
    }
    fsemu_action_post_from_main(paused ? FSEMU_ACTION_PAUSE_ENABLE : FSEMU_ACTION_PAUSE_DISABLE);
}

void fsemu_control_toggle_paused(void)
{
    fsemu_control_set_paused(!fsemu_control_is_paused());
}

bool fsemu_control_warp(void)
{
    return fsemu_control.warping;
}

void fsemu_control_set_warp(bool warping)
{
    if (fsemu_control_is_paused()) {
        // For now at least, disable pause when enabling warp
        fsemu_action_post_from_main(FSEMU_ACTION_PAUSE_DISABLE);
    }
    fsemu_action_post_from_main(warping ? FSEMU_ACTION_WARP_ENABLE : FSEMU_ACTION_WARP_DISABLE);
}

void fsemu_control_toggle_warp(void)
{
    fsemu_control_set_warp(!fsemu_control_warp());
}

void fsemu_control_load_state(int slot)
{
    fsemu_savestate_load(slot);
}

void fsemu_control_save_state(int slot)
{
    fsemu_savestate_save(slot);
}

void fsemu_control_set_paused_internal(bool paused)
{
    fsemu_control_log("set_paused_internal paused=%d\n", paused);
    if (SDL_SetAtomicInt(&fsemu_control.paused, paused ? 1 : 0) != (paused ? 1 : 0)) {
        fsapp_events_push_int(FSEMU_CONTROL_PAUSED_EVENT, paused ? 1 : 0);
    }
}

void fsemu_control_set_warp_internal(bool warping)
{
    fsemu_control.warping = warping;
}

bool fsemu_control_soft_reset_allowed(void)
{
    return fsemu_control.soft_reset_allowed;
}

void fsemu_control_set_soft_reset_allowed(bool allowed)
{
    fsemu_control.soft_reset_allowed = allowed;
}

bool fsemu_control_hard_reset_allowed(void)
{
    return fsemu_control.hard_reset_allowed;
}

void fsemu_control_set_hard_reset_allowed(bool allowed)
{
    fsemu_control.hard_reset_allowed = allowed;
}
