# FS-UAE README

Note: This is an early preview release of FS-UAE 5 – so many features are still missing!

## Portable mode

In portable mode, FS-UAE keeps its files in a portable folder of your choice instead of in its
default data folder. The portable folder is the folder with the Portable.ini file (from Extras):
FS-UAE looks for it in the folder with the FS-UAE program (on macOS, the one with FS-UAE.app), and
in the folders above it.

Any file named Portable.ini will do, whatever it holds. The portable folder is FS-UAE's data folder:
the first start creates the folders you add files to there, ROMs (for Kickstart ROMs),
Configurations and Plugins, and Logs (with the log file). Kickstart ROMs in a Kickstarts folder
there are found too, so a portable folder of FS-UAE 3 or FS-UAE Launcher works as well.

### Linux and Windows

The simplest way to create a portable folder is to just copy the Portable.ini file from Extras into
the parent folder (the folder with this README). Then everything should be set up correctly.

But the system is somewhat flexible, and you can also follow these steps:

1. Create a new folder anywhere to function as the portable folder.
2. Move or copy the "Extras/Portable.ini" into the portable folder.
3. Copy or move the FS-UAE executable as well as the Libs, Python and Resources folders into the
   portable folder – or a subfolder. You can for example store the FS-UAE files inside a `Program`
   or `FS-UAE` subfolder (not `System`, which FS-UAE 3 and FS-UAE Launcher use for plugins).

### macOS

The disk image (.dmg) cannot be changed, so the portable folder must be somewhere else:

1. Create a new folder anywhere (for example on a USB drive) to function as the portable folder.
2. In Finder, drag FS-UAE.app from the disk image into the new folder (on its own).
3. Then copy "Extras/Portable.ini" from the disk image into the same folder, next to FS-UAE.app.

You can also put FS-UAE.app in a subfolder of the portable folder.

### Creating a portable folder for multiple operating systems

You can also, if you like, combine FS-UAE for different operating systems / architectures to create
a portable version that works on many different types of computers (but don't mix version numbers).
You may have to rename the main FS-UAE executable in some cases to make this work to avoid name
clashes (e.g. `FS-UAE (x86-64)` and `FS-UAE (ARM64)`).

The libraries are already stored in folders with unique names per architecture, so you only have to
do this for the main executable.

On macOS, FS-UAE.app has the libraries inside it, but the arm64 and x86_64 versions have the same
name: put each in a subfolder of its own (for example `macOS ARM64` and `macOS x86-64`) in the
portable folder.
