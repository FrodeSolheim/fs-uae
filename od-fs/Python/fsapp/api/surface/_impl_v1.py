"""FS-UAE's implementation of version 1 of the surface API (the interfaces in v1), on fsapp's C
extensions. Private: clients use v1's interfaces, and get the API object from surface_api(1)."""

import errno
import os
from collections.abc import Callable, Sequence
from typing import TypeVar

import _fsapp
import _fsapp_font
import _fsapp_image
import _fsapp_surface

from fsapp.timerservice import Timer as _ServiceTimer
from fsapp.timerservice import TimerService as _TimerService

from . import _uiframe, v1
from ._capsule import SurfaceCapsule as _SurfaceCapsule
from .v1 import (
    _PATH_CIRCLE,
    _PATH_CLOSE,
    _PATH_CUBIC_TO,
    _PATH_LINE_TO,
    _PATH_MOVE_TO,
    _PATH_RECTANGLE,
    Band,
    Edge,
    Filter,
    LineCap,
    Path,
    PointerShape,
    Role,
    ScaleSupport,
    Shadow,
    SurfaceEventHandler,
    _Area,
    _Colour,
    _Rectangle,
    _Size,
)


def _check_values() -> None:
    """v1's enums and path commands have the C extensions' values (v1 imports in plain Python, so
    it has them as literals)."""
    pairs: list[tuple[int, int]] = [
        (Role.TOP_LEVEL, _fsapp_surface.ROLE_TOP_LEVEL),
        (Role.CHILD, _fsapp_surface.ROLE_CHILD),
        (Role.POPUP, _fsapp_surface.ROLE_POPUP),
        (Role.OVERLAY, _fsapp_surface.ROLE_OVERLAY),
        (Band.BACKGROUND, _fsapp_surface.BAND_BACKGROUND),
        (Band.NORMAL, _fsapp_surface.BAND_NORMAL),
        (Band.PANEL, _fsapp_surface.BAND_PANEL),
        (ScaleSupport.ONE, _fsapp_surface.SCALE_ONE),
        (ScaleSupport.ANY, _fsapp_surface.SCALE_ANY),
        (Filter.NEAREST, _fsapp_image.FILTER_NEAREST),
        (Filter.LINEAR, _fsapp_image.FILTER_LINEAR),
        (LineCap.BUTT, _fsapp_surface.CAP_BUTT),
        (LineCap.ROUND, _fsapp_surface.CAP_ROUND),
        (LineCap.SQUARE, _fsapp_surface.CAP_SQUARE),
        (Edge.TOP, _fsapp_surface.SHADOW_TOP),
        (Edge.RIGHT, _fsapp_surface.SHADOW_RIGHT),
        (Edge.BOTTOM, _fsapp_surface.SHADOW_BOTTOM),
        (Edge.LEFT, _fsapp_surface.SHADOW_LEFT),
        (_PATH_MOVE_TO, _fsapp_surface.PATH_MOVE_TO),
        (_PATH_LINE_TO, _fsapp_surface.PATH_LINE_TO),
        (_PATH_CUBIC_TO, _fsapp_surface.PATH_CUBIC_TO),
        (_PATH_CLOSE, _fsapp_surface.PATH_CLOSE),
        (_PATH_RECTANGLE, _fsapp_surface.PATH_RECTANGLE),
        (_PATH_CIRCLE, _fsapp_surface.PATH_CIRCLE),
    ]
    pairs += [
        (shape, getattr(_fsapp_surface, f"POINTER_SHAPE_{shape.name}")) for shape in PointerShape
    ]
    wrong = [f"{value!r} != {native}" for value, native in pairs if int(value) != native]
    if wrong:
        raise RuntimeError(
            "the surface API's values are not the C extensions': " + ", ".join(wrong)
        )


_check_values()


class Surface:
    """v1.Surface, with the surface's capsule (None once it is destroyed)."""

    _capsule: _SurfaceCapsule | None
    _size: _Size
    _scale_support: ScaleSupport
    _visible: bool
    _buffer: bool
    _shadow: Shadow | None
    # The adornments attached to it and not destroyed, destroyed with it.
    _adornments: "list[Adornment]"
    # The client it was created for, whose children and popups are its too, or None.
    _client: "Client | None"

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
        client: "Client | None",
    ) -> "Surface":
        if client is not None:
            client._check_open()
            if handler is not None:
                handler = client._guard("a surface's event handler", handler)
        capsule = _SurfaceCapsule(
            _fsapp_surface.create(size, 0 if buffer else 1, scale_support=scale_support)
        )
        if role != Role.TOP_LEVEL:
            _fsapp_surface.set_role(capsule, role, parent._live() if parent else None)
        if handler is not None:
            _fsapp_surface.set_handler(capsule, handler)
        surface = cls._wrap(capsule, size, scale_support, buffer)
        surface._client = client
        if client is not None:
            client._surfaces[surface] = None
        return surface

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
        surface._client = None
        return surface

    def _live(self) -> _SurfaceCapsule:
        if self._capsule is None:
            raise RuntimeError("the surface is destroyed")
        return self._capsule

    def _canvas_target(self) -> _SurfaceCapsule:
        return self._live()

    @property
    def size(self) -> _Size:
        self._live()
        return self._size

    def resize(self, size: _Size) -> None:
        width, height = size
        _fsapp_surface.resize(self._live(), (width, height))
        self._size = (width, height)

    def set_position(self, x: int, y: int) -> None:
        _fsapp_surface.set_position(self._live(), (x, y))

    @property
    def visible(self) -> bool:
        self._live()
        return self._visible

    def show(self) -> None:
        _fsapp_surface.set_visible(self._live(), True)
        self._visible = True

    def hide(self) -> None:
        _fsapp_surface.set_visible(self._live(), False)
        self._visible = False

    def raise_(self) -> None:
        _fsapp_surface.raise_surface(self._live())

    def lower(self) -> None:
        _fsapp_surface.lower_surface(self._live())

    def raise_or_lower(self) -> None:
        _fsapp_surface.raise_or_lower_surface(self._live())

    def set_translucent(self, translucent: bool) -> None:
        _fsapp_surface.set_translucent(self._live(), translucent)

    def set_opacity(self, opacity: float) -> None:
        _fsapp_surface.set_opacity(self._live(), float(opacity))

    def set_drawn_rectangle(self, rectangle: _Area | None) -> None:
        _fsapp_surface.set_drawn_rectangle(self._live(), rectangle)

    def set_clip_rectangle(self, rectangle: _Area | None) -> None:
        _fsapp_surface.set_clip_rectangle(self._live(), rectangle)

    @property
    def shadow(self) -> Shadow | None:
        self._live()
        return self._shadow

    def set_shadow(self, shadow: Shadow | None) -> None:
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
        _fsapp_surface.set_focusable(self._live(), focusable)

    def set_raise_on_press(self, raise_on_press: bool) -> None:
        _fsapp_surface.set_raise_on_press(self._live(), raise_on_press)

    def set_text_input(self, text_input: bool) -> None:
        _fsapp_surface.set_text_input(self._live(), text_input)

    def set_text_input_area(self, area: _Rectangle | None, cursor: int = 0) -> None:
        if area is None:
            _fsapp_surface.set_text_input_area(self._live(), None)
        else:
            x, y, width, height = area
            _fsapp_surface.set_text_input_area(
                self._live(), (int(x), int(y), int(width), int(height)), int(cursor)
            )

    def set_pointer_shape(self, shape: PointerShape) -> None:
        _fsapp_surface.set_pointer_shape(self._live(), PointerShape(shape))

    def request_clipboard_text(self) -> None:
        _fsapp_surface.request_clipboard_text(self._live())

    def request_focus(self) -> None:
        _fsapp_surface.request_focus(self._live())

    def set_key_target(self, surface: v1.Surface | None) -> None:
        target = None if surface is None else _surface_capsule(surface)
        _fsapp_surface.set_key_target(self._live(), target)

    def create_child(self, size: _Size, handler: SurfaceEventHandler | None = None) -> "Surface":
        self._live()
        return Surface._create(
            size, handler, Role.CHILD, self, self._scale_support, True, self._client
        )

    def create_popup(self, size: _Size, handler: SurfaceEventHandler | None = None) -> "Surface":
        self._live()
        return Surface._create(
            size, handler, Role.POPUP, self, self._scale_support, True, self._client
        )

    def create_adornment(
        self,
        size: _Size,
        rectangle: _Rectangle,
        *,
        behind: bool = False,
        translucent: bool = False,
    ) -> "Adornment":
        capsule = self._live()
        width, height = size
        if width < 1 or height < 1:
            raise ValueError(f"not the size of an adornment: {size!r}")
        adornment = Adornment._create(self, capsule, (width, height), bool(behind))
        _fsapp_surface.set_adornment_translucent(adornment._live(), bool(translucent))
        adornment.set_rectangle(rectangle)
        self._adornments.append(adornment)
        return adornment

    def commit(self, damage: Sequence[_Rectangle] | None = None) -> None:
        _fsapp_surface.commit(self._live(), None if damage is None else list(damage))

    def canvas(self) -> "Canvas":
        self._live()
        if not self._buffer:
            # REVIEW: RuntimeError for the canvas of a surface without a buffer.
            raise RuntimeError("the surface has no buffer")
        return Canvas._create(self)

    def destroy(self) -> None:
        capsule = self._live()
        for adornment in self._adornments:
            adornment._destroy()
        self._adornments.clear()
        _fsapp_surface.destroy(capsule)
        self._capsule = None
        if self._client is not None:
            self._client._surfaces.pop(self, None)

    def _destroy_adornment(self, adornment: "Adornment") -> None:
        self._adornments.remove(adornment)
        adornment._destroy()


class Adornment:
    """v1.Adornment, attached to its surface, with its capsule and buffer (None once it is
    destroyed)."""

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
        self._live()
        return self._size

    @property
    def rectangle(self) -> _Rectangle:
        self._live()
        return self._rectangle

    def set_rectangle(self, rectangle: _Rectangle) -> None:
        x, y, width, height = rectangle
        rectangle = (int(x), int(y), int(width), int(height))
        _fsapp_surface.set_adornment_rectangle(self._live(), rectangle)
        self._rectangle = rectangle

    def canvas(self) -> "Canvas":
        self._live()
        return Canvas._create(self)

    def commit(self) -> None:
        _fsapp_surface.commit_adornment(self._live(), self._canvas_target())

    def destroy(self) -> None:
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


def _surface_capsule(surface: v1.Surface) -> _SurfaceCapsule:
    return _checked(surface, Surface, "a surface")._live()


class Font:
    """v1.Font, with its capsule."""

    _capsule: object

    def __init__(self) -> None:
        raise TypeError("fonts are loaded by SurfaceAPI.load_font")

    @classmethod
    def _create(cls, capsule: object) -> "Font":
        font = cls.__new__(cls)
        font._capsule = capsule
        return font

    def measure(self, text: str) -> _Size:
        return _fsapp_font.measure_text(self._capsule, text)

    def measure_wrapped(self, text: str, wrap_width: int, line_height: int = 0) -> _Size:
        return _fsapp_font.measure_text_wrapped(self._capsule, text, wrap_width, line_height)

    def vertical_metrics(self) -> tuple[int, int]:
        return _fsapp_font.vertical_metrics(self._capsule)


class Image:
    """v1.Image, with its capsule."""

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
        return _fsapp_image.get_size(self._capsule)

    def pixels(self) -> memoryview:
        return memoryview(_fsapp_image.get_pixels(self._capsule))

    def tinted(self, colour: _Colour) -> "Image":
        return Image._create(_fsapp_image.create_tinted(self._capsule, colour))

    def faded(self, opacity: float) -> "Image":
        return Image._create(_fsapp_image.create_faded(self._capsule, float(opacity)))


def _font_capsule(font: v1.Font) -> object:
    return _checked(font, Font, "a font")._capsule


def _image_capsule(image: v1.Image) -> object:
    return _checked(image, Image, "an image")._capsule


def _intersect(a: _Rectangle, b: _Rectangle) -> _Rectangle:
    left = max(a[0], b[0])
    top = max(a[1], b[1])
    right = min(a[0] + a[2], b[0] + b[2])
    bottom = min(a[1] + a[3], b[1] + b[3])
    return left, top, max(0, right - left), max(0, bottom - top)


class Canvas:
    """v1.Canvas, on a surface's or an adornment's buffer, with its origin and clip stack."""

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
        return self._origin

    @origin.setter
    def origin(self, origin: tuple[int, int]) -> None:
        self._origin = origin

    # REVIEW: the clip property makes the clip stack observable.
    @property
    def clip(self) -> _Rectangle:
        x, y, width, height = self._clips[-1]
        return x - self._origin[0], y - self._origin[1], width, height

    def push_clip(self, x: int, y: int, width: int, height: int) -> None:
        rectangle = (x + self._origin[0], y + self._origin[1], width, height)
        self._clips.append(_intersect(self._clips[-1], rectangle))

    def pop_clip(self) -> None:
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
        _fsapp_surface.draw_circle(
            self._target(), self._point(cx, cy), radius, colour, line_width, self._clips[-1]
        )

    def fill_circle(self, cx: int, cy: int, radius: int, colour: _Colour) -> None:
        _fsapp_surface.draw_filled_circle(
            self._target(), self._point(cx, cy), radius, colour, self._clips[-1]
        )

    def fill_path(self, path: Path, colour: _Colour) -> None:
        _fsapp_surface.draw_path(
            self._target(), self._origin, path._commands, colour, 0.0, LineCap.BUTT, self._clips[-1]
        )

    def stroke_path(
        self, path: Path, colour: _Colour, line_width: float = 1.0, cap: LineCap = LineCap.BUTT
    ) -> None:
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

    def draw_text(self, font: v1.Font, text: str, x: int, y: int, colour: _Colour) -> None:
        capsule = _font_capsule(font)
        _fsapp_font.draw_text(
            capsule, self._target(), text, self._point(x, y), colour, self._clips[-1]
        )

    def draw_text_wrapped(
        self,
        font: v1.Font,
        text: str,
        x: int,
        y: int,
        wrap_width: int,
        colour: _Colour,
        line_height: int = 0,
    ) -> None:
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
        image: v1.Image,
        x: int,
        y: int,
        *,
        width: int | None = None,
        height: int | None = None,
        source: _Rectangle | None = None,
        filter: Filter = Filter.LINEAR,
    ) -> None:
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
        return _fsapp_surface.get_buffer(self._target())


class Timer:
    """v1.Timer, on fsapp's timer service."""

    _timer: _ServiceTimer
    _client: "Client | None"

    def __init__(self) -> None:
        raise TypeError("timers are created by SurfaceAPI.call_later")

    @classmethod
    def _create(cls, timer: _ServiceTimer, client: "Client | None" = None) -> "Timer":
        handle = cls.__new__(cls)
        handle._timer = timer
        handle._client = client
        return handle

    def cancel(self) -> None:
        self._timer.cancel()
        if self._client is not None:
            self._client._timers.pop(self, None)


class Client:
    """A client whose surfaces, timers and UI frame callbacks are kept together, such as a plugin's
    UI half (FS-UAE's own UI is none), with its API object, SurfaceAPI(client). An exception in one
    of its callbacks (its surfaces' event handlers, its timers and its UI frame callbacks),
    SystemExit too, is reported to on_error with what failed, within the except, and the client
    goes on. Closing it cancels its timers and UI frame callbacks and destroys its surfaces; its API
    object then refuses to make more (RuntimeError), and a callback of it still on its way is not
    called.
    """

    def __init__(self, name: str, on_error: Callable[[str], object]) -> None:
        self.name = name
        self.closed = False
        self._on_error = on_error
        # Dicts for the order: surfaces are destroyed last first, children before their parents.
        self._surfaces: dict[Surface, None] = {}
        self._timers: dict[Timer, None] = {}
        self._registrations: set[_uiframe.Registration] = set()

    def _check_open(self) -> None:
        if self.closed:
            raise RuntimeError(f"the surface API's client {self.name} is closed")

    def _guard(self, what: str, callback: Callable[..., object]) -> Callable[..., None]:
        def guarded(*args: object) -> None:
            if self.closed:
                return
            # BaseException: SystemExit would end the UI thread, and with it FS-UAE.
            try:
                callback(*args)
            except BaseException:
                self._on_error(what)

        return guarded

    def close(self) -> None:
        self.closed = True
        for registration in list(self._registrations):
            registration.cancel()
        for timer in list(self._timers):
            timer.cancel()
        for surface in reversed(list(self._surfaces)):
            if surface._capsule is not None:
                surface.destroy()
        self._surfaces.clear()


class SurfaceAPI:
    """v1.SurfaceAPI, for a client, or with None (FS-UAE's own UI's, from surface_api(1)) for
    none: then its UI frame callbacks stay until they are cancelled."""

    def __init__(self, client: Client | None = None) -> None:
        self._client = client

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
        if role not in (Role.TOP_LEVEL, Role.OVERLAY):
            raise ValueError(f"a surface is created as a top-level or an overlay, not {role!r}")
        band = Band(band)
        # REVIEW: buffer=False is for a top-level whose content is another surface (the emulator
        # window's); whether plugins need it.
        surface = Surface._create(size, handler, role, None, scale_support, buffer, self._client)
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
        return Image._create(_load(path, "the image", lambda: _fsapp_image.load(path)))

    def load_image_data(self, data: bytes | bytearray | memoryview) -> Image:
        try:
            return Image._create(_fsapp_image.load_data(data))
        except RuntimeError as e:
            raise OSError(str(e)) from e

    def create_image(self, size: _Size, pixels: bytes | bytearray | memoryview) -> Image:
        try:
            return Image._create(_fsapp_image.create(size[0], size[1], pixels))
        except RuntimeError as e:
            raise OSError(str(e)) from e

    def load_svg(self, path: str, size: _Size) -> Image:
        return Image._create(
            _load(path, "the SVG image", lambda: _fsapp_image.load_sized_svg(path, *size))
        )

    def set_clipboard_text(self, text: str) -> None:
        _fsapp_surface.set_clipboard_text(text)

    def call_later(self, seconds: float, callback: Callable[[], object]) -> Timer:
        client = self._client
        if client is None:
            return Timer._create(_TimerService.get().call_after(seconds, callback))
        client._check_open()
        guarded = client._guard("a timer", callback)

        def fire() -> None:
            client._timers.pop(timer, None)
            guarded()

        timer = Timer._create(_TimerService.get().call_after(seconds, fire), client)
        client._timers[timer] = None
        return timer

    def request_ui_frame(self) -> None:
        _fsapp.request_ui_frame()

    def on_ui_frame(self, callback: Callable[[], object]) -> v1.Registration:
        client = self._client
        if client is None:
            return _uiframe.add(callback)
        client._check_open()
        return _uiframe.add(client._guard("a UI frame callback", callback), client._registrations)

    @property
    def display_scale(self) -> float:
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
