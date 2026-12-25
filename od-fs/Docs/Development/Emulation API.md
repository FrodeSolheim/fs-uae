# Emulation API

The emulation API is the Python API of a plugin's emulation half: handlers called at the end of every emulated frame, on the emulation thread, that read the emulated Amiga's memory and rumble game controllers. It is the part of FS-UAE's [plugin API](Plugin%20API.md) for the emulation interpreter, the one a plugin's emulation half runs in; a plugin's UI half runs in the main interpreter, with other parts, such as the [surface API](Surface%20API.md). A plugin gets it from the plugin object its emulation half's `setup` is given: `plugin.emulation_api(1)`. Its version 1, the module `fsuae.api.emulation.v1`, is **provisional**: it may still change until it is declared stable.

Paths on this page are relative to `od-fs`. The docstrings in `Python/fsuae.api.plugin` are the reference for each call. How plugins are found and loaded is in [Plugin API](Plugin%20API.md).

## What is public

- **The plugin API's core**, `fsuae.api.plugin`: `EmulationPlugin`, the plugin object an emulation half's `setup(plugin)` is given, with the plugin's `name`, `folder` and `version` (from `Plugin.ini`) and `emulation_api(version)`. The core changes only by addition.
- **Version 1 of the emulation API**, `fsuae.api.emulation.v1`, what its `__all__` exports: the interfaces FS-UAE implements, `EmulationAPI`, `Memory`, `Input` and `Registration` (`typing.Protocol`s), the values `Frame` and `Region`, `FrameHandler`, and the exception `UnreadableAddress`.

Both import in plain Python, without FS-UAE, so a plugin's logic can be tested outside FS-UAE with the real types and fakes of the interfaces (as `tests/plugins/test_rumble.py` tests the Rumble plugin's). The rest is private and may change in any release: `fsuae.api.plugin._host`, which implements the interfaces, loads the plugins and calls their handlers, `fsuae.api.plugin._discovery`, and the `_fsuae_plugin` extension module under them.

## The emulation interpreter

The emulation halves run in an interpreter of their own, a subinterpreter with its own GIL (PEP 684), on the emulation thread. The emulation thread never waits for the GIL that the UI thread holds while it runs UI frames, so a slow UI frame does not make an emulated frame late, and a plugin cannot hold up the UI.

- **Its lifetime is the session's.** FS-UAE creates it at the first frame boundary of an emulation session, when a plugin chosen to run has an emulation half (the plugins are chosen once a run, at FS-UAE's start-up; see [Plugin API](Plugin%20API.md)), loads the plugins, and calls each plugin's `setup`; if none of them loads, it ends it again, and nothing runs in later frames. It ends the interpreter when the session ends, so each session starts with fresh plugin state. Creating it takes some tens of milliseconds, once.
- **What a plugin can import:** the standard library, `fsuae.api.plugin`, its own package, and extension modules that support an interpreter with its own GIL (multi-phase initialisation, `Py_MOD_PER_INTERPRETER_GIL_SUPPORTED`). FS-UAE's other modules cannot be imported there, by design: the emulation API is the only way into FS-UAE.
- **No threads:** the interpreter is created without threads, so starting one raises `RuntimeError` (a thread waiting for work would keep the session from ending). The API's functions work only in `setup` and in the handlers, on the emulation thread; elsewhere they raise `RuntimeError`.

## Setup and frame handlers

```python
from fsuae.api.plugin import EmulationPlugin
from fsuae.api.emulation.v1 import Frame


def setup(plugin: EmulationPlugin) -> None:
    emu = plugin.emulation_api(1)
    emu.on_frame_end(on_frame_end)


def on_frame_end(frame: Frame) -> None: ...
```

`setup(plugin)`, the entry point that `Plugin.ini` names, is called once a session. `plugin.emulation_api(1)` returns the emulation API's version 1, bound to the plugin: the same object each time for the whole session (an unknown version raises `ValueError`). A plugin keeps the plugin object, or the API object, to use them after `setup`.

`emu.on_frame_end(handler)` calls the handler at the end of every emulated frame with a `Frame`, and returns a `Registration`. A plugin may register several handlers, which are called in the order they were registered. A handler stays registered until `registration.cancel()` is called, the plugin's emulation half is turned off, or the session ends; a plugin that never cancels it need not keep the registration. A `Frame` is keyword-only, and tells:

- `number`: the frame's number: how many frames the Amiga has run in the session before this one, so the first frame is 0. Pauses do not count, and a reset of the Amiga does not restart it.
- `duration_ms`: the emulated frame's nominal length (about 20 ms for PAL, 16.7 ms for NTSC), for turning frames into milliseconds; not the time the frame took on the host.
- `warp`: the emulation runs as fast as it can, in any kind of warp (FS-UAE's warp mode, the emulator's turbo, or the automation channel's). A plugin should not rumble then, or knows to skip.
- `restored`: a savestate was restored since the last frame end (a loaded state, or a rewind), so values in memory may have jumped. A plugin that compares with the last frame should take the new values without acting on the change. Saving a state does not set it, as memory does not change.

The handlers run after the frame has been handed over for display, so their time does not delay the frame on screen, but it is taken from the time for the next one: keep them short. Memory is as the frame left it, before the commands sent to the session (a reset, a changed option) take effect. Their cost is the trace span `python plugins` (see [Timing trace](Timing%20trace.md)).

## Memory

`emu.memory` reads the emulated Amiga's RAM and ROM, by physical address, as the 68000 sees it (big-endian):

- `read_u8(address)`, `read_u16(address)` and `read_u32(address)`: a byte, a word and a long word.
- `read(address, length) -> bytes`: a run of bytes, which may cross from one bank to the next.
- `regions() -> list[Region]`: the RAM and ROM in the address space, as `Region(start=, size=, name=)`, one for each run of 64 KB banks of the same memory bank, named by it (chip RAM, slow RAM, fast RAM, the ROMs), so that a plugin knows where a game's data can be.

Only RAM and ROM can be read: reading custom chip registers or the CIAs would have side effects, so the reads make no bus access. Any other address (a chip register, unmapped space) raises `UnreadableAddress`, a `LookupError`, so that a plugin can catch exactly "this is not there" (its game is not running); a bad length raises `ValueError`. Memory cannot be written.

## Input

`emu.input.rumble(port, *, low, high, duration_ms)` rumbles the game controller in Amiga port `port` (0 to 3) for `duration_ms` milliseconds, with the strengths of its low and high frequency motors, from 0.0 to 1.0, given by keyword (`emu.input.rumble(1, low=0.8, high=0.4, duration_ms=300)`). Nothing happens if the port has no game controller or it cannot rumble. The call does not wait: the request goes to the main thread, which owns the input devices, and the rumble starts shortly after. A new rumble replaces the one playing, and a rumble with both strengths 0 stops it, as SDL's do. Each rumble is logged.

Effects longer than one pulse are built from several calls: a plugin sends a new rumble before the last one ends, as `Plugins/Rumble/rumble/effects.py` does for fades and bursts.

## Errors

A plugin whose `setup` raises is not loaded; one whose handler raises is logged and its emulation half turned off for the rest of the session: none of its handlers is called again. The emulation and the other plugins go on. What a plugin prints goes to the log (see [Plugin API](Plugin%20API.md#errors-and-the-log)).

## An example

The Rumble plugin in `Plugins/Rumble` rumbles the controller in the joystick port at events in a game. A smaller one, which rumbles when a byte that a game counts down (lives, energy) goes down:

```python
from fsuae.api.plugin import EmulationPlugin
from fsuae.api.emulation.v1 import Frame

COUNTER = 0x1000  # where the game keeps the count: an example
PORT = 1  # the joystick port


def setup(plugin: EmulationPlugin) -> None:
    emu = plugin.emulation_api(1)
    last: int | None = None

    def on_frame_end(frame: Frame) -> None:
        nonlocal last
        value = emu.memory.read_u8(COUNTER)
        if last is not None and value < last and not frame.warp and not frame.restored:
            emu.input.rumble(PORT, low=0.8, high=0.4, duration_ms=300)
        last = value

    emu.on_frame_end(on_frame_end)
```

A real plugin checks first that its game is running, by bytes of the game's code at a known address, catching `UnreadableAddress`, as `Plugins/Rumble/rumble/signatures.py` does: the same address holds other things in every other program. The Rumble plugin's `setup` also gives each of its parts only what it uses (`Rumbler(port=1, rumble=emu.input.rumble)`, `Turrican2(memory=emu.memory, rumbler=rumbler)`), so that its game logic can be tested with fakes.

## What version 1 will promise

Version 1 is provisional, so none of this applies yet. Once declared stable, the emulation API follows the same rules as the surface API once it is: within a version only additions (functions, fields, optional arguments), a breaking change makes a new version, and the version before it keeps working beside it for at least one release. Until then, plugins should expect changes.

## Where to look

| Topic | File |
|---|---|
| The plugin object (`EmulationPlugin`) | `Python/fsuae/api/plugin/__init__.py` |
| The emulation API's version 1 | `Python/fsuae/api/emulation/v1.py` |
| Its implementation, and calling the handlers | `Python/fsuae/api/plugin/_host.py` |
| The emulation interpreter, the frame hook and the `_fsuae_plugin` module | `fs/uae/pythonplugins.cpp`, called from `uae_fs_end_frame` in `bridge.cpp` |
| `Frame.restored` | `uae_fs_on_state_restored` in `bridge.cpp`, from `savestate_restore_finish` (`savestate.cpp`) |
| Rumble on the main thread | `fs/emu/input.h` (`fsemu_input_rumble_port`) |
| The Rumble plugin, and its test | `Plugins/Rumble`, `tests/plugins/test_rumble.py` |
