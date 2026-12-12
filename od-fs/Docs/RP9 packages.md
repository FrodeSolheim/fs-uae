# RP9 packages

An RP9 package (`.rp9`) is one Amiga title in one file: a zip archive with the title's disks, pictures, and a manifest that says which Amiga it runs on and how. [Amiga Forever](Amiga%20Forever.md) keeps its games and demos as RP9 packages, in `Amiga Files/Titles`.

FS-UAE opens RP9 packages that run from floppy disks. Packages that need more are not opened yet (see [What is not supported yet](#what-is-not-supported-yet)).

## Opening a package

- **Drop it** on FS-UAE's window. It opens in a configuration window named after the title (in place of an unused configuration window, if there is one).
- **Open** in the dock accepts RP9 packages, next to `.fs-uae` and `.uae` files.
- **From the command line**, `fs-uae "Title.rp9"` starts the title at once.

Click **Start** in the configuration window to run the title.

## What the configuration has

FS-UAE makes a new configuration from the package's manifest:

- **The Amiga model** the title was made for, with the memory, CPU, FPU, video standard (PAL or NTSC), floppy drives and joystick port it asks for. A title for the Amiga 2000 runs on an Amiga 500, which is the same computer as far as the title is concerned.
- **The Kickstart ROM** the title needs, found among your ROMs, Amiga Forever's included (see [Kickstart ROMs](Kickstart%20ROMs.md)).
- **The title's disks** in the floppy drives, in the order the package gives, and all of them in the swap list. A floppy drive's **Insert** offers the swap list's disks by name, also while the title runs, so changing disks when the game asks for the next one is a click.

The configuration has no file of its own: **Save** asks where to save it, and nothing is written next to the package. A saved configuration names its disks inside the package, as the package's path followed by the disk's name in it (`/Games/Title.rp9/Disk1.adf`), so the package must stay where it was.

You can change the configuration before you start it, as any other, for example to give the title more memory or another model.

## Saved disks

The package itself is never changed. When you start a title, FS-UAE unpacks its disks and runs the copies. When the title stops (you start something else, or quit FS-UAE), each disk the title changed, by a saved game or a high score, is kept in the title's save folder, and the title starts with it next time.

- The save folders are in the `Saves` folder in your data folder, next to your other folders (see [Folders used by FS-UAE](Folders.md)), one per title, named `rp9-` and the title's ID, with a `Title.txt` file that names the title.
- **To start a title afresh,** delete its save folder.

## What is not supported yet

FS-UAE does not open these packages yet, and says why in an alert:

- **Titles that boot from Amiga Forever's Workbench** (a boot disk from `Amiga Files/Shared`), as most of the demos and some games do.
- **Titles with a hard drive or CD**, among them the CD32 and CDTV titles.
- **Amiga Forever's systems** (the Workbench installations), the Amiga Walker and AROS, and titles that need add-ons installed by Amiga Forever.
- **Videos and picture galleries**, which have nothing to run.
- **Packages that need a newer RetroPlatform Player** than version 10.0.3.0, the newest one Amiga Forever 11's titles need.
- **Titles whose Kickstart ROM you do not have:** the alert names the ROM.

Some of what a manifest asks for is not applied yet, and the title runs with FS-UAE's defaults instead: the compatibility settings (which mostly allow less accurate, faster emulation), the CPU's speed and JIT, the part of the screen to show, and silent floppy drives. The log lists what was left out for each title.
