# Surface API

The surface API is the public, versioned Python API of fsapp's surfaces: creating surfaces in the host window, receiving their input events, drawing on them, and the timers and UI frames that drive a UI. It is the first part of FS-UAE's [plugin API](Plugin%20API.md), the part of its Python API promised to stay stable for plugins (FS-UAE loads only the emulation halves of Python plugins so far, which do not use it). FS-UAE's own UI toolkit, fsgui, is built on it and uses nothing else of fsapp, so the API is exercised by FS-UAE's own windows all the time, and a client can ship its own copy of fsgui (see [fsgui on the surface API](#fsgui-on-the-surface-api)).

This page describes version 1, in `Python/fsapp/api/surface` (paths on this page are relative to `od-fs`). Version 1 is **provisional**: it may still change until it is declared stable (see [What version 1 will promise](#what-version-1-will-promise)). The docstrings in `Python/fsapp/api/surface/v1.py` are the reference for each call. How fsapp routes input and draws the surfaces is in [Main loop](Main%20loop.md) and [Rendering](Rendering.md).

## What is public

The surface API is what `fsapp.api.surface` and its version modules (`fsapp.api.surface.v1`) export in their `__all__`. Everything else in fsapp is private and may change in any release: its other modules (such as `fsapp.surfaceevent`), the modules in the package that start with an underscore, the `_fsapp*` C extension modules and the `sdl3` package. There is no stable C API. One module in the package is public but unstable, outside version 1: `fsapp.api.surface.automation`, through which a client describes its surfaces for the automation channel's UI tree and hit test (see [Automation channel](Automation%20channel.md)); it may change with the channel's commands.

The API is a contract, not a security boundary. A client runs in FS-UAE's process, on the UI thread, and can import anything; code that uses anything outside the surface API is on its own when that changes.

## Getting the API object

```python
from fsapp.api.surface import surface_api

api = surface_api(1)
```

`surface_api(version)` returns a new **API object** of that version (`v1.SurfaceAPI`), and raises `ValueError` for a version that does not exist. Each client gets its own and keeps it. A plugin gets its API object from its plugin object instead, `plugin.surface_api(1)`, bound to the plugin: what it makes is the plugin's, and an exception in its callbacks is logged with the plugin's name (see [Plugin API](Plugin%20API.md)). The version is chosen here, once: every surface the API object creates, and every child and popup of those, has its version, so a surface tree never mixes versions. The interfaces, enums and events of the version are imported from its module, `fsapp.api.surface.v1`.

What FS-UAE implements is an interface (a `typing.Protocol`): the API object (`SurfaceAPI`) and what it gives, `Surface`, `Adornment`, `Canvas`, `Font`, `Image`, `Timer` and `Registration`. A client gets these from FS-UAE and never constructs them; the implementation is private. What a client makes or receives is concrete: the events, the enums, and `Path` and `Shadow`, which it constructs. `fsapp.api.surface` and `fsapp.api.surface.v1` import in plain Python, without FS-UAE's native modules, so a client's logic can be tested outside FS-UAE with the real public types and fakes of the interfaces.

The API object creates surfaces (`create_surface`), loads fonts and images (`load_font`, `load_image`, `load_image_data`, `load_svg`), gives timers (`call_later`), UI frames (`request_ui_frame`, `on_ui_frame`) and the display scale (`display_scale`), and puts text on the clipboard (`set_clipboard_text`).

## Surfaces

A **surface** is a rectangle in the host window with a place in the stacking order, a buffer that its client draws in and commits, and the input events fsapp routes to it. A `Surface` is a handle: it is created by the API object (or by another surface, for children and popups), never with its constructor.

```python
surface = api.create_surface(
    (320, 200),
    handler,
    role=Role.TOP_LEVEL,
    band=Band.NORMAL,
    scale_support=ScaleSupport.ONE,
    buffer=True,
)
```

- **Roles.** `create_surface` makes a **top-level** (`Role.TOP_LEVEL`, a window) or an **overlay** (`Role.OVERLAY`: above everything else but the host window's own title bar and borders, never focused, taking no pointer input, such as a notification); any other role raises `ValueError`. `surface.create_child(size, handler)` makes a **child** of a surface, stacked just above it, and `surface.create_popup(size, handler)` a **popup**, stacked above the rest of its tree (a menu). Children and popups get their parent's scale support. A role, a band and a parent are fixed when a surface is created.
- **Bands.** A top-level stays in its band when it is raised: `Band.BACKGROUND`, `Band.NORMAL` (the default) or `Band.PANEL`, from back to front. An overlay ignores its band. FS-UAE's own title bar and borders, when it draws them, are in front of every band and the overlays.
- **Trees.** A top-level with its children and popups is a **surface tree**: it stacks and takes keyboard focus together. A surface is shown only when it and all its ancestors are visible.
- **Geometry.** `size`, `resize((width, height))` and `set_position(x, y)` are in the surface's buffer pixels (see [The configure and the scale](#the-configure-and-the-scale)), and positions are relative to the host window whatever the role: moving a surface does not move its children or popups, so the client places them itself.
- **Visibility and stacking.** A new surface is hidden; `show()` and `hide()` change that, and `visible` says which. `raise_()` raises it in front of the others of its kind: a top-level within its band, an overlay among the overlays, a child or popup among its siblings, and `lower()` lowers it behind them; `raise_or_lower()`, a depth gadget's action, lowers a top-level when no top-level of its band in front of it overlaps it, without moving keyboard focus from its tree, and otherwise raises it; when a lowered top-level's tree has keyboard focus, focus moves to the topmost focusable top-level in its band (itself when it is alone there). A surface is opaque unless `set_translucent(True)` makes fsapp blend it with its content's alpha. `set_opacity(opacity)` (0 to 1, 1 by default) fades a surface: it is drawn with its content's alpha (1 when it is opaque) times its opacity, blended below 1 also when it is not translucent, and as without one at 1; the emulation surface ignores it. `set_drawn_rectangle((x, y, width, height))` draws a surface elsewhere in the host window, its rectangle mapped onto that rectangle (floats, so its edges can fall between pixels): a surface with a buffer has its whole buffer scaled into it with linear filtering, and the emulation surface its picture alike. `set_clip_rectangle((x, y, width, height))` (floats too, in the host window) draws nothing of the surface outside that rectangle. fsapp rounds the edges to whole pixels only where it draws, filling the pixels whose centres are inside, so two surfaces given the same edges meet without a gap or an overlap. `None` clears either. Both are visual only, as pointer events and hit testing keep using the surface's own rectangle.
- **Shadow.** `set_shadow(Shadow(offset_x, offset_y, blur, corner_radius, colour))` gives a surface a soft shadow, as CSS's `box-shadow` without spread: its box offset right and down, blurred with a Gaussian whose standard deviation is half the blur, with corners of the radius, in the colour (straight RGBA, its alpha the shadow's where it covers fully). The lengths are in the surface's buffer pixels, with fractions, so a client need not handle the display scale; a negative blur or corner radius is taken as 0. A surface has at most one shadow, none by default, and `set_shadow(None)` removes it; `shadow` gives back the one set. fsapp draws it behind the surface and in front of what is behind it, only outside the surface's box, so a translucent or fading surface does not show its own shadow through it. It moves, raises, hides and fades with its surface, shows with the UI frame, and takes no input: a press on it goes to what is under it. A shadow falls from the edges in its `edges` field, an `Edge` (`TOP`, `RIGHT`, `BOTTOM` and `LEFT`, combined with `|`), all four by default (`Edge.ALL`): past an edge left out its box is taken as reaching on without end, so the shadow has no corner there (the corner radius rounds only the corners where two of its edges meet), and it is drawn only up to the surface's own edge on that side. A bar's shadow of its top edge, `Shadow(0, -4, 16, 0, colour, edges=Edge.TOP)`, lies above the bar only and is as strong at the bar's ends as in its middle. `Shadow` is a frozen dataclass, and raises `ValueError` for a colour that is not four ints from 0 to 255 and `TypeError` for edges that are not an `Edge`.
- **Focus.** A new surface is not focusable. `set_focusable(True)` lets a top-level's tree take keyboard focus, and `request_focus()` asks for it (ignored while the tree's top-level is not focusable or not visible). A press on a surface raises its tree's top-level, unless `set_raise_on_press(False)` was called on that top-level, and, when it is focusable, focuses the tree. The tree's **key target** gets the keys: an open popup, else the surface its top-level names with `set_key_target(surface)` (a surface in its tree), else the top-level. `set_text_input(True)` asks for text input, as while a text field in the surface has focus: while the surface is the key target, it gets the text typed (off by default). `set_text_input_area((x, y, width, height), cursor)` says where the text being edited is in the surface, and the caret's offset in it, so that the host's input method places its candidate window by it (`None` for nowhere, as by default).
- **The pointer.** `set_pointer_shape(shape)` sets the pointer's shape while the pointer is over the surface, or a drag started on it: a `PointerShape`, one of the system's pointers (`DEFAULT`, as by default, `TEXT` for an I-beam over text that can be edited, `HAND` over a link, the resize shapes, `MOVE`, `CROSSHAIR`, `WAIT`, `PROGRESS` and `NOT_ALLOWED`). A client whose parts want different shapes sets the shape as the pointer moves over them. Over the emulation surface and outside every surface the pointer is the default; while the input grab is applied it is hidden.
- **The clipboard.** `api.set_clipboard_text(text)` puts text on the host's clipboard, as copying does, and `surface.request_clipboard_text()` asks for its text, which comes as `ClipboardText` in a later UI frame (after the text set before the request).
- **Content.** The client draws in the surface's buffer with a canvas (`canvas()`, see [Drawing](#drawing)) and then commits it: `commit()` for the whole surface, or `commit(damage)` with a list of rectangles `(x, y, width, height)` that changed. Nothing drawn shows before it is committed, and committed content stays until the next commit: fsapp never asks for a repaint except with a configure. After `resize`, the surface has a new buffer at once, which the client draws whole; the new size shows with its next commit. Everything a UI frame commits shows in the same swap.
- **Adornments.** `surface.create_adornment(size, (x, y, width, height), behind=False, translucent=False)` attaches an `Adornment` to a surface: content of its own, of the size (width and height in pixels, at least 1, else `ValueError`), drawn stretched to the rectangle, which is in the surface's buffer pixels relative to its top left corner and may lie outside the surface, such as a tail under a box that points at something. It is drawn just in front of the surface, or with `behind=True` just behind it, in front of its shadow and of what is behind it; opaque, or with `translucent=True` blended with its content's alpha. An adornment takes no input (a press on it goes to what is under it) and follows its surface: it moves, raises, hides and fades with it, is drawn where the surface's drawn rectangle puts it and is cut to the surface's clip rectangle. Its client draws it with `canvas()`, in a buffer of the adornment's own, and `commit()` shows it: fsapp takes a copy of the whole buffer, so drawing can go on at once. `set_rectangle((x, y, width, height))` moves it (relative to the surface, so it moves with the surface), and `size` and `rectangle` give them back. Its changes (its creation, content, rectangle and destruction) show with the UI frame, in the same swap as the UI frame's surface changes. `destroy()` removes it, and destroying its surface destroys it too; then every method of the adornment, and drawing on its canvases, raises `RuntimeError`.
- **Without a buffer.** `create_surface(..., buffer=False)` makes a surface that is only a rectangle, with nothing to draw, such as a window whose content is a child surface drawn by fsapp. Its `canvas()` raises `RuntimeError`.
- **Destroying.** `destroy()` removes the surface with the UI frame. Every method of a destroyed surface, and drawing on its canvases, raises `RuntimeError`.

A call that takes a surface, font, image or timer raises `TypeError` for anything that is not one of this version's.

The emulated Amiga's display is a surface too, the emulation surface, but it is not part of version 1: a client gets no handle to it, and the host window itself (its size, full screen, minimising, closing) is FS-UAE's, not the surface API's.

## The configure and the scale

Each surface is created with a **scale support**, what its client can draw at:

- `ScaleSupport.ONE` (the default): the client draws at scale 1 only. fsapp scales its content to the display scale when it draws it (nearest when the display scale is whole, linear otherwise), so a simple client gets the right size on a scaled display without handling the scale.
- `ScaleSupport.ANY`: the client draws at any scale, and fsapp gives it the **display scale** (1.5 at 150 %). Its buffer pixels are then the host window's own pixels, and it is drawn pixel for pixel.

That scale is the surface's **surface scale**, and the surface works only in its own **buffer pixels** at it: its buffer, size, position, damage and pointer positions. The handler gets a `Configure(width, height, scale)` first, and again whenever either changes for the surface: the host window's size in the surface's buffer pixels (rounded down) and its surface scale. A configure is the one time fsapp asks for a repaint; a client typically lays itself out, draws and commits on it. `api.display_scale` gives the display scale at any time.

## Events

A surface's handler (given when it is created) gets the events as frozen dataclasses of `fsapp.api.surface.v1`, in the UI frame. A handler matches on the event's class and lets the classes it does not know fall through, since a later FS-UAE may add more within version 1:

```python
def handler(event: SurfaceEvent) -> None:
    match event:
        case Configure(width=width, height=height, scale=scale):
            ...
        case PointerButton(x=x, y=y, button=MouseButton.LEFT, down=True):
            ...
        case _:
            pass
```

- **Keys** (`KeyDown`, `KeyUp`): to the key target of the tree with keyboard focus, with the scancode (the physical key), the keycode (its meaning under the keyboard layout), the modifiers and, for `KeyDown`, whether it is a repeat. `Scancode`, `Keycode`, `Keymod` and `MouseButton` are typed enums with SDL3's values, frozen for the version; a key that SDL has no name for has a plain int as its keycode. FS-UAE's own shortcuts (F12, F11 and the others) never reach a surface, and neither do keys while the Amiga has the input.
- **Text** (`TextInput`): for a key target that asks for text input (`set_text_input`), the text typed, after the `KeyDown` of the key that typed it: one or more characters, as the keyboard layout and the host's input method give them. fsapp turns the host's text input on only while such a surface is the key target, never while the Amiga has the input.
- **Composition** (`TextEditing`): for the same key target, an input method's composition: the text being composed (empty when the composition has ended), which the client draws at the caret (FS-UAE tells SDL that the UI draws it) until `TextInput` commits it, and the selection in it (`start` and `length`, -1 when the input method gives none). The candidate window is the system's, placed by the surface's text input area.
- **Clipboard text** (`ClipboardText`): the clipboard's text, for a surface that asked for it (`request_clipboard_text`), the empty string when there is none.
- **Navigation** (`NavigationEvent`): `Navigation.UP`, `DOWN`, `LEFT`, `RIGHT`, `PAGE_BACK`, `PAGE_FORWARD`, `FIRST`, `LAST`, `ACCEPT`, `BACK` and `MENU`, from gamepads and from the navigation keys (after their `KeyDown`), with the device (`InputDevice`) and whether it is a repeat. The mapping is the same for every client, so a UI that handles navigation works with a gamepad.
- **Focus** (`FocusIn`, `FocusOut`): the surface became or stopped being the key target of the focused tree, or the host window got or lost focus.
- **Pointer** (`PointerEnter`, `PointerLeave`, `PointerMotion`, `PointerButton`, `PointerWheel`): to the surface with pointer focus, the topmost one under the pointer that takes pointer input, or the one a press went to until the last button is released, so drags keep their surface. Positions are relative to the surface in its buffer pixels, as floats. `PointerButton` has SDL's click count (`clicks`, 2 for a double click) and every pointer event but enter and leave has the modifiers. Motion is coalesced.
- **Outside click** (`OutsideClick`): for an open popup (a visible one), a press outside every open popup. No surface gets that press or its release; the popup's client closes the popup, if it should.
- **Configure**: see above.

An exception from a handler is logged with the surface, and delivery goes on.

## Drawing

`surface.canvas()` returns a new `Canvas` for drawing in the surface's buffer. Colours are straight RGBA tuples `(r, g, b, a)`, positions and sizes are ints in buffer pixels relative to the canvas's origin, and nothing is antialiased but paths. Everything is drawn within the clip, and shows once the surface is committed.

- **Origin and clip.** `origin` (an `(x, y)` property, 0, 0 at first) is added to every position. `push_clip(x, y, width, height)` makes the rectangle's intersection with the current clip the clip (in canvas coordinates, at the origin when it is pushed), and `pop_clip()` restores the one before (`RuntimeError` without a push to undo). `clip` gives the current clip in canvas coordinates. A new canvas's clip is the whole buffer: take a new canvas after a resize.
- **Shapes.** `fill_rectangle(x, y, width, height, colour)`, `draw_rectangle(x, y, width, height, colour, line_width=1)` (the outline, `line_width` pixels wide, inside the rectangle), `draw_line(x1, y1, x2, y2, colour, line_width=1)`, `draw_circle(cx, cy, radius, colour, line_width=1)` and `fill_circle(cx, cy, radius, colour)`, on whole pixels.
- **Paths.** A `Path` is built from `move_to(x, y)`, `line_to(x, y)`, `cubic_to(x1, y1, x2, y2, x, y)`, `close()`, `rectangle(x, y, width, height)` and `circle(cx, cy, radius)` (each returns the path), at float positions. `fill_path(path, colour)` fills it (the nonzero rule) and `stroke_path(path, colour, line_width=1.0, cap=LineCap.BUTT)` strokes it, centred on the path with mitered corners and `LineCap.BUTT`, `ROUND` or `SQUARE` at the ends of open subpaths, both antialiased and blended over the buffer (plutovg, in `fsapp/fsapp-path.h`). Line widths are floats too: a stroke 1.6 pixels wide covers two pixels by 80 %.
- **Text.** `api.load_font(path, size_px, *, weight=0, optical_size=0, letter_spacing=0)` loads a TrueType font at a size in pixels; for a variable font, `weight` (100 to 900, as in CSS) and `optical_size` set those axes, and `letter_spacing` (in pixels, also negative) is added between the characters of the text the font measures and draws, with optional ligatures turned off unless it is 0. `font.measure(text)` and `font.measure_wrapped(text, wrap_width, line_height=0)` give the text's width and height, and `draw_text(font, text, x, y, colour)` and `draw_text_wrapped(font, text, x, y, wrap_width, colour, line_height=0)` draw it with its top left at `x, y`. A `line_height` in pixels puts wrapped lines that far apart, each line's text centred in its height as CSS's `line-height` centres it; with 0, the lines are the font's own line spacing apart.
- **Images.** `api.load_image(path)` loads an image file (PNG, JPEG and the other formats SDL_image reads), `api.load_image_data(data)` decodes such a file's data in memory (raising `OSError` when it cannot, as a file that cannot be loaded does), and `api.load_svg(path, (width, height))` renders an SVG file at a size in pixels, with plutosvg (in `fsapp/fsapp-image.cpp`), which draws shapes, strokes, gradients, `use` and embedded PNG or JPEG images, but not text, clip paths, masks or filters. `api.create_image((width, height), pixels)` makes an image from pixels in memory, premultiplied BGRA as `image.pixels()` gives them, for pictures decoded in Python. `draw_image(image, x, y, *, width=None, height=None, source=None, filter=Filter.LINEAR)` draws the `source` rectangle of the image (the whole image by default) into the rectangle at `x, y` of the given size (the source's by default), scaled with `Filter.NEAREST` or `Filter.LINEAR` when the sizes differ. `image.size` is its size, `image.pixels()` a read-only copy of its pixels, `image.tinted(colour)` a new image of the same shape in the colour (each pixel's alpha multiplied by the colour's), and `image.faded(opacity)` a new image with each pixel's alpha multiplied by the opacity (as a disabled widget's icon is drawn), leaving the image as it was.
- **Raw access.** `canvas.buffer()` gives the surface's buffer as a writable `memoryview`, for drawing what the calls above cannot. It is valid until the end of the UI frame, after which it is released: using it, or making a new view from its `obj`, raises `ValueError`. A slice or cast of it shares its memory and is not released with it: the memory stays valid, since the buffer is kept alive, but writing through it after the UI frame is an error, and what the surface then shows of it is undefined. Writing through it ignores the origin and the clip.

The buffer and `image.pixels()` are **premultiplied BGRA**: four bytes per pixel, B, G, R and A, with the colour multiplied by the alpha, in rows of `width * 4` bytes from the top.

Loading raises `FileNotFoundError` for a missing file and `OSError` for one that cannot be loaded. Fonts and images are freed when nothing refers to them any more.

## Timers and UI frames

A **UI frame** is one run of the UI thread that produces new content for the UI's surfaces. The UI thread runs one only when something wakes it: events, a timer that is due or a requested UI frame. Between them it sleeps, so a UI that must change later sets a timer or requests a UI frame instead of polling.

In each UI frame, the timers that are due run first, then the events are delivered to the handlers, and then the UI frame callbacks run, in the order they were registered.

- `api.call_later(seconds, callback)` calls `callback` once on the UI thread after the delay, at the start of the first UI frame after it (a delay of 0 runs it at the end of the UI frame that set it), and returns a `Timer`, whose `cancel()` cancels it (cancelling again does nothing).
- `api.request_ui_frame()` asks for a UI frame at the next frame of the host window, for animation.
- `api.on_ui_frame(callback)` calls `callback` every UI frame, after the events and the due timers, and returns a `Registration`, whose `cancel()` removes it. A client may register several; they run in the order they were registered, and an exception in one is logged without stopping the others. A registration does not belong to the API object: it stays until it is cancelled. A toolkit lays out, paints and commits its windows here.

An exception from a timer or a UI frame callback is logged, and an exception in delivering the events does not keep the UI frame callbacks from running.

## Threads

The surface API is called on the UI thread, where the handlers, timers and UI frame callbacks run, except `request_ui_frame`, which may be called from any thread. A canvas's raw buffer is only valid in the UI frame it was taken in, since fsapp hands the buffers to the drawing side when the UI frame ends.

## A small example

An overlay that shows a line of text in the top right corner of the host window:

```python
import os

from fsapp.api.surface import surface_api
from fsapp.api.surface.v1 import Configure, Role, SurfaceEvent

api = surface_api(1)
font = api.load_font(os.path.join(os.path.dirname(__file__), "font.ttf"), 16)


def on_event(event: SurfaceEvent) -> None:
    match event:
        case Configure(width=width):
            surface.set_position(width - 220, 20)
            canvas = surface.canvas()
            canvas.fill_rectangle(0, 0, 200, 32, (0, 0, 0, 160))
            canvas.draw_text(font, "Hello", 8, 6, (255, 255, 255, 255))
            surface.commit()
        case _:
            pass


surface = api.create_surface((200, 32), on_event, role=Role.OVERLAY)
surface.set_translucent(True)
surface.show()
```

## fsgui on the surface API

fsgui (`Python/fsgui`, described in its [README](../../Python/fsgui/README.md)) is a client of version 1 like any other. It uses the API object `fsgui_init(api)` is given, else gets its own, sets its UI frame callback, creates every window's surface with the scale support "any" and follows the scale of its surfaces' configures. Its modules import each other relatively and, from outside fsgui, only the standard library and `fsapp.api.surface`, so a copy of fsgui can be put inside another package (`plugin/_vendor/fsgui`) and works alongside FS-UAE's own, with its own windows and scale, and with the plugin's API object when it is given it. The host window's title bar, borders and file dialog are FS-UAE's own, outside fsgui.

## What version 1 will promise

Version 1 is provisional, so these rules do not apply yet: until it is declared stable, it may still change, also in ways that break a client. Once it is, they do:

- **Within version 1, only additions:** new functions, methods, event types and optional arguments or fields. Nothing in version 1 is removed or changes its meaning, so a client written for it keeps working with every later FS-UAE that has version 1. A client ignores event types it does not know (`case _:`).
- **The values are frozen:** the enums keep their names and values, SDL3's for keys, modifiers and mouse buttons, even if SDL changes them.
- **A change that would break a client makes a new version**, in a module of its own (`fsapp.api.surface.v2`, returned by `surface_api(2)`), and version 1 keeps working beside it for at least one release. API objects of different versions can be used at the same time, such as FS-UAE's fsgui on one version and a client's own copy on another.

A test guards it, already now: `tests/fsapp/test_surface_api.py` writes version 1's public surface (every public name, the signatures of the classes' methods and properties, the events' fields and the enums' values) and compares it with `tests/fsapp/surface_api_v1.txt`, so any change to it fails until the file is updated with it (`test_surface_api.py --update`), which makes every change deliberate; `tests/fsapp/test_surface_constants.py` checks that the values it writes for roles, bands, scale supports, filters and pointer shapes are the C side's, and `test_surface_api.py` that the public modules import in plain Python. `tests/fsgui/test_imports.py` checks that fsgui uses only the public side of the surface API and itself. See [Automated tests](Automated%20tests.md).

## Where to look

| Topic | File |
|---|---|
| `surface_api` | `Python/fsapp/api/surface/__init__.py` |
| Version 1: the interfaces (the API object, surfaces, adornments, the canvas, fonts, images, timers, UI frame registrations), roles, bands, scale support, pointer shapes, filters, `Path` and `Shadow` | `Python/fsapp/api/surface/v1.py` |
| FS-UAE's implementation of version 1 (private), which checks that `v1`'s enum values are the C side's | `Python/fsapp/api/surface/_impl_v1.py` |
| The UI frame registrations | `Python/fsapp/api/surface/_uiframe.py` |
| The events | `Python/fsapp/api/surface/_events_v1.py`, exported by `v1` |
| The key, modifier, mouse button and navigation enums, generated by `tools/gen_surface_enums.py` | `Python/fsapp/api/surface/_enums_v1.py`, exported by `v1` |
| The events' routing and delivery | `Python/fsapp/surfaceevent.py`, `fsapp/fsapp-input.h` |
| The UI frame's work | `Python/fsapp/_frame.py` |
