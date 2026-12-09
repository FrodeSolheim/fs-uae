#ifndef FSUAE_HARDWARE_H
#define FSUAE_HARDWARE_H

#include "fs/app/pyobject.h"

#ifdef __cplusplus
extern "C" {
#endif

// What the emulation core and the host offer for a configuration, for the configuration UI. Python
// functions of the _fsuae_main module.

// list_sound_boards() -> list of (name, friendly name, manufacturer or None, bus, single only).
// name is the option name (<name>_rom_file), bus is "zorro2", "zorro3", "clockport", "pci", "isa"
// (a card for an x86 bridgeboard) or "other".
PyObject *fsuae_hardware_python_list_sound_boards(PyObject *self, PyObject *args);

// list_midi_output_devices() -> list of names, empty when FS-UAE is built without PortMidi.
PyObject *fsuae_hardware_python_list_midi_output_devices(PyObject *self, PyObject *args);

// has_midi_devices() -> whether FS-UAE is built with PortMidi.
PyObject *fsuae_hardware_python_has_midi_devices(PyObject *self, PyObject *args);

// find_rom(ids) -> the path of the first ROM found among the ROMs the core knows, by WinUAE ROM ID
// (a tuple of ints; romdata in rommgr.cpp), or "" when none was found.
PyObject *fsuae_hardware_python_find_rom(PyObject *self, PyObject *args);

// is_known_rom(crc32) -> whether the core knows the ROM with this CRC32, as add_rom finds it; adds
// nothing.
PyObject *fsuae_hardware_python_is_known_rom(PyObject *self, PyObject *args);

// add_rom(path, crc32) -> whether the core knows the ROM; adds it to the core's ROM list. Called on
// the UI thread before the emulation thread starts (as _fsuae_main.init sets up the core there).
PyObject *fsuae_hardware_python_add_rom(PyObject *self, PyObject *args);

// rom_id(crc32) -> the WinUAE ROM ID of the ROM with this CRC32 (romdata in rommgr.cpp), or -1 when
// the core does not know it.
PyObject *fsuae_hardware_python_rom_id(PyObject *self, PyObject *args);

// clear_roms() -> empties the core's ROM list, before the ROMs that are left are added again
// (add_rom), when a ROM folder is no longer scanned.
PyObject *fsuae_hardware_python_clear_roms(PyObject *self, PyObject *args);

#ifdef __cplusplus
}
#endif

#endif /* FSUAE_HARDWARE_H */
