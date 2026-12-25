"""fsgui's look: a theme gives the widgets and windows their colours, metrics and painting, and the
widgets keep their behaviour, state and layout logic. Theme is fsgui's generic default; a program
subclasses it and overrides only what differs. A widget finds its theme through the tree
(Widget.theme): its own, else its parent's, else its window's (a child or popup window's parent
window's), else the default theme (get_default_theme)."""

import colorsys
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from fsapp.api.surface.v1 import Edge, Shadow

from .drawingcontext import DrawingContext, GradientStops
from .image import Image
from .item import Item
from .path import Path
from .scale import to_pixels
from .types import Colour, PixelRect, Position, Size, TColour

# A colour, or a role: a function giving the colour from a theme, resolved when painting with the
# widget's theme (resolve_colour), so that it follows a theme set while the widget is shown. Used
# for colours given to a widget, such as Style.background_color and a label's text colour.
ThemeColour = TColour | Callable[["Theme"], TColour]


def resolve_colour(colour: ThemeColour, theme: "Theme") -> TColour:
    """The colour, or the role's colour in the theme."""
    return colour(theme) if callable(colour) else colour


def is_dark(colour: TColour) -> bool:
    """Whether light text and icons read better than dark ones on the colour."""
    r, g, b, _ = colour
    return 0.299 * r + 0.587 * g + 0.114 * b < 140


def lightened(colour: TColour, amount: float) -> TColour:
    """The colour mixed with white, by amount from 0 to 1."""
    r, g, b, a = colour
    return (
        round(r + (255 - r) * amount),
        round(g + (255 - g) * amount),
        round(b + (255 - b) * amount),
        a,
    )


def mixed(colour: TColour, other: TColour, amount: float) -> TColour:
    """The colour mixed with the other (opaque) colour, by amount from 0 to 1."""
    return (
        round(colour[0] + (other[0] - colour[0]) * amount),
        round(colour[1] + (other[1] - colour[1]) * amount),
        round(colour[2] + (other[2] - colour[2]) * amount),
        colour[3],
    )


def darkened(colour: TColour, amount: float) -> TColour:
    """The colour mixed with black, by amount from 0 to 1."""
    return mixed(colour, Colour.BLACK, amount)


def with_lightness_raised(colour: TColour, amount: float) -> TColour:
    """The colour with its HSL lightness raised by amount (0 to 1), its hue and saturation kept."""
    r, g, b, a = colour
    hue, lightness, saturation = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    lightness = min(lightness + amount, 1.0)
    r2, g2, b2 = colorsys.hls_to_rgb(hue, lightness, saturation)
    return (round(r2 * 255), round(g2 * 255), round(b2 * 255), a)


def faded(colour: TColour, opacity: float, background: TColour) -> TColour:
    """The colour drawn at opacity over an opaque background."""
    return (
        round(colour[0] * opacity + background[0] * (1 - opacity)),
        round(colour[1] * opacity + background[1] * (1 - opacity)),
        round(colour[2] * opacity + background[2] * (1 - opacity)),
        0xFF,
    )


# The default height of controls (Theme.control_height, FlatStyle.height), in design units.
DEFAULT_CONTROL_HEIGHT = 32
# The corner radius of controls (text fields, buttons, choices, the flat look), in design units.
CONTROL_RADIUS = 3
# The focus ring (Theme.paint_focus_ring): its line's width, and the gap between it and the control.
FOCUS_RING_WIDTH = 2
FOCUS_RING_GAP = 2
# How far the ring reaches outside the control: what a clip must leave around a control.
FOCUS_RING_OUTSET = FOCUS_RING_GAP + FOCUS_RING_WIDTH
# How much tighter the ring's corners are than concentric with the control's, in pixels, below a
# display scale of FOCUS_RING_TIGHTENING_BELOW: at small radii in pixels a concentric ring's gap
# looks wider at the corners than along the sides; from 200 % it looks even.
# REVIEW: A trial (2026-12-18), instead of a larger CONTROL_RADIUS.
FOCUS_RING_CORNER_TIGHTENING = 1
FOCUS_RING_TIGHTENING_BELOW = 2.0


def paint_rounded_rect(
    dc: "DrawingContext",
    position: Position,
    size: Size,
    fill: TColour | None,
    outline: TColour | None = None,
    *,
    radius: float = CONTROL_RADIUS,
    corners: tuple[bool, bool, bool, bool] = (True, True, True, True),
    sides: tuple[bool, bool, bool, bool] = (True, True, True, True),
) -> tuple["Path", tuple[int, int, int, int]]:
    """A rectangle at position of size (design units) with rounded corners (radius), antialiased:
    its outline (a line, inside the size) and its inside filled (no fill with None, for the caller
    to fill, as with a gradient). corners says which corners are rounded (top left, top right,
    bottom right, bottom left), sides which sides have the outline (top, right, bottom, left).
    Returns the inside's path and rectangle, in the context's pixel view."""
    x, y, width, height = dc.rect_to_view_pixels(position, size)
    pixels = dc.pixel_view
    scaled = radius * dc.scale
    radii = tuple(scaled if rounded else 0.0 for rounded in corners)
    inside = (x, y, width, height)
    inner_radii = radii
    if outline is not None:
        unit = dc.design_line_to_pixels(1)
        dc.set_fill_colour(outline)
        pixels.fill_path(Path().rounded_rectangle(x, y, width, height, radii))
        top, right, bottom, left = (unit if side else 0 for side in sides)
        inside = (x + left, y + top, width - left - right, height - top - bottom)
        inner_radii = tuple(max(r - unit, 0) for r in radii)
    box = Path().rounded_rectangle(*inside, inner_radii)
    if fill is not None:
        dc.set_fill_colour(fill)
        pixels.fill_path(box)
    return box, inside


@dataclass(frozen=True)
class FlatStyle:
    """The flat look of a button, a choice or a segmented choice: a box in a thin outline with
    rounded corners, and a vector chevron, instead of the button images. Its colours are the
    theme's (Theme.flat_outline and its siblings) unless the style gives its own."""

    height: float = DEFAULT_CONTROL_HEIGHT
    # The outline's and the text's colour (None: the theme's).
    outline: ThemeColour | None = None
    radius: float = CONTROL_RADIUS
    text: ThemeColour | None = None
    # A choice's space before and after its text; its chevron is centred in the last button_width.
    text_left: float = 12
    text_right: float = 36
    button_width: float = 32
    # A disabled control's look: None for the disabled box and text; an opacity for the enabled
    # look at that opacity over the box's background (assumes that background behind the control).
    disabled_opacity: float | None = None
    # The lines between a segmented choice's segments (None: no lines).
    separator: ThemeColour | None = None
    # The box as a vertical gradient (Theme.flat_gradient; flat_gradient_hover under the pointer)
    # with a highlight line along the top inside the outline, instead of flat_background; pressed,
    # flat_pressed without the highlight.
    gradient: bool = False
    # The box's colour when it is not a gradient (None: the theme's flat_background).
    background: ThemeColour | None = None


# A button's look (Theme.paint_button): the flat look with its gradient.
BUTTON_STYLE = FlatStyle(gradient=True)


@dataclass(frozen=True)
class BoxShadow:
    """A shadow under a box, as CSS's box-shadow: the offset (x, y), the blur and the box's corner
    radius in design units, and the colour (RGB) at alpha (0 to 1). A blur of b is a Gaussian with
    a standard deviation of b / 2. fsapp draws it outside the box (to_shadow, Surface.set_shadow),
    out to 1.5 b beyond the offset box, from the box's edges in edges (all four by default; of the
    top edge only, a bar's shadow is as strong at its ends as in its middle: Shadow.edges)."""

    offset: tuple[float, float] = (0, 12)
    blur: float = 30
    colour: tuple[int, int, int] = (0x1A, 0x1E, 0x27)
    alpha: float = 0.25
    corner_radius: float = 0
    edges: Edge = Edge.ALL

    def to_shadow(self, scale: float) -> Shadow:
        """The shadow for a surface (Surface.set_shadow) in pixels at the scale: the offset rounded
        as positions are, the blur and the corner radius with fractions."""
        dx, dy = self.offset
        alpha = min(max(self.alpha, 0.0), 1.0)
        return Shadow(
            offset_x=to_pixels(dx, scale),
            offset_y=to_pixels(dy, scale),
            blur=self.blur * scale,
            corner_radius=self.corner_radius * scale,
            colour=(*self.colour, int(alpha * 255 + 0.5)),
            edges=self.edges,
        )


@dataclass(frozen=True)
class MenuStyle:
    """A menu's own look, instead of a choice's list look: items of item_height (separators of
    separator_height, a line across the middle) in a box with an outline, padding inside the
    outline, and a shadow outside it (the menu's window is the box, and asks fsapp for the shadow
    around it). Its colours are the theme's (Theme.menu_outline and its
    siblings); the highlighted item (the pointer's, or navigation's) is filled with highlight and
    its text is highlight_text, or by default Theme.menu_highlight and Theme.menu_text."""

    item_height: float = 32
    separator_height: float = 9
    padding: float = 4
    text_left: float = 12
    text_right: float = 12
    min_width: float = 200
    # In a menu with items that can be checked, the column before the texts for the check marks;
    # the least space between an item's text and its shortcut; and the width of a submenu's arrow.
    check_width: float = 20
    shortcut_gap: float = 32
    arrow_width: float = 12
    shadow: BoxShadow | None = BoxShadow()
    highlight: ThemeColour | None = None
    highlight_text: ThemeColour | None = None


def menu_check_column(items: Sequence[Item], style: MenuStyle) -> float:
    """The width of a styled menu's check mark column: the style's check_width when an item can be
    checked, else 0."""
    return style.check_width if any(item.checked is not None for item in items) else 0


def menu_rows(items: Sequence[Item], style: MenuStyle) -> list[tuple[float, float]]:
    """Each item's row in a styled menu (its top, from the first item's, and its height)."""
    rows = []
    top = 0.0
    for item in items:
        height = style.separator_height if item.is_separator else style.item_height
        rows.append((top, height))
        top += height
    return rows


class Theme:
    """fsgui's generic look. Colours are roles (what something is), not uses; metrics are in design
    units. The paint_* methods draw with a DrawingContext, in its units, so that they follow
    fsgui/scale.py's edge rounding and line rule as a widget does."""

    # --- Metrics ---

    # The height of a control: a button, a choice, a text field, a check box's row, a slider, a
    # segmented choice and an icon button (as wide as it is high).
    control_height: float = DEFAULT_CONTROL_HEIGHT
    # The space beside a button's text.
    control_padding: float = 16
    # Where text starts inside a field (a text field, a choice, a list's items), from its edge.
    text_inset: float = 8
    # The width of a choice's button (with the menu arrow), and of a menu button's arrow.
    choice_button_width: float = 24
    # A check box's box, and the gap between it and the text.
    check_size: float = 16
    check_gap: float = 6
    # The height of a decorated window's title bar, and where its title starts.
    title_bar_height: float = 40
    title_inset: float = 12
    # How far the band that an edited text field's caret and selection fill is from the field's top
    # and bottom edges.
    text_band_inset: float = 6
    # A progress bar's track: its height (centred in a taller bar) and its smallest width.
    progress_bar_height: float = 8
    progress_bar_min_width: float = 120
    # The shadow of a window with a title bar in the normal band (Window.get_shadow), the same
    # focused or not; None for none.
    window_shadow: BoxShadow | None = BoxShadow()

    # --- Colours ---

    # The accent: the focused window's title bar and a chosen item's background (title_bar_focused,
    # selection), with text and glyphs on it in selection_text. The accent as text and lines on the
    # theme's own backgrounds (links, a focus outline, the caret) is accent_foreground, the accent
    # itself unless a theme sets it (a dark theme's is lighter, to read on dark surfaces).
    accent: TColour = (0x60, 0x2C, 0x68, 0xFF)

    # Text, and disabled text.
    text: TColour = Colour.BLACK
    disabled_text: TColour = Colour.GREY_88
    # The background of a window that has none of its own.
    window_background: TColour = (0xE4, 0xE4, 0xE4, 0xFF)
    # A decorated window's title bar and border, and the outline around them, while the window has
    # keyboard focus (title_bar_focused, window_outline_focused: from the accent) and not.
    title_bar_unfocused: TColour = (0xD8, 0xD8, 0xD8, 0xFF)
    window_outline_unfocused: TColour = (0x55, 0x33, 0x66, 0xFF)
    # A title bar button under the pointer, and pressed, on a light title bar (on a dark one, the
    # bar's colour lightened).
    title_button_hover: TColour = (0xDD, 0xDD, 0xDD, 0xFF)
    title_button_pressed: TColour = (0xEE, 0xEE, 0xEE, 0xFF)
    # The text on a chosen item (in a list view, a choice's menu or a segmented choice), whose
    # background is the accent (selection), and on the focused window's title bar.
    selection_text: TColour = Colour.WHITE
    # A field: the box of a text field, a choice, a check box, a slider's track and a list. Its
    # text, a disabled item's text, its background and outline (and while disabled), the shade
    # inside its top and left edges (outer and inner line), and its softened corners (outer and
    # inner pixel).
    field_text: TColour = Colour.GREY_22
    field_disabled_item_text: TColour = Colour.GREY_99
    field_background: TColour = Colour.WHITE
    field_outline: TColour = Colour.GREY_AA
    field_disabled_background: TColour = Colour.GREY_EE
    field_disabled_outline: TColour = Colour.GREY_BB
    field_shade: TColour = (0xF2, 0xF2, 0xF2, 0xFF)
    # A field's inset line, inside its outline along the top and the left (paint_box).
    field_inset: TColour = (0xEC, 0xEC, 0xEC, 0xFF)
    field_shade_inner: TColour = (0xF6, 0xF6, 0xF6, 0xFF)
    field_corner: TColour = (0xD2, 0xD2, 0xD2, 0xFF)
    field_corner_inner: TColour = (0xCC, 0xCC, 0xCC, 0xFF)
    # An edited text field: its outline while it has focus (in a focused window) and the caret (both
    # accent_foreground), the selection's background (text_selection, from the accent, while the
    # window has keyboard focus, and this while it does not), and the placeholder's text (in an
    # empty field).
    text_selection_inactive: TColour = (0xDF, 0xDF, 0xDF, 0xFF)
    placeholder_text: TColour = Colour.GREY_99
    # A check box's mark, and while disabled.
    check_mark: TColour = Colour.GREY_33
    check_mark_disabled: TColour = Colour.GREY_AA
    # A slider's stops (while disabled, the field's disabled outline).
    slider_stop: TColour = Colour.GREY_99
    # The flat look (FlatStyle): the outline, the text, the box, the box while pressed, and the
    # disabled box's background and outline (its text is disabled_text).
    flat_outline: TColour = (0xC8, 0xC8, 0xC8, 0xFF)
    flat_text: TColour = (0x26, 0x26, 0x26, 0xFF)
    flat_background: TColour = Colour.WHITE
    flat_pressed: TColour = (0xE4, 0xE4, 0xE4, 0xFF)
    flat_disabled_background: TColour = (0xF4, 0xF4, 0xF4, 0xFF)
    flat_disabled_outline: TColour = (0xD8, 0xD8, 0xD8, 0xFF)
    # The flat look's gradient box (FlatStyle.gradient): its top and bottom colours, and under the
    # pointer, and the highlight line along its top.
    flat_gradient: tuple[TColour, TColour] = ((0xF8, 0xF8, 0xF8, 0xFF), (0xEB, 0xEB, 0xEB, 0xFF))
    flat_gradient_hover: tuple[TColour, TColour] = (
        (0xFB, 0xFB, 0xFB, 0xFF),
        (0xEF, 0xEF, 0xEF, 0xFF),
    )
    flat_highlight: TColour = Colour.WHITE
    # A scroll area's thumb.
    scroll_thumb: TColour = (0xC4, 0xC4, 0xC4, 0xFF)
    # The thumb with the pointer over its scroll bar, while it is dragged, and the track behind it
    # then.
    scroll_thumb_hover: TColour = (0xB4, 0xB4, 0xB4, 0xFF)
    scroll_thumb_active: TColour = (0x70, 0x70, 0x70, 0xFF)
    scroll_track: TColour = Colour.WHITE
    # A progress bar's track (its filled part is progress_fill, from the accent).
    progress_track: TColour = (0xCC, 0xCC, 0xCC, 0xFF)
    # A menu in its own style (MenuStyle): the outline, the box, the text, a disabled item's text,
    # the highlighted item, and a separator's line.
    menu_outline: TColour = (0x88, 0x88, 0x88, 0xFF)
    menu_background: TColour = Colour.WHITE
    menu_text: TColour = (0x26, 0x26, 0x26, 0xFF)
    menu_disabled_text: TColour = (0xA0, 0xA0, 0xA0, 0xFF)
    menu_highlight: TColour = (0xDC, 0xDC, 0xDC, 0xFF)
    menu_separator: TColour = (0xD8, 0xD8, 0xD8, 0xFF)

    # --- Images ---

    # The images the theme paints with, loaded together once per theme class when it first paints
    # with one of them.
    image_names: tuple[str, ...] = (
        "Widgets/choice-arrow.png",
        "Widgets/choice-arrow-disabled.png",
        "Widgets/button.9p.png",
        "Widgets/button_disabled.9p.png",
        "Widgets/button-pressed.9p.png",
    )
    _images: dict[str, Image]

    def _image(self, name: str) -> Image:
        cls = type(self)
        if "_images" not in cls.__dict__:
            cls._images = {n: Image.from_resource(n) for n in self.image_names}
        return cls._images[name]

    # --- Colours from the accent ---

    @property
    def accent_foreground(self) -> TColour:
        return self.accent

    @property
    def title_bar_focused(self) -> TColour:
        return self.accent

    @property
    def window_outline_focused(self) -> TColour:
        return darkened(self.accent, 0.25)

    @property
    def selection(self) -> TColour:
        return self.accent

    @property
    def progress_fill(self) -> TColour:
        return self.accent

    @property
    def focus_outline(self) -> TColour:
        return self.accent_foreground

    @property
    def caret(self) -> TColour:
        return self.accent_foreground

    @property
    def text_selection(self) -> TColour:
        """Selected text's background: a light tint of the accent, under dark text."""
        return mixed(self.field_background, self.accent, 0.3)

    # --- Derived colours ---

    def title_bar_colour(self, focused: bool) -> TColour:
        """A decorated window's title bar and border."""
        return self.title_bar_focused if focused else self.title_bar_unfocused

    def window_outline_colour(self, focused: bool) -> TColour:
        """The outline around a decorated window's title bar and border."""
        return self.window_outline_focused if focused else self.window_outline_unfocused

    def text_on(self, background: TColour) -> TColour:
        """Text (and icons) drawn on a coloured background, such as a title bar."""
        return Colour.WHITE if is_dark(background) else Colour.BLACK

    def title_button_background(self, bar: TColour, pressed: bool) -> TColour:
        """A title bar button's background under the pointer, on the bar's colour."""
        if is_dark(bar):
            return lightened(bar, 0.3 if pressed else 0.2)
        return self.title_button_pressed if pressed else self.title_button_hover

    def field_outline_colour(self, enabled: bool) -> TColour:
        return self.field_outline if enabled else self.field_disabled_outline

    def field_text_colour(self, enabled: bool) -> TColour:
        return self.field_text if enabled else self.disabled_text

    def flat_outline_colour(self, style: FlatStyle, enabled: bool) -> TColour:
        outline = (
            self.flat_outline if style.outline is None else resolve_colour(style.outline, self)
        )
        if enabled:
            return outline
        if style.disabled_opacity is not None:
            return faded(outline, style.disabled_opacity, self.flat_background)
        return self.flat_disabled_outline

    def flat_fill_colour(self, style: FlatStyle, enabled: bool) -> TColour:
        if enabled or style.disabled_opacity is not None:
            if style.background is not None:
                return resolve_colour(style.background, self)
            return self.flat_background
        return self.flat_disabled_background

    def flat_gradient_stops(
        self, style: FlatStyle, *, enabled: bool, hover: bool, highlight: float
    ) -> GradientStops:
        """The gradient box's stops (FlatStyle.gradient), from its top inside the outline to its
        bottom, the highlight line taking the first highlight (0 to 1) of it; disabled, the enabled
        look faded as flat_outline_colour fades it (assumes disabled_opacity)."""
        top, bottom = self.flat_gradient_hover if hover and enabled else self.flat_gradient
        line = self.flat_highlight
        if not enabled and style.disabled_opacity is not None:
            opacity = style.disabled_opacity
            top, bottom, line = (
                faded(c, opacity, self.flat_background) for c in (top, bottom, line)
            )
        return ((0, line), (highlight, line), (highlight, top), (1, bottom))

    def flat_text_colour(self, style: FlatStyle, enabled: bool) -> TColour:
        text = self.flat_text if style.text is None else resolve_colour(style.text, self)
        if enabled:
            return text
        if style.disabled_opacity is not None:
            return faded(text, style.disabled_opacity, self.flat_background)
        return self.disabled_text

    @property
    def item_height(self) -> float:
        """The height of an item in a list view or a choice's menu: a choice's height inside its
        outline."""
        outline = 1
        return self.control_height - 2 * outline

    # --- Painting ---

    def paint_box(self, dc: DrawingContext, position: Position, size: Size, *, enabled: bool):
        """A field's box (fields' colours): a rounded rectangle (CONTROL_RADIUS) in its outline,
        and while enabled an inset line (field_inset) inside the outline along the top and the
        left, following the corners, so that the field looks set in. Sets the context's text colour
        to text, or disabled text."""
        if not enabled:
            dc.set_text_colour(self.disabled_text)
            outline = self.field_disabled_outline
            paint_rounded_rect(dc, position, size, self.field_disabled_background, outline)
            return
        dc.set_text_colour(self.text)
        _, inside = paint_rounded_rect(dc, position, size, self.field_inset, self.field_outline)
        # The background over the inside but its top and left line.
        x, y, width, height = inside
        unit = dc.design_line_to_pixels(1)
        radius = max(CONTROL_RADIUS * dc.scale - 2 * unit, 0)
        dc.set_fill_colour(self.field_background)
        dc.pixel_view.fill_path(
            Path().rounded_rectangle(x + unit, y + unit, width - unit, height - unit, (radius,) * 4)
        )

    def paint_focus_ring(
        self, dc: DrawingContext, position: Position, size: Size, radius: float
    ) -> None:
        """The focus ring around a control at position of size with corners of radius (design
        units): a FOCUS_RING_WIDTH line in focus_outline, FOCUS_RING_GAP outside the control, its
        corners parallel to the control's (radius plus the gap inside, plus the outset outside).
        Drawn in pixels around the control's box as its edges are rounded (to whole pixels), so
        that the line is as sharp as the control's outline also where the control is not at a
        whole pixel."""
        x, y, width, height = dc.rect_to_view_pixels(position, size)
        line = dc.design_line_to_pixels(FOCUS_RING_WIDTH)
        gap = dc.design_line_to_pixels(FOCUS_RING_GAP)
        out = gap + line / 2
        tightening = FOCUS_RING_CORNER_TIGHTENING if dc.scale < FOCUS_RING_TIGHTENING_BELOW else 0
        path = Path().rounded_rectangle(
            x - out,
            y - out,
            width + 2 * out,
            height + 2 * out,
            (max(radius * dc.scale + out - tightening, 0),) * 4,
        )
        dc.pixel_view.stroke_path(path, line, colour=self.focus_outline)

    def paint_check_box(
        self, dc: DrawingContext, position: Position, size: Size, *, checked: bool, enabled: bool
    ) -> None:
        """A check box's box, and its mark (a square) when checked. Sets the context's text colour
        as paint_box does."""
        self.paint_box(dc, position, size, enabled=enabled)
        if checked:
            p = 3
            dc.set_fill_colour(self.check_mark if enabled else self.check_mark_disabled)
            dc.draw_filled_rectangle(
                (position[0] + p, position[1] + p), (size[0] - 2 * p, size[1] - 2 * p)
            )

    def paint_progress_bar(
        self,
        dc: DrawingContext,
        position: Position,
        size: Size,
        part: tuple[float, float] | None,
        *,
        enabled: bool,
    ) -> None:
        """A progress bar's track, and the part of it from part's start to its end (fractions of
        the track, 0 to 1) filled; disabled, the part in the disabled text's colour."""
        dc.set_fill_colour(self.progress_track)
        dc.draw_filled_rectangle(position, size)
        if part is None or part[1] <= part[0]:
            return
        start, end = part
        x, y = position
        width, height = size
        dc.set_fill_colour(self.progress_fill if enabled else self.disabled_text)
        dc.draw_filled_rectangle((x + start * width, y), ((end - start) * width, height))

    def paint_flat_box(
        self,
        dc: DrawingContext,
        size: Size,
        style: FlatStyle,
        *,
        enabled: bool,
        corners: tuple[bool, bool, bool, bool] = (True, True, True, True),
        sides: tuple[bool, bool, bool, bool] = (True, True, True, True),
        pressed: bool = False,
        hover: bool = False,
        position: Position = (0, 0),
    ) -> None:
        """A flat box at position of size: its outline (a line) with rounded corners, antialiased,
        and the box inside it (flat_fill_colour, or the style's gradient, the hover gradient under
        the pointer; flat_pressed when pressed). For a box that is part of a group (a split
        button), corners says which corners are rounded (top left, top right, bottom right, bottom
        left) and sides which sides have the outline (top, right, bottom, left)."""
        outline = self.flat_outline_colour(style, enabled)
        gradient = (
            not pressed and style.gradient and (enabled or style.disabled_opacity is not None)
        )
        fill = None
        if not gradient:
            fill = self.flat_pressed if pressed else self.flat_fill_colour(style, enabled)
        box, inside = paint_rounded_rect(
            dc,
            position,
            size,
            fill,
            outline,
            radius=style.radius,
            corners=corners,
            sides=sides,
        )
        if gradient:
            unit = dc.design_line_to_pixels(1)
            stops = self.flat_gradient_stops(
                style, enabled=enabled, hover=hover, highlight=unit / inside[3]
            )
            dc.pixel_view.fill_path_with_vertical_gradient(box, inside[1], inside[3], stops)

    def paint_styled_menu(
        self,
        dc: DrawingContext,
        items: list[Item],
        style: MenuStyle,
        highlighted: int | None,
        *,
        shortcut_prefix: str = "",
    ) -> None:
        """A menu in its own style, filling the drawing context: the box in its outline, and the
        items inside its padding (menu_rows), the highlighted one filled. A checked item has a
        check mark in the column before the texts (menu_check_column), an item with a shortcut has
        the shortcut at its right after shortcut_prefix ("Ctrl+"), and an item with a submenu an
        arrow there. The style's shadow is not painted: the menu's window asks fsapp for it."""
        width, height = dc.size
        dc.set_pen_colour(self.menu_outline)
        dc.set_fill_colour(self.menu_background)
        dc.draw_filled_rectangle_with_outline((0, 0), (width, height))
        inset = 1 + style.padding
        item_width = width - 2 * inset
        check_column = menu_check_column(items, style)
        text_left = inset + style.text_left + check_column
        text_right = width - inset - style.text_right
        highlight = resolve_colour(style.highlight or self.menu_highlight, self)
        highlight_text = resolve_colour(style.highlight_text or self.menu_text, self)
        for i, (item, (row_top, row_height)) in enumerate(
            zip(items, menu_rows(items, style), strict=True)
        ):
            item_y = inset + row_top
            if item.is_separator:
                dc.set_fill_colour(self.menu_separator)
                line_y = item_y + (row_height - 1) / 2
                dc.draw_filled_rectangle((inset, line_y), (item_width, 1))
                continue
            text_colour = self.menu_text if item.enabled else self.menu_disabled_text
            if i == highlighted and item.enabled:
                dc.set_fill_colour(highlight)
                dc.draw_filled_rectangle((inset, item_y), (item_width, row_height))
                text_colour = highlight_text
            dc.set_text_colour(text_colour)
            end = text_right
            if item.subitems is not None:
                end = text_right - style.arrow_width
                self.paint_submenu_arrow(
                    dc, (end, item_y), (style.arrow_width, row_height), text_colour
                )
            elif item.shortcut:
                shortcut = shortcut_prefix + item.shortcut
                shortcut_width = dc.measure_text(shortcut)[0]
                end = text_right - shortcut_width
                dc.draw_text_centred(shortcut, (end, item_y), (shortcut_width, row_height))
            if item.checked:
                self.paint_menu_check(
                    dc, (inset + style.text_left, item_y), (check_column, row_height), text_colour
                )
            dc.draw_text_centred(
                item.text, (text_left, item_y), (end - text_left, row_height), elide=True
            )

    def paint_menu_check(
        self, dc: DrawingContext, position: Position, size: Size, colour: TColour
    ) -> None:
        """A menu item's check mark, 12 by 9 (M1 5 l3 3 7-7), stroked, at the left of the
        rectangle and centred vertically."""
        x, y = dc.snap_to_pixels((position[0], position[1] + (size[1] - 9) / 2))
        check = Path().move_to(x + 1, y + 4.5).line_to(x + 4.5, y + 8).line_to(x + 11, y + 1)
        dc.stroke_path(check, 1.8, colour=colour)

    def paint_submenu_arrow(
        self, dc: DrawingContext, position: Position, size: Size, colour: TColour
    ) -> None:
        """A submenu's arrow, a 6 by 10 ">" (M1 1 l4 4-4 4), stroked, at the right of the
        rectangle and centred vertically."""
        x, y = dc.snap_to_pixels((position[0] + size[0] - 6, position[1] + (size[1] - 10) / 2))
        arrow = Path().move_to(x + 1, y + 1).line_to(x + 5, y + 5).line_to(x + 1, y + 9)
        dc.stroke_path(arrow, 1.8, colour=colour)

    def paint_chevron(
        self, dc: DrawingContext, position: Position, size: Size, colour: TColour
    ) -> None:
        """A 12 by 8 "v" (M1 1 l5 5 5-5), stroked, centred in the rectangle."""
        x, y = dc.snap_to_pixels(
            (position[0] + (size[0] - 12) / 2, position[1] + (size[1] - 8) / 2)
        )
        chevron = Path().move_to(x + 1, y + 1).line_to(x + 6, y + 6).line_to(x + 11, y + 1)
        dc.stroke_path(chevron, 1.8, colour=colour)

    def paint_items(
        self,
        dc: DrawingContext,
        items: list[Item],
        size: Size,
        padding: tuple[float, float, float, float],
        selected_index: int | None,
    ) -> None:
        """A list view's or a choice menu's items in a field's box of size with an outline, inside
        the padding (top, right, bottom, left), which is the outline's unit. An item's fill spans
        the box inside the outline in pixels, and reaches the outline above the first item and
        below an item that ends at the padding, so that a highlighted item meets the outline on
        every side."""
        dc.set_pen_colour(self.field_outline)
        dc.set_fill_colour(self.field_background)
        dc.draw_filled_rectangle_with_outline((0, 0), size)

        top, right, bottom, left = padding
        line = dc.design_line_to_pixels(1)
        _, _, box_width, box_height = dc.rect_to_view_pixels((0, 0), size)
        width = size[0] - left - right
        height = self.item_height
        y = top
        for i, item in enumerate(items):
            _, fill_top, _, fill_height = dc.rect_to_view_pixels((left, y), (width, height))
            fill_bottom = fill_top + fill_height
            if i == 0:
                fill_top = line
            if math.isclose(y + height, size[1] - bottom):
                fill_bottom = box_height - line
            fill = (line, fill_top, box_width - 2 * line, fill_bottom - fill_top)
            self._paint_item(dc, item, (left, y), (width, height), i == selected_index, fill)
            y += height

    def _paint_item(
        self,
        dc: DrawingContext,
        item: Item,
        position: Position,
        size: Size,
        selected: bool,
        fill: PixelRect,
    ) -> None:
        """An item of a list view or a choice's menu, its background filling fill (in the pixel
        view). Its text is where a choice's text is (text_inset in, less the outline), centred
        on the fill (which can reach beyond the item to the outline), so that it is centred on
        what is seen."""
        if selected:
            fill_colour = self.selection
            text_colour = self.selection_text
        elif item.enabled:
            fill_colour = self.field_background
            text_colour = self.field_text
        else:
            fill_colour = self.field_background
            text_colour = self.field_disabled_item_text

        dc.set_text_colour(text_colour)
        dc.set_fill_colour(fill_colour)
        dc.pixel_view.draw_filled_rectangle(fill[:2], fill[2:])
        text_x = position[0] + self.text_inset - 1
        text_left = dc.rect_to_view_pixels((text_x, position[1]), size)[0]
        fill_x, fill_y, fill_width, fill_height = fill
        dc.pixel_view.draw_text_centred(
            item.text, (text_left, fill_y), (fill_x + fill_width - text_left, fill_height)
        )

    def paint_button(
        self,
        dc: DrawingContext,
        position: Position,
        size: Size,
        *,
        enabled: bool,
        pressed: bool,
        hover: bool = False,
    ) -> None:
        """A button: the flat look with its gradient (BUTTON_STYLE), pressed while pressed, and
        the hover gradient under the pointer."""
        self.paint_flat_box(
            dc,
            size,
            BUTTON_STYLE,
            enabled=enabled,
            pressed=enabled and pressed,
            hover=hover,
            position=position,
        )

    def paint_segment(
        self,
        dc: DrawingContext,
        position: Position,
        size: Size,
        pressed: bool,
        square: tuple[bool, bool],
        *,
        enabled: bool,
    ) -> None:
        """A segment of a segmented choice: a button, pressed in while chosen, also when disabled,
        with square corners on the sides where it meets another (left, right)."""
        if pressed:
            image = self._image("Widgets/button-pressed.9p.png")
        elif enabled:
            image = self._image("Widgets/button.9p.png")
        else:
            image = self._image("Widgets/button_disabled.9p.png")
        dc.draw_image_stretched(image, position, size, square=square)

    def paint_menu_arrow(
        self, dc: DrawingContext, position: Position, size: Size, *, enabled: bool
    ) -> None:
        """The arrow of a choice's button or a menu button, centred in the rectangle."""
        if enabled:
            icon = self._image("Widgets/choice-arrow.png")
        else:
            icon = self._image("Widgets/choice-arrow-disabled.png")
        x = position[0] + (size[0] - icon.width) // 2
        y = position[1] + (size[1] - icon.height) // 2
        dc.draw_image_scaled(icon, (x, y))


_default_theme = Theme()


def get_default_theme() -> Theme:
    """The theme of a widget that has none of its own and is in no window that has one."""
    return _default_theme


def set_default_theme(theme: Theme) -> None:
    """Sets the default theme: every window is laid out and painted again (as for a new scale)."""
    global _default_theme
    if theme is _default_theme:
        return
    _default_theme = theme
    from .windowmanager import WindowManager

    WindowManager.get().restyle_windows()


class DarkTheme(Theme):
    """fsgui's generic look in a dark colour scheme: the same metrics and drawing, light text on
    dark greys with a faint cool cast, and buttons and menu arrows drawn in code (the button images
    are made for a light background)."""

    text: TColour = (0xE8, 0xE9, 0xEB, 0xFF)
    disabled_text: TColour = (0x73, 0x76, 0x7C, 0xFF)
    window_background: TColour = (0x20, 0x22, 0x25, 0xFF)
    # Lighter than the light theme's: that plum barely stands out from dark surfaces.
    accent: TColour = (0x8B, 0x40, 0x96, 0xFF)
    accent_foreground: TColour = (0xD6, 0xA6, 0xDD, 0xFF)

    @property
    def text_selection(self) -> TColour:
        return mixed(self.field_background, self.accent, 0.45)

    title_bar_unfocused: TColour = (0x2F, 0x31, 0x36, 0xFF)
    window_outline_unfocused: TColour = (0x10, 0x10, 0x12, 0xFF)
    title_button_hover: TColour = (0x3E, 0x42, 0x48, 0xFF)
    title_button_pressed: TColour = (0x4B, 0x4F, 0x56, 0xFF)
    selection_text: TColour = Colour.WHITE
    field_text: TColour = (0xDC, 0xDE, 0xE1, 0xFF)
    field_disabled_item_text: TColour = (0x73, 0x76, 0x7C, 0xFF)
    field_background: TColour = (0x2D, 0x2F, 0x33, 0xFF)
    field_inset: TColour = (0x27, 0x29, 0x2D, 0xFF)
    field_outline: TColour = (0x4E, 0x52, 0x58, 0xFF)
    field_disabled_background: TColour = (0x26, 0x27, 0x2A, 0xFF)
    field_disabled_outline: TColour = (0x3A, 0x3C, 0x41, 0xFF)
    # Darker than the field inside its top and left edges, as the light theme's shade is.
    field_shade: TColour = (0x27, 0x29, 0x2C, 0xFF)
    field_shade_inner: TColour = (0x2A, 0x2C, 0x30, 0xFF)
    field_corner: TColour = (0x39, 0x3C, 0x40, 0xFF)
    field_corner_inner: TColour = (0x40, 0x42, 0x47, 0xFF)
    text_selection_inactive: TColour = (0x3E, 0x40, 0x45, 0xFF)
    placeholder_text: TColour = (0x73, 0x76, 0x7C, 0xFF)
    check_mark: TColour = (0xD2, 0xD4, 0xD8, 0xFF)
    check_mark_disabled: TColour = (0x5E, 0x61, 0x67, 0xFF)
    slider_stop: TColour = (0x73, 0x76, 0x7C, 0xFF)
    flat_outline: TColour = (0x50, 0x54, 0x5B, 0xFF)
    flat_text: TColour = (0xE5, 0xE6, 0xE9, 0xFF)
    flat_background: TColour = (0x2D, 0x2F, 0x33, 0xFF)
    flat_pressed: TColour = (0x38, 0x3B, 0x41, 0xFF)
    flat_disabled_background: TColour = (0x26, 0x28, 0x2C, 0xFF)
    flat_disabled_outline: TColour = (0x39, 0x3B, 0x40, 0xFF)
    # REVIEW: Stand-ins: only the light theme's gradient is designed.
    flat_gradient: tuple[TColour, TColour] = ((0x35, 0x37, 0x3B, 0xFF), (0x2D, 0x2F, 0x33, 0xFF))
    flat_gradient_hover: tuple[TColour, TColour] = (
        (0x3B, 0x3D, 0x42, 0xFF),
        (0x33, 0x35, 0x39, 0xFF),
    )
    flat_highlight: TColour = (0x40, 0x43, 0x48, 0xFF)
    scroll_thumb: TColour = (0x50, 0x54, 0x5B, 0xFF)
    scroll_thumb_hover: TColour = (0x60, 0x64, 0x6B, 0xFF)
    scroll_thumb_active: TColour = (0x80, 0x84, 0x8B, 0xFF)
    scroll_track: TColour = (0x2D, 0x2F, 0x33, 0xFF)
    progress_track: TColour = (0x3A, 0x3C, 0x41, 0xFF)
    menu_outline: TColour = (0x56, 0x59, 0x60, 0xFF)
    menu_background: TColour = (0x2D, 0x2F, 0x33, 0xFF)
    menu_text: TColour = (0xE5, 0xE6, 0xE9, 0xFF)
    menu_disabled_text: TColour = (0x73, 0x76, 0x7C, 0xFF)
    menu_highlight: TColour = (0x3E, 0x42, 0x48, 0xFF)
    menu_separator: TColour = (0x3A, 0x3C, 0x41, 0xFF)

    # A button drawn in code: its box, pressed, disabled, its outline and disabled outline, and the
    # menu arrow (a chevron) and while disabled.
    button_background: TColour = (0x37, 0x39, 0x3E, 0xFF)
    button_pressed: TColour = (0x2A, 0x2C, 0x30, 0xFF)
    button_disabled_background: TColour = (0x28, 0x2A, 0x2E, 0xFF)
    button_outline: TColour = (0x54, 0x58, 0x5E, 0xFF)
    button_disabled_outline: TColour = (0x3A, 0x3C, 0x41, 0xFF)
    arrow: TColour = (0xCB, 0xCE, 0xD2, 0xFF)
    arrow_disabled: TColour = (0x5E, 0x61, 0x67, 0xFF)
    # The drawn button's corner radius, in design units.
    button_radius: float = CONTROL_RADIUS

    def _paint_drawn_button(
        self,
        dc: DrawingContext,
        position: Position,
        size: Size,
        *,
        enabled: bool,
        pressed: bool,
        square: tuple[bool, bool] = (False, False),
    ) -> None:
        """A button's box in its outline, antialiased, with square corners on the sides square
        names (left, right)."""
        x, y, width, height = dc.rect_to_view_pixels(position, size)
        unit = dc.design_line_to_pixels(1)
        radius = self.button_radius * dc.scale
        left = 0 if square[0] else radius
        right = 0 if square[1] else radius
        radii = (left, right, right, left)
        pixels = dc.pixel_view
        if not enabled and not pressed:
            outline, fill = self.button_disabled_outline, self.button_disabled_background
        else:
            outline = self.button_outline if enabled else self.button_disabled_outline
            fill = self.button_pressed if pressed else self.button_background
        dc.set_fill_colour(outline)
        pixels.fill_path(Path().rounded_rectangle(x, y, width, height, radii))
        inner = tuple(max(r - unit, 0) for r in radii)
        dc.set_fill_colour(fill)
        pixels.fill_path(
            Path().rounded_rectangle(x + unit, y + unit, width - 2 * unit, height - 2 * unit, inner)
        )

    def paint_button(
        self,
        dc: DrawingContext,
        position: Position,
        size: Size,
        *,
        enabled: bool,
        pressed: bool,
        hover: bool = False,
    ) -> None:
        self._paint_drawn_button(dc, position, size, enabled=enabled, pressed=enabled and pressed)

    def paint_segment(
        self,
        dc: DrawingContext,
        position: Position,
        size: Size,
        pressed: bool,
        square: tuple[bool, bool],
        *,
        enabled: bool,
    ) -> None:
        self._paint_drawn_button(
            dc, position, size, enabled=enabled, pressed=pressed, square=square
        )

    def paint_menu_arrow(
        self, dc: DrawingContext, position: Position, size: Size, *, enabled: bool
    ) -> None:
        self.paint_chevron(dc, position, size, self.arrow if enabled else self.arrow_disabled)
