from typing import Self

from fsapp.api.surface import v1

__all__ = ["Path"]


class Path:
    """A shape for DrawingContext.fill_path and stroke_path, drawn antialiased: subpaths of lines
    and curves, and closed rectangles and circles, at float positions in the drawing context's
    units (design units, or pixels in the pixel view). Unlike the other drawing calls, nothing is
    rounded to whole pixels. Each method returns the path, so that calls can be chained."""

    def __init__(self) -> None:
        # The calls to make on a canvas path, each with its points (x, y pairs) and its lengths.
        self._commands: list[tuple[str, tuple[float, ...], tuple[float, ...]]] = []

    def move_to(self, x: float, y: float) -> Self:
        """Starts a new subpath at x, y."""
        self._commands.append(("move_to", (x, y), ()))
        return self

    def line_to(self, x: float, y: float) -> Self:
        self._commands.append(("line_to", (x, y), ()))
        return self

    def cubic_to(self, x1: float, y1: float, x2: float, y2: float, x: float, y: float) -> Self:
        """A cubic Bézier curve with the control points x1, y1 and x2, y2, to x, y."""
        self._commands.append(("cubic_to", (x1, y1, x2, y2, x, y), ()))
        return self

    def close(self) -> Self:
        """A line back to the subpath's start, closing it."""
        self._commands.append(("close", (), ()))
        return self

    def rectangle(self, x: float, y: float, width: float, height: float) -> Self:
        """A closed rectangle, as a subpath of its own."""
        self._commands.append(("rectangle", (x, y), (width, height)))
        return self

    def rounded_rectangle(
        self, x: float, y: float, width: float, height: float, radii: tuple[float, ...]
    ) -> Self:
        """A closed rectangle with rounded corners, as a subpath of its own; radii are the corners'
        (top left, top right, bottom right, bottom left), 0 for a square corner."""
        tl, tr, br, bl = radii
        # How far a quarter circle's control points are from its ends, as a part of the radius.
        k = 1 - 0.5523
        right = x + width
        bottom = y + height
        self.move_to(x + tl, y)
        self.line_to(right - tr, y)
        self.cubic_to(right - tr * k, y, right, y + tr * k, right, y + tr)
        self.line_to(right, bottom - br)
        self.cubic_to(right, bottom - br * k, right - br * k, bottom, right - br, bottom)
        self.line_to(x + bl, bottom)
        self.cubic_to(x + bl * k, bottom, x, bottom - bl * k, x, bottom - bl)
        self.line_to(x, y + tl)
        self.cubic_to(x, y + tl * k, x + tl * k, y, x + tl, y)
        return self.close()

    def ellipse(self, cx: float, cy: float, rx: float, ry: float) -> Self:
        """A closed ellipse with the radii rx and ry, as a subpath of its own (four cubics)."""
        # The control points' distance for a quarter of a circle, as a fraction of its radius.
        k = 0.5522847498
        self.move_to(cx + rx, cy)
        self.cubic_to(cx + rx, cy + ry * k, cx + rx * k, cy + ry, cx, cy + ry)
        self.cubic_to(cx - rx * k, cy + ry, cx - rx, cy + ry * k, cx - rx, cy)
        self.cubic_to(cx - rx, cy - ry * k, cx - rx * k, cy - ry, cx, cy - ry)
        self.cubic_to(cx + rx * k, cy - ry, cx + rx, cy - ry * k, cx + rx, cy)
        return self.close()

    def circle(self, cx: float, cy: float, radius: float) -> Self:
        """A closed circle, as a subpath of its own."""
        self._commands.append(("circle", (cx, cy), (radius,)))
        return self

    def to_canvas(self, scale: float, dx: float, dy: float) -> v1.Path:
        """The path in a canvas's pixels: each position times scale plus dx, dy, and each length
        times scale."""
        path = v1.Path()
        for name, points, lengths in self._commands:
            values = [value * scale + (dx if i % 2 == 0 else dy) for i, value in enumerate(points)]
            values += [length * scale for length in lengths]
            getattr(path, name)(*values)
        return path
