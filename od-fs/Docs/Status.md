# FS-UAE 5

Information about FS-UAE 5 – currently in development.

**TL;DR; You can use FS-UAE 5 right now if you want to enjoy mostly floppy-based content, WHDLoad games or Amiga Forever’s floppy titles, and don’t need a lot of configurability.**

It is currently **not** a drop-in replacement for FS-UAE 3 (or 4) due to missing features. But please read on for more detailed status, and to get an idea of the plans ahead.

## Design goals and status

Design goals for the next major version of FS-UAE include:

- Implement the latest emulation code from WinUAE 6.x.
- Include a keyboard/mouse interface in addition to a gamepad interface and expose more customisation options in the UI – but still strive to make it understandable and user-friendly.
- Possibly include the Launcher functionality in FS-UAE itself.
- Build on top of the rewritten input/audio/video layer written for FS-UAE 4 for better performance and more flexibility going forward.
- Increase compatibility with WinUAE and other UAE flavours?

Basic functionality is implemented (basic audio/video output, basic input), and for now, the initial versions are not very configurable. The idea is of course that FS-UAE 5 will over time do everything FS-UAE 3 did, and more. But at this point I am not promising that it will be 100% backwards compatible.

You can now – finally – freely insert any floppy image while the emulation is running via native file browsing dialogs. This has possibly been the most requested feature. Additionally, floppy images are now writable by default.

FS-UAE 3.x/4.x options are not supported yet (no command line arguments, no .fs-uae config files), and configurations cannot be saved yet. So while FS-UAE 4 could work as a drop-in replacement for FS-UAE 3 in most cases, FS-UAE 5 cannot yet be used that way!

Ironically, FS-UAE can now already load .uae config files (given on the command line, dropped on the window or opened with the dock's Open), but please note that some options are blacklisted because they will not work in FS-UAE (yet?) – examples are gfx_* options – and some options may not have any effect. But the ones that are core emulation-related generally work.

## User interface

Basic mouse/keyboard GUI via F12 is implemented: a dock, configuration windows, a session window and a Settings window. They can be used with the mouse, the keyboard and gamepads (see below).

Keys reach the Amiga only while it has the keyboard focus. While a UI window (the configuration window or the F12 session window) has focus, typing does not reach the Amiga; clicking on the Amiga or closing the window gives the keys back.

Shortcuts (Mod is Alt, or Cmd on macOS) never reach the Amiga: F11 or Mod+F (fullscreen), F12 (the UI's windows, the dock and the session window along the bottom), Mod+B (the session window), Mod+D (the dock), Mod+G (mouse grab), Mod+Q (quit), Mod+P (pause), Mod+S (integer scaling), Mod+Z (auto-crop, only while the Amiga has the keyboard), Mod+J (pacing), Mod+O (performance graph), Mod+K ([full keyboard emulation](Full%20keyboard%20emulation.md)), and Mod+arrows and Mod+Shift+arrows (the picture's position and size, only while the Amiga has the keyboard). Neither does the Left Alt (or Left Cmd) key itself, nor any key pressed while it is held. F12 is a shortcut key too: F12 with another key is Mod with it (F12+G is Mod+G), and F12 alone shows the UI when it is released. In full keyboard emulation, Mod and the keys pressed with it go to the Amiga, and F12 is the only way to the shortcuts. Other keys, such as F10, go only to the Amiga.

On high-DPI screens the user interface follows the desktop's display scale and the Amiga picture is drawn in device pixels ([High-DPI support](High-DPI%20support.md)).

Gamepads move around a focused UI window instead of the Amiga's joystick: the d-pad and left stick move, the shoulder buttons page, the south button (A) accepts and the east button (B) goes back, with held directions repeating. The keyboard does the same with the arrow keys, Return, Escape, Backspace, Page Up/Down and Home/End. Guide, or Start and Select pressed together (the Menu key on the keyboard), moves the focus from a UI window to the session window and back, and is kept from the Amiga for a future gamepad menu; Start alone still reaches the game. On the session window, left and right move between its buttons and accept presses one. On the dock, which Mod+D focuses, left and right (or Tab and Shift+Tab, Home and End) move between its tiles (skipping those that do nothing yet, which are greyed out), Return or Space activates one, and Escape gives the focus back.

There is no gamepad/couch interface at the moment, but this is of course planned to be (re-)added to FS-UAE, in a similar manner to FS-UAE 3 and FS-UAE 4.

Fullscreen mode is implemented. Must be toggled with F11 or Alt/Cmd+F. UAE gfx_fullscreen_amiga / gfx_fullscreen_picasso options are not respected at this point.

## Audio, video and input

Video output is working, but with limited configurability. FS-UAE currently only shows a fixed view of the Amiga display displayed at approximate 4:3 display aspect ratio. UAE gfx_ options for setting display output parameters and filters are generally ignored/non-working.

A few additional features have preliminary implementation (with Cmd instead of Alt on macOS): Alt+arrows move the picture and Alt+Shift+arrows make it larger or smaller, as a monitor's position and size knobs do (`fs.monitor_h_position`, `fs.monitor_v_position`, `fs.monitor_h_size` and `fs.monitor_v_size` in the config, `fs.monitor_ntsc_h_size` and `fs.monitor_ntsc_v_size` for NTSC, or the same keys without `fs.` in `Settings.ini`; the shortcuts change only the running session), plugins can show a part of the picture as large as the window allows, in whole steps of Amiga pixels unless the Settings window's Integer scaling is off (`integer_scaling = 0` in `Settings.ini`, or `fs.integer_scaling` in the config), Alt+K toggles auto-crop, Alt+S goes through normal, lines (even lines, exact 4:3) and integer scaling, Alt+I goes through the filters (sharp, the default, nearest and linear), Alt+P toggles pause, and Alt+O goes through the performance graph's views (or `fs.performance_gui` in the config: `simple`, `detailed`, `sidebars` or `off`) ([how to read it](Performance%20graphs.md)).

Adaptive sync (G-Sync/FreeSync) probably works fine. With v-sync, each frame is planned from a predicted vertical blank of the display (using presentation feedback on Wayland and X11), and the emulation is paced line by line, with input read at every scanline.

RetroArch's GLSL shader presets (`.glslp`), such as libretro's CRT shaders, can be put on the picture from the Settings window's Shaders page, or with the `fs.shader` key in a `.uae` configuration ([Shaders](Shaders.md)).

Audio output is working, but with limited configurability. UAE options for specifying stereo separation works. FS-UAE decides frequency and output device (using OS default device) by itself. Paula runs at the audio device's own rate, with a small rate adjustment that keeps the audio buffer at its target level.

Keyboard input works, but is not configurable (no custom key mapping, no shortcut rebinding).

Joystick: Cursor keys/right ctrl or alt, right shift emulates joystick, or real gamepads can be used. Not configurable except for choosing input devices in the UI. SDL's own game controller mappings are used.

Gamepads and joysticks only work while the FS-UAE window has focus, unless the Settings window's Controllers page says otherwise. See [Controllers](Controllers.md).

Gamepads are hot pluggable and should in most cases be recognised / auto-configured. If not, there is not yet any UI to configure the gamepad.

Mouse input works. The mouse is grabbed when the emulation starts (the Settings window's Mouse page, or `fs.initial_input_grab`, can turn that off), and switching to another window lets go of it. A left click on the Amiga grabs the mouse (the click itself does not reach the Amiga), a middle click lets it go, and Alt+G (Cmd+G on macOS) toggles the grab. The grab is let go while a UI window has keyboard focus, and comes back when the Amiga has it again. Absolute mouse / mousehack / tablet mode is not implemented yet. See [Mouse input](Mouse%20input.md), also for trackpads.

Net play is not implemented yet.

# Emulation features

FS-UAE is now built on top of the latest emulation code from WinUAE 6.0.3 (and the later upstream changes). Stock Amiga emulation is generally working.

Floppy support: Working (ADF, ADZ, DMS, and IPF with the CAPSImg plugin). Currently working as in WinUAE – writable adf file as default (no custom overlay functionality).

HDF images: Not extensively tested, but seems to work. There is no UI to configure .hdf yet, so only way right now is via .uae config file.

WHDLoad games: a WHDLoad archive (.lha) can be run directly (`fs-uae Game.lha`, or dropped on the window). FS-UAE prepares a run directory with WHDLoad and a configuration for it. WHDLoad 19.2 comes with FS-UAE, and other WHDLoad versions are downloaded when a game asks for them (see [WHDLoad support](WHDLoad%20support.md)).

Amiga Forever: its RP9 floppy titles can be opened, with the model, Kickstart, memory and drives the title asks for. Titles with other media than floppies are not supported yet.

MT-32 / CM-32L emulation is built in (with your own MT-32 ROMs), and MIDI output can be chosen per configuration.

JIT: Working on x86-64, and on ARM64 (Linux, and macOS on Apple silicon).

RTG / UAGFX / Picasso96: Basic output works, and the graphics cards are available. The RTG mouse pointer (Picasso96's hardware sprite, `gfxcard_hardware_sprite`) is drawn as part of the picture.

PPC emulation: Working with the QEMU-UAE plugin (the AmigaOS 4.1 Final Edition install CD boots on a CyberStorm PPC).

A2065 emulation (with slirp) and bsdsocket.library emulation (WinUAE's Unix implementation) are available.

CDTV/CD32/AmigaCD works:
- Also, CHD support has been added (tested)!
- And mp3 files in .cue files!

Other / more advanced features may or may not work at this point. Many of them probably does not work:
- Directory hard drives
- Clipboard sharing
- Etc.

## Under the hood

FS-UAE is now built with SDL3 which works even better than SDL2 on modern operating systems, and it is easier now to get features like native file dialogs. The window's contents are drawn with OpenGL 2.1.

The code repository layout and organisation has been altered to better match WinUAE’s code repository, to make it easier to merge and compare changes.

## A new UI system

A major change in FS-UAE 5 is that a new bespoke GUI system is integrated into FS-UAE, built with Python (which is also included in FS-UAE itself now). This allows for quite rapid development of a new mouse/keyboard interface.

Quite a bit of work has gone into designing the GUI system. The actual Python/UI code is running in a separate thread, rendering the UI into offscreen images which is then rendered together with UAE video output in the same window. This allows the CPU some time to update and draw the GUI without affecting the emulation thread much, and the GUI can be active while the emulation is running.

The GUI system includes "sub-windows" so the system allows for dialogs and multiple "windows" also in fullscreen modes on all platforms.

The bottom line is that complex UIs – and non-emulation functionality – can be integrated directly into FS-UAE without having to write it in C/C++.

This also means that the Launcher will likely over time "disappear" (as in being integrated directly into FS-UAE instead). But that's not realistic in the very near future. So the focus will instead probably be to be able to replace FS-UAE 3 in the first instance.

## A note about FS-UAE 4 – and version number

FS-UAE 4 was in development, but never saw a "stable release". Most of the FS-UAE 4 improvements are being carried over into FS-UAE 5.

Some have suggested that the next version should be called FS-UAE 6 due to being based on WinUAE 6 emulation code. There has never before been a direct link between these versions, but we’ll see.

## Builds and source code

FS-UAE is mainly developed and tested on Linux – the code is regularly built on macOS and Windows, but I’m actually using it much less often on these systems. So at this point, there could be performance issues or other issues with the Windows and/or macOS versions that I am not aware of yet.

I have the following distribution channels set up already for FS-UAE 5:

- [Ready-made packages](https://fs-uae.net/alpha) for Windows, Linux and macOS.
- Official packages built for your specific Linux distribution via [OBS repositories](https://software.opensuse.org//download.html?project=home%3AFrodeSolheim&package=fs-uae-5).
- Source code is available from https://github.com/FrodeSolheim/fs-uae in the main branch.

Minimum requirements for the builds from [fs-uae.net](https://fs-uae.net/alpha):

- Windows (x86-64) version is built for Windows 8.1 and higher (not tested on Windows 8.1, but presumed to work).
- macOS versions (ARM64 and x86-64) are built for macOS 10.13 and higher (not tested on macOS 10.13, but presumed to work).
- Linux standalone versions (x86-64 + ARM64) are built on Ubuntu 24.04, and should work on all Linux distributions with glibc 2.39 or newer.

How the builds are made, and what their versions mean, is described in [Development/Distributions.md](Development/Distributions.md) and [Development/Builds and versioning.md](Development/Builds%20and%20versioning.md).

The Linux distro-specific versions on openSUSE build service are being built for Debian 13, Ubuntu 25.04, Fedora 41, Fedora 42 and openSUSE Leap 16.0 (older releases of these distributions lack some libraries). Packages are only built for releases that are still supported.
