#ifndef FSEMU_EMULATORPLUGIN_H
#define FSEMU_EMULATORPLUGIN_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Other emulators, loaded as plugins, which run a file in a session of their own, in place of the
// emulation core's: VICE for C64 files (fs/emu/plugins/vice.h), Hatari for Atari ST files
// (fs/emu/plugins/hatari.h), Fuse for ZX Spectrum files (fs/emu/plugins/fuse.h), Caprice32 for
// Amstrad CPC files (fs/emu/plugins/caprice32.h), DOSBox for DOS programs
// (fs/emu/plugins/dosbox.h), Mednafen for console games (fs/emu/plugins/mednafen.h) and MAME for
// arcade games (fs/emu/plugins/mame.h). A first, minimal version: the file is started as the
// emulator starts it, in its default machine (or the one the file needs), with no options,
// configuration or UI of its own.
//
// Each plugin is a module with the same kind of interface: fs/emu/plugins/vicefs.h,
// fs/emu/plugins/hatarifs.h, fs/emu/plugins/fusefs.h, fs/emu/plugins/cap32fs.h,
// fs/emu/plugins/dosboxfs.h, fs/emu/plugins/mednafenfs.h and fs/emu/plugins/mamefs.h (copies of the
// plugins' own), whose host structs have the same layout. Its run function takes the host struct
// and a command line, and returns when the emulator has shut down; the emulator's data (ROMs and
// the like) is the Data folder of its plugin folder. It runs on the emulation thread, between the
// emulation core's sessions or before the first (the caller sees to that), paced by fsemu in whole
// frames (fsemu_frame_end waits for the frame's planned end): its pictures go to fsemu's video, and
// its sound to fsemu's audio ring buffer, resampled by the audio rate adjustment, so that the sound
// follows the emulation. It runs until it is stopped (fsemu_emulatorplugin_request_stop) or fsemu
// is asked to quit, or until the emulator ends by itself (DOSBox's does when its file has ended),
// and can be reset (fsemu_emulatorplugin_request_reset).
//
// The module is loaded for each run and unloaded after it: the emulators keep their state in
// globals and run once per load, so each run starts with the globals as they are when the module is
// loaded. A module must leave no threads running and nothing registered outside itself (signal
// handlers and the like) when its run function returns. An emulator that cannot restart its machine
// in place returns restart_result, and the file is run again in the module loaded anew, within the
// same session.
//
// Its input is fsemu actions of its own (not the emulation core's), which the input ports and the
// keyboard are mapped to while it runs (Python's fsemu.emulatorplugins has the same numbers): the
// joysticks of its first two joystick ports, and, for an emulator with a keyboard, its keys.

// A plugin's joystick actions: joystick_actions + port * 8 + direction, for its first two joystick
// ports (0 and 1, the emulator's first_joystick_port and the next), and the directions below. The
// joystick's state for the module has bit (1 << direction) set while the action is. A plugin whose
// controllers have more buttons has joystick_port_actions actions for each port instead of 8, the
// directions below first.
enum {
    FSEMU_EMULATORPLUGIN_JOYSTICK_UP,
    FSEMU_EMULATORPLUGIN_JOYSTICK_DOWN,
    FSEMU_EMULATORPLUGIN_JOYSTICK_LEFT,
    FSEMU_EMULATORPLUGIN_JOYSTICK_RIGHT,
    FSEMU_EMULATORPLUGIN_JOYSTICK_FIRE,
};

typedef struct fsemu_emulatorplugin {
    // The emulator's name, for the log, such as "VICE"; Python knows the plugin by it, in any
    // case.
    const char *name;
    // The module, without its extension, such as "vice-x64sc".
    const char *module;
    // The module's functions: run, set_joystick, set_key (NULL for an emulator without a
    // keyboard; a module without it runs without a keyboard, logged) and reset (a hard reset of the
    // emulated machine; a module without it has no reset, logged), and the interface version the
    // host struct is given.
    const char *run_function;
    const char *set_joystick_function;
    const char *set_key_function;
    const char *reset_function;
    int interface_version;
    // The emulator's joystick port for joystick actions of port 0; port 1's is the next.
    int first_joystick_port;
    // The first of the plugin's joystick actions (see above), and of its key actions: key
    // actions + k is the module's key k, for k from 0 to key_count - 1.
    uint16_t joystick_actions;
    uint16_t key_actions;
    int key_count;
    // The command line: the program's name, the option that sets the sound's frequency (followed by
    // fsemu's), then the file.
    const char *program_name;
    const char *sound_frequency_option;
    // The pixel aspect ratio (a pixel's width divided by its height) and the rows per emulated line
    // of a picture, by the emulated machine's frame rate. NULL when the module tells them. For now
    // the pixel aspect ratio is only used with own_picture_shape: the other pictures are stretched
    // to 4:3 (emulatorplugin.cpp).
    void (*picture_format)(double frame_rate, double *pixel_aspect_ratio, int *rows_per_line);
    // The module's function that tells the format of its last picture (the same as above, without
    // the frame rate), or NULL when picture_format does.
    const char *picture_format_function;
    // What the run function returns when the emulated machine is to be restarted, or 0 for an
    // emulator that does it by itself.
    int restart_result;
    // How many joystick actions each port has (at most 32), or 0 for the 8 above, of which only the
    // directions and fire are used.
    int joystick_port_actions;
    // The command line's option for the folder with the user's ROMs (followed by it), or NULL for
    // an emulator that has its own ROMs, or needs none.
    const char *roms_dir_option;
    // Whether the picture is shown in the shape its pixel aspect ratio gives it, not stretched to
    // 4:3.
    bool own_picture_shape;
    // The module's function that tells why its run function failed, as a text for the user (a few
    // lines, UTF-8, or an empty string), or NULL for a module that has none.
    const char *error_function;
} fsemu_emulatorplugin_t;

// The plugin with this name (case is ignored: "vice", "hatari", "fuse", "caprice32", "dosbox",
// "mednafen" or "mame"), or NULL. Any thread.
const fsemu_emulatorplugin_t *fsemu_emulatorplugin_find(const char *name);

// Loads the plugin's module (the path of the shared library, found by the caller), runs the file in
// it until it is stopped (fsemu_emulatorplugin_request_stop with run_id) or fsemu is asked to quit
// (fsemu_quit_check), or the emulator ends by itself, and unloads the module when the emulator has
// shut down; false (logged) if it could not be loaded or started, or failed. run_id, not 0, tells
// this run's stop and reset requests from others' (the caller's launch). roms_dir is the folder
// with the user's ROMs, for a plugin with a roms_dir_option, or NULL. Emulation thread.
bool fsemu_emulatorplugin_run(const fsemu_emulatorplugin_t *plugin, const char *module_path,
                              const char *roms_dir, const char *file, int run_id);

// Why the last run failed (fsemu_emulatorplugin_run returned false), as a text for the user, where
// the module tells it (error_function); else an empty string. Valid until the next run. Emulation
// thread.
const char *fsemu_emulatorplugin_get_error(void);

// Asks the run with this id to stop, at the end of its emulated frame (at once if it has not
// started yet): the emulator shuts down, and fsemu_emulatorplugin_run returns. The request stays
// until that run ends, or another is made; none for a run that has ended. Any thread.
void fsemu_emulatorplugin_request_stop(int run_id);

// Asks the run with this id to reset the emulated machine, at the end of its emulated frame. Any
// thread.
void fsemu_emulatorplugin_request_reset(int run_id);

#ifdef __cplusplus
}
#endif

#endif // FSEMU_EMULATORPLUGIN_H
