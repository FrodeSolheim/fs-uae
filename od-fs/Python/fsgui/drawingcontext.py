from fsapp.api.surface import v1
from fsapp.api.surface.v1 import Canvas, LineCap

from .font import Font
from .fontmanager import FontManager
from .image import Image, nine_patch_parts
from .internal.surface import Surface
from .path import Path
from .scale import (
    fitting_pixels,
    get_scale,
    line_to_pixels,
    rect_to_pixels,
    to_pixels,
    units_from_pixel_size,
    wrapped_line_height,
)
from .types import Colour, PixelPosition, PixelRect, PixelSize, Position, Size, TColour

__all__ = ["DrawingContext", "GradientStops", "gradient_colour", "pop_clip"]

# A linear gradient's colour stops: (offset from 0 to 1, colour), in order of offset.
GradientStops = tuple[tuple[float, TColour], ...]

# The clips that new drawing contexts start with (push_clip), in surface pixels, innermost last.
_clips: list[PixelRect] = []


def gradient_colour(stops: GradientStops, offset: float) -> TColour:
    """The gradient's colour at offset (0 to 1): the stops' colours interpolated linearly, as CSS's
    linear-gradient, with the first and last stop's colour before and after them."""
    if offset <= stops[0][0]:
        return stops[0][1]
    for (start, a), (end, b) in zip(stops, stops[1:], strict=False):
        if offset <= end:
            t = (offset - start) / (end - start) if end > start else 1
            return (
                round(a[0] + (b[0] - a[0]) * t),
                round(a[1] + (b[1] - a[1]) * t),
                round(a[2] + (b[2] - a[2]) * t),
                round(a[3] + (b[3] - a[3]) * t),
            )
    return stops[-1][1]


def pop_clip() -> None:
    """Ends the clip of the last push_clip."""
    _clips.pop()


class _Paint:
    """The colours and the font, shared by a drawing context and its pixel view."""

    def __init__(self, font: Font) -> None:
        self.pen_colour: TColour = Colour.BLACK
        self.fill_colour: TColour = Colour.BLACK
        self.text_colour: TColour = Colour.BLACK
        self.font = font


class DrawingContext:
    """Draws in a window's surface, through a canvas whose origin is the widget's position in the
    surface's pixels. Every call takes design units, relative to origin (the widget's position in
    its window, in design units); each rectangle becomes pixels by rounding its edges relative to
    the window's origin (fsgui/scale.py), so that what a widget draws matches its rounded
    rectangle. Lines (outlines, line widths, 9-patch images' edges) follow the line rule
    (line_to_pixels). Paths (fill_path, stroke_path, and the lines and circles drawn with them)
    are the exception: antialiased, at float positions and line widths, with nothing rounded.

    To draw with pixel values, use the pixel view (pixel_view): the same calls in pixels, relative
    to the widget's rectangle in the surface's pixels; rect_to_view_pixels and
    design_line_to_pixels give the pixels of design values for it."""

    def __init__(self, surface: Surface, origin: Position, font: Font, size: Size = (0, 0)) -> None:
        self._setup(surface.canvas(), origin, size, get_scale(), get_scale(), _Paint(font))
        x, y, _, _ = self._rect_to_surface_pixels((0, 0), size)
        self._canvas.origin = (x, y)
        if _clips:
            clip_x, clip_y, clip_width, clip_height = _clips[-1]
            self._canvas.push_clip(clip_x - x, clip_y - y, clip_width, clip_height)

    def push_clip(self) -> None:
        """Clips what the drawing contexts made from now on draw to this one's rectangle (within the
        clip already pushed), until pop_clip: for a widget whose children reach outside it."""
        x, y, width, height = self._rect_to_surface_pixels((0, 0), self.size)
        if _clips:
            outer_x, outer_y, outer_width, outer_height = _clips[-1]
            left, top = max(x, outer_x), max(y, outer_y)
            right = min(x + width, outer_x + outer_width)
            bottom = min(y + height, outer_y + outer_height)
            x, y, width, height = left, top, max(right - left, 0), max(bottom - top, 0)
        _clips.append((x, y, width, height))

    def _setup(
        self,
        canvas: Canvas,
        origin: Position,
        size: Size,
        scale: float,
        pixels_per_unit: float,
        paint: _Paint,
    ) -> None:
        # Shared with the pixel view.
        self._canvas = canvas
        # The widget's rectangle in the surface, in this context's units.
        self.origin = origin
        self.size = size
        # fsgui's scale, also in the pixel view.
        self.scale = scale
        # The scale of this context's units: fsgui's scale, or 1 in the pixel view.
        self._pixels_per_unit = pixels_per_unit
        self._paint = paint
        # In this context's units.
        self.line_width: float = 1

        # FIXME: Setup clipping based on widget rect!

    @property
    def pen_colour(self) -> TColour:
        return self._paint.pen_colour

    @pen_colour.setter
    def pen_colour(self, colour: TColour) -> None:
        self._paint.pen_colour = colour

    @property
    def fill_colour(self) -> TColour:
        return self._paint.fill_colour

    @fill_colour.setter
    def fill_colour(self, colour: TColour) -> None:
        self._paint.fill_colour = colour

    @property
    def text_colour(self) -> TColour:
        return self._paint.text_colour

    @text_colour.setter
    def text_colour(self, colour: TColour) -> None:
        self._paint.text_colour = colour

    @property
    def _font(self) -> Font:
        return self._paint.font

    @property
    def pixel_view(self) -> "DrawingContext":
        """A view of this drawing context in pixels: the same calls, taking pixels relative to the
        widget's rectangle in the surface's pixels, with the same colours and font."""
        x, y, w, h = self._rect_to_surface_pixels((0, 0), self.size)
        view = DrawingContext.__new__(DrawingContext)
        view._setup(self._canvas, (x, y), (w, h), self.scale, 1.0, self._paint)
        return view

    def rect_to_view_pixels(self, position: Position, size: Size) -> PixelRect:
        """A rectangle in this context's units in the pixel view's pixels: its edges rounded,
        relative to the widget's rectangle in the surface's pixels."""
        x, y, w, h = self._rect_to_surface_pixels(position, size)
        widget_x, widget_y = self._point_to_surface_pixels((0, 0))
        return x - widget_x, y - widget_y, w, h

    def surface_pixel_rect(self) -> PixelRect:
        """The context's rectangle in the pixels of its window's surface, relative to the surface
        (for Window.set_text_input_area)."""
        return self._rect_to_surface_pixels((0, 0), self.size)

    def design_line_to_pixels(self, width: float = 1) -> int:
        """A line of width design units in pixels (the line rule), also in the pixel view."""
        return line_to_pixels(width, self.scale)

    def _line_to_pixels(self, width: float) -> int:
        """A line of width in this context's units in pixels."""
        return line_to_pixels(width, self._pixels_per_unit)

    def _point_to_surface_pixels(self, point: Position) -> PixelPosition:
        return (
            to_pixels(self.origin[0] + point[0], self._pixels_per_unit),
            to_pixels(self.origin[1] + point[1], self._pixels_per_unit),
        )

    def _rect_to_surface_pixels(self, position: Position, size: Size) -> PixelRect:
        return rect_to_pixels(
            (self.origin[0] + position[0], self.origin[1] + position[1]),
            size,
            self._pixels_per_unit,
        )

    def _point_to_canvas(self, point: PixelPosition) -> PixelPosition:
        """A point in the surface's pixels in the canvas's coordinates."""
        return point[0] - self._canvas.origin[0], point[1] - self._canvas.origin[1]

    def _point_to_canvas_pixels(self, point: Position) -> PixelPosition:
        return self._point_to_canvas(self._point_to_surface_pixels(point))

    def _fill_surface_pixels(self, x: int, y: int, w: int, h: int, colour: TColour) -> None:
        self._canvas.fill_rectangle(*self._point_to_canvas((x, y)), w, h, colour)

    def draw_filled_rectangle(self, position: Position, size: Size) -> None:
        x, y, w, h = self._rect_to_surface_pixels(position, size)
        self._fill_surface_pixels(x, y, w, h, self.fill_colour)

    def draw_blended_rectangle(self, position: Position, size: Size) -> None:
        """A rectangle filled with the fill colour blended over what is drawn there by its alpha
        (draw_filled_rectangle replaces it), with the same rounded edges."""
        x, y, w, h = self._rect_to_surface_pixels(position, size)
        x, y = self._point_to_canvas((x, y))
        self._canvas.fill_path(v1.Path().rectangle(x, y, w, h), self.fill_colour)

    def draw_vertical_gradient(self, position: Position, size: Size, stops: GradientStops) -> None:
        """Fills the rectangle (rounded edges, as draw_filled_rectangle, replacing what is drawn
        there) with a vertical linear gradient from its top (offset 0) to its bottom (1): each row
        of pixels in the colour at its centre."""
        x, y, w, h = self._rect_to_surface_pixels(position, size)
        for row in range(h):
            colour = gradient_colour(stops, (row + 0.5) / h)
            self._fill_surface_pixels(x, y + row, w, 1, colour)

    def draw_filled_rectangle_with_outline(
        self, position: Position, size: Size, width: float = 1
    ) -> None:
        """A rectangle filled with the fill colour inside an outline of width (a line) in the pen
        colour."""
        x, y, w, h = self._rect_to_surface_pixels(position, size)
        thickness = self._line_to_pixels(width)
        self._fill_surface_pixels(
            x + thickness, y + thickness, w - 2 * thickness, h - 2 * thickness, self.fill_colour
        )
        self.draw_outline(position, size, width=width)

    def draw_outline(
        self,
        position: Position,
        size: Size,
        *,
        width: float = 1,
        top: bool = True,
        right: bool = True,
        bottom: bool = True,
        left: bool = True,
    ) -> None:
        """The sides asked for of an outline of width (a line) in the pen colour, inside the
        rectangle's rounded edges, the same thickness on every side. The top and bottom sides span
        the whole width; the left and right sides span the height between them."""
        x, y, w, h = self._rect_to_surface_pixels(position, size)
        thickness = self._line_to_pixels(width)
        side_top = y + thickness if top else y
        side_bottom = y + h - thickness if bottom else y + h
        colour = self.pen_colour
        if top:
            self._fill_surface_pixels(x, y, w, thickness, colour)
        if left:
            self._fill_surface_pixels(x, side_top, thickness, side_bottom - side_top, colour)
        if right:
            self._fill_surface_pixels(
                x + w - thickness, side_top, thickness, side_bottom - side_top, colour
            )
        if bottom:
            self._fill_surface_pixels(x, side_bottom, w, thickness, colour)

    def draw_image(self, image: Image, position: Position) -> None:
        """Draws an image at its own size in pixels."""
        self._canvas.draw_image(image._image, *self._point_to_canvas_pixels(position))

    # REVIEW: Stretched (linear) at a scale other than 1, so a little blurred; the icons that use it
    # (the title bars' buttons, the choice arrow) have no SVG.
    def draw_image_scaled(self, image: Image, position: Position) -> None:
        """Draws an image made for a scale of 1 (a PNG resource) at the scale: its size in pixels is
        its size in design units."""
        x, y, w, h = self._rect_to_surface_pixels(position, (image.width, image.height))
        x, y = self._point_to_canvas((x, y))
        self._canvas.draw_image(image._image, x, y, width=w, height=h)

    def draw_image_sharp(self, image: Image, position: Position, size: Size) -> None:
        """Draws an image stretched to size with nearest sampling, so that its pixels stay sharp
        blocks (a picture zoomed in)."""
        x, y, w, h = self._rect_to_surface_pixels(position, size)
        x, y = self._point_to_canvas((x, y))
        self._canvas.draw_image(image._image, x, y, width=w, height=h, filter=v1.Filter.NEAREST)

    # REVIEW: The 9-patch edge factor is the line width of 1 unit, so edges match the outlines (1 px
    # at 125 to 175 %); an @2x image is used for even factors only, at half the factor.
    def draw_image_stretched(
        self,
        image: Image,
        position: Position,
        size: Size,
        *,
        square: tuple[bool, bool] = (False, False),
    ) -> None:
        """Draws an image stretched to size. A 9-patch image's corners and edges are drawn at a
        whole factor, the line width of 1 unit, from its @2x image where it has one; only its
        centre is stretched. Its corners on the sides square names are square (nine_patch_parts)."""
        x, y, w, h = self._rect_to_surface_pixels(position, size)
        x, y = self._point_to_canvas((x, y))
        factor = self.design_line_to_pixels(1)
        if image.image_2x is not None and factor % 2 == 0:
            image = image.image_2x
            factor //= 2
        if image.nine_patch is None:
            self._canvas.draw_image(image._image, x, y, width=w, height=h)
            return
        parts = nine_patch_parts(
            (image.width, image.height), image.nine_patch, (x, y, w, h), factor, square=square
        )
        for source, part, filter in parts:
            self._canvas.draw_image(
                image._image,
                part[0],
                part[1],
                width=part[2],
                height=part[3],
                source=source,
                filter=filter,
            )

    def draw_line(
        self,
        point_a: Position,
        point_b: Position,
        color: TColour | None = None,
        *,
        cap: LineCap = LineCap.BUTT,
    ) -> None:
        """A line from point_a to point_b, line_width wide, in the pen colour (or color),
        antialiased (a path)."""
        path = Path().move_to(*point_a).line_to(*point_b)
        self.stroke_path(path, cap=cap, colour=color)

    def draw_point(self, point_a: Position, color: TColour | None = None) -> None:
        if color is None:
            color = self.pen_colour
        p1 = self._point_to_canvas_pixels(point_a)
        # FIXME: Using line draw for now
        self._canvas.draw_line(*p1, *p1, color, self._line_to_pixels(self.line_width))

    def draw_text(self, text: str, position: Position) -> None:
        self._draw_text_at_surface_pixels(text, self._point_to_surface_pixels(position))

    def draw_text_centred(
        self,
        text: str,
        position: Position,
        size: Size,
        *,
        horizontally: bool = False,
        elide: bool = False,
        elide_start: bool = False,
    ) -> None:
        """Draws text centred vertically in the rectangle of position and size, and horizontally
        too if asked; centred in pixels, so that it sits centred at any scale. With elide, text
        wider than the rectangle is cut short with an ellipsis to fit it; with elide_start, its
        start is cut off instead, after an ellipsis (a path, whose end matters most)."""
        x, y, w, h = self._rect_to_surface_pixels(position, size)
        if elide or elide_start:
            text = self._elided(text, w, at_start=elide_start)
        if horizontally:
            x += (w - self._measure_text_pixels(text)[0]) // 2
        # The capitals centred, as drawn; a pixel left over goes below them, where lowercase
        # letters' bodies and descenders weigh the text down.
        cap_height, baseline = self._font.font.vertical_metrics()
        baseline_y = y + (h - cap_height) // 2 + cap_height
        self._draw_text_at_surface_pixels(text, (x, baseline_y - baseline))

    def _elided(self, text: str, width: int, *, at_start: bool = False) -> str:
        """The text, or as much of it as fits in width pixels followed by an ellipsis (at_start:
        as much of its end as fits, after an ellipsis)."""
        if self._measure_text_pixels(text)[0] <= width:
            return text

        def shortened(length: int) -> str:
            if at_start:
                return "\u2026" + text[len(text) - length :].lstrip()
            return text[:length].rstrip() + "\u2026"

        # The longest part that fits, by bisection on its length.
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if self._measure_text_pixels(shortened(middle))[0] <= width:
                low = middle
            else:
                high = middle - 1
        return shortened(low)

    def _draw_text_at_surface_pixels(self, text: str, point: PixelPosition) -> None:
        # FIXME: For later - we also need to send a bounding box... for clipping!
        x, y = self._point_to_canvas(point)
        self._canvas.draw_text(self._font.font, text, x, y, self.text_colour)

    def draw_text_wrapped(
        self, text: str, position: Position, wrap_width: float, line_height: float = 0
    ) -> None:
        """Draws text in the text colour wrapped at the pixels wrap_width has wherever it is
        (fitting_pixels), as Label measures it, its lines line_height apart (wrapped_line_height),
        or the font's own line spacing with 0."""
        # FIXME: For later - we also need to send a bounding box... for clipping!
        self._canvas.draw_text_wrapped(
            self._font.font,
            text,
            *self._point_to_canvas_pixels(position),
            fitting_pixels(wrap_width, self._pixels_per_unit),
            self.text_colour,
            wrapped_line_height(line_height, self._pixels_per_unit),
        )

    def get_bold_ui_font(self) -> Font:
        return FontManager.get().get_bold_ui_font()

    def get_ui_font(self) -> Font:
        return FontManager.get().get_ui_font()

    def measure_text(self, text: str) -> Size:
        """The text's width and the font's line height, in this context's units (rounded up)."""
        return units_from_pixel_size(self._measure_text_pixels(text), self._pixels_per_unit)

    def _measure_text_pixels(self, text: str) -> PixelSize:
        """The text's width and the font's line height in pixels."""
        return self._font.font.measure(text)

    def set_pen_colour(self, pen_colour: TColour) -> None:
        self.pen_colour = pen_colour

    def set_fill_colour(self, fill_colour: TColour) -> None:
        self.fill_colour = fill_colour

    def set_text_colour(self, text_colour: TColour) -> None:
        self.text_colour = text_colour

    def set_font(self, font: Font) -> None:
        self._paint.font = font

    def set_line_colour(self, line_colour: TColour) -> None:
        """Set the line/pen colour"""
        self.pen_colour = line_colour

    def set_line_width(self, width: float) -> None:
        """Set the line width for drawing operations, in this context's units (a line: the line
        rule)."""
        self.line_width = width

    def draw_circle(self, center: Position, radius: float) -> None:
        """A circle's outline in the pen colour, line_width wide and centred on the radius,
        antialiased (a path)."""
        self.stroke_path(Path().circle(*center, radius))

    def draw_filled_circle(self, center: Position, radius: float) -> None:
        """A filled circle in the fill colour, antialiased (a path)."""
        self.fill_path(Path().circle(*center, radius))

    def fill_path(self, path: Path) -> None:
        """Fills the path in the fill colour (the nonzero rule), antialiased."""
        self._canvas.fill_path(self._path_to_canvas(path), self.fill_colour)

    def fill_path_with_vertical_gradient(
        self, path: Path, top: float, height: float, stops: GradientStops
    ) -> None:
        """Fills the path (the nonzero rule, antialiased) with a vertical linear gradient from top
        (offset 0) to top + height (1): each row of pixels in the colour at its centre, the path
        filled once per row, clipped to the row."""
        ppu = self._pixels_per_unit
        first = to_pixels(self.origin[1] + top, ppu)
        last = to_pixels(self.origin[1] + top + height, ppu)
        rows = last - first
        canvas_path = self._path_to_canvas(path)
        clip_x, _, clip_width, _ = self._canvas.clip
        for row in range(rows):
            y = first + row - self._canvas.origin[1]
            self._canvas.push_clip(clip_x, y, clip_width, 1)
            self._canvas.fill_path(canvas_path, gradient_colour(stops, (row + 0.5) / rows))
            self._canvas.pop_clip()

    def stroke_path(
        self,
        path: Path,
        width: float | None = None,
        *,
        cap: LineCap = LineCap.BUTT,
        colour: TColour | None = None,
    ) -> None:
        """Strokes the path in the pen colour (or colour), antialiased, width units wide (line_width
        by default) and centred on it, with mitered corners and the cap at the ends of open
        subpaths. The width is not rounded to whole pixels (no line rule)."""
        if width is None:
            width = self.line_width
        self._canvas.stroke_path(
            self._path_to_canvas(path),
            self.pen_colour if colour is None else colour,
            width * self._pixels_per_unit,
            cap,
        )

    def snap_to_pixels(self, position: Position) -> Position:
        """The position moved to the nearest whole pixel of the surface (rounded as rectangles'
        edges are), so that a path drawn from it sits on the pixel grid: a glyph's straight edges
        then stay sharp where its geometry is on whole pixels."""
        ppu = self._pixels_per_unit
        return (
            to_pixels(self.origin[0] + position[0], ppu) / ppu - self.origin[0],
            to_pixels(self.origin[1] + position[1], ppu) / ppu - self.origin[1],
        )

    def _path_to_canvas(self, path: Path) -> v1.Path:
        ppu = self._pixels_per_unit
        return path.to_canvas(
            ppu,
            self.origin[0] * ppu - self._canvas.origin[0],
            self.origin[1] * ppu - self._canvas.origin[1],
        )
