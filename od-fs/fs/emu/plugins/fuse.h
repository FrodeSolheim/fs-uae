#ifndef FSEMU_PLUGINS_FUSE_H
#define FSEMU_PLUGINS_FUSE_H

#include "fs/emu/emulatorplugin.h"

#ifdef __cplusplus
extern "C" {
#endif

// Fuse, for ZX Spectrum files: an emulator plugin (fs/emu/emulatorplugin.h). Its module is fuse,
// Fuse as a shared library, with the interface in fs/emu/plugins/fusefs.h. The file (a tape, a
// snapshot or a disk image) is opened in Fuse's default machine, the 48K Spectrum, as Fuse's File >
// Open opens it: a tape is loaded with LOAD "", a snapshot started, with the plugin's ROMs.

// Fuse's actions (fsemu actions; Python's fsemu.emulatorplugins has the same numbers): the
// joysticks of the plugin's joystick ports 0 (Sinclair) and 1 (Kempston), and the host's keys as
// Fuse's input layer names them, FSEMU_FUSE_ACTION_KEY + a key (fusefs_set_key).
#define FSEMU_FUSE_ACTION_JOYSTICK 0x1400
#define FSEMU_FUSE_ACTION_KEY 0x1500

extern const fsemu_emulatorplugin_t fsemu_fuse_plugin;

#ifdef __cplusplus
}
#endif

#endif // FSEMU_PLUGINS_FUSE_H
