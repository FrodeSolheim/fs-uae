# MT-32 emulation

Some Amiga games can play their music on a Roland MT-32 or CM-32L connected to the Amiga’s serial port. FS-UAE can emulate either synthesiser with its built-in copy of Munt. You supply the synthesiser’s ROM files, and you hear its music alongside the usual Amiga sounds.

## Getting started

1. Open **Settings → Folders** and click **Open** next to **ROMs**. Inside that folder, open or create a folder named `MT-32`. Both models use this folder.
2. Copy a complete control ROM and a complete PCM ROM for your model into `MT-32`. For example, an MT-32 set can be named `mt32_control.rom` and `mt32_pcm.rom`. The control ROM contains the synthesiser’s firmware, and the PCM ROM contains its sound samples. See [ROM images](#rom-images) for other recognised filenames. Or drop the ROM files on the **MT-32 / CM-32L** tab of the ROM manager (**ROMs** in the dock), which identifies them by their contents and copies them there under names FS-UAE recognises.
3. In the game’s FS-UAE configuration, open **Audio** and set **MIDI output** to **Auto MT-32**. By default this uses **Built-in MT-32 emulation**. If you supplied CM-32L ROMs, choose **Built-in CM-32L emulation**.
4. Start the game. If it offers a choice of music devices in its own setup, select the Roland MT-32 or CM-32L option. For WHDLoad games with a separate MT-32 version, open that version. FS-UAE selects **Auto MT-32** when the archive name contains `MT32` or `MT-32`, in any letter case.

## Choosing the device

**Auto MT-32** (`fs.midiout_device_name = auto:mt32` in a `.uae` file) lets you use the same game configuration on different computers. On each computer, **Settings → MIDI → MT-32 device** chooses where the music plays. For example, if you usually use CM-32L ROMs, choose **Built-in CM-32L emulation** there. The game’s Audio page will then show **Auto MT-32 (Built-in CM-32L emulation)**. Changes to this setting take effect the next time you start a configuration.

You can also use an external synthesiser with **Auto MT-32**. In **Settings → MIDI**, choose the **MT-32 device** that matches your setup.

- **Software synthesiser.** Start a standalone MT-32 emulator such as Munt, click **Refresh devices**, then choose its MIDI port. The [Munt section of the MIDI guide](MIDI.md#munt) lists the port name for each operating system.
- **Roland hardware.** Connect your MIDI interface’s **MIDI OUT** to the **MIDI IN** on your MT-32 or CM-32L, then choose the interface’s output in FS-UAE. Connect speakers or headphones to the Roland to hear its music.

To use a specific output for just one game, choose it on that configuration’s Audio page. If a game offers General MIDI music, **Auto General MIDI** uses the separate **General MIDI device** setting. For file settings, see [MIDI configuration options](MIDI.md#in-configuration-files).

## ROM images

You need one matching pair for each model you want to emulate. Both pairs can share the same `MT-32` folder. Use the lowercase filenames below or their fully uppercase equivalents, such as `MT32_CONTROL.ROM`. FS-UAE identifies each ROM by its contents. If you have split dumps (pairs ending in `_a.rom` and `_b.rom` or `_l.rom` and `_h.rom`), you’ll need to supply the assembled image.

### MT-32 ROMs

- **PCM ROM** – `pcm_mt32.rom` or `mt32_pcm.rom`.
- **Control ROM** – `mt32_control.rom` or `ctrl_mt32.rom`. Version-specific names are also recognised for the original MT-32 (`ctrl_mt32_1_04.rom`, `ctrl_mt32_1_05.rom`, `ctrl_mt32_1_06.rom`, `ctrl_mt32_1_07.rom`, `ctrl_mt32_bluer.rom`) and later models (`ctrl_mt32_2_03.rom`, `ctrl_mt32_2_04.rom`, `ctrl_mt32_2_06.rom`, `ctrl_mt32_2_07.rom`).

### CM-32L ROMs

- **PCM ROM** – `pcm_cm32l.rom` or `cm32l_pcm.rom`.
- **Control ROM** – `cm32l_control.rom`, `ctrl_cm32l.rom`, `ctrl_cm32l_1_00.rom`, `ctrl_cm32l_1_02.rom` or `ctrl_cm32ln_1_00.rom`.

### If you already have a ROM folder

FS-UAE uses the first folder that exists, even if it is empty. It looks first for `MT-32` in your ROMs folder, then for `mt32-roms` alongside it, and finally, on Windows, for `C:\mt32-rom-data`.

The usual location is `ROMs/MT-32` in your base folder, even when a game configuration sets its own `fs.rom_path`. FS-UAE does not look in a `Kickstarts/MT-32` folder of FS-UAE Launcher's: move the ROMs to `ROMs/MT-32`, or import them with the ROM manager. See [Folders used by FS-UAE](Folders.md).

## If the music is missing

If FS-UAE can’t load the ROMs when the game opens the synthesiser, the game keeps running without the Roland music. A warning appears, then after a while shrinks to a badge. Press **F12**: the Alerts panel opens with the warning (or choose **Alerts** in the dock, if you have seen it there before). Click **Import ROMs…** to open the ROM manager on its MT-32 tab, or **Open MT-32 ROM folder**. That opens the usual folder for both models and creates it if needed.

Check that the folder contains both ROMs for the model named in the alert. For more detail, open **Settings → Folders**, click **Open** next to **Logs** and look in `FS-UAE-5.log.txt`. The log gives the folder path and tells you whether a ROM is missing or unrecognised, or whether the two ROMs could not be used together.

After adding or replacing the ROMs, restart the game or reset the emulated Amiga. You can leave FS-UAE open. It reads the ROMs again when the game next opens the synthesiser. Once you hear the music, click **Dismiss** in Alerts to clear the badge. FS-UAE shows the warning at most once per launch.
