# Kickstart ROMs

Every Amiga has a Kickstart ROM: the operating system's core, built into the computer. It starts the Amiga, and it holds the parts of AmigaOS that games and programs call (Exec, graphics, input, the floppy disk drives). An emulated Amiga needs the same ROM as the real one: FS-UAE emulates the hardware, and Kickstart is the software that runs on it.

Kickstart is copyrighted, so FS-UAE cannot include it. You import ROM files you own, and FS-UAE finds them from then on. Each Amiga model needs its own ROM (see [The models' ROMs](#the-models-roms)), so you only need the ROMs of the models you use.

## Where to get Kickstart ROMs

- **Amiga Forever**, by Cloanto, has the Kickstart ROMs of every model, licensed for use in emulators. When it is installed where FS-UAE finds it, FS-UAE uses its ROMs without importing anything; otherwise import them from it (see [Amiga Forever](Amiga%20Forever.md)).
- **Your own Amiga:** you can copy the ROM of an Amiga you own into a file with a program that runs on the Amiga, such as TransROM, which comes with WinUAE, and move the file to your computer.
- **FS-UAE 3, FS-UAE Launcher, WinUAE and other emulators:** ROM files you already use with them work in FS-UAE too. Import them, or choose FS-UAE 3's `FS-UAE` folder as FS-UAE's data folder (see below).

FS-UAE recognises a ROM by its contents, not its name, so the files can be named anything. Without a ROM, FS-UAE starts the Amiga with AROS instead (see [Without the Kickstart ROM](#without-the-kickstart-rom)).

## Importing ROMs

Import ROMs with the [ROM manager](ROM%20manager.md), which also lists the ROMs FS-UAE has and the ones that are missing: click **ROMs** in the dock and drop ROM files, zip archives or a folder on it. FS-UAE identifies each file by its contents and copies the ROMs it recognises into your ROMs folder (see [Folders used by FS-UAE](Folders.md)). When the configuration you are editing needs a ROM that is missing, a hint above **ROMs** says so, and **ROMs** is marked with "!" until the ROM is imported (see [Warnings about missing ROMs](ROM%20manager.md#warnings-about-missing-roms)).

You can also copy ROM files into the ROMs folder yourself: FS-UAE finds them the next time it starts, or at once when you click **Rescan** on the folder's page in the ROM manager. It looks for Kickstart ROMs in these folders, in order:

1. `ROMs` in your data folder, where imported ROMs go.
2. `Kickstarts` in your data folder, when there is one: the folder FS-UAE 3 and FS-UAE Launcher keep their Kickstart ROMs in, so that ROMs there are found when you choose their `FS-UAE` folder as the data folder, without moving them. FS-UAE never creates it.
3. Amiga Forever's ROM folder (see [Amiga Forever](Amiga%20Forever.md)).
4. The folders you add to **Scanned folders** in the ROM manager, which are scanned where they are, without copying anything (see [Two ways to add ROMs](ROM%20manager.md#two-ways-to-add-roms)).

The ROM manager's **Scanned folders** lists these folders. You can remove the `Kickstarts` folder and Amiga Forever's from it, and they stay removed; your ROMs folder is always searched.

## Without the Kickstart ROM

A configuration whose model's ROM is missing still starts, with AROS, a free replacement for Kickstart that is built into FS-UAE, in its place. AROS runs many Amiga programs, but some games and programs only work with the original Kickstart, so FS-UAE shows a warning when it starts a configuration this way (see [When a configuration starts without its Kickstart ROM](ROM%20manager.md#when-a-configuration-starts-without-its-kickstart-rom)). A CD32 or CDTV configuration starts too, but its CDs do not run without the model's own ROMs.

## The models' ROMs

| Model | Kickstart ROM |
| --- | --- |
| Amiga 500 | Kickstart 1.3 (34.005) |
| Amiga 500+ | Kickstart 2.04 (37.175) |
| Amiga 600 | Kickstart 2.05 (37.350) |
| Amiga 1000 | Kickstart 1.2 (33.180) |
| Amiga 1200 | Kickstart 3.1 (40.068), A1200 |
| Amiga 3000 | Kickstart 3.1 (40.068), A3000 |
| Amiga 4000 and 4000T | Kickstart 3.1 (40.068), A4000 |
| Amiga CD32 | CD32 Kickstart 3.1 (40.060) and the CD32 extended ROM, or one file with both |
| Commodore CDTV | Kickstart 1.3 (34.005) and the CDTV extended ROM 1.0 |

A configuration that names a Kickstart ROM of its own uses that ROM instead.

## MT-32 and CM-32L ROMs

The ROM manager's **MT-32 / CM-32L** tab imports the ROMs of the Roland synthesisers in the same way; see [MT-32 emulation](MT-32%20emulation.md).
