# Automation channel

The automation channel lets another program drive a running FS-UAE: a GUI test, an emulation test, a script or an AI agent (a **client**). The client sends requests on FS-UAE's stdin and reads the replies from its stdout, one JSON object per line both ways (JSON Lines). The channel is in fsapp (`od-fs/fsapp/fsapp-automation.h`), and each module adds its own commands to it.

This page describes the transport, the protocol, each command in full, how the channel works across the modules, how a module adds a command, and the Python helper the tests use. An overview for those who drive FS-UAE, with examples and a minimal client, is in [Automation channel](../Automation%20channel.md).

## Turning it on

- `FSUAE_AUTOMATION=stdio` turns the channel on. Any other value is logged as unknown (`[AUTO] Unknown FSUAE_AUTOMATION value: ...`), and the channel stays off. Off (the default), FS-UAE does not read stdin, and nothing else changes.
- `FSUAE_AUTOMATION_LOG` sets which log lines go to stdout while the channel is on: `off`, `critical`, `error`, `warning`, `info` (the default), `debug`, `verbose` or `trace`, each letting through that level and those above it, from the first log line on. The `log` command changes it while FS-UAE runs. The log file still gets every line (see [Log](Log.md)).
- `FSUAE_AUTOMATION_START_PAUSED=1` makes every emulation session start paused, at the start of its first frame (frame number 0), before it has run: `session-started` says `paused` `true`, and `status` says paused at frame 0 until a `run` or `resume`. It is taken as a run's end is (`fsemu_automation_should_pause`), so the UI shows the pause as for `pause`. It applies to every session, also one started later from the UI, and only while the channel is on; any other value leaves it off. The log says `Automation: sessions start paused (FSUAE_AUTOMATION_START_PAUSED=1)`.

```sh
FSUAE_AUTOMATION=stdio FSUAE_AUTOMATION_LOG=warning fs-uae game.uae < script.jsonl
```

## Transport

- **stdin** has the requests, one per line. A thread of its own (`stdin`) reads it, from when the main loop starts; it parses each line and hands it to the main thread, which handles the requests in the order they came, each at the next chance its thread gets. There is no scheduling: a request is not held for a later frame or time.
- **stdout** has the replies and the log lines. A line that starts with `{` is a reply; any other line is a log line, which starts with its padded time (`    12.345678 main   I ...`). Both are written by the log writer, in the order they were queued, so the log lines that a command caused come before its `done`. A reply is always one line, however long. stdout is the only place replies go; the log file has none.
- **stderr** gets nothing from FS-UAE's own code, but libraries and code shared with WinUAE may write to it, and the debugger console writes there while the channel is on. A client must read it or send it to a file, since a full pipe blocks whoever writes to it.
- **The end of stdin:** once stdin is closed and no command is pending, FS-UAE quits, as the `quit` command does. A script piped in runs to completion, and FS-UAE never keeps running after its client has gone.
- **The debugger** never reads stdin while the channel is on: its prompt logs a warning and returns at once, instead of taking the channel's requests or waiting for input that never comes. Its output goes to stderr.
- On Windows, the requests are read from the standard input handle, which the console proxy passes on to the real executable.

## Requests

```json
{"id": "k1", "cmd": "status"}
```

- `cmd` names the command: `<family>.<verb>` (such as `sdl.key.press`) or one word for a command outside a family (such as `status`).
- `id` is optional: any string the client chooses, repeated in the replies. Without it, the replies use the line number instead (`"L17"`, counting every line of stdin from 1, comments and blank lines too).
- The command's arguments are the other fields, at the top level. An unknown field, a field of the wrong type and a required field that is missing give `err`, so that typos do not go unnoticed. The fields `at`, `in` and `after_ms` are reserved for scheduling, which there is not yet, and give `err` too.
- A line that starts with `#` (after spaces) is a comment, and a blank line is ignored: neither gets a reply.
- A line is at most 64 KiB (65536 bytes, without its newline); a longer one gets `err` and is skipped. Lines end with a newline, optionally after a carriage return.

## Replies

```text
{"type":"ok","id":"s"}
{"type":"done","id":"s"}
{"type":"err","id":"x","error":"unknown command: no.such.command"}
{"type":"event","event":"session-started"}
```

`type` is one of:

- `ok`: accepted, for a command that completes later (such as `sync`).
- `done`: completed. The command's results are further fields.
- `err`: rejected or failed (bad JSON, an unknown command or field, a wrong value), with a text for people in `error`.
- `cancelled`: dropped before it took effect (such as when the session ends), with a `reason`.
- `event`: sent unprompted, with no `id`; `event` names it. Events come with the commands that ask for them, such as the session's events and frame events.

While an emulation session runs, every `done` has `frame`: the frame number when the command took effect (see [The frame number](#the-frame-number)). A command that knows a better frame number (`run`, `wait.frame`) gives its own; for the others, the channel asks fsemu when it sends the `done`.

Every request gets exactly one final reply: `done`, `err` or `cancelled`. A command that completes at once gets only that; one that completes later gets `ok` first, and is **pending** until its final reply. Clients ignore reply fields they do not know, so fields can be added without breaking them. A client should report lines that start with `{` but do not parse (raw output that ran into a reply), and skip them.

A line that is not JSON has no id to read, so its `err` has the line's number. A request whose JSON is good but whose fields are not gets its own id.

## Commands

### status

The state of FS-UAE: `done` with

- `session`: the emulation session's state, `none` (no session has been started, or one has stopped and FS-UAE waits for the next), `starting` (started, before its first emulated frame), `running` or `stopping` (the session has been told to stop and has not stopped yet, FS-UAE quits, or the emulation has ended).
- `paused`: whether the emulation is paused (at a frame's start); `false` without a session.
- `frame`: the frame number, or `null` without a session.
- `fps`: the emulated frame rate (frames per second), or `null` without a session.
- `window`: the host window's size in pixels, `[width, height]`, or `null` before the window exists.
- `scale`: the display scale, or `null` before the window exists.
- `grab`: whether the input grab is on (wanted: it is suspended, and the Amiga does not get the mouse, while a UI window has the keyboard focus).
- `pending`: the number of pending commands.
- `dropped_events`: the number of events dropped because the client did not read them in time (only events that may be dropped, such as frame events, are ever dropped; replies never are).

```text
{"id":"s","cmd":"status"}
{"type":"done","id":"s","grab":false,"paused":false,"frame":null,"fps":null,"session":"none","window":[1082,852],"scale":1,"pending":0,"dropped_events":0}
```

### sync

`ok`, then `done` once the main thread has handled everything that came before the request (the requests before it, and the events they pushed).

### log

`level`: which log lines go to stdout from now on, as `FSUAE_AUTOMATION_LOG` (`off`, `critical`, `error`, `warning`, `info`, `debug`, `verbose`, `trace`). An unknown level gives `err`. The line that logs the change comes before the change, so it is on stdout whatever the new level.

### quit

FS-UAE quits, as when the host window is closed, and exits with 0. `done` comes before the log lines of the shutdown.

When FS-UAE quits (for `quit`, the end of stdin or any other reason), the requests that come too late still get their final reply, `cancelled` with `reason` `FS-UAE quits`: those read after the main loop has ended, or read before and not yet dispatched, and the commands still pending once the other threads have ended (a press still held, a `sync` whose marker was not handled). Commands that end with the session get their own `cancelled` first (`the session has ended`). What remains without a reply: requests written after FS-UAE has stopped reading (it exits without reading stdin to its end), and the replies of a crash.

### pause

Pauses the emulation, through fsemu's own pause (as Mod+P does): it takes effect at the start of the next emulated frame (`fsemu-frame.cpp`), and that frame does not run. `ok`, then `done` with `frame` once the emulation has paused, the frame number it is paused at; `done` at once when it is already paused. A `run` in progress is cancelled (`cancelled`, `reason` `paused`). `err` without a session.

### resume

Resumes the emulation, which then runs on without an end. `ok`, then `done` once the emulation runs again; `done` at once when it is not paused. A `run` in progress is cancelled (`reason` `resumed`), and so is a `pause` that has not taken effect yet. `err` without a session.

### run

`frames` (1 or more), `warp` (optional, `false` by default): resumes the emulation, runs that many emulated frames and pauses again at the start of the frame after them. `ok`, then `done` with `frame` once paused: the frame number before the run plus `frames`. While paused, the paused frame is the first one run; while running, the frame in progress counts as the first (then the run can be a frame short). A `run` while one is in progress gives `err`; `pause` and `resume` cancel it, and so does the session's end. `err` without a session.

```text
{"id":"p","cmd":"pause"}
{"type":"ok","id":"p"}
{"type":"done","id":"p","frame":1}
{"id":"r","cmd":"run","frames":50}
{"type":"ok","id":"r"}
{"type":"done","id":"r","frame":51}
```

With `warp` `true`, the run's frames are emulated as fast as the computer can, unpaced (no wait for a frame's planned start or for a line's, no vertical blank, and the audio dropped, as fsemu's warp does). The channel's warp is a state of its own, which `fsemu_frame_warping` reads beside fsemu's warp and the core's (`fsemu_automation_run_warps`); it is set when the run is handled and cleared when the run pauses at its end or is cancelled, so nothing of it is left after the run. It does not use fsemu's warp actions: fsemu's own warp (`fsemu_control_set_warp`, used today by `FSEMU_TEST_ACTIONS`' `warp`) is not changed, though a run's resume turns it off as every resume does. Every warped frame is drawn, so a `screenshot` after the run shows its last frame, the same picture as after the same run in real time. An AROS boot to frame 1500 took 4.3 s in warp and 30 s in real time, headless with llvmpipe (2026-12-01).

```text
{"id":"r","cmd":"run","frames":300,"warp":true}
{"type":"ok","id":"r"}
{"type":"done","id":"r","frame":300}
```

Input sent while paused reaches the emulation in the first line of the first frame the next `run` (or `resume`) runs. The main thread queues the input actions (fsemu's action queue) as it handles the events, also while the emulation is paused, and the emulation takes in what is queued at every scanline (`od-fs/input_fs.cpp`'s `handle_msgpump`, then `fsuae_events_input_handler_loop` in `od-fs/fsuae/fsuae-events.cpp`), so the resumed frame's first line takes all of it. Checked with the timing trace in an AROS session in both modes of the main loop: keys pressed while paused (`FSAPP_TEST_INPUT`), then `run` with 5 frames, gave one `input taken in` instant with `line` 1 and all four actions (two presses and their releases), in the resumed frame, and none in the paused one.

### wait.frame

`frame` (a frame number, 0 or more) or `frames` (1 or more), exactly one of them: waits until that frame has run. With `frames`, that many frames from the frame in progress: the frame number then plus `frames` minus 1, so that the frame number is `frames` higher when it completes, as after a `run`. `ok`, then `done` with `frame` once that frame has run: the frame number then, the waited frame's plus 1. A frame that has already run gives `done` at once, without `ok`. While paused it stays pending, until a `run` or `resume` gets there; it counts as pending for the end of stdin, so FS-UAE keeps running until it completes. `cancelled` (`reason` `the session has ended`) when the session ends first; `err` without a session.

### events

`frames` (`true` or `false`) and optional `every` (1 or more, default 1): frame events on or off. While on, a frame event comes after each emulated frame run whose frame number is a multiple of `every`:

```text
{"type":"event","event":"frame","frame":25}
```

None come while paused, since no frames run. Frame events may be dropped when the client does not read them in time (they are counted in `status`'s `dropped_events`); they are for logging and checking timing in a harness. A client that waits for the emulation should use `wait.frame` and `frame` instead. `done` at once, also without a session.

### screenshot

`path` (optional): a screenshot of the composited window (the emulation surface and the UI, as shown) at the next swap, written as PNG, with the host window's size in pixels. `ok`, then `done` once the file is written, with:

- `path`: the file written, as an absolute path.
- `swap`: the swap whose picture it is.
- `frame` (in a session): the frame number of the emulated frame whose picture the swap shows, or `null` while the emulation surface shows no picture (before the session's first picture). While paused, that is the last frame run (one less than `pause`'s or `run`'s `frame`), and the same in every screenshot until the emulation runs again.

A relative `path` is relative to FS-UAE's working directory. Without one, the file gets a generated name, `FS-UAE <date> <time>.png` (such as `FS-UAE 2026-11-30 14.03.27.png`, with ` 2`, ` 3` and so on before `.png` when the name is taken), in FS-UAE's screenshots directory: `FSEMU_SCREENSHOTS_DIR`, else Settings.ini's `screenshots_output_dir`, else `Screenshots` in the data directory (made when missing; fsemu gives it, and without fsemu it would be the working directory). A file that cannot be written gives `err` (after `ok`).

The screenshot requests a frame of the host window, so it completes also while idle and while paused, and it is pending until written (the end of stdin waits for it). Several screenshots requested before the same swap are taken from it.

```text
{"id":"s","cmd":"screenshot","path":"shot.png"}
{"type":"ok","id":"s"}
{"type":"done","id":"s","path":"/home/user/shot.png","swap":212,"frame":200}
```

How it works: the main thread finds the path, numbers the screenshot and queues it (`fsapp/fsapp-automation-screenshot.h`), and the host window side puts the number of the latest screenshot requested in the snapshot it writes for the drawing side. Before the swap of a frame drawn from a snapshot with screenshots not taken yet, the drawing side (the render thread in render thread mode, the main thread in one-thread mode) reads the back buffer as the GL grab does and writes the screenshots queued up to that number. So the screenshot shows a frame whose host window side ran after the request was handled. fsemu gives the screenshots directory and the frame number shown (each emulated picture takes its frame number from its frame's info when the drawing side commits it), since fsapp may not call fsemu.

In AROS's first dozen frames, the display's frame ends a few lines into the next frame and the picture is posted whole then (`od-fs/video_fs.cpp`), so a pause there shows the picture of the frame before the last one run until the emulation runs again.

### ui.sync

`ok`, then `done` once the UI thread has handled everything that came before the request (the requests before it and the events they pushed, delivered to the UI and laid out) and the UI frame after that has been shown in a swap. It requests that UI frame (and a frame of the host window to show it), so it completes also when nothing changes, while idle, without a session and while the emulation is paused. `done` has:

- `ui_frame`: the number of the UI frame whose state is shown (UI frames are numbered from 1).
- `swap`: the swap that showed it: the swap that showed that UI frame's record, or, if it changed nothing, the record of the latest UI frame before it that changed something (so it can be an earlier swap than the last).

```text
{"id":"u","cmd":"ui.sync"}
{"type":"ok","id":"u"}
{"type":"done","id":"u","ui_frame":10,"swap":103}
```

A screenshot or UI tree taken after `ui.sync` is not from before the input that came before it.

### ui.tree

A UI tree: what the UI shows, as JSON, so that a test can find a widget, check that it is shown, not covered, enabled, focused or has the right text, and where to click it, without reading screenshots. `ok`, then `done` in the next UI frame, after its layout, with:

- `tree`: the tree (below), always on one line however large; or, with `path`, nothing of it: it is written to that file instead (one line), and `done` has `path`. A file that cannot be written gives `err`.
- `ui_frame`: the UI frame it describes.
- `frame`: while a session runs, the frame number when it was taken, the same as the tree's.

Optional fields:

- `path`: the file to write the tree to. Large trees are better written to a file and searched (with `jq`, for example) than read whole.
- `surface`: a surface's id: only that surface is listed (still with what covers it). An id that is not a surface's gives `err`.

Do a `ui.sync` first after input, so that the tree is not from before it: the surface list is captured on the main thread when the command is handled, and is the state of the last UI frame's record applied.

```text
{"id":"s","cmd":"ui.tree"}
{"type":"ok","id":"s"}
{"type":"done","id":"s","tree":{"scale":1,"window":[1082,852],"ui_frame":13,"surfaces":[...]},"ui_frame":13}
```

The tree has `scale` (the display scale), `window` (the host window's size, `[width, height]`; both `null` before the host window exists), `ui_frame`, `frame` (the frame number, while a session runs; `fsapp_automation_get_frame`), and `surfaces`: every surface, back to front as stacked (fsapp's stacking order, the same that hit testing uses). Rectangles are `[x, y, width, height]` in host window pixels, the pixels of the mouse commands and screenshots; widgets' rectangles come from fsgui's design units by the edge rounding fsgui draws with (`fsgui/scale.py`). Fields at their default are left out, to keep the tree small.

Each surface has:

- `id`: the surface's id (an integer, the same as `_fsapp_surface.get_id` gives in Python), stable while the surface lives.
- `role`: `top-level`, `child`, `popup` or `overlay`.
- `band`: the band of its tree's top-level (`background`, `normal`, `panel`, `chrome`), or `null` for an overlay.
- `parent`: a child's or popup's parent's id, else `null`.
- `rect`: where it is drawn and hit tested (its device rectangle, clipped to its clip rectangle).
- `kind`: what provides it: `fsgui` (an fsgui window), `emulation` (the emulation surface), `overlay` (an overlay that describes nothing itself) or `surface` (any other, such as the emulator window's backdrop).
- `visible`: `false` when it is not shown (it or a parent is hidden).
- `input`: `false` when it takes no pointer input: an overlay, a hidden surface or an empty rectangle.
- `focus`: `true` for the surface that gets the keys (the focused tree's key target).
- `covered`: `partial` or `full` when surfaces in front of it that take pointer input lie over its rectangle (overlays and hidden surfaces do not count); left out when nothing does, and for hidden surfaces. Its own children and popups count too, since they take the presses there: a window whose child surface fills it is `full`, as the emulator window is under the emulation surface (in the example below).
- `class` and `widgets`, for an fsgui window: the window's class, and its widget tree (a list with the window itself, whose children are its widgets). A surface that is not shown has no `widgets`.

Each widget has:

- `class`: its class (`Button`, `Label`, `SessionButton`).
- `name`: its name, when it has one (see below).
- `rect`: its rectangle, as drawn. The window's is its surface's, with its title bar and borders.
- `visible_rect`: the part of it inside its parents and its surface, when that is not all of it (empty, `[x, y, 0, 0]`, when nothing of it is inside).
- `visible`: `false` for a hidden widget, which is listed with `class`, `name`, `rect` and `visible_rect` only, without its children.
- `enabled`: `false` when disabled.
- `focused`: `true` for its window's focused widget (whether the window has the keys is its surface's `focus`).
- `hovered`, `pressed`: `true` while the pointer is over it or has pressed it, for widgets that track these (buttons, check boxes, sliders).
- `text`: the text it shows: a label's or button's text, a text field's contents (what is being typed, while it has focus), a check box's label, a choice's shown item. Left out when empty.
- `value`: its value, where its class has one: a check box's checked state (`true` or `false`), a slider's value, a choice's index.
- `colors`: `foreground` (its text colour) and `background` (a background of its own) as `#rrggbb` or `#rrggbbaa`, each left out at its default: the theme's text colour, and no background of its own.
- `covered`: `partial` or `full` when surfaces in front of its surface that take pointer input lie over its visible rectangle.
- `children`: its child widgets, in the order they were added.

A trimmed example, pretty-printed (on the channel it is one line):

```json
{"scale": 1, "window": [1082, 852], "ui_frame": 13, "surfaces": [
  {"id": 281472500042240, "role": "top-level", "band": "background", "parent": null, "rect": [1, 41, 1080, 810], "kind": "fsgui", "covered": "full", "class": "EmulatorWindow", "widgets": [...]},
  {"id": 187651413266496, "role": "child", "band": "background", "parent": 281472500042240, "rect": [1, 41, 1080, 810], "kind": "emulation", "covered": "partial"},
  {"id": 281472769596416, "role": "top-level", "band": "panel", "parent": null, "rect": [1, 723, 1080, 44], "kind": "fsgui", "class": "SessionWindow",
   "widgets": [{"class": "SessionWindow", "rect": [1, 723, 1080, 44], "text": "Session", "colors": {"background": "#f4f4f4"}, "children": [
     {"class": "SessionButton", "name": "reset", "rect": [13, 731, 67, 28], "text": "Reset"},
     {"class": "SessionButton", "name": "pause", "rect": [88, 731, 82, 28], "text": "Resume"}]}]}]}
```

**Widget names and paths.** A widget can have a name (`name`, a constructor argument of `Widget` and of the common widget classes, and an attribute), set where tests need a stable way to refer to it: the session window's buttons are `reset`, `pause` and `configuration`, the configuration window's `save` and `start`, a floppy row's Inspect button `inspect-df<n>` (its drive's number), an error requester's (`fsuae/gui/errorrequester.py`) `ok` and `show-in-folder`, the dock's tiles `dock-<icon>` with the icon's name in lower case (such as `dock-alerts`, whose text is its accessible name), the Alerts panel `alerts-panel` with its links `see-all` and `dismiss-all`, the preparing panel `preparing-panel` (`app/preparingpanel.py`, while a launch has been prepared for 0.3 s) with its `step`, `progress` and `cancel`, and an alert card `alert-<id>` (such as `alert-mt32-roms`) with its buttons `dismiss` and the alert's actions (`open-rom-folder`, `help`). A widget's **path** is its window's class, then each widget's class and index among its siblings of that class (counted from 0, named siblings too), down to it: `SettingsWindow/Group[1]/Button[0]`; a named widget is `#<name>` in place of its part: `SettingsWindow/#ok`, `SessionWindow/#pause`. Paths are not in the tree (a client can make them from the tree); `widget_path` in `Python/fsgui/_uitree.py` makes them in fsgui.

### ui.hittest

`x`, `y` (numbers, fractions allowed, host window pixels as for [sdl.mouse.move](#sdlmousemove)): which surface and widget a press of the mouse at that position would go to, by the hit testing that real pointer events go through, so that a test cannot disagree with it. `ok`, then `done` in the next UI frame, after its layout, with:

- `surface`: the surface's id (as in `ui.tree`), or `null` outside every surface that takes pointer input (outside the host window too).
- `widget`: the widget's path (see [Widget names and paths](#uitree): `ConfigurationWindow/BottomBar[0]/#start`, with `#<name>` for a named widget), the window's own path where none of its widgets is at the point (its class, or its name), or `null`: outside every surface, for a surface that has no widgets (the emulation surface), and for one whose window ignores the pointer (a decoration window).

```text
{"id":"h","cmd":"ui.hittest","x":969,"y":809}
{"type":"ok","id":"h"}
{"type":"done","id":"h","surface":281472769596416,"widget":"ConfigurationWindow/BottomBar[0]/#start"}
```

The surface comes from fsapp's routing hit test (`fsapp_routing_hit_test`, the function that routes real pointer events), run on the main thread when the command is handled, on the surface list of the last UI frame's record applied: the topmost surface in the stacking order that takes pointer input and contains the point (overlays and hidden surfaces take none). The widget comes from fsgui's lookup of a press in that window (`WindowManager.find_widget_in`, `Window.find_widget_at_position`): the topmost child under the point, passing over hidden widgets but not disabled ones (a disabled widget takes the press and does nothing), the title bar's above the client area. Do a `ui.sync` first after input, as for `ui.tree`.

It is the plain hit test, of a press with nothing else going on. A real press goes elsewhere while a drag is going on (pointer focus stays with the surface where the drag started, and fsgui keeps a press handed over to a widget in another window), and while a popup is open, where a press outside every open popup is the outside click: it is consumed (the popups are told, and fsgui's close), so it reaches nothing that `ui.hittest` names (`fsapp-routing.h`).

### sdl.key.down, sdl.key.up

`key` (a key name, see [Key names](#key-names)): the key's press or release, an SDL event pushed into SDL's queue as a real keyboard's (see [Synthetic input](#synthetic-input)). `ok`, then `done` once the main thread has handled the event (the shortcuts, routing, focus, navigation and the emulation's input mapping have had it). An unknown key name gives `err` (`unknown key: retrun`).

### sdl.key.press

`key`, and optional `frames` (1 or more, default 2): the key's press, then its release after a hold. While a session runs, the hold counts emulated frames run: the key is released once `frames` frames have run from the frame in which the main thread handled the press, so that the Amiga sees it held over them; no frames run while paused, so a press sent while paused stays pending until a `run` (or `resume`) has run them. Without a session, the hold is 50 ms of host time. `ok`, then one `done` once the main thread has handled the release. The release is not frame-exact: it is pushed when the frame number has reached the press's plus `frames`, and the emulation takes it in at the next scanline that drains the input (a frame or so later while it runs). When the session ends, the presses still held are released, and so are the keys held down with `sdl.key.down` (while the main loop runs: when FS-UAE quits, the main loop has ended first, and nothing is released).

```text
{"id":"p","cmd":"pause"}
{"type":"ok","id":"p"}
{"type":"done","id":"p","frame":120}
{"id":"k","cmd":"sdl.key.press","key":"return","frames":3}
{"type":"ok","id":"k"}
{"id":"r","cmd":"run","frames":5}
{"type":"ok","id":"r"}
{"type":"done","id":"k","frame":123}
{"type":"done","id":"r","frame":125}
```

### sdl.text

`text` (not empty): the text typed, as one text input event (`SDL_EVENT_TEXT_INPUT`), as SDL sends it while text input is on. GUI text fields need it: key events alone do not make text, as they do not with SDL. The text can be of any length and in any script (SDL3's text events have no size limit), and the channel keeps it until the main thread has handled the event. `ok`, then `done` once the main thread has handled it. Text reaches the focused text field only while text input is on (a text field has the keyboard focus) and the Amiga does not have the input, as with a keyboard (`fsapp-routing.h`).

### sdl.mouse.move

`x`, `y` (numbers, fractions allowed): the mouse moved to that position in host window pixels, with (0, 0) at the top left: the same coordinates as screenshots and the rectangles of `ui.tree`, so a widget is clicked at the centre of its rectangle as it is. The event is in SDL's window coordinates, as a real mouse's (fsapp converts them to pixels first thing; see [Mouse coordinates](#mouse-coordinates)), with the relative motion (`xrel`, `yrel`) from the last position the channel moved to. `ok`, then `done` once the main thread has handled it. Positions outside the window are sent as they are.

Where the motion goes is routing's choice, as for a real mouse: to the surface under the pointer (the UI), or, while the input grab is applied, to the emulation, whose mouse takes the relative motion. So the Amiga's mouse moves only while grabbed (see [grab](#grab)).

### sdl.mouse.move_by

`dx`, `dy` (numbers): relative motion, as from a grabbed mouse (in relative mouse mode, which hides the pointer): the event's `xrel` and `yrel` as given (the units of a mouse's relative motion, which the emulation's mouse takes; not pixels), at the channel's last position, which does not change. `ok`, then `done` once the main thread has handled it. While the grab is applied, it moves the Amiga's mouse; without the grab, it goes to the UI as motion that stays where it was.

### sdl.mouse.down, sdl.mouse.up

`button` (`left`, `middle` or `right`): the button's press or release at the last position the channel moved to (0, 0 before the first move). `ok`, then `done` once the main thread has handled it. Presses have the click count SDL gives a real mouse's (`clicks`, which fsgui uses): 2 for a second press of the button before SDL's double-click time has passed since the last (500 ms, or the system's on Windows, or `SDL_HINT_MOUSE_DOUBLE_CLICK_TIME`), within its double-click radius along each axis (32 window coordinates, or `SDL_HINT_MOUSE_DOUBLE_CLICK_RADIUS`), 3 for a third and so on; a release has its press's count. The middle button toggles the input grab, as a real one does (and goes nowhere else). An unknown button gives `err` (`unknown button: centre (left, middle or right)`).

### sdl.mouse.click

`button`, and optional `frames` (1 or more, default 2): the button's press, then its release after a hold, as `sdl.key.press`'s (frames run while a session runs, else 50 ms); `ok`, then `done` once the main thread has handled the release. Two clicks sent one after the other are a double click when they come within the double-click time (which a hold of host time leaves room for; frames held while running take 40 ms at 50 Hz).

```text
{"id":"m","cmd":"sdl.mouse.move","x":969,"y":809}
{"type":"ok","id":"m"}
{"type":"done","id":"m"}
{"id":"c","cmd":"sdl.mouse.click","button":"left"}
{"type":"ok","id":"c"}
{"type":"done","id":"c"}
```

### grab

`on` (`true` or `false`): the input grab on or off, as the shortcut (Mod+G) toggles it: on, it focuses the emulation surface's tree, and is applied (relative mouse mode) while the emulation surface has the keyboard focus. `ok`, then `done` with `grab` (the new state) once the main thread has handled the events after it (the program has set relative mouse mode by then). As the shortcut, it changes nothing while a UI window has the keyboard focus: then `err`, also for `false` while the grab is suspended. `done` at once (after `ok`) when the grab is already as asked.

```text
{"id":"g","cmd":"grab","on":true}
{"type":"ok","id":"g"}
{"type":"done","id":"g","grab":true,"frame":310}
```

### Mouse coordinates

The mouse commands take host window pixels (device pixels, as fsapp and the surface API work in). SDL gives mouse positions in window coordinates (pixels on Windows, X11 and KMSDRM, points on macOS and Wayland), so the channel converts its positions back with the host window's pixel density per axis (the size in pixels over the size in window coordinates, `fsapp_pixels_convert_to_window_position` in `fsapp-pixels.h`, the inverse of what fsapp does when an event arrives), as floats. At a density of 2 (a Retina display), pixel (101, 1) is window position (50.5, 0.5). The display scale does not enter: it changes the size of the UI in pixels, which the tree's rectangles already have.

### Key names

Keys are named by SDL3's scancodes: the lowercase suffix of the `SDL_SCANCODE_*` name (`SDL_SCANCODE_KP_ENTER` is `kp_enter`), looked up without regard to case. They are physical keys, whatever the keyboard layout: `a` is the key where A is on a US keyboard. SDL's own names for people ("Return", "Left Shift", "Keypad Enter") are not the channel's. The event's keycode is SDL's for the scancode (`SDL_GetKeyFromScancode`, unmodified), and its modifiers are those of the keys the channel holds down (pressed and not yet released by its commands).

- Letters and digits: `a` to `z`, `0` to `9`.
- Function keys: `f1` to `f24`.
- Editing and navigation: `return`, `escape`, `backspace`, `tab`, `space`, `insert`, `delete`, `home`, `end`, `pageup`, `pagedown`, `up`, `down`, `left`, `right`.
- Modifiers: `lshift`, `rshift`, `lctrl`, `rctrl`, `lalt`, `ralt`, `lgui`, `rgui` (the Windows or Command keys), and `capslock`.
- Punctuation: `minus`, `equals`, `leftbracket`, `rightbracket`, `backslash`, `nonushash`, `semicolon`, `apostrophe`, `grave`, `comma`, `period`, `slash`, `nonusbackslash` (the key left of Z on ISO keyboards).
- The keypad: `kp_0` to `kp_9`, `kp_enter`, `kp_plus`, `kp_minus`, `kp_multiply`, `kp_divide`, `kp_period`, `numlockclear`.
- Others: `printscreen`, `scrolllock`, `pause`, `application` (the Menu key), and the rest of `SDL_scancode.h`.

## Synthetic input

The `sdl` commands are in fsapp, `fsapp-automation-input.h`. They push SDL events into SDL's queue (`SDL_PushEvent`), so that the events go the way real ones do: through the main thread's event handling, the shortcuts, routing, focus, navigation and fsemu's event hook (the emulation's input mapping), and the UI's copy. The events are built by `fsapp-synthetic.h`, which `FSAPP_TEST_INPUT` (`fsapp-testaids.h`) uses too: key events with the host window's ID, the keycode from the scancode and the modifiers the caller holds down, and text events whose text the caller keeps until the event has been handled. Pushed events do not change SDL's own keyboard and mouse state, so nothing they must reach may poll it (`SDL_GetModState`, `SDL_GetMouseState`). Nothing does: pointer events reach the UI and the emulation through routing, which keeps the pointer's position from the events (`fsapp_input_get_pointer_position`), and the top's grab handling (`fsuae/fsuae-mainthread.cpp`), which remembers where to warp the pointer back to when the grab ends, takes that position.

- A command is done once the main thread has handled its events: after pushing them, it pushes a marker (`fsapp_automation_call_after_events`), and replies when the main thread handles the marker. While a session runs, the `done` has the frame number then.
- A press is held with `fsapp_automation_input_hold(frames, release, data)`, called on the main thread once it has handled the press: while a session runs, `release` is called on the main thread once the frame number has reached the frame number then plus `frames` (fsemu tells the channel of each frame run and of the session's end, `fsapp_automation_on_frame_run` and `fsapp_automation_on_session_ended`, from the emulation thread); without a session, after 50 ms (an SDL timer). The session's end ends the holds that count frames at once.
- The key names are a pure unit, `fsapp-keynames.h`, tested by `od-fs/tests/fsapp/test_keynames.py` (also against SDL3's header); the runs are in `od-fs/tests/automation/test_input_runs.py`.
- Mouse events are built with the host window's ID, `which` 0 (`SDL_GLOBAL_MOUSE_ID`, as SDL gives a real mouse's outside relative mouse mode; nothing filters on it) and the buttons the channel holds down. The channel keeps its mouse's position, buttons and clicks on the main thread. The click count is a pure unit, `fsapp-clicks.h` (SDL3's counting, `SDL_mouse.c`), tested by `od-fs/tests/fsapp/test_clicks.py`; the conversion to window coordinates is tested by `od-fs/tests/fsapp/test_pixels.py`. The runs are in `od-fs/tests/automation/test_mouse_runs.py`: they click a dock tile at its rectangle's centre at display scales 1 and 2, and check that `move_by` reaches the emulation only while grabbed with the timing trace's `input taken in` instants (the input actions the emulation took in), since AROS's screen without boot media shows no pointer.

## The frame number

The frame number counts the emulated frames run in the session: 0 at its start, the number of the frame being emulated, or while paused, of the frame that runs next. Frames used up by a pause (`FSEMU_FRAMEINFO(n).paused`, which fsemu's pause loop starts and ends without emulating) do not count, and an Amiga reset does not restart it. It is a counter of its own in fsemu (`fsemu_frame_get_emulated_frame_number()` in `fsemu/fsemu-frame.h`, readable from any thread), advanced when an emulated frame ends; `fsemu_frame_counter()` counts paused frames too, and the core's `vsync_counter` restarts at each reset. Each frame's info records its frame number at its start (`FSEMU_FRAMEINFO(n).emulated_frame_number`), so that the frame shown at a swap can be told (`screenshot`'s `frame`).

fsemu registers its commands, its `status` fields and the frame number with the channel (`fsemu/fsemu-automation.h`, `fsapp_automation_set_frame_function`), since fsapp may not call fsemu. The commands are handled on the main thread; the emulation thread completes the ones that wait for frames at the frame boundary, from hooks in `fsemu-frame.cpp`: at each frame start (whether a run has run its frames, then the emulation pauses as `FSEMU_ACTION_PAUSE_ENABLE` does, with the pause state the UI shows), when the emulation pauses and resumes, and when a frame has run.

The session's events:

- `session-started`, with `fps` and `paused` (whether the session starts paused, `FSUAE_AUTOMATION_START_PAUSED`): the session's first emulated frame starts.
- `session-stopped`: the session has ended (commands waiting for frames are cancelled first).

A session that starts after one has stopped (when a new configuration is started) sends `session-started` again, and its frame number starts again at 0.

## Adding a command

A module above fsapp (or fsapp itself) registers its commands with `fsapp_automation_add_command`, at init on the main thread: the command's name, the fields it takes (a static array ended by an entry with a `NULL` name) and a callback. The channel checks each request against the fields, then calls the callback on the main thread. The callback gives the final reply before it returns, or defers it:

```c
static const fsapp_automation_field_t g_run_fields[] = {
    {"frames", FSAPP_AUTOMATION_INTEGER, true},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

static void handle_run(fsapp_automation_request_t *request, void *data)
{
    int64_t frames = fsapp_automation_request_get_integer(request, "frames", 0);
    if (frames < 1) {
        fsapp_automation_send_error(request, "frames must be 1 or more");
        return;
    }
    // Sends ok; the command is pending until the final reply.
    fsapp_automation_pending_t *pending = fsapp_automation_defer(request);
    start_running(frames, pending);
}

// Later, from any thread:
fsapp_automation_reply_t *reply = fsapp_automation_create_pending_done(pending);
fsapp_automation_reply_add_integer(reply, "frame", frame);
fsapp_automation_send_reply(reply);

// At init:
fsapp_automation_add_command("run", g_run_fields, handle_run, NULL);
```

- A command that completes at once: `fsapp_automation_create_done(request)`, the fields (`fsapp_automation_reply_add_string`, `_integer`, `_number`, `_boolean`, `_null`, `_integers` for an array of integers, `_json` for JSON text as it is), then `fsapp_automation_send_reply`. Or `fsapp_automation_send_error(request, format, ...)`.
- A command that completes later: `fsapp_automation_defer(request)` sends `ok` and returns a pending reply. Its final reply comes from any thread, exactly once: `fsapp_automation_create_pending_done` (then fields and `fsapp_automation_send_reply`), `fsapp_automation_send_pending_error` or `fsapp_automation_cancel_pending`. The command is pending until then, which `status` reports and the end of stdin waits for.
- A callback that does neither gets an `err` sent for it, and an error in the log.
- A family's commands are registered one by one and may share a callback, which tells them apart with `fsapp_automation_request_get_command`.
- Events: `fsapp_automation_create_event(name)`, from any thread, then fields and `fsapp_automation_send_reply`. `fsapp_automation_create_droppable_event` is for events that may be dropped when the client does not keep up (frame events): they are counted in `dropped_events`. While the channel is off the event functions return `NULL`, and every reply function takes `NULL` and does nothing, so callers need not check.
- `fsapp_automation_call_after_events(callback, data)` calls the callback on the main thread once it has handled every event pushed before the call: a marker event goes into SDL's queue after them. `sync` uses it, and so can a command that pushes input events and is done once they have been handled.
- `status` fields: `fsapp_automation_add_status_fields(callback, data)`; the callback adds its fields to each `status` reply, on the main thread, before fsapp's own. The top adds `session` this way.

The protocol itself (splitting stdin into lines, parsing and checking requests, making replies) is a pure unit, `fsapp-automation-protocol.h`, with cJSON (`od-fs/3rdparty/cjson`), whose allocation hooks the channel sets to SDL's. Replies go to stdout as channel lines of the log (`FS_QueueChannelLine` in `fs/log.h`), which are never dropped or cut and come after the log lines queued before them; droppable events use `FS_QueueDroppableChannelLine`.

## Commands for the UI (ui.*)

The `ui.*` commands are answered by the UI thread, in fsapp's Python package, since that is where the UI's state is. Their C side is in `fsapp-automation-ui.h`, their Python side in `od-fs/Python/fsapp/_automation.py`; a new one is registered on both sides, as `ui.hittest` is (shortened):

```c
// C, at init on the main thread (fsapp): its fields, and an optional capture callback.
static bool capture_hittest(fsapp_automation_request_t *request, void *data, char **json)
{
    // On the main thread: what only the host window side has, as JSON text (SDL_malloc'd).
    const void *surface = fsapp_routing_hit_test(surfaces, count, x, y);
    *json = ...;  // {"surface": id or null, "x", "y"}
    return true;  // false after replying an err itself (fsapp_automation_send_error)
}

fsapp_automation_ui_add_command("ui.hittest", g_hittest_fields, capture_hittest, NULL);
```

```python
# Python, on the UI thread (fsapp's package).
def _hittest(command: UICommand) -> None:
    # command.arguments: the request's fields; command.data: what the capture callback captured.
    command.done(**_uitree.hit_test(command.data))


register_ui_command("ui.hittest", _hittest)
```

How a request goes:

1. The main thread dispatches it after it has handled every event that the requests before it pushed (SDL's queue is in order). The capture callback runs there, and may capture what only the host window side has, such as the surface list or the routing hit test, as JSON text; or reply `err` and return false.
2. The request is deferred (`ok`) and queued for the UI thread with its arguments (the fields its command takes, as a JSON object) and the captured JSON, and the UI thread is woken: a command is a wake reason, so the UI thread runs a UI frame for it.
3. The UI thread takes the queued commands at the start of its next UI frame, before it takes that UI frame's events (app events, shortcuts, surface events, copied events). The events queued before a command were queued before it on the main thread, so they are delivered in the same UI frame or an earlier one.
4. It handles them after fsgui's frame (layout and paint) has run, each by the handler registered for its `cmd` with `register_ui_command`. The handler gets a `UICommand` with `cmd`, `arguments` (a dict) and `data` (the captured JSON, parsed, or `None`), and gives the final reply before it returns: `done(**fields)`, `error(text)`, or `done_when_shown(**fields)`, which sends `done` with `ui_frame`, `swap` and the fields once the next UI frame's state has been shown (as `ui.sync` does). A handler that raises or returns without a reply gets an `err` sent for it; `get_ui_frame()` is the current UI frame's number.
5. The reply goes out from the UI thread (or, for `done_when_shown`, from whichever thread sees the swap). Commands still queued, and replies still waiting for a swap, when the main loop ends are `cancelled`.

How `ui.sync` knows the swap: the UI thread numbers its UI frames (`fsapp_surface_get_ui_frame`), each record carries its UI frame's number through the snapshot to the drawing side (`fsapp_snapshot_layout_t.ui_frame`), and the drawing side reports after each swap that took in a record which UI frame's record it showed (`fsapp_automation_ui_on_record_shown`). The waits are a pure unit, `fsapp-uisync.h`, tested by `od-fs/tests/fsapp/test_uisync.py`; the runs are in `od-fs/tests/automation/test_ui_sync_runs.py`.

How `ui.tree` is made, across the modules (fsgui uses only the surface API):

- **The surface list** is host window side state (routing's list, `fsapp_surface_get_routing_surfaces`), so `ui.tree`'s capture callback takes it on the main thread when the command is handled: `fsapp_automation_ui_capture_surfaces()` (`fsapp-automation-ui.h`) gives the scale, the window and every surface with its fsapp fields as JSON, for any capture callback that needs them. The role and parent come from the applied state (`fsapp_surface_get_applied_role`), the focus and the emulation surface from fsapp's input (`fsapp_input_get_key_target`, `fsapp_input_get_emulation_surface`).
- **Describers:** a surface's client says what it shows through `fsapp.api.surface.automation`, a public module of the surface API documented as unstable (fsgui imports only the surface API's public modules; it is not part of version 1). The client registers a describer for each of its surfaces (`set_describer(surface, describer)`, held weakly); fsapp asks it, on the UI thread, with a `DescribeContext`: the surface's rectangle, whether it is shown, and `covered(rect)`, which says how much of a rectangle lies under the surfaces in front of it that take pointer input. Each fsgui window registers itself for its surface (`Window.describe_surface`) and answers with its class and widget tree (`Python/fsgui/_uitree.py`), computing each widget's rectangle from the parent chain, so that windows not painted again are right too. Widgets give their text, value and text colour through `describe_text`, `describe_value` and `get_text_colour`, which widget classes override. Surfaces without a describer are described from fsapp's data alone. The module imports in plain Python, and a describer for a surface that is not FS-UAE's own (a test's fake, or a client's wrapper of FS-UAE's surface) is ignored, so that fsgui works with any implementation of the surface API it is given.
- **The tree** is put together by `fsapp._uitree.build_tree` from the captured list and the describers, with `covered` computed from rectangles (`covered`, a pure function), and sent or written by the handler in `fsapp/_automation.py`.

How `ui.hittest` is made, the same way: its capture callback runs `fsapp_routing_hit_test` on routing's list on the main thread and converts the position to the surface's buffer pixels (`fsapp_surface_get_relative_position`, as for the surface's pointer events), and the UI thread asks the surface's describer for the widget there (`widget_at(x, y)`, the describer's second method, which gives the widget's path or `None`; `fsapp._uitree.hit_test`). An fsgui window answers with the window manager's lookup of a press (`Window.widget_at`, `WindowManager.find_widget_in`) and `widget_path`; a decoration window, which ignores the pointer, answers `None`.

The tests: `od-fs/tests/fsapp/test_ui_tree.py` (`covered` from tables of rectangles, the tree built from a captured list with stand-in describers, the hit test's widget from a stand-in describer), `od-fs/tests/fsgui/test_uitree.py` (widget names and paths, a window's description with fsgui's stand-ins, with rectangles rounded as drawn, and the widget at a point), and the runs, `od-fs/tests/automation/test_ui_tree_runs.py` and `test_ui_hittest_runs.py`.

## The Python helper

`od-fs/tests/automation.py` drives FS-UAE through the channel in tests. `AutomationTestCase` (built on `fsuae_runs.FSUAERunTestCase` and its isolated environment) starts FS-UAE headless with `FSUAE_AUTOMATION=stdio` and returns an `Automation`, the client:

```python
class MyTestCase(AutomationTestCase):
    def out_subdir(self) -> Path:
        return Path("automation") / self.method_name()

    def test_status(self) -> None:
        fs_uae = self.start_fs_uae()  # no config: no session
        status = fs_uae.send("status")  # the final reply, as a dict
        self.assertEqual(status["session"], "none")
        fs_uae.send("quit")
        self.assertEqual(fs_uae.wait(), 0)
```

- `start_fs_uae(config, render_thread, variables, automation)`: the config's text (written to `test.uae`; no config when `None`), the main loop's mode, more variables, and the channel's value. The log file is `log.txt` in the test's output directory (`log_file_texts()`), stderr goes to `stderr.txt`, and what came on stdout is written to `stdout.txt` at the end.
- `send(cmd, id=None, check=True, timeout=60, **args)` sends a request (with an id of its own unless given) and returns its final reply; it raises `AutomationError` on `err` unless `check` is `False`. `send_line(text)` sends a line as it is, and `wait_reply(id)` waits for the final reply with an id.
- A thread reads stdout: `lines()` has every line in order (replies parsed, log lines with their thread, level and text), and `log_texts()`, `replies()`, `events(name)` and `bad_lines()` pick from them. `wait_log(text)` and `wait_for(predicate)` wait for what is to come.
- `close_stdin()` closes stdin, and `wait()` waits for FS-UAE to end and returns its exit code (killing it after a timeout, and returning `None`).
- At teardown, FS-UAE must have ended: if it still runs, stdin is closed, and it is killed after a timeout, which fails the test. A line that starts with `{` but is not JSON fails it too.

The channel's own tests are in `od-fs/tests/automation` (runs, both modes of the main loop), `od-fs/tests/fsapp/test_automation_protocol.py` (the protocol) and `od-fs/tests/fs/test_log.py` (channel lines in the log). The runs take the shared lock like other headless runs.
