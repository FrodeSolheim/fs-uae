# Plugin API

The plugin API is the part of FS-UAE's Python API that is promised to stay stable for plugins. It is made of parts, each versioned on its own, and which parts a plugin can use depends on the interpreter its code runs in:

- **In the main interpreter**, on the UI thread: the [surface API](Surface%20API.md) (`fsapp.surfaceapi.v1`, from the plugin object: `plugin.surface_api(1)`), surfaces in the host window, their input events and drawing on them. Version 1 is provisional. It is the first part there; others can join it.
- **In the emulation interpreter**, on the emulation thread: the [emulation API](Emulation%20API.md) (`fsuae_plugin.emulation.v1`, from the plugin object: `plugin.emulation_api(1)`), handlers called at the end of every emulated frame that read the emulated Amiga's memory and rumble game controllers. Version 1 is provisional.

This page is about Python plugins: how they are found and loaded, and the two halves a plugin can have, one for each interpreter. Paths on it are relative to `od-fs`.

The plugin API is a contract, not a security boundary. A plugin is code with the user's rights, as a native plugin is, and comes only from the plugins folders, where the user puts it. Code that uses anything outside the plugin API is on its own when that changes.

## Two halves

A Python plugin has up to two halves, in one folder and one Python package:

- **The UI half** runs in the main interpreter, on the UI thread, as long as the UI does, with the parts of the plugin API available there, such as the surface API.
- **The emulation half** runs in the emulation interpreter, on the emulation thread, while an emulation session runs, and uses the emulation API, the only part available there.

Both halves import the same package, so shared code is written once, but each interpreter has its own copy of the modules and their state: the halves share no objects.

## Plugin folders

A Python plugin is a plugin folder, as a native plugin is (see [Plugins](../Plugins.md)): a folder with a `Plugin.ini`, in the plugins folder in the base folder, the `Plugins` folder that comes with FS-UAE, or the application's folder. A `[python]` section names the entry point of each half the plugin has, a function in a module of the plugin's package:

```ini
[plugin]
name = Rumble
version = 0.1

[python]
; a UI half (the Rumble plugin has none yet)
ui = rumble.ui:setup
emulation = rumble.emulation:setup
```

```text
Plugins/Rumble/
    Plugin.ini
    rumble/
        __init__.py
        ui.py             # def setup(plugin): ... (a UI half)
        emulation.py      # def setup(plugin): ...
```

**A plugin is one regular package**, a folder with an `__init__.py` beside `Plugin.ini` (`rumble/` above), and its entry points must both be in it (`rumble.emulation`, `rumble.ui`). An entry point is a module and a function, in Python names (`rumble.emulation:setup`; `setup` when the function is left out), never a path; module names outside ASCII must be in Unicode NFKC, the form Python gives the names in source code, and the package's folder and its `__init__.py` must be spelled as `Plugin.ini` spells them, case included, also where the file system ignores case. FS-UAE imports that package from the plugin's folder, and nothing else: the folder does not go on `sys.path`, so other files and folders beside the package cannot be imported. Keep a plugin's helpers inside its package, and import them relatively or by the package's name (`from . import effects`, `import rumble.effects`), at `setup` or later. Importing another plugin's package is not supported: it may work once that plugin is loaded, in the same interpreter, but nothing promises it. A folder may also hold native libraries (`Libs/<triplet>/`): a plugin can have both. Every Python plugin found runs: its UI half from FS-UAE's start-up, its emulation half in every session. `FSUAE_PYTHON_PLUGINS=0` starts none.

A plugin is known by its name (`[plugin] name`, else its folder's name, without case). When several plugin folders have a plugin of the same name, the first one found is used, in the order above (the plugins folder in the base folder first), so a copy in your plugins folder replaces the one that comes with FS-UAE; the others are skipped. A plugin is also skipped when its entry points are in two packages, when its package is another plugin's or exists already (a package of FS-UAE's or of the standard library), or when its package is not in its folder (as spelled) or has no `__init__.py`, and when an entry point is not a module and a function. Each skipped plugin is logged (`Python/fsuae_plugin/_discovery.py`). The plugins are chosen once a run, when FS-UAE starts, for both halves, so that a plugin's two halves always come from the same copy. The choice fixes which plugins run, from which folders, with which `Plugin.ini`: a plugin added, a copy that would now win, or a changed `Plugin.ini`, takes effect when FS-UAE is started again. What is in a chosen folder is read when a half is loaded: a UI half's once a run, and an emulation half's at the start of each session (each session has a fresh interpreter). So a change to an emulation half's Python files takes effect at the next session, and a plugin folder moved or removed while FS-UAE runs makes its emulation half fail to load at the next session (logged), with no other copy taking its place until FS-UAE is started again.

A development build has no `Plugins` folder of its own; link the repository's in (`ln -s ../../od-fs/Plugins/ .build/dev/Plugins`) to try the plugins kept there.

## The UI half

The UI half's `setup(plugin)` is called once, at the end of FS-UAE's start-up, on the UI thread, with a `fsuae_plugin.UIPlugin`: the plugin's `name`, `folder` and `version`, and `surface_api(1)`, the surface API bound to the plugin, the same object every time. Keep the plugin object to get it later. The UI half lives as long as the UI does.

```python
from fsapp.surfaceapi.v1 import Role
from fsuae_plugin import UIPlugin


def setup(plugin: UIPlugin) -> None:
    api = plugin.surface_api(1)
    overlay = api.create_surface((120, 40), role=Role.OVERLAY)
    canvas = overlay.canvas()
    canvas.fill_rectangle(0, 0, 120, 40, (255, 0, 0, 255))
    overlay.commit()
    overlay.show()
```

What a plugin makes through its API object is the plugin's: its surfaces (with their children and popups), its timers and its UI frame callbacks. A callback stays until it is cancelled, also when the code that registered it no longer holds the API object, and a plugin may register several. An exception in one of its callbacks (a surface's event handler, a timer, a UI frame callback) is logged with the plugin's name, and the plugin goes on. When its `setup` raises, its surfaces are destroyed, its timers and UI frame callbacks cancelled, and its package unloaded.

A plugin can draw its windows with its own copy of fsgui, FS-UAE's toolkit, which is made to be copied into a plugin's package (`mypackage/_vendor/fsgui`, imported relatively). Give the copy the plugin's API object before creating windows, `fsgui_init(plugin.surface_api(1))`, so that its windows and its frame are the plugin's. fsgui itself is not part of the plugin API.

The UI half's parts end at the surface API for now: it is not told when an emulation session starts or ends, and cannot talk to its emulation half.

What a plugin prints, and the tracebacks of its errors, go to FS-UAE's log, a line at a time, as do the plugins loaded; the lines of the emulation half, and FS-UAE's lines about plugins, are prefixed with `[PLUGINS]`. A plugin half that cannot be loaded is logged and left out, and an emulation half whose handler fails is turned off for the session (a UI half goes on; see above); FS-UAE and the other plugins go on. That includes a plugin that raises `SystemExit`: it ends the plugin, not FS-UAE. A plugin left out does not affect the others: when its loading fails, its package and everything in it are removed from Python's import cache.

## Where to look

| Topic | File |
|---|---|
| Finding plugin folders | `fs/uae/plugins.cpp` (`fsuae_plugins_for_each_folder`) |
| Loading the plugins' emulation halves, and their log | `Python/fsuae_plugin/_host.py` |
| Loading the plugins' UI halves | `Python/fsuae_plugin/_uihost.py`, called at the end of `Python/app/app_init.py` |
| Importing a plugin's package, for both halves | `Python/fsuae_plugin/_loading.py` |
| Choosing the plugins, once a run | `Python/fsuae_plugin/_discovery.py`, `Python/fsuae_plugin/_uihost.py` (`choose`) |
| The surface API bound to a plugin | `Python/fsapp/surfaceapi/_impl_v1.py` (`Client`) |
| The emulation API | [Emulation API](Emulation%20API.md) |
| The surface API | [Surface API](Surface%20API.md) |
| The Rumble plugin | `Plugins/Rumble` |
