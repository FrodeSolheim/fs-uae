# Folders used by FS-UAE

This page says where FS-UAE keeps your files, how to choose another folder for them, and what goes where. [Data directory and Paths.ini](Development/Data%20directory%20and%20Paths.ini.md) specifies the details.

## The data folder

FS-UAE keeps your files (Kickstart ROMs, configurations, plugins, logs and its settings file) in its data folder. Unless you choose another folder, the data folder is the default data folder:

- `C:\Users\<username>\AppData\Roaming\FS-UAE` on Windows.
- `/home/<username>/.local/share/FS-UAE` on Linux (`$XDG_DATA_HOME/FS-UAE` when `XDG_DATA_HOME` is set).
- `/Users/<username>/Library/Application Support/FS-UAE` on macOS.

The default data folder is hidden on most systems. To open the data folder, choose Settings in the dock, then Folders: its Open button opens the data folder FS-UAE uses, and the page also shows where each of your folders is (and where screenshots go), each with an Open button. When the data folder is another folder than the default data folder, the page shows the default data folder under it.

On Windows, the default data folder is in your roaming application data folder. With a roaming domain profile, Windows copies it between computers, large folders included, and OneDrive's folder backup covers Documents but not AppData: choose another data folder, or move the cache folder (below). Your roaming folder could also be stored elsewhere, especially on older Windows versions. While FS-UAE does not have official Snap or Flatpak packages, an unofficial FS-UAE version run via Snap or Flatpak may have its default data folder somewhere under `$HOME/snap` or `$HOME/.var`.

## Choosing another data folder

On the Folders page (Settings in the dock), **Change…** chooses another folder as the data folder, for example the `FS-UAE` folder you use with FS-UAE 3 or FS-UAE Launcher. FS-UAE uses it from the next start: restart FS-UAE for the change to take effect. Nothing is moved: move your files, and `Settings.ini`, yourself if you want them in the new folder. While a change is waiting, the page shows the folder used from the next start. **Use default** goes back to the default data folder.

FS-UAE never looks for an existing `FS-UAE` folder on its own: until you choose one, your files are in the default data folder.

The choice is kept in `Paths.ini` in the default data folder, as `base_dir`. You can also write the file yourself:

```ini
[paths]
base_dir = /home/user/FS-UAE
logs_dir = /tmp/FS-UAE Logs
```

- `base_dir`: the data folder. Without it, the data folder is the default data folder.
- `cache_dir` and `logs_dir`: move the cache and logs folders, for example out of a roaming profile.

All three are optional. A relative `base_dir` is relative to the default data folder, and relative `cache_dir` and `logs_dir` are relative to the data folder; `~/` is your home folder. If `Paths.ini` is not valid, FS-UAE shows the file and the line that is wrong, and does not start.

## A data folder for one run

`--base-dir=PATH` (or `--base-dir PATH`) on the command line chooses the data folder for one run, for scripts and tests, as in `fs-uae --base-dir=/home/user/FS-UAE Game.uae`. The `FS_UAE_BASE_DIR` environment variable does the same, after `--base-dir`. A relative path is relative to the current directory, as in `fs-uae --base-dir=. Game.uae`. No `Paths.ini` is read or written then, and the Folders page cannot change the data folder: it says what chose it. In [portable mode](Portable%20mode.md), the portable folder takes the default data folder's place instead: it is the data folder, unless its own `Paths.ini` names another.

## Earlier names

FS-UAE 5.0.8 called the data folder the base directory, and the base folder on its Folders page, and it called the default data folder the data folder. Only the words have changed: the folders are where they were. The names in files and on the command line keep the old word: `base_dir` in `Paths.ini`, `--base-dir` and `FS_UAE_BASE_DIR`.

FS-UAE 3 and FS-UAE Launcher call their own folder (such as `Documents/FS-UAE` or `~/FS-UAE`) the base directory. You can choose it as FS-UAE's data folder (above), and FS-UAE then finds your files there. The legacy `Data` subfolder in it, which FS-UAE 3 and FS-UAE Launcher create, is not FS-UAE's data folder.

## Your folders

These folders in the data folder are created when FS-UAE starts:

- `ROMs`: Kickstart ROMs and the other ROMs of the emulated hardware (subfolders are searched too), and the MT-32 and CM-32L ROMs in its `MT-32` folder, created when you first import them. ROMs you import go here (see [ROM manager](ROM%20manager.md)).
- `Configurations`: your configurations.
- `Plugins`: plugins such as CAPSImg.
- `Logs` (`logs_dir`): the log files (below).

These are created when they are first used:

- `Saves`: the saved disks of [RP9 packages](RP9%20packages.md).
- `Shared`: files for the workspace's Shared volume, created when you first open it. The volume shows them when the Workspace menu's Backdrop > Show icons is on. Put files there with your file manager: pictures and texts open in MultiView from Shared's window, ADF files in the ADF Viewer, and games, disk images and configurations start as when you drop them on FS-UAE's window. A configuration can also have it in the Amiga, as the volume Shared:, with Shared volume on its Hard drives page (saved as `shared_volume = 1` in `.fs-uae` files): FS-UAE adds it after the configuration's other hard drives when it starts, wherever the data folder is. A configuration with a volume called Shared of its own, such as Amiga Forever's systems, keeps that one.
- `Cache` (`cache_dir`): files FS-UAE can delete and recreate without loss of data. Its `Ram Disk` folder holds the workspace's Ram Disk volume, created when you first open it, and is emptied each time FS-UAE starts, as the Amiga's RAM disk is by a reset: don't keep anything there.
- `Screenshots`: the screenshots you take (below), created when you take the first one.
- `Resources`: files FS-UAE uses that you add yourself, looked for before those that come with FS-UAE. For a WHDLoad game that is set to run with another WHDLoad version than the one FS-UAE comes with (19.2), FS-UAE downloads that version's release archive, such as `WHDLoad_20.1_usr.lzx`, into `Resources/WHDLoad` when the game starts; you can also put it there yourself, unchanged, for example to play without a network connection (see [WHDLoad support](WHDLoad%20support.md)). The settings window's Folders page has a button that opens it.

FS-UAE also looks for Kickstart ROMs in a `Kickstarts` folder in the data folder, as FS-UAE 3 and FS-UAE Launcher keep them, but never creates it (see [Kickstart ROMs](Kickstart%20ROMs.md)). It looks for shader presets in a `Shaders` folder in `Resources`, after the configuration's own folder and before those that come with FS-UAE, and never creates that either (see [Shaders](Shaders.md)); FS-UAE 3's `Shaders` folder in the data folder is not used. Each folder in the data folder is found by its name, whatever its case (`roms` works too). Your other folders, such as `Floppies` or `Hard Drives`, are your own: the file requesters start in the data folder the first time, so they are one step away.

The settings file is `Settings.ini` in the data folder. If there is none, but there is a `Data/Settings.ini` in the legacy `Data` subfolder (FS-UAE Launcher's settings file), FS-UAE uses that one, so the two share their settings.

If a folder FS-UAE creates at startup cannot be created (on a drive that is not connected, for example), FS-UAE names it, and does not start. A missing folder is created with its parents, though: one on a mount point (such as `/media/usb`) whose drive is not mounted is created on the system disk.

## Screenshots

Screenshots you take go to `Screenshots` in the data folder, so that they are with the rest of your files and move with the data folder. The `screenshots_output_dir` setting in `Settings.ini` (FS-UAE Launcher's setting, used by FS-UAE 3 too) chooses another folder. The Folders page's Screenshots row shows where they go, with an Open button. FS-UAE 3 and FS-UAE Launcher keep theirs in `FS-UAE` in your Pictures folder when the setting is not set.

## Logs

FS-UAE's log file is `FS-UAE-5.log.txt` in the logs folder, written anew at each start. FS-UAE first keeps the log of the session before as the previous log file, `FS-UAE-5.previous.log.txt`, so that the log of a session that went wrong is still there after the next start.

When FS-UAE crashed, it says so at the next start in the crash window, and keeps the crashed session's log in the `Crash reports` folder in the logs folder, with the crash's report in official builds: see [Crash reporting](Crash%20reporting.md#the-files-in-the-crash-reports-folder) for what the folder holds and how long.
