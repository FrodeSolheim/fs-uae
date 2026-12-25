#ifndef FSEMU_PLUGINS_HATARI_H
#define FSEMU_PLUGINS_HATARI_H

#include "fs/emu/emulatorplugin.h"

#ifdef __cplusplus
extern "C" {
#endif

// Hatari, for Atari ST files: an emulator plugin (fs/emu/emulatorplugin.h). Its module is hatari,
// Hatari as a shared library, with the interface in fs/emu/plugins/hatarifs.h. The file (a floppy
// image) is inserted in drive A of Hatari's default ST, which boots from it, with the plugin's TOS
// ROM (EmuTOS).

// Hatari's actions (fsemu actions; Python's fsemu.emulatorplugins has the same numbers): the
// joysticks in the ST's joystick ports 0 and 1, and the ST's keys, FSEMU_HATARI_ACTION_KEY + a
// key's scancode, as the ST's keyboard processor reports it (hatarifs_set_key).
#define FSEMU_HATARI_ACTION_JOYSTICK 0x1200
#define FSEMU_HATARI_ACTION_KEY 0x1300

extern const fsemu_emulatorplugin_t fsemu_hatari_plugin;

#ifdef __cplusplus
}
#endif

#endif // FSEMU_PLUGINS_HATARI_H
