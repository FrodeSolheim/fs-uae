#ifndef FSEMU_PLUGINS_DOSBOX_H
#define FSEMU_PLUGINS_DOSBOX_H

#include "fs/emu/emulatorplugin.h"

#ifdef __cplusplus
extern "C" {
#endif

// DOSBox Staging, for DOS programs: an emulator plugin (fs/emu/emulatorplugin.h). Its module is
// dosbox, DOSBox Staging's emulation as a shared library, with the interface in
// fs/emu/plugins/dosboxfs.h. The file is a batch file (.bat) or a program (.exe or .com): the
// folder it is in is the PC's drive C, and the file is run there. The session ends when the file
// does. A program in DOS that restarts the PC, and a reset, run the file again from the start.

// DOSBox's actions (fsemu actions; Python's fsemu.emulatorplugins has the same numbers): the
// joysticks of the plugin's joystick ports 0 (the PC's joystick B) and 1 (its joystick A, the one
// most games read), and the PC's keys, FSEMU_DOSBOX_ACTION_KEY + a scancode (dosboxfs_set_key).
#define FSEMU_DOSBOX_ACTION_JOYSTICK 0x1900
#define FSEMU_DOSBOX_ACTION_KEY 0x1a00

extern const fsemu_emulatorplugin_t fsemu_dosbox_plugin;

#ifdef __cplusplus
}
#endif

#endif // FSEMU_PLUGINS_DOSBOX_H
