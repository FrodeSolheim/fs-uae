/*
 * fsapp's start-up, the host window's events, shortcuts and quitting.
 *
 * Copyright (c) 2025-2026 Frode Solheim
 */

#ifndef FSAPP_MAIN_H
#define FSAPP_MAIN_H

#ifdef __cplusplus
extern "C" {
#endif

#include <SDL3/SDL.h>
#include <stdbool.h>
#include <stdint.h>

#include "fs/app/channel.h"
#include "fs/app/window.h"

extern uint32_t SDL_EVENT_FSAPP_WINDOW;
extern uint32_t SDL_EVENT_FSAPP_CUSTOM;

bool fsapp_main_init(int argc, char *argv[], int *error);

// Sends Python's output to the log (fsapp/log.py): sys.stdout and sys.stderr hand their lines to
// it, and the root logger's handler the logging module's records. Call it on the thread that
// initialised Python, right after Python is initialised and its path set, before any other of the
// program's Python code is imported. Returns false (and logs why) if it could not.
bool fsapp_main_install_python_log(void);

// fsapp's handling of an event the shortcut registry did not consume (window operations, quitting),
// after routing (fs/app/input.h), and its raw copy for the UI thread when copy_for_ui is set.
void fsapp_main_handle_event(SDL_Event *event, bool copy_for_ui);

void fsapp_main_handle_dialog_result(void);

// The system's theme (light or dark, SDL_SystemTheme), for the UI thread. SDL_GetSystemTheme may
// only be called on the main thread, so fsapp reads it there when it starts (fsapp_main_init) and
// when SDL says it has changed (SDL_EVENT_SYSTEM_THEME_CHANGED), keeps it for
// _fsapp.get_system_theme() (od-fs/Python/fsapp/systemtheme.py), and queues this app event, with
// the new SDL_SystemTheme as intdata, when it differs from the one before.
#define FSAPP_SYSTEM_THEME_CHANGED_EVENT "FSAPP_SYSTEM_THEME_CHANGED"

// A test aid (FSAPP_TEST_INPUT's theme item, fs/app/testaids.h): from now on, the system's theme is
// this one instead of SDL's. Any thread; it takes effect with the next
// SDL_EVENT_SYSTEM_THEME_CHANGED, which the caller pushes.
void fsapp_main_set_test_system_theme(SDL_SystemTheme theme);

// Shortcuts: keys (with modifiers) of the program's, looked up in fsapp's shortcut registry
// (fs/app/shortcuts.h has the rules) for each key event before anything else sees it. The key
// events of a shortcut are consumed: they reach neither routing (fs/app/input.h), the event hooks
// (the Amiga), fsapp's handling nor the copy for the UI thread. fsapp registers F11 and Mod+F
// (fullscreen), Mod+G (the input grab, fsapp_input_toggle_grab), Mod+K (full keyboard emulation)
// and Mod+Q (quit), and makes F12 a modifier key too (F12+G is Mod+G); Python code
// registers with _fsapp.register_shortcut, whose callback runs on the UI thread in its next UI
// frame.

// Mod, the modifier of the program's shortcuts: Left Alt, or Left GUI (Cmd) on macOS. The modifier
// key itself is no shortcut; routing keeps it, and the keys pressed while it is held, from the
// Amiga (fs/app/routing.h).
SDL_Keymod fsapp_main_get_shortcut_mod(void);

// The key of Mod: SDL_SCANCODE_LALT, or SDL_SCANCODE_LGUI on macOS.
SDL_Scancode fsapp_main_get_shortcut_mod_scancode(void);

// Called on the main thread (the host window side) when the shortcut is pressed (and for its
// repeats when it repeats; not for its release).
typedef void (*fsapp_main_shortcut_callback_t)(void *data);

// Registers a shortcut: the key with the modifiers that must be down (others may be down too;
// fsapp_main_get_shortcut_mod() for Mod), and the callback called with data when it is pressed.
// Returns its id (above 0), or 0 if the key is already registered with the same modifiers. Call
// after fsapp_main_init; any thread.
int fsapp_main_register_shortcut(SDL_Keycode key, SDL_Keymod modifiers,
                                 fsapp_main_shortcut_callback_t callback, void *data);

// Sets a registered shortcut's flags (fs/app/shortcuts.h: FSAPP_SHORTCUTS_REPEATS, and
// FSAPP_SHORTCUTS_EMULATION_INPUT for one that is only a shortcut while the emulation has the
// input, which is while the emulation surface is the key target or the input grab is applied).
// Returns false for an unknown id. Any thread.
bool fsapp_main_set_shortcut_flags(int id, unsigned flags);

// Full keyboard emulation: every key goes to the Amiga, as far as the system allows. Mod is no
// longer a shortcut modifier (it and the keys pressed with it reach the Amiga), F12 is the only one
// (F12+K turns the mode off, F12+Q quits), the keyboard is grabbed (SDL_SetWindowKeyboardGrab, and
// on macOS the system's hot keys turned off while the host window has the focus), and the system's
// quit keys (Cmd+Q, Alt+F4) no longer quit, all only while the emulation has the input. Only while
// an emulation session runs: Mod+K (and F12+K) toggles it then, only while the emulation has the
// input (it does nothing without a session or in the F12 workspace), and _fsapp.set_full_keyboard
// from Python asks for it, on from the session's start when asked before. A change pushes the app
// event FSAPP_FULL_KEYBOARD (intdata 1 when on, 0 when off, -1 when off because the session ended).
bool fsapp_main_is_full_keyboard(void);

// Whether full keyboard emulation is applied: on, and the emulation has the input
// (fsapp_input_has_emulation_input). Only then is the keyboard grabbed and Mod ignored; while a UI
// window has the keys (the F12 workspace over the session), keys and shortcuts are as without it.
// Any thread.
bool fsapp_main_is_full_keyboard_applied(void);

// Called by routing when the emulation gets or loses the input. Host window side.
void fsapp_main_on_emulation_input_changed(void);

// Turns full keyboard emulation on or off: on while a session runs. Host window side.
void fsapp_main_set_full_keyboard(bool on);

// Whether an emulation session runs (from its first emulated frame until it ends), as fsemu tells
// it (fsemu_mainloop_set_session). Any thread; taken in on the host window side.
void fsapp_main_set_session_running(bool running);

// Looks up a key event in the shortcut registry: returns true if it belongs to a shortcut (and is
// consumed), after calling its callback (or queueing a Python one) on the shortcut's press, and
// false for any other event. Host window side, before the event hooks.
bool fsapp_main_handle_shortcut_event(const SDL_Event *event);

// The menu input (Guide, or Start and Select together; fs/app/input.h) while the emulation has the
// input: queues the callback registered with _fsapp.register_menu_input for the UI thread's next UI
// frame, with the shortcuts' callbacks, and returns true; returns false and does nothing if none is
// registered. The callback is registered once, and never unregistered. Host window side.
bool fsapp_main_handle_menu_input(void);

// What fsapp calls when the user asks to quit: the quit shortcut, closing the host window, the
// system's quit request (SDL_EVENT_QUIT) and _fsapp.quit() from Python. fsapp does not quit by
// itself; the program sets the quit function, on the main thread before the main loop runs, and
// decides what quitting means. Called on the main thread (and from Python, on the UI thread).
typedef void (*fsapp_main_quit_function_t)(void);

void fsapp_main_set_quit_function(fsapp_main_quit_function_t quit_function);

// Ask the program to quit, by calling the quit function, and wake the main loop
// (fsapp_frame_wake), so that it sees the request also while it idles. Does nothing (with a
// warning) if no quit function is set.
void fsapp_main_quit(void);

// Stop the program because of an error it cannot run with, such as no OpenGL 2.1 context or a GL
// function missing: logs the message, keeps it (only the first, if called again) and asks to quit
// (fsapp_main_quit). The program shows the message after the main loop has ended (see
// fsapp_main_get_error) and exits with an error. Call on the main thread.
void fsapp_main_stop_with_error(const char *message);

// The message given to fsapp_main_stop_with_error, or NULL if it has not been called. Call on the
// main thread.
const char *fsapp_main_get_error(void);

// Asks the main thread to create the host window (fsapp supports one), with its GL context, and
// returns its record at once; the window itself exists once the main loop has handled the request
// (g_fsapp_window and g_window are set then). Called on the UI thread (_fsapp's create_window does
// the same). The size is in pixels. Without the window or the context, the program stops with an
// error. With native_decorations, the window has the desktop's title bar and borders, and the size
// is its client area's; otherwise it is borderless, and the UI draws its own.
fsapp_window_t *fsapp_main_create_window(const char *title, int width, int height, bool fullscreen,
                                         bool native_decorations);

// Sets the colour the host window is cleared with. Called on the UI thread (_fsapp's
// set_window_background_color does the same).
void fsapp_main_set_window_background_color(fsapp_window_t *window, SDL_Color color);

// The host window's background colour, set from the UI (the colour the compositor clears with).
// Call on the main loop's host window side (fs/app/mainthread.h), once the host window exists.
SDL_Color fsapp_main_get_background_color(void);

// Sets the dots drawn on the host window's background colour (fs/app/window.h; none with spacing 0,
// as at the start), and wakes the main loop when they change. Called on the UI thread (_fsapp's
// set_window_background_dots does the same).
void fsapp_main_set_window_background_dots(fsapp_window_t *window,
                                           const fsapp_background_dots_t *dots);

// The dots drawn on the host window's background colour. Call on the main loop's host window side,
// once the host window exists.
fsapp_background_dots_t fsapp_main_get_background_dots(void);

// Whether the mouse is in relative mode for the emulation (input grab): set on the main thread by
// the program's mouse grab policy, together with SDL's relative mouse mode. False before the host
// window exists.
bool fsapp_main_is_relative_mouse(void);
void fsapp_main_set_relative_mouse(bool relative_mouse);

// The host window's size in window coordinates, for host window operations (SDL's own unit), and
// its size in pixels, which surfaces and layout are in. They differ with high pixel density. Call
// on the main loop's host window side (fs/app/mainthread.h), once the host window exists; the
// drawing side has them in the frame's snapshot.
void fsapp_main_get_window_size(int *width, int *height);
void fsapp_main_get_window_size_in_pixels(int *width, int *height);

// Converts the mouse position of a mouse event (motion, button or wheel), or the position of a drop
// event (a file, or the position of a drag), from window coordinates to pixels, in place; relative
// motion is left as it is. Called on the host window side when the
// event arrives, before routing and the copy for the UI.
void fsapp_main_convert_event_to_pixels(SDL_Event *event);

// Converts a position in pixels to window coordinates (the inverse of the conversion above), for
// the host window as it is now: for synthetic mouse events and for warping the pointer. Unchanged
// before the host window exists. Call on the host window side.
void fsapp_main_convert_to_window_position(float pixel_x, float pixel_y, float *x, float *y);

extern SDL_Window *g_window;
extern int g_window_width;
extern int g_window_height;

extern fsapp_channel_t *g_fsapp_main_channel;

#ifdef __cplusplus
}
#endif

#endif /* FSAPP_MAIN_H */
