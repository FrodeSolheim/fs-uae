"""Version 1 of the surface API: what a client of fsapp's surfaces may rely on.

Get it with fsapp.surfaceapi.surface_api(1), the API object (SurfaceAPI), which creates surfaces
(Surface) and loads fonts (Font) and images (Image), and gives timers (Timer), UI frames, the
display scale and the clipboard. A surface draws with a canvas (Canvas) and gets the events
defined here, and may have a shadow (Shadow) and adornments attached to it (Adornment).
"""

import errno
import itertools
import os
import weakref
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import IntEnum, IntFlag
from typing import TypeVar

import _fsapp
import _fsapp_font
import _fsapp_image
import _fsapp_surface

from fsapp.timerservice import Timer as _ServiceTimer
from fsapp.timerservice import TimerService as _TimerService

from . import _uiframe
from ._capsule import SurfaceCapsule as _SurfaceCapsule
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
    (_fsapp_surface.set_role; fsapp/fsapp-stacking.h has the rules)."""

    TOP_LEVEL = _fsapp_surface.ROLE_TOP_LEVEL
    CHILD = _fsapp_surface.ROLE_CHILD
    POPUP = _fsapp_surface.ROLE_POPUP
    OVERLAY = _fsapp_surface.ROLE_OVERLAY


class Band(IntEnum):
    """A top-level's band, from back to front (_fsapp_surface.set_band)."""

    BACKGROUND = _fsapp_surface.BAND_BACKGROUND
    NORMAL = _fsapp_surface.BAND_NORMAL
    PANEL = _fsapp_surface.BAND_PANEL


class ScaleSupport(IntEnum):
    """What a surface's client can draw at (_fsapp_surface.create): ONE, the default, at scale 1
    only, or ANY, at its surface scale, the display scale."""

    ONE = _fsapp_surface.SCALE_ONE
    ANY = _fsapp_surface.SCALE_ANY


class PointerShape(IntEnum):
    """The pointer's shape over a surface (Surface.set_pointer_shape): the system's pointers."""

    DEFAULT = _fsapp_surface.POINTER_SHAPE_DEFAULT
    # An I-beam, over text that can be selected or edited.
    TEXT = _fsapp_surface.POINTER_SHAPE_TEXT
    # Busy: nothing can be done.
    WAIT = _fsapp_surface.POINTER_SHAPE_WAIT
    CROSSHAIR = _fsapp_surface.POINTER_SHAPE_CROSSHAIR
    # Busy in the background: the arrow with a busy sign.
    PROGRESS = _fsapp_surface.POINTER_SHAPE_PROGRESS
    # Resizing from a corner or an edge (the top left and bottom right corners, the other corners,
    # the left and right edges, the top and bottom edges).
    NWSE_RESIZE = _fsapp_surface.POINTER_SHAPE_NWSE_RESIZE
    NESW_RESIZE = _fsapp_surface.POINTER_SHAPE_NESW_RESIZE
    EW_RESIZE = _fsapp_surface.POINTER_SHAPE_EW_RESIZE
    NS_RESIZE = _fsapp_surface.POINTER_SHAPE_NS_RESIZE
    MOVE = _fsapp_surface.POINTER_SHAPE_MOVE
    NOT_ALLOWED = _fsapp_surface.POINTER_SHAPE_NOT_ALLOWED
    # A pointing hand, over a link.
    HAND = _fsapp_surface.POINTER_SHAPE_HAND


class Filter(IntEnum):
    """How an image is sampled when it is drawn at another size (Canvas.draw_image)."""

    NEAREST = _fsapp_image.FILTER_NEAREST
    LINEAR = _fsapp_image.FILTER_LINEAR


class LineCap(IntEnum):
    """The ends of a stroked path's open subpaths (Canvas.stroke_path)."""

    BUTT = _fsapp_surface.CAP_BUTT
    ROUND = _fsapp_surface.CAP_ROUND
    SQUARE = _fsapp_surface.CAP_SQUARE


class Edge(IntFlag):
    """The edges of a surface's box that its shadow falls from (Shadow.edges)."""

    TOP = _fsapp_surface.SHADOW_TOP
    RIGHT = _fsapp_surface.SHADOW_RIGHT
    BOTTOM = _fsapp_surface.SHADOW_BOTTOM
    LEFT = _fsapp_surface.SHADOW_LEFT
    ALL = TOP | RIGHT | BOTTOM | LEFT


class Path:
    """A shape for Canvas.fill_path and Canvas.stroke_path: subpaths of lines and curves, and closed
    rectangles and circles, at float positions in the canvas's pixels. Each method returns the path,
    so that calls can be chained."""

    def __init__(self) -> None:
        self._commands: list[tuple[float, ...]] = []

    def move_to(self, x: float, y: float) -> "Path":
        """Starts a new subpath at x, y."""
        self._commands.append((_fsapp_surface.PATH_MOVE_TO, x, y))
        return self

    def line_to(self, x: float, y: float) -> "Path":
        self._commands.append((_fsapp_surface.PATH_LINE_TO, x, y))
        return self

    def cubic_to(self, x1: float, y1: float, x2: float, y2: float, x: float, y: float) -> "Path":
        """A cubic Bézier curve with the control points x1, y1 and x2, y2, to x, y."""
        self._commands.append((_fsapp_surface.PATH_CUBIC_TO, x1, y1, x2, y2, x, y))
        return self

    def close(self) -> "Path":
        """A line back to the subpath's start, closing it."""
        self._commands.append((_fsapp_surface.PATH_CLOSE,))
        return self

    def rectangle(self, x: float, y: float, width: float, height: float) -> "Path":
        """A closed rectangle, as a subpath of its own."""
        self._commands.append((_fsapp_surface.PATH_RECTANGLE, x, y, width, height))
        return self

    def circle(self, cx: float, cy: float, radius: float) -> "Path":
        """A closed circle, as a subpath of its own."""
        self._commands.append((_fsapp_surface.PATH_CIRCLE, cx, cy, radius))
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


class Surface:
    """A surface: a rectangle in the host window, with a buffer that its client draws in (from
    canvas) and commits, and the events fsapp routes to it. From SurfaceAPI.create_surface,
    create_child or create_popup; its role, band and scale support are fixed when it is created.

    Positions and sizes are ints in the surface's buffer pixels, relative to the host window. A
    surface's methods are called on the UI thread; once it is destroyed, they raise RuntimeError.
    """

    _capsule: _SurfaceCapsule | None
    _size: _Size
    _scale_support: ScaleSupport
    _visible: bool
    _buffer: bool
    _shadow: Shadow | None
    # The adornments attached to it and not destroyed, destroyed with it.
    _adornments: "list[Adornment]"

    def __init__(self) -> None:
        raise TypeError("surfaces are created by SurfaceAPI.create_surface")

    @classmethod
    def _create(
        cls,
        size: _Size,
        handler: SurfaceEventHandler | None,
        role: Role,
        parent: "Surface | None",
        scale_support: ScaleSupport,
        buffer: bool,
    ) -> "Surface":
        capsule = _SurfaceCapsule(
            _fsapp_surface.create(size, 0 if buffer else 1, scale_support=scale_support)
        )
        if role != Role.TOP_LEVEL:
            _fsapp_surface.set_role(capsule, role, parent._live() if parent else None)
        if handler is not None:
            _fsapp_surface.set_handler(capsule, handler)
        return cls._wrap(capsule, size, scale_support, buffer)

    @classmethod
    def _wrap(
        cls, capsule: _SurfaceCapsule, size: _Size, scale_support: ScaleSupport, buffer: bool
    ) -> "Surface":
        surface = cls.__new__(cls)
        surface._capsule = capsule
        surface._size = size
        surface._scale_support = scale_support
        surface._visible = False
        surface._buffer = buffer
        surface._shadow = None
        surface._adornments = []
        return surface

    def _live(self) -> _SurfaceCapsule:
        if self._capsule is None:
            raise RuntimeError("the surface is destroyed")
        return self._capsule

    def _canvas_target(self) -> _SurfaceCapsule:
        return self._live()

    @property
    def size(self) -> _Size:
        """The surface's width and height."""
        self._live()
        return self._size

    def resize(self, width: int, height: int) -> None:
        """Resizes the surface. A surface with a buffer gets a new one at once (draw it all again),
        and its new size shows with its next commit."""
        _fsapp_surface.resize(self._live(), (width, height))
        self._size = (width, height)

    def set_position(self, x: int, y: int) -> None:
        """Places the surface in the host window (a child and a popup too: they do not follow
        their parent)."""
        _fsapp_surface.set_position(self._live(), (x, y))

    @property
    def visible(self) -> bool:
        """Whether the surface is shown (it is hidden when created)."""
        self._live()
        return self._visible

    def show(self) -> None:
        _fsapp_surface.set_visible(self._live(), True)
        self._visible = True

    def hide(self) -> None:
        _fsapp_surface.set_visible(self._live(), False)
        self._visible = False

    def raise_(self) -> None:
        """Raises the surface in front of the others of its kind: a top-level in front of the
        top-levels in its band, an overlay in front of the overlays, a child or popup in front of
        its siblings."""
        _fsapp_surface.raise_surface(self._live())

    def lower(self) -> None:
        """Lowers the surface behind the others of its kind: a top-level behind the top-levels in
        its band, an overlay behind the overlays, a child or popup behind its siblings. When a
        lowered top-level's tree has keyboard focus, focus moves to the topmost focusable top-level
        in its band (itself when it is alone there)."""
        _fsapp_surface.lower_surface(self._live())

    def raise_or_lower(self) -> None:
        """A depth gadget's action: lowers a top-level as lower() when no top-level of its band in
        front of it overlaps it, but without moving keyboard focus from its tree, and otherwise
        raises it as raise_(). A child, popup or overlay is raised."""
        _fsapp_surface.raise_or_lower_surface(self._live())

    def set_translucent(self, translucent: bool) -> None:
        """Whether the surface is blended with its content's alpha, or opaque, as by default."""
        _fsapp_surface.set_translucent(self._live(), translucent)

    def set_opacity(self, opacity: float) -> None:
        """The surface's opacity, from 0 to 1 (as by default; clamped to that range): it is drawn
        with its content's alpha (1 where it is opaque) times its opacity, so below 1 it is blended
        also when it is not translucent. The emulation surface ignores it."""
        _fsapp_surface.set_opacity(self._live(), float(opacity))

    def set_drawn_rectangle(self, rectangle: _Area | None) -> None:
        """Where the surface is drawn ((x, y, width, height) in the host window, with sub-pixel
        edges), its rectangle mapped onto it: a surface's whole buffer scaled into it with linear
        filtering, the emulation surface's picture where it falls. With None at its own rectangle,
        as by default. Visual only: pointer events and hit testing keep using its own rectangle."""
        _fsapp_surface.set_drawn_rectangle(self._live(), rectangle)

    def set_clip_rectangle(self, rectangle: _Area | None) -> None:
        """The rectangle in the host window (x, y, width, height, with sub-pixel edges) outside
        which nothing of the surface is drawn, where its drawn rectangle puts it, or with None
        none, as by default. The surface also takes the pointer only inside it (hit testing keeps
        the surface's own rectangle, cut to it: the drawn rectangle is visual only)."""
        _fsapp_surface.set_clip_rectangle(self._live(), rectangle)

    @property
    def shadow(self) -> Shadow | None:
        """The surface's shadow (set_shadow), or None."""
        self._live()
        return self._shadow

    def set_shadow(self, shadow: Shadow | None) -> None:
        """Gives the surface a shadow, or with None none, as by default; at most one. fsapp draws
        it behind the surface (and in front of what is behind it) and only outside the surface's
        box, so a translucent surface does not show its own shadow through it. It moves, raises,
        hides and fades with the surface, and takes no input: a press on it goes to what is under
        it. It shows with the UI frame.

        Raises:
            TypeError: If shadow is not a Shadow of this version or None.
        """
        capsule = self._live()
        if shadow is None:
            _fsapp_surface.set_shadow(capsule, None)
        else:
            _checked(shadow, Shadow, "a shadow")
            _fsapp_surface.set_shadow(
                capsule,
                (
                    float(shadow.offset_x),
                    float(shadow.offset_y),
                    float(shadow.blur),
                    float(shadow.corner_radius),
                    shadow.colour,
                    int(shadow.edges),
                ),
            )
        self._shadow = shadow

    def set_focusable(self, focusable: bool) -> None:
        """Whether a top-level's tree may take keyboard focus (not by default)."""
        _fsapp_surface.set_focusable(self._live(), focusable)

    def set_raise_on_press(self, raise_on_press: bool) -> None:
        """Whether a press raises a top-level's tree (as by default), or only focuses it."""
        _fsapp_surface.set_raise_on_press(self._live(), raise_on_press)

    def set_text_input(self, text_input: bool) -> None:
        """Whether the surface asks for text input (not by default), as while a text field in it
        has focus: while the surface has the keys, the text typed comes as TextInput events, after
        the KeyDown events of the keys that type it."""
        _fsapp_surface.set_text_input(self._live(), text_input)

    def set_text_input_area(self, area: _Rectangle | None, cursor: int = 0) -> None:
        """Where the text being edited is in the surface ((x, y, width, height), relative to it),
        and the caret's offset from the area's left edge, or None for nowhere, as by default: while
        the surface has the keys with text input on, the host's input method places its candidate
        window by it."""
        if area is None:
            _fsapp_surface.set_text_input_area(self._live(), None)
        else:
            x, y, width, height = area
            _fsapp_surface.set_text_input_area(
                self._live(), (int(x), int(y), int(width), int(height)), int(cursor)
            )

    def set_pointer_shape(self, shape: PointerShape) -> None:
        """The pointer's shape while the pointer is over the surface (or a drag started on it), the
        default by default. A client whose parts want different shapes sets the shape as the
        pointer moves (PointerMotion).

        Raises:
            ValueError: If shape is not a PointerShape.
        """
        _fsapp_surface.set_pointer_shape(self._live(), PointerShape(shape))

    def request_clipboard_text(self) -> None:
        """Asks for the clipboard's text, which comes as ClipboardText in a later UI frame (after
        the text set with SurfaceAPI.set_clipboard_text before it)."""
        _fsapp_surface.request_clipboard_text(self._live())

    def request_focus(self) -> None:
        """Asks for keyboard focus for the surface's tree; the surface that gets the keys hears it
        from FocusIn. Ignored if the tree's top-level is not focusable or not visible."""
        _fsapp_surface.request_focus(self._live())

    def set_key_target(self, surface: "Surface | None") -> None:
        """Names the surface in this top-level's tree that gets the keys while the tree has
        keyboard focus, or with None this top-level itself, as by default.

        Raises:
            TypeError: If surface is not a Surface of this version.
        """
        target = None if surface is None else _surface_capsule(surface)
        _fsapp_surface.set_key_target(self._live(), target)

    def create_child(self, size: _Size, handler: SurfaceEventHandler | None = None) -> "Surface":
        """A new child of this surface, of the size and with its scale support, hidden. A child is
        stacked with its parent, in front of it."""
        self._live()
        return Surface._create(size, handler, Role.CHILD, self, self._scale_support, True)

    def create_popup(self, size: _Size, handler: SurfaceEventHandler | None = None) -> "Surface":
        """A new popup of this surface, of the size and with its scale support, hidden. A visible
        popup is open: it is its tree's key target, and gets OutsideClick for a press outside every
        open popup."""
        self._live()
        return Surface._create(size, handler, Role.POPUP, self, self._scale_support, True)

    def create_adornment(
        self,
        size: _Size,
        rectangle: _Rectangle,
        *,
        behind: bool = False,
        translucent: bool = False,
    ) -> "Adornment":
        """A new adornment attached to the surface: content of the size (width and height in
        pixels, each at least 1), drawn stretched to the rectangle ((x, y, width, height) in the
        surface's buffer pixels relative to its top left corner; it may lie outside the surface),
        just in front of the surface or with behind just behind it (in front of its shadow and of
        what is behind it). Opaque, or with translucent blended with its content's alpha. It shows
        once it is committed, and is destroyed with the surface.

        Raises:
            ValueError: If the size is not at least 1 by 1.
        """
        capsule = self._live()
        width, height = size
        if width < 1 or height < 1:
            raise ValueError(f"not the size of an adornment: {size!r}")
        adornment = Adornment._create(self, capsule, (width, height), bool(behind))
        _fsapp_surface.set_adornment_translucent(adornment._live(), bool(translucent))
        adornment.set_rectangle(*rectangle)
        self._adornments.append(adornment)
        return adornment

    def commit(self, damage: Sequence[_Rectangle] | None = None) -> None:
        """Commits what was drawn inside the damaged rectangles ((x, y, width, height)), or in the
        whole surface with None: it shows with the UI frame."""
        _fsapp_surface.commit(self._live(), None if damage is None else list(damage))

    def canvas(self) -> "Canvas":
        """A new canvas for drawing in the surface's buffer, with origin 0, 0 and the whole buffer
        as its clip (take a new one after a resize).

        Raises:
            RuntimeError: If the surface has no buffer.
        """
        self._live()
        if not self._buffer:
            # REVIEW: RuntimeError for the canvas of a surface without a buffer.
            raise RuntimeError("the surface has no buffer")
        return Canvas._create(self)

    def destroy(self) -> None:
        """Destroys the surface and the adornments attached to it: it disappears with the UI
        frame."""
        capsule = self._live()
        for adornment in self._adornments:
            adornment._destroy()
        self._adornments.clear()
        _fsapp_surface.destroy(capsule)
        self._capsule = None

    def _destroy_adornment(self, adornment: "Adornment") -> None:
        self._adornments.remove(adornment)
        adornment._destroy()


class Adornment:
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

    _surface: Surface
    _capsule: object | None
    # The buffer its canvas draws in (an _fsapp_surface buffer).
    _buffer: _SurfaceCapsule | None
    _size: _Size
    _rectangle: _Rectangle

    def __init__(self) -> None:
        raise TypeError("adornments are created by Surface.create_adornment")

    @classmethod
    def _create(
        cls, surface: Surface, surface_capsule: _SurfaceCapsule, size: _Size, behind: bool
    ) -> "Adornment":
        adornment = cls.__new__(cls)
        adornment._surface = surface
        adornment._capsule = _fsapp_surface.create_adornment(surface_capsule, behind)
        adornment._buffer = _SurfaceCapsule(_fsapp_surface.create_buffer(size))
        adornment._size = size
        adornment._rectangle = (0, 0, 0, 0)
        return adornment

    def _live(self) -> object:
        if self._capsule is None:
            raise RuntimeError("the adornment is destroyed")
        return self._capsule

    def _canvas_target(self) -> _SurfaceCapsule:
        self._live()
        assert self._buffer is not None
        return self._buffer

    @property
    def size(self) -> _Size:
        """The width and height of its content in pixels."""
        self._live()
        return self._size

    @property
    def rectangle(self) -> _Rectangle:
        """Where it is drawn: (x, y, width, height) in its surface's buffer pixels, relative to
        the surface's top left corner."""
        self._live()
        return self._rectangle

    def set_rectangle(self, x: int, y: int, width: int, height: int) -> None:
        """Moves it to the rectangle, relative to its surface as rectangle is, which its content
        is stretched to."""
        rectangle = (int(x), int(y), int(width), int(height))
        _fsapp_surface.set_adornment_rectangle(self._live(), rectangle)
        self._rectangle = rectangle

    def canvas(self) -> "Canvas":
        """A new canvas for drawing in its buffer (its size), with origin 0, 0 and the whole
        buffer as its clip."""
        self._live()
        return Canvas._create(self)

    def commit(self) -> None:
        """Commits its whole buffer: fsapp takes a copy, so drawing can go on at once."""
        _fsapp_surface.commit_adornment(self._live(), self._canvas_target())

    def destroy(self) -> None:
        """Destroys it: it disappears with the UI frame."""
        self._live()
        self._surface._destroy_adornment(self)

    def _destroy(self) -> None:
        _fsapp_surface.destroy_adornment(self._live())
        self._capsule = None
        self._buffer = None


_T = TypeVar("_T")


def _checked(value: object, cls: type[_T], what: str) -> _T:
    if not isinstance(value, cls):
        raise TypeError(f"not {what} of version 1: {value!r}")
    return value


def _surface_capsule(surface: Surface) -> _SurfaceCapsule:
    return _checked(surface, Surface, "a surface")._live()


class Font:
    """A font at a size in pixels, from SurfaceAPI.load_font."""

    _capsule: object

    def __init__(self) -> None:
        raise TypeError("fonts are loaded by SurfaceAPI.load_font")

    @classmethod
    def _create(cls, capsule: object) -> "Font":
        font = cls.__new__(cls)
        font._capsule = capsule
        return font

    def measure(self, text: str) -> _Size:
        """The width of the text on one line and the font's line height, in pixels."""
        return _fsapp_font.measure_text(self._capsule, text)

    def measure_wrapped(self, text: str, wrap_width: int, line_height: int = 0) -> _Size:
        """The width and height of the text wrapped at wrap_width pixels, its lines line_height
        pixels high (with 0, the font's own height and line spacing; see Canvas.draw_text_wrapped).
        """
        return _fsapp_font.measure_text_wrapped(self._capsule, text, wrap_width, line_height)

    def vertical_metrics(self) -> tuple[int, int]:
        """The capitals' height as drawn (H's, fitted to the pixel grid) and the distance from the
        top of drawn text (Canvas.draw_text's y) to the baseline, in pixels: for placing text by
        its baseline, such as centring its capitals."""
        return _fsapp_font.vertical_metrics(self._capsule)


class Image:
    """An image, from SurfaceAPI.load_image, load_image_data, create_image or load_svg."""

    _capsule: object

    def __init__(self) -> None:
        raise TypeError("images are loaded by SurfaceAPI.load_image")

    @classmethod
    def _create(cls, capsule: object) -> "Image":
        image = cls.__new__(cls)
        image._capsule = capsule
        return image

    @property
    def size(self) -> _Size:
        """The image's width and height in pixels."""
        return _fsapp_image.get_size(self._capsule)

    def pixels(self) -> memoryview:
        """A read-only copy of the image's pixels: premultiplied BGRA (bytes B, G, R, A), rows of
        width * 4 bytes from the top."""
        return memoryview(_fsapp_image.get_pixels(self._capsule))

    def tinted(self, colour: _Colour) -> "Image":
        """A new image of the same shape in the colour: every pixel that is not transparent gets
        the colour, its alpha multiplied by the colour's alpha. The image is unchanged."""
        return Image._create(_fsapp_image.create_tinted(self._capsule, colour))

    def faded(self, opacity: float) -> "Image":
        """A new image with each pixel's alpha multiplied by the opacity (from 0 to 1; clamped to
        that range), as a disabled widget's icon is drawn. The image is unchanged."""
        return Image._create(_fsapp_image.create_faded(self._capsule, float(opacity)))


def _font_capsule(font: Font) -> object:
    return _checked(font, Font, "a font")._capsule


def _image_capsule(image: Image) -> object:
    return _checked(image, Image, "an image")._capsule


def _intersect(a: _Rectangle, b: _Rectangle) -> _Rectangle:
    left = max(a[0], b[0])
    top = max(a[1], b[1])
    right = min(a[0] + a[2], b[0] + b[2])
    bottom = min(a[1] + a[3], b[1] + b[3])
    return left, top, max(0, right - left), max(0, bottom - top)


class Canvas:
    """Draws in a surface's buffer, from Surface.canvas, or an adornment's, from Adornment.canvas:
    shapes, text and images, in the buffer's pixels relative to the canvas's origin, within its
    clip, or directly in the buffer's bytes (buffer). Colours are straight RGBA tuples. Only paths
    (fill_path, stroke_path) are antialiased, at float positions and line widths; the other shapes
    are drawn on whole pixels. What is drawn shows once the surface or adornment is committed.

    The clip is a stack: push_clip intersects a rectangle with the current clip, pop_clip restores
    the one before. A draw on the canvas of a destroyed surface or adornment raises RuntimeError.
    """

    # The surface or adornment whose buffer it draws in.
    _owner: Surface | Adornment
    _origin: tuple[int, int]
    # The clip stack in buffer pixels, the whole buffer at the bottom.
    _clips: list[_Rectangle]

    def __init__(self) -> None:
        raise TypeError("canvases are created by Surface.canvas and Adornment.canvas")

    @classmethod
    def _create(cls, owner: Surface | Adornment) -> "Canvas":
        canvas = cls.__new__(cls)
        canvas._owner = owner
        canvas._origin = (0, 0)
        width, height = owner.size
        canvas._clips = [(0, 0, width, height)]
        return canvas

    @property
    def origin(self) -> tuple[int, int]:
        """The buffer position that the canvas's 0, 0 is at, added to every position."""
        return self._origin

    @origin.setter
    def origin(self, origin: tuple[int, int]) -> None:
        self._origin = origin

    # REVIEW: the clip property makes the clip stack observable.
    @property
    def clip(self) -> _Rectangle:
        """The current clip (x, y, width, height) in canvas coordinates."""
        x, y, width, height = self._clips[-1]
        return x - self._origin[0], y - self._origin[1], width, height

    def push_clip(self, x: int, y: int, width: int, height: int) -> None:
        """Makes the rectangle's intersection with the current clip the clip, until pop_clip."""
        rectangle = (x + self._origin[0], y + self._origin[1], width, height)
        self._clips.append(_intersect(self._clips[-1], rectangle))

    def pop_clip(self) -> None:
        """Restores the clip from before the last push_clip.

        Raises:
            RuntimeError: Without a push_clip to undo.
        """
        if len(self._clips) == 1:
            # REVIEW: RuntimeError for an unbalanced pop_clip.
            raise RuntimeError("pop_clip without push_clip")
        self._clips.pop()

    def _target(self) -> _SurfaceCapsule:
        return self._owner._canvas_target()

    def _point(self, x: int, y: int) -> tuple[int, int]:
        return x + self._origin[0], y + self._origin[1]

    def fill_rectangle(self, x: int, y: int, width: int, height: int, colour: _Colour) -> None:
        _fsapp_surface.draw_filled_rectangle(
            self._target(), self._point(x, y), (width, height), colour, self._clips[-1]
        )

    def draw_rectangle(
        self, x: int, y: int, width: int, height: int, colour: _Colour, line_width: int = 1
    ) -> None:
        """Draws the rectangle's outline, line_width pixels wide, inside the rectangle."""
        _fsapp_surface.draw_rectangle(
            self._target(), self._point(x, y), (width, height), colour, line_width, self._clips[-1]
        )

    def draw_line(
        self, x1: int, y1: int, x2: int, y2: int, colour: _Colour, line_width: int = 1
    ) -> None:
        _fsapp_surface.draw_line(
            self._target(),
            self._point(x1, y1),
            self._point(x2, y2),
            colour,
            line_width,
            self._clips[-1],
        )

    def draw_circle(
        self, cx: int, cy: int, radius: int, colour: _Colour, line_width: int = 1
    ) -> None:
        """Draws a circle's outline, line_width pixels wide."""
        _fsapp_surface.draw_circle(
            self._target(), self._point(cx, cy), radius, colour, line_width, self._clips[-1]
        )

    def fill_circle(self, cx: int, cy: int, radius: int, colour: _Colour) -> None:
        _fsapp_surface.draw_filled_circle(
            self._target(), self._point(cx, cy), radius, colour, self._clips[-1]
        )

    def fill_path(self, path: Path, colour: _Colour) -> None:
        """Fills the path (nonzero rule), antialiased."""
        _fsapp_surface.draw_path(
            self._target(), self._origin, path._commands, colour, 0.0, LineCap.BUTT, self._clips[-1]
        )

    def stroke_path(
        self, path: Path, colour: _Colour, line_width: float = 1.0, cap: LineCap = LineCap.BUTT
    ) -> None:
        """Strokes the path, antialiased, line_width pixels wide centred on it, with mitered
        corners and the cap at the ends of open subpaths."""
        if line_width <= 0:
            return
        _fsapp_surface.draw_path(
            self._target(),
            self._origin,
            path._commands,
            colour,
            float(line_width),
            cap,
            self._clips[-1],
        )

    def draw_text(self, font: Font, text: str, x: int, y: int, colour: _Colour) -> None:
        """Draws the text on one line with its top left at x, y."""
        capsule = _font_capsule(font)
        _fsapp_font.draw_text(
            capsule, self._target(), text, self._point(x, y), colour, self._clips[-1]
        )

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
        as CSS's line-height centres it; with 0, they are the font's own line spacing apart."""
        capsule = _font_capsule(font)
        _fsapp_font.draw_text_wrapped(
            capsule,
            self._target(),
            text,
            self._point(x, y),
            wrap_width,
            colour,
            self._clips[-1],
            line_height,
        )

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
        scaled with the filter when the sizes differ."""
        capsule = _image_capsule(image)
        target = self._target()
        if source is None:
            source = (0, 0, *image.size)
        destination = (
            *self._point(x, y),
            source[2] if width is None else width,
            source[3] if height is None else height,
        )
        _fsapp_image.draw_part(capsule, target, source, destination, filter, self._clips[-1])

    def buffer(self) -> memoryview:
        """The surface's or adornment's buffer, writable: premultiplied BGRA (bytes B, G, R, A),
        rows of width * 4 bytes from the top, in buffer pixels (the origin and the clip do not
        apply).

        It is valid until the end of the UI frame: then it is released, and using it, or making a
        new view from its obj, raises ValueError. A slice or cast of it shares its memory and is
        not released with it: its memory stays valid (the buffer is kept alive), but writing
        through it after the UI frame is an error, and what the surface shows of it is undefined.
        """
        return _fsapp_surface.get_buffer(self._target())


class Timer:
    """A function that runs once on the UI thread after a delay, from SurfaceAPI.call_later."""

    _timer: _ServiceTimer

    def __init__(self) -> None:
        raise TypeError("timers are created by SurfaceAPI.call_later")

    @classmethod
    def _create(cls, timer: _ServiceTimer) -> "Timer":
        handle = cls.__new__(cls)
        handle._timer = timer
        return handle


_api_numbers = itertools.count()


class SurfaceAPI:
    """A client's entry to version 1 of the surface API, from fsapp.surfaceapi.surface_api(1): it
    creates surfaces, loads fonts and images, and gives timers, UI frames, the display scale and the
    clipboard.
    Its methods are called on the UI thread, except request_ui_frame."""

    def __init__(self) -> None:
        self._number = next(_api_numbers)
        # Its UI frame callback goes with it.
        weakref.finalize(self, _uiframe.set_callback, self._number, None)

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
        if role not in (Role.TOP_LEVEL, Role.OVERLAY):
            raise ValueError(f"a surface is created as a top-level or an overlay, not {role!r}")
        band = Band(band)
        # REVIEW: buffer=False is for a top-level whose content is another surface (the emulator
        # window's); whether plugins need it.
        surface = Surface._create(size, handler, role, None, scale_support, buffer)
        if band != Band.NORMAL:
            _fsapp_surface.set_band(surface._live(), band)
        return surface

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
        return Font._create(
            _load(
                path,
                "the font",
                lambda: _fsapp_font.load(
                    path, size_px, weight, optical_size, letter_spacing, hinting
                ),
            )
        )

    def load_image(self, path: str) -> Image:
        """The image file at the path (PNG, JPEG and the other formats SDL_image reads).

        Raises:
            FileNotFoundError: If there is no file at the path.
            OSError: If the image cannot be loaded.
        """
        return Image._create(_load(path, "the image", lambda: _fsapp_image.load(path)))

    def load_image_data(self, data: bytes | bytearray | memoryview) -> Image:
        """The image file's data in memory (PNG and the other formats SDL_image reads), decoded.

        Raises:
            OSError: If the data cannot be decoded.
        """
        try:
            return Image._create(_fsapp_image.load_data(data))
        except RuntimeError as e:
            raise OSError(str(e)) from e

    def create_image(self, size: _Size, pixels: bytes | bytearray | memoryview) -> Image:
        """An image of the size (width, height) in pixels from its pixels: premultiplied BGRA
        (bytes B, G, R, A), rows of width * 4 bytes from the top, as Image.pixels gives them. For
        pictures decoded in Python.

        Raises:
            ValueError: If the size is not from 1 to 16384 pixels each way, or pixels is not
                width * height * 4 bytes.
            OSError: If the image cannot be created.
        """
        try:
            return Image._create(_fsapp_image.create(size[0], size[1], pixels))
        except RuntimeError as e:
            raise OSError(str(e)) from e

    def load_svg(self, path: str, size: _Size) -> Image:
        """The SVG file at the path, rendered at the size (width, height) in pixels.

        Raises:
            FileNotFoundError: If there is no file at the path.
            OSError: If the image cannot be loaded.
        """
        return Image._create(
            _load(path, "the SVG image", lambda: _fsapp_image.load_sized_svg(path, *size))
        )

    def set_clipboard_text(self, text: str) -> None:
        """Puts the text on the host's clipboard, as copying it does."""
        _fsapp_surface.set_clipboard_text(text)

    def call_later(self, seconds: float, callback: Callable[[], object]) -> Timer:
        """Calls callback once on the UI thread after the delay, at the start of the first UI frame
        after it (or at the end of the UI frame that set it, for a delay of 0). An exception in it
        is logged."""
        return Timer._create(_TimerService.get().call_after(seconds, callback))

    def cancel(self, timer: Timer) -> None:
        """Cancels the timer, so that its function is not called (if it has not been already).

        Raises:
            TypeError: If timer is not a Timer of this version.
        """
        _checked(timer, Timer, "a timer")._timer.cancel()

    def request_ui_frame(self) -> None:
        """Requests a UI frame at the next host window frame, for animation: the UI thread sleeps
        between UI frames until something wakes it (events, a due timer or this request).
        Callable from any thread."""
        _fsapp.request_ui_frame()

    def on_ui_frame(self, callback: Callable[[], object] | None) -> None:
        """Sets the API object's UI frame callback, or with None removes it. It runs every UI
        frame, after the events are delivered and the due timers have run, the API objects'
        callbacks in the order the API objects were created, until the API object is gone. An
        exception in it is logged."""
        _uiframe.set_callback(self._number, callback)

    @property
    def display_scale(self) -> float:
        """The display scale now: how many pixels the UI draws per design unit. A surface with
        ScaleSupport.ANY gets its surface scale, the display scale, in every Configure."""
        return _fsapp.get_display_scale()


def _load(path: str, what: str, load: Callable[[], object]) -> object:
    """The capsule from load, FileNotFoundError without a file at the path, or OSError when load
    fails."""
    if not os.path.isfile(path):
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), path)
    try:
        return load()
    except RuntimeError as e:
        raise OSError(f"cannot load {what} {path}") from e
