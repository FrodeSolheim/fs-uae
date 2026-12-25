# Emulator plugins

FS-UAE's side of the emulators it loads as plugins (`od-fs/fs/emu/emulatorplugin.h`): for each, the code that runs it (`vice.cpp` and so on) and the interface to its module (`vicefs.h` and so on).

## The interfaces

Each interface header is a copy of the plugin's own, which is part of FSEMU, the plugin's front end in the emulator's source tree. Change the plugin's header, then copy it here unchanged (the plugin's `DESIGN.md`, "Changing the interface"). The copies keep the style and licence notice of the emulator they belong to, and clang-format leaves them alone (`od-fs/.clang-format-ignore`). They are under the GPL, version 2 or later, as FS-UAE is.

| Header | The plugin's header, in the emulator's source tree | Used by |
| --- | --- | --- |
| `cap32fs.h` | Caprice32: `src/fsemu/cap32fs.h` | `caprice32.cpp` |
| `dosboxfs.h` | DOSBox Staging: `src/fsemu/dosboxfs.h` | `dosbox.cpp` |
| `fusefs.h` | Fuse: `ui/fsemu/fusefs.h` | `fuse.cpp` |
| `hatarifs.h` | Hatari: `src/gui-fsemu/hatarifs.h` | `hatari.cpp` |
| `mamefs.h` | MAME: `src/osd/fsemu/mamefs.h` | `mame.cpp` |
| `mednafenfs.h` | Mednafen: `src/fsemu/mednafenfs.h` | `mednafen.cpp` |
| `vicefs.h` | VICE: `src/arch/fsemu/vicefs.h` | `vice.cpp` |
