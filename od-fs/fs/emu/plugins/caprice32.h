#ifndef FSEMU_PLUGINS_CAPRICE32_H
#define FSEMU_PLUGINS_CAPRICE32_H

#include "fs/emu/emulatorplugin.h"

#ifdef __cplusplus
extern "C" {
#endif

// Caprice32, for Amstrad CPC files: an emulator plugin (fs/emu/emulatorplugin.h). Its module is
// caprice32, Caprice32's emulation as a shared library, with the interface in
// fs/emu/plugins/cap32fs.h. The file (a disk image, a tape, a snapshot or a cartridge) is started
// as a user would start it, on the model it needs (a tape on a CPC 464, a cartridge on a 6128 Plus,
// anything else on a 6128), with the plugin's ROMs: a disk's program with RUN"<name>, a tape's with
// RUN" and its play button pressed.

// Caprice32's actions (fsemu actions; Python's fsemu.emulatorplugins has the same numbers): the
// joysticks of the plugin's joystick ports 0 (the CPC's joystick 1) and 1 (its joystick 0, the
// one most games read), and the CPC's keys, FSEMU_CAPRICE32_ACTION_KEY + a key of the keyboard
// matrix (cap32fs_set_key).
#define FSEMU_CAPRICE32_ACTION_JOYSTICK 0x1700
#define FSEMU_CAPRICE32_ACTION_KEY 0x1800

extern const fsemu_emulatorplugin_t fsemu_caprice32_plugin;

#ifdef __cplusplus
}
#endif

#endif // FSEMU_PLUGINS_CAPRICE32_H
