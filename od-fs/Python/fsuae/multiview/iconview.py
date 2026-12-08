"""MultiView's icon view: an icon's first image set, large, or the grid of all its image sets, one
row per format; in each, the format's label above the normal image and the selected one beside it,
with each set's own pixel shape or square pixels, zoomed by whole factors on the palette's
background. How the selected image comes about is in the window's information text."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from fsgui.image import Image
from fsgui.types import Size
from fsgui.widget import Widget

from .iconmodel import Icon, IconImage, ImageSet, Palette
from .pixels import Colour

# Around the images and between them, in the images' pixels.
MARGIN = 4
GAP = 8

MAX_OPENING_ZOOM = 4

SQUARE_PIXELS = (1, 1)

Measure = Callable[[str], tuple[float, float]]


@dataclass
class _Drawn:
    """An image set's images as fsapp images: the normal one and the selected one, if there is
    one (none if the normal one could not be drawn), and whether a selected image could not be."""

    images: list[Image]
    selected_undrawable: bool = False


@dataclass
class _Row:
    """A row of the view: its label, the images' sizes in their own pixels, and the pixel shape
    they are drawn with."""

    label: str
    sizes: list[tuple[int, int]]
    aspect: tuple[int, int]


@dataclass
class _Layout:
    """Where a view's parts go at a zoom: labels (text, x, y, height) and images (x, y, width,
    height), in the units the labels were measured in."""

    size: tuple[float, float]
    texts: list[tuple[str, float, float, float]]
    images: list[tuple[float, float, float, float]]


class IconView(Widget):
    """The view of an icon with images: the first image set, or with grid all of them, drawn with
    palette (the images that take one), each set with its own pixel shape or, with square, square
    pixels, at the largest whole zoom that fits the widget (in pixels, so that it stays sharp at
    any display scale). Its minimum size holds both views with both pixel shapes at the zooms they
    open at: the largest whole zoom, at most MAX_OPENING_ZOOM, at which the first set fits
    opening_size, and at most that for the grid."""

    def __init__(self, icon: Icon, opening_size: Size) -> None:
        super().__init__()
        self.image_sets = icon.image_sets
        self.palette = icon.default_palette
        self.square = False
        self.grid = False
        self.on_click: Callable[[], None] | None = None
        # The images that could not be drawn or decoded, a sentence each.
        self.problems: list[str] = []
        self._drawn = [self._draw(image_set) for image_set in self.image_sets]
        measure = self.font.measure_text
        self.zoom = _fitting_zoom(self._both_shapes(False), opening_size, measure)
        self.grid_zoom = _fitting_zoom(self._both_shapes(True), opening_size, measure, self.zoom)

    @property
    def shown_sets(self) -> list[ImageSet]:
        return self.image_sets if self.grid else self.image_sets[:1]

    @property
    def uses_palette(self) -> bool:
        """Whether an image shown is drawn with the palette."""
        return any(image_set.uses_palette for image_set in self.shown_sets)

    def describe_sets(self) -> list[str]:
        """Each image set described, a selected image that could not be drawn as damaged."""
        return [
            image_set.describe(drawn.selected_undrawable)
            for image_set, drawn in zip(self.image_sets, self._drawn, strict=True)
        ]

    def set_grid(self, grid: bool) -> None:
        self.grid = grid
        self.refresh()

    def set_palette(self, palette: Palette) -> None:
        """Draws the images that take a palette again with this one, on its background."""
        self.palette = palette
        self._drawn = [
            self._draw(image_set) if image_set.uses_palette else drawn
            for image_set, drawn in zip(self.image_sets, self._drawn, strict=True)
        ]
        self.refresh()

    def set_square(self, square: bool) -> None:
        """Draws the images with square pixels, or each set with its own pixel shape."""
        self.square = square
        self.refresh()

    def _draw(self, image_set: ImageSet) -> _Drawn:
        drawn = _Drawn([])
        for which, image in (
            ("", image_set.normal(self.palette)),
            ("selected ", image_set.selected(self.palette)),
        ):
            if image is None:
                continue
            try:
                drawn.images.append(_image(image))
            except (OSError, ValueError) as e:
                verb = "draw" if image.encoded is None else "decode"
                self.problems.append(f"Could not {verb} the {which}{image_set.format} image ({e})")
                if not which:
                    return drawn
                drawn.selected_undrawable = True
        return drawn

    def _rows(self, grid: bool, square: bool) -> list[_Row]:
        rows = []
        for image_set, drawn in zip(self.image_sets, self._drawn, strict=True):
            sizes = [(image.width, image.height) for image in drawn.images]
            rows.append(_Row(image_set.label, sizes, SQUARE_PIXELS if square else image_set.aspect))
            if not grid:
                break
        return rows

    def _both_shapes(self, grid: bool) -> list[list[_Row]]:
        return [self._rows(grid, square) for square in (False, True)]

    def calculate_min_width(self) -> float:
        return self._min_size()[0]

    def calculate_min_height(self, width: float) -> float:
        return self._min_size()[1]

    def _min_size(self) -> tuple[float, float]:
        measure = self.font.measure_text
        sizes = [
            _layout(rows, zoom, measure).size
            for grid, zoom in ((False, self.zoom), (True, self.grid_zoom))
            for rows in self._both_shapes(grid)
        ]
        return max(w for w, _ in sizes), max(h for _, h in sizes)

    def on_left_click(self) -> None:
        if self.on_click is not None:
            self.on_click()

    def on_paint(self) -> None:
        view = self.create_dc().pixel_view
        width, height = view.size
        view.fill_colour = (*self.palette.background, 0xFF)
        view.draw_filled_rectangle((0, 0), (width, height))
        rows = self._rows(self.grid, self.square)
        zoom = _fitting_zoom([rows], (width, height), view.measure_text, None)
        layout = _layout(rows, zoom, view.measure_text)
        x = (width - layout.size[0]) // 2
        y = (height - layout.size[1]) // 2
        view.text_colour = (*_text_colour(self.palette.background), 0xFF)
        for text, text_x, text_y, line_height in layout.texts:
            view.draw_text_centred(text, (x + text_x, y + text_y), (0, line_height))
        shown = [image for drawn in self._drawn[: len(rows)] for image in drawn.images]
        for image, (image_x, image_y, w, h) in zip(shown, layout.images, strict=True):
            view.draw_image_sharp(image, (x + image_x, y + image_y), (w, h))


def _image(image: IconImage) -> Image:
    """The image, decoded (OSError if it cannot be) and changed by its effect (ValueError if fsapp
    cannot make an image of its size)."""
    if image.encoded is None:
        return Image.from_pixels((image.width, image.height), image.pixels)
    decoded = Image.from_data(image.encoded)
    if image.effect is None:
        return decoded
    return Image.from_pixels((decoded.width, decoded.height), image.effect(decoded.pixels()))


def _layout(rows: Sequence[_Row], zoom: int, measure: Measure) -> _Layout:
    """The rows one below the other, each with its label above its images, the images beside each
    other with the row's pixel shape and the zoom; measure gives a text's width and line height."""
    margin, gap = MARGIN * zoom, GAP * zoom
    texts: list[tuple[str, float, float, float]] = []
    images: list[tuple[float, float, float, float]] = []
    width: float = 0
    y: float = margin
    for row in rows:
        label_width, line_height = measure(row.label)
        texts.append((row.label, margin, y, line_height))
        width = max(width, margin + label_width)
        y += line_height + margin
        across, down = row.aspect[0] * zoom, row.aspect[1] * zoom
        x = margin
        for w, h in row.sizes:
            images.append((x, y, w * across, h * down))
            x += w * across + gap
        width = max(width, x - gap)
        y = max([y] + [y + h * down for _, h in row.sizes]) + gap
    return _Layout((width + margin, y - gap + margin), texts, images)


def _fitting_zoom(
    views: Sequence[Sequence[_Row]],
    size: tuple[float, float],
    measure: Measure,
    max_zoom: int | None = MAX_OPENING_ZOOM,
) -> int:
    """The largest whole zoom, at least 1 and at most max_zoom (if not None), at which each of the
    views (rows laid out together) fits size."""
    zoom = 1
    while max_zoom is None or zoom < max_zoom:
        layouts = [_layout(rows, zoom + 1, measure) for rows in views]
        if any(w > size[0] or h > size[1] for w, h in (layout.size for layout in layouts)):
            break
        zoom += 1
    return zoom


def _text_colour(background: Colour) -> Colour:
    """Black or white, whichever reads better on the background."""
    r, g, b = background
    return (0, 0, 0) if r * 299 + g * 587 + b * 114 >= 128_000 else (0xFF, 0xFF, 0xFF)
