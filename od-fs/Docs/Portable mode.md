# Portable mode

> FIXME: This text duplicates od-fs/build/dist/FS-UAE.txt. Maybe copy/append text from this document automatically when creating distributions?

FS-UAE includes support for a portable mode where it can be completely self-contained within a single folder – including data files. You need to use the FS-UAE versions downloaded from [fs-uae.net](https://fs-uae.net), and not any Linux distribution-specific version.

The simplest way to create a portable folder is to just copy the `Portable.ini` file from the `Extras` folder into the parent folder. Then everything should be set up correctly.

But the system is somewhat flexible, and you can also follow these steps:

1. Create a new folder anywhere to function as the portable folder.
2. Move or copy the `Extras/Portable.ini` into the portable folder.
3. Copy or move the FS-UAE executable as well as the `Libs`, `Python` and `Resources` folders into the portable folder – or a subfolder. You can for example store them inside a `Program` or `FS-UAE` subfolder (not `System`, which FS-UAE 3 and FS-UAE Launcher use for plugins).

Any file named `Portable.ini` makes its folder the portable folder, whatever it holds. The portable folder then takes the place of the [default data folder](Folders.md#the-data-folder), and nothing is created in the per-user one. Unless you choose another, it is FS-UAE's data folder: FS-UAE creates `ROMs`, `Configurations`, `Plugins` and `Logs` (with the log file) in it at the first start, and finds Kickstart ROMs in a `Kickstarts` folder there too, so a portable folder of FS-UAE 3 or FS-UAE Launcher works as well.

As in the default data folder, a [`Paths.ini`](Folders.md#choosing-another-data-folder) in the portable folder can choose another data folder (`base_dir`) and move the cache and logs folders. A relative `base_dir` is relative to the portable folder, so `base_dir = ../Amiga` keeps working when the drive gets another letter or mount point. The Folders page in Settings writes `Paths.ini` there when you choose another data folder, and says that FS-UAE runs in portable mode. FS-UAE never writes `Paths.ini` on its own. With a `base_dir` outside the portable folder, the data folder no longer travels with the program.

Since any `Portable.ini` counts, also one in a folder above FS-UAE, a `Portable.ini` that another program put there (at the top of a USB drive, say) turns portable mode on, with that folder as the portable folder. Remove it, or move FS-UAE out from under it, if that is not what you want.

### macOS

The disk image (`.dmg`) cannot be changed, so the portable folder must be somewhere else:

1. Create a new folder anywhere (for example on a USB drive) to function as the portable folder.
2. In Finder, drag `FS-UAE.app` from the disk image into the new folder (on its own).
3. Then copy `Extras/Portable.ini` from the disk image into the same folder, next to `FS-UAE.app`.

You can also put `FS-UAE.app` in a subfolder of the portable folder.

### Creating a portable folder for multiple operating systems

You can also, if you like, combine FS-UAE for different operating systems / architectures to create a portable version that works on many different types of computers (but don't mix version numbers). You may have to rename the main FS-UAE executable in some cases to make this work to avoid name clashes (e.g. `FS-UAE (x86-64)` and `FS-UAE (ARM64)`).

The libraries are already stored in folders with unique names per architecture, so you only have to do this for the main executable.

On macOS, `FS-UAE.app` has the libraries inside it, but the arm64 and x86_64 versions have the same name: put each in a subfolder of its own (for example `macOS ARM64` and `macOS x86-64`) in the portable folder.
