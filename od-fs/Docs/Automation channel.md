# Automation channel

The automation channel lets another program drive a running FS-UAE. The program can be a test, a script or an AI agent. It can press keys, type text, move and click the mouse, pause the emulation and run it a few frames at a time, take screenshots, and ask what the user interface shows and where its buttons are. The channel is off by default, and is in every build.

The channel is new, and its commands may still change.

## Turning it on

Set the environment variable `FSUAE_AUTOMATION` to `stdio` when you start FS-UAE. FS-UAE then reads requests from its standard input (stdin), and writes its replies to its standard output (stdout), between the lines of its log. Each request and each reply is a small JSON object on a line of its own (JSON Lines).

```sh
FSUAE_AUTOMATION=stdio fs-uae game.uae
```

`FSUAE_AUTOMATION_LOG` chooses which log lines go to stdout while the channel is on: `off`, `error`, `warning`, `info` (the default) or `debug`, for example. A program that reads the output itself may want only `warning`. The log file still gets every line.

FS-UAE quits when stdin is closed and nothing is still in progress. So you can pipe a few requests into it, and FS-UAE exits once they are done. FS-UAE also quits if the program that drives it goes away. This example takes a screenshot and quits:

```sh
printf '%s\n' '{"cmd": "screenshot", "path": "shot.png"}' | FSUAE_AUTOMATION=stdio fs-uae game.uae
```

## Requests and replies

A request names its command in `cmd`. The command's arguments are the other fields. `id` is optional: FS-UAE repeats it in the replies, so you can tell which request a reply answers.

```json
{"id": "k1", "cmd": "sdl.key.press", "key": "return"}
```

Every request gets exactly one final reply: `done` when it succeeded, `err` when it failed, or `cancelled` when it was dropped before it took effect, for example because the emulation stopped. A command that takes some time, such as running frames or taking a screenshot, sends `ok` first. While the emulation runs, `done` says in `frame` which emulated frame the command took effect in.

```text
{"type":"ok","id":"k1"}
{"type":"done","id":"k1","frame":312}
{"type":"err","id":"k2","error":"unknown key: retrun"}
```

On stdout, a line that starts with `{` is a reply. Any other line is a log line. FS-UAE writes them in the order things happened, so the log lines a command caused come before its `done`. Some replies have no `id`: they are events, such as `session-started` and `session-stopped` when the emulation starts and ends.

Requests do not wait for each other. FS-UAE handles each request when it arrives, even if an earlier command is still in progress. If a step must come after another one has finished, wait for that one's `done` before you send the next request.

A misspelled command or field gives `err`, so mistakes do not go unnoticed. Lines that start with `#` are comments, so a file of requests can explain itself.

## What you can do

| Command | What it does |
| --- | --- |
| `sdl.key.press`, `sdl.key.down`, `sdl.key.up` | Presses or releases a key, as a real keyboard would |
| `sdl.text` | Types text into a text field |
| `sdl.mouse.move`, `sdl.mouse.move_by` | Moves the mouse to a position in the window, or by an amount |
| `sdl.mouse.click`, `sdl.mouse.down`, `sdl.mouse.up` | Clicks, presses or releases a mouse button |
| `grab` | Turns the input grab on or off, as Mod+G does |
| `pause`, `resume` | Pauses or resumes the emulation |
| `run` | Runs a number of emulated frames, then pauses again, optionally as fast as it can (warp) |
| `wait.frame` | Waits until the emulation reaches a frame |
| `screenshot` | Saves a PNG of the window as it is shown |
| `ui.sync` | Waits until the user interface has caught up with the requests before it |
| `ui.tree` | Describes what the user interface shows: its windows and their widgets |
| `ui.hittest` | Says which window and widget a click at a position would reach |
| `status` | Reports whether the emulation runs or is paused, the frame, the window size and more |
| `sync` | Waits until FS-UAE has handled the requests before it |
| `events` | Turns on an event for every emulated frame, for logging and timing |
| `log` | Changes which log lines go to stdout |
| `quit` | Quits FS-UAE |

[The developer documentation](Development/Automation%20channel.md#commands) describes each command, its fields and its replies.

## Driving the user interface

To check the user interface, ask for a UI tree instead of reading a screenshot. A UI tree lists the windows that are shown, front to back, and in each window its widgets. For each widget, it gives the widget's class, rectangle, text and state, such as enabled, focused or checked. It also says whether another window covers the widget. A UI tree is smaller than a screenshot and does not change with the theme or the fonts.

After you send input, send `ui.sync` before you ask for a tree or a screenshot. Otherwise you may see the state from before the input.

Positions are window pixels, with (0, 0) at the top left. A screenshot and a UI tree use the same pixels, so you can click a widget at the centre of its rectangle:

```text
{"id":"u","cmd":"ui.tree","path":"tree.json"}
# After the tree's done: the Start button's rectangle is [920, 795, 98, 28].
{"id":"m","cmd":"sdl.mouse.move","x":969,"y":809}
{"id":"c","cmd":"sdl.mouse.click","button":"left"}
{"id":"s","cmd":"ui.sync"}
```

Some widgets have names, so that a script can find them by name, such as the session window's `pause` and the configuration window's `start`. A UI tree can be large: write it to a file with `path`, and search it with a tool such as `jq`.

## Driving the emulation

Input from the channel goes the way real input goes. Keys are named by their position on the keyboard, not by what they type: `a` is the key where A is on a US keyboard, whatever your keyboard layout. Other names include `return`, `escape`, `space`, `lshift`, `f1` and `kp_enter`. The mouse moves the Amiga's mouse only while the input grab is on, as a real mouse does. Turn the grab on with `grab`.

To work step by step, pause the emulation and then use `run`. Input sent while the emulation is paused reaches the Amiga at the start of the next frames that run:

```text
{"id":"p","cmd":"pause"}
{"id":"k","cmd":"sdl.key.press","key":"return","frames":3}
{"id":"r","cmd":"run","frames":50}
# After the run's done:
{"id":"s","cmd":"screenshot"}
```

While the emulation runs, `sdl.key.press` holds a key for a number of emulated frames (2 by default). The channel does not yet promise frame-exact timing: input reaches the emulation in the frame it was handled in, or in the next one.

To start from the very first frame, set `FSUAE_AUTOMATION_START_PAUSED=1` as well: the emulation then starts paused, before its first frame has run, and the `session-started` event says `"paused":true`.

To get somewhere in the emulation quickly, such as to the end of a boot, add `"warp":true` to `run`. The frames then run as fast as your computer can, with no sound, and the emulation pauses after them as usual. The pictures are the same as without warp; only the waiting is shorter.

```text
{"id":"r","cmd":"run","frames":1500,"warp":true}
# After the run's done:
{"id":"s","cmd":"screenshot"}
```

A screenshot without `path` goes to FS-UAE's screenshots folder (`Screenshots` in the base folder by default, see [Folders used by FS-UAE](Folders.md#screenshots)).

## Writing a client

A client starts FS-UAE with pipes for stdin and stdout, writes requests and reads lines until it finds its final reply. In Python:

```python
import json
import os
import subprocess

env = dict(os.environ, FSUAE_AUTOMATION="stdio", FSUAE_AUTOMATION_LOG="warning")
fs_uae = subprocess.Popen(
    ["fs-uae", "game.uae"],
    env=env,
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.DEVNULL,
    text=True,
)


def send(request: dict) -> dict:
    fs_uae.stdin.write(json.dumps(request) + "\n")
    fs_uae.stdin.flush()
    for line in fs_uae.stdout:
        if not line.startswith("{"):
            continue  # A log line.
        reply = json.loads(line)
        if reply.get("id") == request["id"] and reply["type"] != "ok":
            return reply
    raise EOFError("FS-UAE has quit")


print(send({"id": "1", "cmd": "status"}))
send({"id": "2", "cmd": "quit"})
fs_uae.wait()
```

- Read stderr, or send it to a file or to the null device, as above. A pipe that no one reads fills up and blocks whoever writes to it.
- Ignore reply fields you do not know. New fields may be added.
- If a line starts with `{` but is not valid JSON, report it and skip it. Something other than FS-UAE's log may have written to stdout.

## For developers

The developer documentation, [Automation channel](Development/Automation%20channel.md), describes each command in full, the protocol's details, how the channel works across FS-UAE's modules, how to add a command, and the Python helper that FS-UAE's own tests use.
