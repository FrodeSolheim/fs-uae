"""Version 1 of the surface API: what a client of fsapp's surfaces may rely on.

Get it with fsapp.api.surface.surface_api(1), the API object (SurfaceAPI), which creates surfaces
(Surface) and loads fonts (Font) and images (Image), and gives timers (Timer), UI frames, the
display scale and the clipboard. A surface draws with a canvas (Canvas) and gets the events
defined here, and may have a shadow (Shadow) and adornments attached to it (Adornment).

FS-UAE implements the interfaces (SurfaceAPI, Surface, Adornment, Canvas, Font, Image, Timer and
Registration, typing.Protocols); the enums, events, Path and Shadow are concrete. The module imports
in plain Python, so a client can be tested outside FS-UAE with fakes of the interfaces.

Provisional: version 1 may still change until it is declared stable.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import IntEnum, IntFlag
from typing import Protocol

from ._enums_v1 import Keycode, Keymod, MouseButton, Navigation, Scancode
from ._events_v1 import (
    ClipboardText,
    Configure,
    DeviceKind,
    FocusIn,
    FocusOut,
    InputDevice,
    KeyDown,
    KeyUp,
    NavigationEvent,
    OutsideClick,
    PointerButton,
    PointerEnter,
    PointerEvent,
    PointerLeave,
    PointerMotion,
    PointerWheel,
    SurfaceEvent,
    SurfaceEventHandler,
    TextEditing,
    TextInput,
)

__all__ = [
    "Adornment",
    "Band",
    "Canvas",
    "ClipboardText",
    "Configure",
    "DeviceKind",
    "Edge",
    "Filter",
    "FocusIn",
    "FocusOut",
    "Font",
    "Image",
    "InputDevice",
    "KeyDown",
    "KeyUp",
    "Keycode",
    "Keymod",
    "LineCap",
    "MouseButton",
    "Navigation",
    "NavigationEvent",
    "OutsideClick",
    "Path",
    "PointerButton",
    "PointerEnter",
    # REVIEW: the type aliases PointerEvent, SurfaceEvent and SurfaceEventHandler are public.
    "PointerEvent",
    "PointerLeave",
    "PointerMotion",
    "PointerShape",
    "PointerWheel",
    "Registration",
    "Role",
    "ScaleSupport",
    "Scancode",
    "Shadow",
    "Surface",
    "SurfaceAPI",
    "SurfaceEvent",
    "SurfaceEventHandler",
    "TextEditing",
    "TextInput",
    "Timer",
]


class Role(IntEnum):
    """A surface's role, which with its parent decides its place in the stacking order
    (fs/app/stacking.h has the rules)."""

    TOP_LEVEL = 0
    CHILD = 1
    POPUP = 2
    OVERLAY = 3


class Band(IntEnum):
    """A top-level's band, from back to front."""

    BACKGROUND = 0
    NORMAL = 1
    PANEL = 2


class ScaleSupport(IntEnum):
    """What a surface's client can draw at (SurfaceAPI.create_surface): ONE, the default, at scale 1
    only, or ANY, at its surface scale, the display scale."""

    ONE = 0
    ANY = 1


class PointerShape(IntEnum):
    """The pointer's shape over a surface (Surface.set_pointer_shape): the system's pointers."""

    DEFAULT = 0
    # An I-beam, over text that can be selected or edited.
    TEXT = 1
    # Busy: nothing can be done.
    WAIT = 2
    CROSSHAIR = 3
    # Busy in the background: the arrow with a busy sign.
    PROGRESS = 4
    # Resizing from a corner or an edge (the top left and bottom right corners, the other corners,
    # the left and right edges, the top and bottom edges).
    NWSE_RESIZE = 5
    NESW_RESIZE = 6
    EW_RESIZE = 7
    NS_RESIZE = 8
    MOVE = 9
    NOT_ALLOWED = 10
    # A pointing hand, over a link.
    HAND = 11


class Filter(IntEnum):
    """How an image is sampled when it is drawn at another size (Canvas.draw_image)."""

    NEAREST = 0
    LINEAR = 1


class LineCap(IntEnum):
    """The ends of a stroked path's open subpaths (Canvas.stroke_path)."""

    BUTT = 0
    ROUND = 1
    SQUARE = 2


class Edge(IntFlag):
    """The edges of a surface's box that its shadow falls from (Shadow.edges)."""

    TOP = 1
    RIGHT = 2
    BOTTOM = 4
    LEFT = 8
    ALL = TOP | RIGHT | BOTTOM | LEFT


# Path's commands, as the C side takes them (_fsapp_surface's PATH_ constants).
_PATH_MOVE_TO = 0
_PATH_LINE_TO = 1
_PATH_CUBIC_TO = 2
_PATH_CLOSE = 3
_PATH_RECTANGLE = 4
_PATH_CIRCLE = 5


class Path:
    """A shape for Canvas.fill_path and Canvas.stroke_path: subpaths of lines and curves, and closed
    rectangles and circles, at float positions in the canvas's pixels. Each method returns the path,
    so that calls can be chained."""

    def __init__(self) -> None:
        self._commands: list[tuple[float, ...]] = []

    def move_to(self, x: float, y: float) -> "Path":
        """Starts a new subpath at x, y."""
        self._commands.append((_PATH_MOVE_TO, x, y))
        return self

    def line_to(self, x: float, y: float) -> "Path":
        self._commands.append((_PATH_LINE_TO, x, y))
        return self

    def cubic_to(self, x1: float, y1: float, x2: float, y2: float, x: float, y: float) -> "Path":
        """A cubic Bézier curve with the control points x1, y1 and x2, y2, to x, y."""
        self._commands.append((_PATH_CUBIC_TO, x1, y1, x2, y2, x, y))
        return self

    def close(self) -> "Path":
        """A line back to the subpath's start, closing it."""
        self._commands.append((_PATH_CLOSE,))
        return self

    def rectangle(self, x: float, y: float, width: float, height: float) -> "Path":
        """A closed rectangle, as a subpath of its own."""
        self._commands.append((_PATH_RECTANGLE, x, y, width, height))
        return self

    def circle(self, cx: float, cy: float, radius: float) -> "Path":
        """A closed circle, as a subpath of its own."""
        self._commands.append((_PATH_CIRCLE, cx, cy, radius))
        return self


_Size = tuple[int, int]
_Rectangle = tuple[int, int, int, int]
# A rectangle with sub-pixel edges.
_Area = tuple[float, float, float, float]
# Straight RGBA, each 0 to 255.
_Colour = tuple[int, int, int, int]


@dataclass(frozen=True)
class Shadow:
    """A surface's shadow (Surface.set_shadow), as CSS's box-shadow without spread: the surface's
    box offset by offset_x and offset_y (right and down) and blurred by blur, a Gaussian with a
    standard deviation of blur / 2, with corners of corner_radius, in colour (straight RGBA: its
    alpha is the shadow's where it covers fully). Lengths are in the surface's buffer pixels, with
    fractions; a negative blur or corner radius is taken as 0.

    It falls from the box's edges in edges, all four by default. Past an edge left out the box is
    taken as reaching on without end, and the shadow is drawn only up to the surface's own edge
    there: a bar's shadow of its top edge (Edge.TOP) is as strong at the bar's ends as in its
    middle. The corner radius rounds only the corners where two of its edges meet.

    Raises:
        ValueError: If colour is not four ints from 0 to 255.
        TypeError: If edges is not an Edge.
    """

    offset_x: float
    offset_y: float
    blur: float
    corner_radius: float
    colour: _Colour
    edges: Edge = Edge.ALL

    def __post_init__(self) -> None:
        colour = self.colour
        if len(colour) != 4 or not all(isinstance(c, int) and 0 <= c <= 255 for c in colour):
            raise ValueError(f"not an RGBA colour: {colour!r}")
        if not isinstance(self.edges, Edge):
            raise TypeError(f"not an Edge: {self.edges!r}")


class Timer(Protocol):
    """A function that runs once on the UI thread after a delay, from SurfaceAPI.call_later."""

    def cancel(self) -> None:
        """Cancels the timer, so that its function is not called (if it has not been already).
        Cancelling again does nothing."""
        ...


class Registration(Protocol):
    """A UI frame callback, from SurfaceAPI.on_ui_frame. It stays until it is cancelled (for a
    plugin, also until its UI half is turned off); keeping this is only needed to cancel it."""

    def cancel(self) -> None:
        """Removes the callback; it is not called again. Cancelling again does nothing."""
        ...


class Font(Protocol):
    """A font at a size in pixels, from SurfaceAPI.load_font."""

    def measure(self, text: str) -> _Size:
        """The width of the text on one line and the font's line height, in pixels."""
        ...

    def measure_wrapped(self, text: str, wrap_width: int, line_height: int = 0) -> _Size:
        """The width and height of the text wrapped at wrap_width pixels, its lines line_height
        pixels high (with 0, the font's own height and line spacing; see Canvas.draw_text_wrapped).
        """
        ...

    def vertical_metrics(self) -> tuple[int, int]:
        """The capitals' height as drawn (H's, fitted to the pixel grid) and the distance from the
        top of drawn text (Canvas.draw_text's y) to the baseline, in pixels: for placing text by
        its baseline, such as centring its capitals."""
        ...


class Image(Protocol):
    """An image, from SurfaceAPI.load_image, load_image_data, create_image or load_svg."""

    @property
    def size(self) -> _Size:
        """The image's width and height in pixels."""
        ...

    def pixels(self) -> memoryview:
        """A read-only copy of the image's pixels: premultiplied BGRA (bytes B, G, R, A), rows of
        width * 4 bytes from the top."""
        ...

    def tinted(self, colour: _Colour) -> "Image":
        """A new image of the same shape in the colour: every pixel that is not transparent gets
        the colour, its alpha multiplied by the colour's alpha. The image is unchanged."""
        ...

    def faded(self, opacity: float) -> "Image":
        """A new image with each pixel's alpha multiplied by the opacity (from 0 to 1; clamped to
        that range), as a disabled widget's icon is drawn. The image is unchanged."""
        ...


class Canvas(Protocol):
    """Draws in a surface's buffer, from Surface.canvas, or an adornment's, from Adornment.canvas:
    shapes, text and images, in the buffer's pixels relative to the canvas's origin, within its
    clip, or directly in the buffer's bytes (buffer). Colours are straight RGBA tuples. Only paths
    (fill_path, stroke_path) are antialiased, at float positions and line widths; the other shapes
    are drawn on whole pixels. What is drawn shows once the surface or adornment is committed.

    The clip is a stack: push_clip intersects a rectangle with the current clip, pop_clip restores
    the one before. A draw on the canvas of a destroyed surface or adornment raises RuntimeError.
    """

    @property
    def origin(self) -> tuple[int, int]:
        """The buffer position that the canvas's 0, 0 is at, added to every position."""
        ...

    @origin.setter
    def origin(self, origin: tuple[int, int]) -> None: ...

    # REVIEW: the clip property makes the clip stack observable.
    @property
    def clip(self) -> _Rectangle:
        """The current clip (x, y, width, height) in canvas coordinates."""
        ...

    def push_clip(self, x: int, y: int, width: int, height: int) -> None:
        """Makes the rectangle's intersection with the current clip the clip, until pop_clip."""
        ...

    def pop_clip(self) -> None:
        """Restores the clip from before the last push_clip.

        Raises:
            RuntimeError: Without a push_clip to undo.
        """
        ...

    def fill_rectangle(self, x: int, y: int, width: int, height: int, colour: _Colour) -> None: ...

    def draw_rectangle(
        self, x: int, y: int, width: int, height: int, colour: _Colour, line_width: int = 1
    ) -> None:
        """Draws the rectangle's outline, line_width pixels wide, inside the rectangle."""
        ...

    def draw_line(
        self, x1: int, y1: int, x2: int, y2: int, colour: _Colour, line_width: int = 1
    ) -> None: ...

    def draw_circle(
        self, cx: int, cy: int, radius: int, colour: _Colour, line_width: int = 1
    ) -> None:
        """Draws a circle's outline, line_width pixels wide."""
        ...

    def fill_circle(self, cx: int, cy: int, radius: int, colour: _Colour) -> None: ...

    def fill_path(self, path: Path, colour: _Colour) -> None:
        """Fills the path (nonzero rule), antialiased."""
        ...

    def stroke_path(
        self, path: Path, colour: _Colour, line_width: float = 1.0, cap: LineCap = LineCap.BUTT
    ) -> None:
        """Strokes the path, antialiased, line_width pixels wide centred on it, with mitered
        corners and the cap at the ends of open subpaths."""
        ...

    def draw_text(self, font: Font, text: str, x: int, y: int, colour: _Colour) -> None:
        """Draws the text on one line with its top left at x, y.

        Raises:
            TypeError: If font is not a font FS-UAE gave.
        """
        ...

    def draw_text_wrapped(
        self,
        font: Font,
        text: str,
        x: int,
        y: int,
        wrap_width: int,
        colour: _Colour,
        line_height: int = 0,
    ) -> None:
        """Draws the text wrapped at wrap_width pixels with its top left at x, y. With a
        line_height, its lines are that many pixels apart, each line's text centred in its height
        as CSS's line-height centres it; with 0, they are the font's own line spacing apart.

        Raises:
            TypeError: If font is not a font FS-UAE gave.
        """
        ...

    def draw_image(
        self,
        image: Image,
        x: int,
        y: int,
        *,
        width: int | None = None,
        height: int | None = None,
        source: _Rectangle | None = None,
        filter: Filter = Filter.LINEAR,
    ) -> None:
        """Draws the source rectangle of the image (x, y, width, height; the whole image by
        default) into the rectangle at x, y of the width and height (the source's by default),
        scaled with the filter when the sizes differ.

        Raises:
            TypeError: If image is not an image FS-UAE gave.
        """
        ...

    def buffer(self) -> memoryview:
        """The surface's or adornment's buffer, writable: premultiplied BGRA (bytes B, G, R, A),
        rows of width * 4 bytes from the top, in buffer pixels (the origin and the clip do not
        apply).

        It is valid until the end of the UI frame: then it is released, and using it, or making a
        new view from its obj, raises ValueError. A slice or cast of it shares its memory and is
        not released with it: its memory stays valid (the buffer is kept alive), but writing
        through it after the UI frame is an error, and what the surface shows of it is undefined.
        """
        ...


class Adornment(Protocol):
    """Content attached to a surface, from Surface.create_adornment: just in front of the surface
    or just behind it, drawn stretched to its rectangle, which is relative to the surface. It takes
    no input (a press on it goes to what is under it) and follows the surface: it moves, raises,
    hides and fades with it, is drawn where the surface's drawn rectangle puts it and is cut to the
    surface's clip rectangle. It draws with a canvas (canvas) in a buffer of its own, and shows
    what was drawn once it is committed (commit).

    Its methods are called on the UI thread; once it is destroyed (also with its surface), they
    raise RuntimeError. Its changes show with the UI frame, in the same swap as the UI frame's
    surface changes; its rectangle is relative to the surface, so it moves with the surface.
    """

    @property
    def size(self) -> _Size:
        """The width and height of its content in pixels."""
        ...

    @property
    def rectangle(self) -> _Rectangle:
        """Where it is drawn: (x, y, width, height) in its surface's buffer pixels, relative to
        the surface's top left corner."""
        ...

    def set_rectangle(self, rectangle: _Rectangle) -> None:
        """Moves it to the rectangle ((x, y, width, height), relative to its surface as rectangle
        is), which its content is stretched to."""
        ...

    def canvas(self) -> Canvas:
        """A new canvas for drawing in its buffer (its size), with origin 0, 0 and the whole
        buffer as its clip."""
        ...

    def commit(self) -> None:
        """Commits its whole buffer: fsapp takes a copy, so drawing can go on at once."""
        ...

    def destroy(self) -> None:
        """Destroys it: it disappears with the UI frame."""
        ...


class Surface(Protocol):
    """A surface: a rectangle in the host window, with a buffer that its client draws in (from
    canvas) and commits, and the events fsapp routes to it. From SurfaceAPI.create_surface,
    create_child or create_popup; its role, band and scale support are fixed when it is created.

    Positions and sizes are ints in the surface's buffer pixels, relative to the host window. A
    surface's methods are called on the UI thread; once it is destroyed, they raise RuntimeError.
    """

    @property
    def size(self) -> _Size:
        """The surface's width and height."""
        ...

    def resize(self, size: _Size) -> None:
        """Resizes the surface to the size (width, height), as create_surface and size take it. A
        surface with a buffer gets a new one at once (draw it all again), and its new size shows
        with its next commit."""
        ...

    def set_position(self, x: int, y: int) -> None:
        """Places the surface in the host window (a child and a popup too: they do not follow
        their parent)."""
        ...

    @property
    def visible(self) -> bool:
        """Whether the surface is shown (it is hidden when created)."""
        ...

    def show(self) -> None: ...

    def hide(self) -> None: ...

    def raise_(self) -> None:
        """Raises the surface in front of the others of its kind: a top-level in front of the
        top-levels in its band, an overlay in front of the overlays, a child or popup in front of
        its siblings."""
        ...

    def lower(self) -> None:
        """Lowers the surface behind the others of its kind: a top-level behind the top-levels in
        its band, an overlay behind the overlays, a child or popup behind its siblings. When a
        lowered top-level's tree has keyboard focus, focus moves to the topmost focusable top-level
        in its band (itself when it is alone there)."""
        ...

    def raise_or_lower(self) -> None:
        """A depth gadget's action: lowers a top-level as lower() when no top-level of its band in
        front of it overlaps it, but without moving keyboard focus from its tree, and otherwise
        raises it as raise_(). A child, popup or overlay is raised."""
        ...

    def set_translucent(self, translucent: bool) -> None:
        """Whether the surface is blended with its content's alpha, or opaque, as by default."""
        ...

    def set_opacity(self, opacity: float) -> None:
        """The surface's opacity, from 0 to 1 (as by default; clamped to that range): it is drawn
        with its content's alpha (1 where it is opaque) times its opacity, so below 1 it is blended
        also when it is not translucent. The emulation surface ignores it."""
        ...

    def set_drawn_rectangle(self, rectangle: _Area | None) -> None:
        """Where the surface is drawn ((x, y, width, height) in the host window, with sub-pixel
        edges), its rectangle mapped onto it: a surface's whole buffer scaled into it with linear
        filtering, the emulation surface's picture where it falls. With None at its own rectangle,
        as by default. Visual only: pointer events and hit testing keep using its own rectangle."""
        ...

    def set_clip_rectangle(self, rectangle: _Area | None) -> None:
        """The rectangle in the host window (x, y, width, height, with sub-pixel edges) outside
        which nothing of the surface is drawn, where its drawn rectangle puts it, or with None
        none, as by default. The surface also takes the pointer only inside it (hit testing keeps
        the surface's own rectangle, cut to it: the drawn rectangle is visual only)."""
        ...

    @property
    def shadow(self) -> Shadow | None:
        """The surface's shadow (set_shadow), or None."""
        ...

    def set_shadow(self, shadow: Shadow | None) -> None:
        """Gives the surface a shadow, or with None none, as by default; at most one. fsapp draws
        it behind the surface (and in front of what is behind it) and only outside the surface's
        box, so a translucent surface does not show its own shadow through it. It moves, raises,
        hides and fades with the surface, and takes no input: a press on it goes to what is under
        it. It shows with the UI frame.

        Raises:
            TypeError: If shadow is not a Shadow of this version or None.
        """
        ...

    def set_focusable(self, focusable: bool) -> None:
        """Whether a top-level's tree may take keyboard focus (not by default)."""
        ...

    def set_raise_on_press(self, raise_on_press: bool) -> None:
        """Whether a press raises a top-level's tree (as by default), or only focuses it."""
        ...

    def set_text_input(self, text_input: bool) -> None:
        """Whether the surface asks for text input (not by default), as while a text field in it
        has focus: while the surface has the keys, the text typed comes as TextInput events, after
        the KeyDown events of the keys that type it."""
        ...

    def set_text_input_area(self, area: _Rectangle | None, cursor: int = 0) -> None:
        """Where the text being edited is in the surface ((x, y, width, height), relative to it),
        and the caret's offset from the area's left edge, or None for nowhere, as by default: while
        the surface has the keys with text input on, the host's input method places its candidate
        window by it."""
        ...

    def set_pointer_shape(self, shape: PointerShape) -> None:
        """The pointer's shape while the pointer is over the surface (or a drag started on it), the
        default by default. A client whose parts want different shapes sets the shape as the
        pointer moves (PointerMotion).

        Raises:
            ValueError: If shape is not a PointerShape.
        """
        ...

    def request_clipboard_text(self) -> None:
        """Asks for the clipboard's text, which comes as ClipboardText in a later UI frame (after
        the text set with SurfaceAPI.set_clipboard_text before it)."""
        ...

    def request_focus(self) -> None:
        """Asks for keyboard focus for the surface's tree; the surface that gets the keys hears it
        from FocusIn. Ignored if the tree's top-level is not focusable or not visible."""
        ...

    def set_key_target(self, surface: "Surface | None") -> None:
        """Names the surface in this top-level's tree that gets the keys while the tree has
        keyboard focus, or with None this top-level itself, as by default.

        Raises:
            TypeError: If surface is not a surface FS-UAE gave.
        """
        ...

    def create_child(self, size: _Size, handler: SurfaceEventHandler | None = None) -> "Surface":
        """A new child of this surface, of the size and with its scale support, hidden. A child is
        stacked with its parent, in front of it."""
        ...

    def create_popup(self, size: _Size, handler: SurfaceEventHandler | None = None) -> "Surface":
        """A new popup of this surface, of the size and with its scale support, hidden. A visible
        popup is open: it is its tree's key target, and gets OutsideClick for a press outside every
        open popup."""
        ...

    def create_adornment(
        self,
        size: _Size,
        rectangle: _Rectangle,
        *,
        behind: bool = False,
        translucent: bool = False,
    ) -> Adornment:
        """A new adornment attached to the surface: content of the size (width and height in
        pixels, each at least 1), drawn stretched to the rectangle ((x, y, width, height) in the
        surface's buffer pixels relative to its top left corner; it may lie outside the surface),
        just in front of the surface or with behind just behind it (in front of its shadow and of
        what is behind it). Opaque, or with translucent blended with its content's alpha. It shows
        once it is committed, and is destroyed with the surface.

        Raises:
            ValueError: If the size is not at least 1 by 1.
        """
        ...

    def commit(self, damage: Sequence[_Rectangle] | None = None) -> None:
        """Commits what was drawn inside the damaged rectangles ((x, y, width, height)), or in the
        whole surface with None: it shows with the UI frame."""
        ...

    def canvas(self) -> Canvas:
        """A new canvas for drawing in the surface's buffer, with origin 0, 0 and the whole buffer
        as its clip (take a new one after a resize).

        Raises:
            RuntimeError: If the surface has no buffer.
        """
        ...

    def destroy(self) -> None:
        """Destroys the surface and the adornments attached to it: it disappears with the UI
        frame."""
        ...


class SurfaceAPI(Protocol):
    """A client's entry to version 1 of the surface API, from fsapp.api.surface.surface_api(1): it
    creates surfaces, loads fonts and images, and gives timers, UI frames, the display scale and the
    clipboard. Its methods are called on the UI thread, except request_ui_frame."""

    def create_surface(
        self,
        size: _Size,
        handler: SurfaceEventHandler | None = None,
        *,
        role: Role = Role.TOP_LEVEL,
        band: Band = Band.NORMAL,
        scale_support: ScaleSupport = ScaleSupport.ONE,
        buffer: bool = True,
    ) -> Surface:
        """A new top-level or overlay surface of the size, hidden and not focusable, with handler
        getting its events (Configure first). band is a top-level's (an overlay ignores it).
        buffer=False makes a surface without a buffer: a rectangle with nothing to draw.

        Raises:
            ValueError: If role is not TOP_LEVEL or OVERLAY, or band is not a Band.
        """
        ...

    def load_font(
        self,
        path: str,
        size_px: int,
        *,
        weight: int = 0,
        optical_size: float = 0,
        letter_spacing: float = 0,
        hinting: bool = True,
    ) -> Font:
        """The TrueType font file at the path, at the size in pixels. For a variable font, weight
        (100 to 900, as in CSS) and optical_size (the size the text is meant to be read at, in
        points) set those axes; 0 leaves an axis at the font's default, and a static font ignores
        both. letter_spacing (in pixels, also negative) is added between the characters of text
        the font measures and draws, with optional ligatures turned off unless it is 0. Without
        hinting, glyphs keep their outlines' heights instead of being fitted to the pixel grid.

        Raises:
            FileNotFoundError: If there is no file at the path.
            OSError: If the font cannot be loaded.
        """
        ...

    def load_image(self, path: str) -> Image:
        """The image file at the path (PNG, JPEG and the other formats SDL_image reads).

        Raises:
            FileNotFoundError: If there is no file at the path.
            OSError: If the image cannot be loaded.
        """
        ...

    def load_image_data(self, data: bytes | bytearray | memoryview) -> Image:
        """The image file's data in memory (PNG and the other formats SDL_image reads), decoded.

        Raises:
            OSError: If the data cannot be decoded.
        """
        ...

    def create_image(self, size: _Size, pixels: bytes | bytearray | memoryview) -> Image:
        """An image of the size (width, height) in pixels from its pixels: premultiplied BGRA
        (bytes B, G, R, A), rows of width * 4 bytes from the top, as Image.pixels gives them. For
        pictures decoded in Python.

        Raises:
            ValueError: If the size is not from 1 to 16384 pixels each way, or pixels is not
                width * height * 4 bytes.
            OSError: If the image cannot be created.
        """
        ...

    def load_svg(self, path: str, size: _Size) -> Image:
        """The SVG file at the path, rendered at the size (width, height) in pixels.

        Raises:
            FileNotFoundError: If there is no file at the path.
            OSError: If the image cannot be loaded.
        """
        ...

    def set_clipboard_text(self, text: str) -> None:
        """Puts the text on the host's clipboard, as copying it does."""
        ...

    def call_later(self, seconds: float, callback: Callable[[], object]) -> Timer:
        """Calls callback once on the UI thread after the delay, at the start of the first UI frame
        after it (or at the end of the UI frame that set it, for a delay of 0), unless the timer is
        cancelled. An exception in it is logged."""
        ...

    def request_ui_frame(self) -> None:
        """Requests a UI frame at the next host window frame, for animation: the UI thread sleeps
        between UI frames until something wakes it (events, a due timer or this request).
        Callable from any thread."""
        ...

    def on_ui_frame(self, callback: Callable[[], object]) -> Registration:
        """Calls callback every UI frame, after the events are delivered and the due timers have
        run, until the registration it returns is cancelled. A client may register several; they
        run in the order they were registered. An exception in one is logged, and the others still
        run."""
        ...

    @property
    def display_scale(self) -> float:
        """The display scale now: how many pixels the UI draws per design unit. A surface with
        ScaleSupport.ANY gets its surface scale, the display scale, in every Configure."""
        ...
