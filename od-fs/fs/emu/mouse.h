#ifndef FSEMU_MOUSE_H
#define FSEMU_MOUSE_H

#include <stdbool.h>

#include "fs/emu/common.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * Initializes the mouse subsystem. Note, this is a higher-level subsystem,
 * the actual mouse input is handled by the fsemu_input and/or fsemu_window.
 */
void fsemu_mouse_init_module(void);

/**
 * Returns true if the mouse cursor is (or will be) captured.
 */
bool fsemu_mouse_captured(void);

/**
 * This function does not actually capture the mouse. Instead, it just sets
 * a flag, and the window driver will (at some point) check if the mouse
 * should be captured or released, compare with the actual state, and do the
 * actual capture/release if needed.
 */
void fsemu_mouse_set_captured(bool captured);

// Whether an emulation session grabs the input when it starts (initial_input_grab): on until set.
// The main loop asks fsapp for the grab (fsapp_input_request_grab) when a session starts running,
// which fsapp ignores while the host window does not have the focus. Any thread.
void fsemu_mouse_set_initial_grab(bool initial_grab);
bool fsemu_mouse_get_initial_grab(void);
void fsemu_mouse_toggle_captured(void);

void fsemu_mouse_add_devices(void);

extern int fsemu_mouse_log_level;

#ifdef FSEMU_INTERNAL

#define fsemu_mouse_log(format, ...)                                                               \
    FS_LOG_INFO(fsemu_mouse_log_level, "[FSE] [MOU]", format, ##__VA_ARGS__)

#define fsemu_mouse_log_debug(format, ...)                                                         \
    FS_LOG_DEBUG(fsemu_mouse_log_level, "[FSE] [MOU]", format, ##__VA_ARGS__)

#if 0

void fsemu_mouse_handle_position(int window_x, int window_y);
void fsemu_mouse_handle_click(int button,
                              int state,
                              int window_x,
                              int window_y);
#endif

typedef struct fsemu_mouse_event {
    int pressed;
    int released;
    bool moved;
    int x;
    int y;
    int rel_x;
    int rel_y;

    // bool buttons[4];
    // deprecated:
    int button;
    int state;
} fsemu_mouse_event_t;

bool fsemu_mouse_handle_mouse(fsemu_mouse_event_t *event);

enum {
    // Make sure to keep these in the same order as in fsemu-inputdevice.
    FSEMU_MOUSE_BEFORE_FIRST_BUTTON,
    FSEMU_MOUSE_LEFT,
    FSEMU_MOUSE_MIDDLE,
    FSEMU_MOUSE_RIGHT,
    FSEMU_MOUSE_X,
    FSEMU_MOUSE_XNEG,
    FSEMU_MOUSE_XPOS,
    FSEMU_MOUSE_Y,
    FSEMU_MOUSE_YNEG,
    FSEMU_MOUSE_YPOS,
};

#endif // FSEMU_INTERNAL

#ifdef __cplusplus
}
#endif

#endif /* FSEMU_MOUSE_H */
