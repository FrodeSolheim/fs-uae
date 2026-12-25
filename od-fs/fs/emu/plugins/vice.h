#ifndef FSEMU_PLUGINS_VICE_H
#define FSEMU_PLUGINS_VICE_H

#include "fs/emu/emulatorplugin.h"

#ifdef __cplusplus
extern "C" {
#endif

// VICE, for C64 files: an emulator plugin (fs/emu/emulatorplugin.h). Its module is vice-x64sc,
// VICE's x64sc (the C64 with the cycle-exact VIC-II) as a shared library, with the interface in
// fs/emu/plugins/vicefs.h. The file is autostarted as VICE does it, in VICE's default C64.

// VICE's actions (fsemu actions; Python's fsemu.emulatorplugins has the same numbers): the
// joysticks in control ports 1 and 2 (as the plugin's joystick ports 0 and 1), and the C64's keys,
// FSEMU_VICE_ACTION_KEY + a key of vicefs_set_key (VICEFS_KEY_*).
#define FSEMU_VICE_ACTION_JOYSTICK 0x1000
#define FSEMU_VICE_ACTION_KEY 0x1100

extern const fsemu_emulatorplugin_t fsemu_vice_plugin;

#ifdef __cplusplus
}
#endif

#endif // FSEMU_PLUGINS_VICE_H
