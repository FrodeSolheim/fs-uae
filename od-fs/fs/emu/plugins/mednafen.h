#ifndef FSEMU_PLUGINS_MEDNAFEN_H
#define FSEMU_PLUGINS_MEDNAFEN_H

#include "fs/emu/emulatorplugin.h"

#ifdef __cplusplus
extern "C" {
#endif

// Mednafen, for console games: an emulator plugin (fs/emu/emulatorplugin.h). Its module is
// mednafen, Mednafen's emulation as a shared library, with the interface in
// fs/emu/plugins/mednafenfs.h. The file is a cartridge's (.sfc, .nes, .gba and many others), or a
// CD image (.cue, .iso and the like), and Mednafen recognises the console by it. Some consoles need
// a BIOS file, which is the user's: the module looks for it in the ROMs folder.

// Mednafen's actions (fsemu actions; Python's fsemu.emulatorplugins has the same numbers): the
// controllers of the plugin's joystick ports 0 (the console's second) and 1 (its first), with
// FSEMU_MEDNAFEN_PORT_ACTIONS each: action + button is the module's button 1 << button
// (MEDNAFENFS_JOYSTICK_*). The consoles have no keyboard.
#define FSEMU_MEDNAFEN_ACTION_JOYSTICK 0x1b00
#define FSEMU_MEDNAFEN_PORT_ACTIONS 32

extern const fsemu_emulatorplugin_t fsemu_mednafen_plugin;

#ifdef __cplusplus
}
#endif

#endif // FSEMU_PLUGINS_MEDNAFEN_H
