#ifndef FSEMU_PLUGINS_MAME_H
#define FSEMU_PLUGINS_MAME_H

#include "fs/emu/emulatorplugin.h"

#ifdef __cplusplus
extern "C" {
#endif

// MAME, for arcade games: an emulator plugin (fs/emu/emulatorplugin.h). Its module is mame, MAME's
// emulation of arcade machines as a shared library, with the interface in fs/emu/plugins/mamefs.h.
// The file is a romset (a .zip or .7z file with MAME's name for it, such as bublbobl.zip); Python
// knows the names by the list in the plugin's Data folder (fsemu.mameromsets). The other romsets it
// needs are looked for beside it and in the ROMs folder.

// MAME's actions (fsemu actions; Python's fsemu.emulatorplugins has the same numbers): the controls
// of the players in the plugin's joystick ports 0 (player 2) and 1 (player 1), with
// FSEMU_MAME_PORT_ACTIONS each: action + control is the module's bit 1 << control
// (MAMEFS_JOYSTICK_*). The machines have no keyboard.
#define FSEMU_MAME_ACTION_JOYSTICK 0x1c00
#define FSEMU_MAME_PORT_ACTIONS 32

extern const fsemu_emulatorplugin_t fsemu_mame_plugin;

#ifdef __cplusplus
}
#endif

#endif // FSEMU_PLUGINS_MAME_H
