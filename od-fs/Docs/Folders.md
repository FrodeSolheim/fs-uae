# Folders used by FS-UAE

FS-UAE keeps your files in its base folder: its data folder, unless you choose another folder. [Data directory and Paths.ini](Development/Data%20directory%20and%20Paths.ini.md) specifies the details.

## The data folder

The data folder is:

- `C:\Users\<username>\AppData\Roaming\FS-UAE` on Windows.
- `/home/<username>/.local/share/FS-UAE` on Linux (`$XDG_DATA_HOME/FS-UAE` when `XDG_DATA_HOME` is set).
- `/Users/<username>/Library/Application Support/FS-UAE` on macOS.

The data folder is hidden on most systems. To open it, choose Settings in the dock, then Folders, which shows the base folder and where each of your folders is (and where screenshots go), each with an Open button.

On Windows, the data folder is in your roaming application data folder. With a roaming domain profile, Windows copies it between computers, large folders included, and OneDrive's folder backup covers Documents but not AppData: choose another base folder, or move the cache folder (below). Your roaming folder could also be stored elsewhere, especially on older Windows versions. While FS-UAE does not have official Snap or Flatpak packages, an unofficial FS-UAE version run via Snap or Flatpak may have its data folder somewhere under `$HOME/snap` or `$HOME/.var`.

## Choosing another base folder

On the Folders page (Settings in the dock), **Change…** chooses another folder as the base folder, for example the `FS-UAE` folder you use with FS-UAE 3 or FS-UAE Launcher. FS-UAE uses it from the next start: restart FS-UAE for the change to take effect. Nothing is moved: move your files, and `Settings.ini`, yourself if you want them in the new folder. While a change is waiting, the page shows the folder used from the next start. **Use default** goes back to the data folder.

FS-UAE never looks for an existing `FS-UAE` folder on its own: until you choose one, your files are in the data folder.

The choice is kept in `Paths.ini` in the data folder, as `base_dir`. You can also write the file yourself:

```ini
[paths]
base_dir = /home/user/FS-UAE
logs_dir = /tmp/FS-UAE Logs
```

- `base_dir`: the base folder. Without it, the base folder is the data folder.
- `cache_dir` and `logs_dir`: move the cache and logs folders, for example out of a roaming profile.

All three are optional. A relative `base_dir` is relative to the data folder, and relative `cache_dir` and `logs_dir` are relative to the base folder; `~/` is your home folder. If `Paths.ini` is not valid, FS-UAE shows the file and the line that is wrong, and does not start.

## A base folder for one run

`--base-dir=PATH` (or `--base-dir PATH`) on the command line chooses the base folder for one run, for scripts and tests, as in `fs-uae --base-dir=/home/user/FS-UAE Game.uae`. The `FS_UAE_BASE_DIR` environment variable does the same, after `--base-dir`. A relative path is relative to the current directory, as in `fs-uae --base-dir=. Game.uae`. No `Paths.ini` is read or written then, and the Folders page cannot change the base folder: it says what chose it. [Portable mode](Portable%20mode.md) makes the portable folder the base folder in the same way.

## Your folders

These folders in the base folder are created when FS-UAE starts:

- `ROMs`: Kickstart ROMs and the other ROMs of the emulated hardware (subfolders are searched too), and the MT-32 and CM-32L ROMs in its `MT-32` folder, created when you first import them. ROMs you import go here (see [ROM manager](ROM%20manager.md)).
- `Configurations`: your configurations.
- `Plugins`: plugins such as CAPSImg.
- `Logs` (`logs_dir`): the log files (below).

These are created when they are first used:

- `Saves`: the saved disks of [RP9 packages](RP9%20packages.md).
- `Cache` (`cache_dir`): files FS-UAE can delete and recreate without loss of data.
- `Screenshots`: the screenshots you take (below), created when you take the first one.

FS-UAE also looks for Kickstart ROMs in a `Kickstarts` folder in the base folder, as FS-UAE 3 and FS-UAE Launcher keep them, but never creates it (see [Kickstart ROMs](Kickstart%20ROMs.md)). It looks for shader presets in a `Shaders` folder in the base folder too, after the configuration's own folder, and never creates that either (see [Shaders](Shaders.md)). Each folder is found by its name, whatever its case (`roms` works too). Your other folders, such as `Floppies` or `Hard Drives`, are your own: the file requesters start in the base folder the first time, so they are one step away.

The settings file is `Settings.ini` in the base folder. If there is none, but there is a `Data/Settings.ini` (FS-UAE Launcher's), FS-UAE uses that one, so the two share their settings.

If a folder FS-UAE creates at startup cannot be created (on a drive that is not connected, for example), FS-UAE names it, and does not start. A missing folder is created with its parents, though: one on a mount point (such as `/media/usb`) whose drive is not mounted is created on the system disk.

## Screenshots

Screenshots you take go to `Screenshots` in the base folder, so that they are with the rest of your files and move with the base folder. The `screenshots_output_dir` setting in `Settings.ini` (FS-UAE Launcher's setting, used by FS-UAE 3 too) chooses another folder. The Folders page's Screenshots row shows where they go, with an Open button. FS-UAE 3 and FS-UAE Launcher keep theirs in `FS-UAE` in your Pictures folder when the setting is not set.

## Logs

FS-UAE's log file is `FS-UAE-5.log.txt` in the logs folder, written anew at each start. FS-UAE first keeps the log of the session before as the previous log file, `FS-UAE-5.previous.log.txt`, so that the log of a session that went wrong is still there after the next start.

When FS-UAE crashed, it says so at the next start in the crash window, and keeps the crashed session's log in the `Crash reports` folder in the logs folder, with the crash's report in official builds: see [Crash reporting](Crash%20reporting.md#the-files-in-the-crash-reports-folder) for what the folder holds and how long.
