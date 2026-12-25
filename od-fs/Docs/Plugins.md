# Plugins

You can install plugins to increase the capabilities of FS-UAE. It currently supports the following plugins:

- `CAPSImg`: support for `.ipf` floppy images.
- `QEMU-UAE`: PPC accelerator support.
- `FloppyBridge` (soon?): support for real floppy drives.

You can download plugins from https://fs-uae.net/download and extract the contents into your plugins folder: `Plugins` in your [data folder](Folders.md#the-data-folder) (the default data folder, unless you have chosen another folder). Each plugin comes in a plugin folder of its own, with a `Plugin.ini` and its libraries in `Libs/<triplet>/`, a folder for each platform, as FS-UAE's own libraries are. When extracted correctly, you'll then end up with something like this (plus some more files):

```
Plugins/QEMU-UAE/
Plugins/QEMU-UAE/Plugin.ini
Plugins/QEMU-UAE/Libs/x86_64-linux-gnu/qemu-uae.so
Plugins/QEMU-UAE/Libs/x86_64-w64-mingw32/qemu-uae.dll
(...)
```

When you insert an `.ipf` floppy image and the `CAPSImg` plugin is not installed (or is too old), the image is not inserted, and FS-UAE shows a warning, with a button that opens your plugins folder. Install the plugin there, then insert the image again.

The Settings window's Plugins page shows your plugins folder, with a button that opens it, and lists the installed plugins by name, with their versions: those in your plugins folder and those that come with FS-UAE. When two have the same name, the one in your plugins folder comes first and is used, and the one that comes with FS-UAE is marked **Replaced**.

Older plugin packages have their libraries in `<OS>/<arch>/` instead (`Plugins/CAPSImg/Linux/x86-64/capsimg.so`), which FS-UAE also finds.

A plugin folder may also have a `Resources` folder, with files FS-UAE uses, such as WHDLoad release archives in `Resources/WHDLoad` (see [WHDLoad support](WHDLoad%20support.md#where-fs-uae-looks-for-them)). FS-UAE looks for them in the `Resources` folder in your data folder first, then in each plugin's, in the order the plugins are looked up in (below), and then in the files that come with FS-UAE.

## Plugin library search path

Plugins are looked up first in your plugins folder (`Plugins` below), then in `(Bundled)`, and then in `(AppDir)`. `(Bundled)` is the `Plugins` folder that comes with FS-UAE: next to `FS-UAE` on Linux and to `FS-UAE.exe` on Windows, and `FS-UAE.app/Contents/Resources/Plugins` on macOS. `(AppDir)` represents the folder containing the FS-UAE executable (on Windows, `Libs/x86_64-w64-mingw32`).

In each of these, FS-UAE looks in every plugin folder in it, in order of name: every folder with a `Plugin.ini` (or a `Version.txt`, in older packages), whatever its name. In a plugin folder, it looks in `Libs/<triplet>/` first, then in `<OS>/<arch>/`, and then in the plugin folder itself. Then it looks in a folder named for the plugin that has no `Plugin.ini`, and last for the library directly in `Plugins` (or `(Bundled)` or `(AppDir)`), so plugin libraries do not have to be in plugin folders.

Here is an example to illustrate search order and where FS-UAE looks for plugin libraries. In this case, the operating system is Linux (x86-64), the plugin to look for is `qemu-uae`, and `Plugins` has one plugin folder, `QEMU-UAE`. Also note that on case-sensitive file systems – and for historical reasons – FS-UAE also checks for the lowercase version of the library name (`capsimg.so` for `CAPSImg`), and on macOS first for a framework (`qemu-uae.framework/qemu-uae`) in each place.

```
Plugins/QEMU-UAE/Libs/x86_64-linux-gnu/qemu-uae.so
Plugins/QEMU-UAE/Linux/x86-64/qemu-uae.so
Plugins/QEMU-UAE/qemu-uae.so
Plugins/qemu-uae/Libs/x86_64-linux-gnu/qemu-uae.so
Plugins/qemu-uae/Linux/x86-64/qemu-uae.so
Plugins/qemu-uae/qemu-uae.so
Plugins/qemu-uae.so
(Bundled)/...
(AppDir)/...
```

To provide some compatibility with WinUAE, on 64-bit Windows, `qemu-uae_x64.dll` is preferred over `qemu-uae.dll` directly in your plugins folder, `(Bundled)` and `(AppDir)`. So on 64-bit Windows, the search order is:

```
Plugins/QEMU-UAE/Libs/x86_64-w64-mingw32/qemu-uae.dll
Plugins/QEMU-UAE/Windows/x86-64/qemu-uae.dll
Plugins/QEMU-UAE/qemu-uae.dll
Plugins/qemu-uae/Libs/x86_64-w64-mingw32/qemu-uae.dll
Plugins/qemu-uae/Windows/x86-64/qemu-uae.dll
Plugins/qemu-uae/qemu-uae.dll
Plugins/qemu-uae_x64.dll
Plugins/qemu-uae.dll
(Bundled)/...
(AppDir)/...
```
