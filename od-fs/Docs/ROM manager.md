# ROM manager

The ROM manager is where you add ROMs, by importing ROM files or scanning folders, and see which ROMs FS-UAE has. FS-UAE does not include any ROMs: you import files you own, for example from [Amiga Forever](Amiga%20Forever.md), or dumped from your own Amiga or Roland synthesiser.

Open it with **ROMs** in the dock. The hint above **ROMs** and the **Import ROMs…** button of an MT-32 warning open it too (see [Warnings about missing ROMs](#warnings-about-missing-roms)). Press **Escape** or click its close button to close it.

## The window

At the top of the window is the import strip, which copies ROM files into FS-UAE's ROMs folder. Below it, the sidebar has two sections:

- **ROM types**: **Kickstart ROMs**, the Kickstart ROMs of the Amiga models and the CD32's and CDTV's extended ROMs (see [Kickstart ROMs](Kickstart%20ROMs.md) for which model uses which), and **MT-32 / CM-32L**, the control and PCM ROMs of the Roland synthesisers (see [MT-32 emulation](MT-32%20emulation.md)). Under each is its status: how many of its ROMs are found ("3 of 12 found"), or, when a configuration you have open needs a ROM that is missing, how many such ROMs there are ("1 needed missing"), in amber. Each shows a short explanation with a link to more help, and the list of its ROMs.
- **Scanned folders**: the folders FS-UAE looks for ROMs in, with how many ROMs were found in each. Each shows its full path, the ROMs found in it, **Open folder** (opens it in your file manager), **Rescan** and **Remove folder**.

## Two ways to add ROMs

**Importing** copies ROM files into FS-UAE's ROMs folder, where they stay even when the files you imported them from are gone. Drop ROM files, zip archives or folders on the import strip, or click **Import files…** or **Import folder…**. FS-UAE identifies each file by its contents, whatever its name, copies the ROMs it recognises into your ROMs folder (the MT-32 and CM-32L ROMs into its `MT-32` folder; see [Folders used by FS-UAE](Folders.md)), and leaves out the other files. It recognises every ROM the emulated hardware can use: besides the Kickstart ROMs, the ROMs of accelerator boards, hard drive controllers and other expansion boards, freezer cartridges and Arcadia systems. Those are counted in what an import says, but not listed in the ROM manager, which lists only the Kickstart and MT-32 ROMs. An imported ROM keeps the name of the file it came from (`.rom` is added to a name without a ROM extension), and gets a number, such as `kick (2).rom`, when another file in your ROMs folder has that name. In a folder, its subfolders are read too, but only files with a ROM extension (such as `.rom` or `.bin`) and zip archives. Amiga Forever's encrypted ROMs are copied as they are, still encrypted, and their `rom.key` with them into your ROMs folder; it must be next to them, or in the same zip archive. If your ROMs folder already has another `rom.key` (from another copy of Amiga Forever), they are not copied, and an error says so: add their folder to the scanned folders instead. A `rom.key` you import by itself goes into your ROMs folder, unless that already has another one. When FS-UAE runs as a Flatpak, see [Flatpak](Flatpak.md). A ROM that is in your ROMs folder already is not copied again. Importing a folder does not add it to the scanned folders.

**Scanning** keeps the files where they are: FS-UAE looks for ROMs in the folder, and its subfolders, from then on, also when you start FS-UAE again. Drop a folder on **Scanned folders** in the sidebar, or click **+ Add folder…** under the folders. Nothing is copied, so the ROMs are gone again if the folder is moved or deleted. Only Kickstart ROMs and the other ROMs of the emulated hardware are found in scanned folders: the MT-32 and CM-32L ROMs must be imported.

While you drag files over the window, the import strip and **Scanned folders** are outlined, and the rest of the window is faded: a drop anywhere else does nothing. FS-UAE only learns what you are dragging when you drop it, so files dropped on **Scanned folders** are not scanned: a line says so, and you can drop them on the import strip instead.

A line under the list says what was done ("Imported 3 ROMs into ROMs", "Imported 2 ROMs into ROMs, 1 already present", "Added ~/Amiga/ROMs to scanned folders · 2 ROMs found" or "No ROMs found in …"). **Show folder** opens the folder imported ROMs were copied into. Both take effect at once: there is nothing to confirm. The lists and the warnings follow straight away, and a configuration uses the new ROM the next time it starts.

### The scanned folders

The first folder is always your ROMs folder, where imported ROMs go; it cannot be removed. FS-UAE also adds two folders by itself when it finds them: the `Kickstarts` folder of FS-UAE 3 and FS-UAE Launcher in your data folder, and Amiga Forever's ROM folder (in blue; see [Amiga Forever](Amiga%20Forever.md)).

FS-UAE scans the folders when it starts, in the background. **Rescan** scans them again, for ROMs you have added to a folder or deleted from it since. While FS-UAE scans, the folders say **Scanning…**, and a configuration you start waits for the scan.

**Remove folder** stops FS-UAE scanning a folder: no files are deleted. A folder FS-UAE added by itself does not come back after you have removed it, unless you add it again with **+ Add folder…**.

The scanned folders are kept in your settings (`rom_folders` in `Settings.ini`): the folders you added, and, with `-` before them, the folders FS-UAE found that you removed, separated by `;`. A folder inside your data folder is kept as `$BASE/` and its path in the data folder (`$BASE/ROMs2`), so it is still found when you move the data folder. Change them in the ROM manager: they are not on the **Advanced** page of the settings.

## The list

Each ROM is listed with its name, the models that use it ("Used by A500, CDTV") and, when it is found, the folder it is in ("in ~/Amiga/ROMs"), and its status on the right:

- **Found** (green): FS-UAE has the ROM.
- **Missing** (grey): FS-UAE does not have the ROM, and none of your open configurations needs it. This is normal: you only need the ROMs of the models you use.
- **Missing** (amber, its row highlighted): a configuration you have open needs the ROM. The row names the configurations: "needed by Game.uae", "needed by Game.uae and Demo.uae", or "needed by Game.uae and 2 others".

Your open configurations are those in open configuration windows, including the one that is running. A configuration needs its model's Kickstart ROM (and the CD32's or CDTV's extended ROM) unless it names a Kickstart ROM of its own, and the MT-32 or CM-32L ROMs when its MIDI output is the built-in MT-32 or CM-32L emulation, also through **Auto MT-32**.

The list keeps its order (the Kickstart ROMs by version), so that nothing moves while you import. When the ROM manager opens, the list scrolls to the first missing ROM that is needed.

## Warnings about missing ROMs

FS-UAE tells you about a missing ROM in a few places, each when it matters.

### The hint above ROMs

When the configuration window you used last needs a Kickstart ROM that is missing, a hint above **ROMs** in the dock says so, pointing at the button: for example "**Kickstart 1.3 (34.005) missing** – import it in ROMs". Click the hint to open the ROM manager.

The hint goes away when:

- you import the ROM;
- you click its **×**;
- you open the ROM manager;
- you start the configuration: the warning that it started with AROS (below) takes over.

Once you have closed it with **×**, opened the ROM manager or started the configuration, the hint does not come back for that ROM until you start FS-UAE again, also when you open other configurations that need it: the **ROMs** button and the warning when the configuration starts (below) still remind you. A different missing ROM, such as after choosing another Amiga model, shows the hint again.

The hint is shown with the dock (in the F12 workspace), not while the Amiga runs, nor while the Amiga zooms in when it starts. To reach its **×** with the keyboard, press **Mod+D** to move to the dock (Mod is Alt, or Cmd on macOS), then move right past **ROMs** with the arrow keys or **Tab**, and press **Return**.

### The ROMs button

While any of your open configurations needs a ROM that is missing (a ROM shown in amber in the ROM manager), the **ROMs** button in the dock is amber, with a "!" in its corner. The button stays this way after you close the hint, until the ROMs are imported or no open configuration needs them.

### When a configuration starts without its Kickstart ROM

A configuration whose model's Kickstart ROM is missing still starts, with AROS, a free replacement for Kickstart that is built into FS-UAE, in its place. FS-UAE then shows a warning, for example "Kickstart 1.3 (34.005) missing", which says that the Amiga was started with the AROS replacement Kickstart. AROS runs many Amiga programs, but some games and programs need the original Kickstart. A CD32 or CDTV configuration starts too, but its CDs do not run without the model's own ROMs.

Over the Amiga, it is shown for 30 seconds, then shrinks to a badge in the corner. Press **F12** to see it in the Alerts panel, where you can dismiss it. It stays among the alerts (**Alerts** in the dock) until you dismiss it, also after the configuration has stopped. It comes once: starting again while it is open does not add another.

A configuration that names a Kickstart ROM of its own, AROS included, gets none of these warnings.

### MT-32 and CM-32L ROMs

When a game sends music to the built-in MT-32 or CM-32L emulation and the ROMs are missing, a warning says so while the game runs; its **Import ROMs…** button opens the ROM manager on **MT-32 / CM-32L**. See [MT-32 emulation](MT-32%20emulation.md#if-the-music-is-missing).
