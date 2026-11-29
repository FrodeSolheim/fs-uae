"""fsgui's look: a theme gives the widgets and windows their colours, metrics and painting, and the
widgets keep their behaviour, state and layout logic. Theme is fsgui's generic default; a program
subclasses it and overrides only what differs. A widget finds its theme through the tree
(Widget.theme): its own, else its parent's, else its window's (a child or popup window's parent
window's), else the default theme (get_default_theme)."""

import math
from collections.abc import Callable
from dataclasses import dataclass

from .drawingcontext import DrawingContext
from .image import Image
from .item import Item
from .path import Path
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


def faded(colour: TColour, opacity: float, background: TColour) -> TColour:
    """The colour drawn at opacity over an opaque background."""
    return (
        round(colour[0] * opacity + background[0] * (1 - opacity)),
        round(colour[1] * opacity + background[1] * (1 - opacity)),
        round(colour[2] * opacity + background[2] * (1 - opacity)),
        0xFF,
    )


@dataclass(frozen=True)
class FlatStyle:
    """The flat look of a button, a choice or a segmented choice: a box in a thin outline with
    rounded corners, and a vector chevron, instead of the button images. Its colours are the
    theme's (Theme.flat_outline and its siblings) unless the style gives its own."""

    height: float = 32
    # The outline's and the text's colour (None: the theme's).
    outline: ThemeColour | None = None
    radius: float = 2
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


@dataclass(frozen=True)
class BoxShadow:
    """A shadow under a box, as CSS's box-shadow: the offset (x, y) and the blur in design units,
    and the colour (RGB) at alpha (0 to 1). A blur of b is a Gaussian with a standard deviation of
    b / 2, reaching b beyond the offset box."""

    offset: tuple[float, float] = (0, 12)
    blur: float = 30
    colour: tuple[int, int, int] = (0x14, 0x1C, 0x2D)
    alpha: float = 0.25

    def margins(self) -> tuple[float, float, float, float]:
        """How far the shadow reaches beyond the box (top, right, bottom, left)."""
        dx, dy = self.offset
        blur = self.blur
        return (max(blur - dy, 0), max(blur + dx, 0), max(blur + dy, 0), max(blur - dx, 0))


@dataclass(frozen=True)
class MenuStyle:
    """A menu's own look, instead of a choice's list look: items of item_height in a box with an
    outline, padding inside the outline, and a shadow outside it (the menu's window is translucent,
    and larger by the shadow's margins). Its colours are the theme's (Theme.menu_outline and its
    siblings); the highlighted item (the pointer's, or navigation's) is filled with
    Theme.menu_highlight."""

    item_height: float = 32
    padding: float = 4
    text_left: float = 12
    text_right: float = 12
    min_width: float = 200
    shadow: BoxShadow | None = BoxShadow()


class Theme:
    """fsgui's generic look. Colours are roles (what something is), not uses; metrics are in design
    units. The paint_* methods draw with a DrawingContext, in its units, so that they follow
    fsgui/scale.py's edge rounding and line rule as a widget does."""

    # --- Metrics ---

    # The height of a control: a button, a choice, a text field, a check box's row, a slider, a
    # segmented choice and an icon button (as wide as it is high).
    control_height: float = 28
    # The space beside a button's text.
    control_padding: float = 16
    # Where text starts inside a field (a text field, a choice, a list's items), from its edge.
    text_inset: float = 6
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

    # --- Colours ---

    # Text, and disabled text.
    text: TColour = Colour.BLACK
    disabled_text: TColour = Colour.GREY_88
    # The background of a window that has none of its own.
    window_background: TColour = (0xE4, 0xE4, 0xE4, 0xFF)
    # A decorated window's title bar and border, and the outline around them, while the window has
    # keyboard focus (focused) and not.
    title_bar_focused: TColour = (0x3F, 0x67, 0xAD, 0xFF)
    title_bar_unfocused: TColour = (0xD5, 0xDA, 0xE2, 0xFF)
    window_outline_focused: TColour = (0x1D, 0x45, 0x8B, 0xFF)
    window_outline_unfocused: TColour = (0x55, 0x33, 0x66, 0xFF)
    # A title bar button under the pointer, and pressed, on a light title bar (on a dark one, the
    # bar's colour lightened).
    title_button_hover: TColour = (0xDD, 0xDD, 0xDD, 0xFF)
    title_button_pressed: TColour = (0xEE, 0xEE, 0xEE, 0xFF)
    # A chosen item (in a list view, a choice's menu or a segmented choice), and its text.
    selection: TColour = (0x3F, 0x67, 0xAD, 0xFF)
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
    field_shade_inner: TColour = (0xF6, 0xF6, 0xF6, 0xFF)
    field_corner: TColour = (0xD2, 0xD2, 0xD2, 0xFF)
    field_corner_inner: TColour = (0xCC, 0xCC, 0xCC, 0xFF)
    # An edited text field: its outline while it has focus (in a focused window), the caret, the
    # selection's background (while the window has keyboard focus, and while it does not), and the
    # placeholder's text (in an empty field).
    focus_outline: TColour = (0x3F, 0x67, 0xAD, 0xFF)
    caret: TColour = (0x3F, 0x67, 0xAD, 0xFF)
    text_selection: TColour = (0xB8, 0xCE, 0xF2, 0xFF)
    text_selection_inactive: TColour = (0xDD, 0xDF, 0xE3, 0xFF)
    placeholder_text: TColour = Colour.GREY_99
    # A check box's mark, and while disabled.
    check_mark: TColour = Colour.GREY_33
    check_mark_disabled: TColour = Colour.GREY_AA
    # A slider's stops (while disabled, the field's disabled outline).
    slider_stop: TColour = Colour.GREY_99
    # The flat look (FlatStyle): the outline, the text, the box, the box while pressed, and the
    # disabled box's background and outline (its text is disabled_text).
    flat_outline: TColour = (0xAA, 0xB1, 0xBD, 0xFF)
    flat_text: TColour = (0x1C, 0x22, 0x30, 0xFF)
    flat_background: TColour = Colour.WHITE
    flat_pressed: TColour = (0xE6, 0xEA, 0xF1, 0xFF)
    flat_disabled_background: TColour = (0xF3, 0xF4, 0xF6, 0xFF)
    flat_disabled_outline: TColour = (0xD3, 0xD7, 0xDE, 0xFF)
    # A scroll area's thumb.
    scroll_thumb: TColour = (0xAA, 0xB1, 0xBD, 0xFF)
    # A menu in its own style (MenuStyle): the outline, the box, the text, a disabled item's text,
    # and the highlighted item.
    menu_outline: TColour = (0x7D, 0x85, 0x94, 0xFF)
    menu_background: TColour = Colour.WHITE
    menu_text: TColour = (0x1C, 0x22, 0x30, 0xFF)
    menu_disabled_text: TColour = (0x9A, 0xA0, 0xAA, 0xFF)
    menu_highlight: TColour = (0xD5, 0xDA, 0xE2, 0xFF)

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
            return self.flat_background
        return self.flat_disabled_background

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
        """A field's box (fields' colours) with an outline, a shade inside its top and left edges
        and softened corners, each a line of one design unit, drawn in pixels. Sets the context's
        text colour to text, or disabled text."""
        x1, y1, width, height = dc.rect_to_view_pixels(position, size)
        unit = dc.design_line_to_pixels(1)
        # Where the right and bottom edges' last lines start.
        x2 = x1 + width - unit
        y2 = y1 + height - unit
        pixels = dc.pixel_view

        if enabled:
            dc.set_text_colour(self.text)
            dc.set_pen_colour(self.field_outline)
            dc.set_fill_colour(self.field_background)
        else:
            dc.set_text_colour(self.disabled_text)
            dc.set_pen_colour(self.field_disabled_outline)
            dc.set_fill_colour(self.field_disabled_background)

        pixels.draw_filled_rectangle_with_outline((x1, y1), (width, height), unit)

        if enabled:
            # A subtle shade.
            dc.set_fill_colour(self.field_shade)
            pixels.draw_filled_rectangle((x1 + unit, y1 + unit), (width - 2 * unit, unit))
            pixels.draw_filled_rectangle((x1 + unit, y1 + 2 * unit), (unit, height - 3 * unit))

            dc.set_fill_colour(self.field_shade_inner)
            pixels.draw_filled_rectangle((x1 + 2 * unit, y1 + 2 * unit), (width - 3 * unit, unit))
            pixels.draw_filled_rectangle((x1 + 2 * unit, y1 + 3 * unit), (unit, height - 4 * unit))

        # The corners.
        dc.set_fill_colour(self.field_corner)
        for point in [(x1, y1), (x2, y1), (x1, y2), (x2, y2)]:
            pixels.draw_filled_rectangle(point, (unit, unit))

        dc.set_fill_colour(self.field_corner_inner)
        for point in [
            (x1 + unit, y1 + unit),
            (x2 - unit, y1 + unit),
            (x1 + unit, y2 - unit),
            (x2 - unit, y2 - unit),
        ]:
            pixels.draw_filled_rectangle(point, (unit, unit))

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
    ) -> None:
        """A flat box filling size: its outline (a line) with rounded corners, antialiased, and the
        box inside it (flat_fill_colour; flat_pressed when pressed). For a box that is part of a
        group (a split button), corners says which corners are rounded (top left, top right,
        bottom right, bottom left) and sides which sides have the outline (top, right, bottom,
        left)."""
        x, y, width, height = dc.rect_to_view_pixels((0, 0), size)
        unit = dc.design_line_to_pixels(1)
        radius = style.radius * dc.scale
        inner_radius = max(radius - unit, 0)
        pixels = dc.pixel_view
        dc.set_fill_colour(self.flat_outline_colour(style, enabled))
        radii = tuple(radius if rounded else 0 for rounded in corners)
        pixels.fill_path(Path().rounded_rectangle(x, y, width, height, radii))
        dc.set_fill_colour(self.flat_pressed if pressed else self.flat_fill_colour(style, enabled))
        top, right, bottom, left = (unit if side else 0 for side in sides)
        inside = (x + left, y + top, width - left - right, height - top - bottom)
        inner_radii = tuple(inner_radius if rounded else 0 for rounded in corners)
        pixels.fill_path(Path().rounded_rectangle(*inside, inner_radii))

    def paint_box_shadow(
        self, dc: DrawingContext, position: Position, size: Size, shadow: BoxShadow
    ) -> None:
        """The shadow of the box at position and size: rectangles from the blur's outer edge
        inwards, rounded as far as they reach beyond the box, each adding to the alpha so that it
        follows the Gaussian's falloff from the offset box's edges."""
        x = position[0] + shadow.offset[0]
        y = position[1] + shadow.offset[1]
        width, height = size
        sigma = shadow.blur / 2
        layers = max(round(shadow.blur / 2), 1)
        step = 2 * shadow.blur / layers
        covered = 0.0
        for layer in range(layers):
            # How far the rectangle reaches beyond the box (negative: inside it).
            spread = shadow.blur - (layer + 0.5) * step
            target = shadow.alpha * 0.5 * math.erfc(spread / (sigma * math.sqrt(2)))
            alpha = 1 - (1 - target) / (1 - covered)
            covered = target
            w = width + 2 * spread
            h = height + 2 * spread
            if w <= 0 or h <= 0 or alpha <= 0:
                continue
            radius = min(max(spread, 0), w / 2, h / 2)
            dc.set_fill_colour((*shadow.colour, round(alpha * 255)))
            dc.fill_path(Path().rounded_rectangle(x - spread, y - spread, w, h, (radius,) * 4))

    def paint_styled_menu(
        self,
        dc: DrawingContext,
        items: list[Item],
        box: tuple[float, float, float, float],
        style: MenuStyle,
        highlighted: int | None,
    ) -> None:
        """A menu in its own style in a translucent window: the shadow around the box (x, y, width,
        height), the box in its outline, and the items inside its padding, the highlighted one
        filled."""
        x, y, width, height = box
        dc.set_fill_colour((0, 0, 0, 0))
        dc.draw_filled_rectangle((0, 0), dc.size)
        if style.shadow is not None:
            self.paint_box_shadow(dc, (x, y), (width, height), style.shadow)
        dc.set_pen_colour(self.menu_outline)
        dc.set_fill_colour(self.menu_background)
        dc.draw_filled_rectangle_with_outline((x, y), (width, height))
        inset = 1 + style.padding
        item_width = width - 2 * inset
        text_width = item_width - style.text_left - style.text_right
        for i, item in enumerate(items):
            item_y = y + inset + i * style.item_height
            if i == highlighted and item.enabled:
                dc.set_fill_colour(self.menu_highlight)
                dc.draw_filled_rectangle((x + inset, item_y), (item_width, style.item_height))
            dc.set_text_colour(self.menu_text if item.enabled else self.menu_disabled_text)
            dc.draw_text_centred(
                item.text,
                (x + inset + style.text_left, item_y),
                (text_width, style.item_height),
                elide=True,
            )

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
        self, dc: DrawingContext, position: Position, size: Size, *, enabled: bool, pressed: bool
    ) -> None:
        """A button (its 9-patch image), pressed in while pressed."""
        if enabled:
            if pressed:
                image = self._image("Widgets/button-pressed.9p.png")
            else:
                image = self._image("Widgets/button.9p.png")
        else:
            image = self._image("Widgets/button_disabled.9p.png")
        dc.draw_image_stretched(image, position, size)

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
    dark greys with a blue cast, and buttons and menu arrows drawn in code (the button images are
    made for a light background)."""

    text: TColour = (0xE6, 0xE8, 0xEC, 0xFF)
    disabled_text: TColour = (0x6E, 0x75, 0x81, 0xFF)
    window_background: TColour = (0x1E, 0x21, 0x27, 0xFF)
    title_bar_focused: TColour = (0x35, 0x5A, 0x9C, 0xFF)
    title_bar_unfocused: TColour = (0x2B, 0x30, 0x39, 0xFF)
    window_outline_focused: TColour = (0x1B, 0x33, 0x5E, 0xFF)
    window_outline_unfocused: TColour = (0x0E, 0x10, 0x14, 0xFF)
    title_button_hover: TColour = (0x3A, 0x40, 0x4C, 0xFF)
    title_button_pressed: TColour = (0x46, 0x4D, 0x5B, 0xFF)
    selection: TColour = (0x3F, 0x67, 0xAD, 0xFF)
    selection_text: TColour = Colour.WHITE
    field_text: TColour = (0xDA, 0xDD, 0xE3, 0xFF)
    field_disabled_item_text: TColour = (0x6E, 0x75, 0x81, 0xFF)
    field_background: TColour = (0x2A, 0x2E, 0x36, 0xFF)
    field_outline: TColour = (0x4A, 0x50, 0x5C, 0xFF)
    field_disabled_background: TColour = (0x23, 0x26, 0x2D, 0xFF)
    field_disabled_outline: TColour = (0x36, 0x3B, 0x45, 0xFF)
    # Darker than the field inside its top and left edges, as the light theme's shade is.
    field_shade: TColour = (0x24, 0x28, 0x2F, 0xFF)
    field_shade_inner: TColour = (0x27, 0x2B, 0x33, 0xFF)
    field_corner: TColour = (0x36, 0x3B, 0x44, 0xFF)
    field_corner_inner: TColour = (0x3C, 0x41, 0x4B, 0xFF)
    focus_outline: TColour = (0x5A, 0x82, 0xC8, 0xFF)
    caret: TColour = (0x7F, 0xA6, 0xE8, 0xFF)
    text_selection: TColour = (0x2F, 0x4C, 0x7E, 0xFF)
    text_selection_inactive: TColour = (0x3A, 0x3F, 0x49, 0xFF)
    placeholder_text: TColour = (0x6E, 0x75, 0x81, 0xFF)
    check_mark: TColour = (0xD0, 0xD4, 0xDA, 0xFF)
    check_mark_disabled: TColour = (0x5A, 0x60, 0x6B, 0xFF)
    slider_stop: TColour = (0x6E, 0x75, 0x81, 0xFF)
    flat_outline: TColour = (0x4B, 0x52, 0x60, 0xFF)
    flat_text: TColour = (0xE3, 0xE6, 0xEB, 0xFF)
    flat_background: TColour = (0x2A, 0x2E, 0x36, 0xFF)
    flat_pressed: TColour = (0x34, 0x3A, 0x45, 0xFF)
    flat_disabled_background: TColour = (0x24, 0x27, 0x2E, 0xFF)
    flat_disabled_outline: TColour = (0x35, 0x3A, 0x44, 0xFF)
    scroll_thumb: TColour = (0x4B, 0x52, 0x60, 0xFF)
    menu_outline: TColour = (0x50, 0x57, 0x66, 0xFF)
    menu_background: TColour = (0x2A, 0x2E, 0x36, 0xFF)
    menu_text: TColour = (0xE3, 0xE6, 0xEB, 0xFF)
    menu_disabled_text: TColour = (0x6E, 0x75, 0x81, 0xFF)
    menu_highlight: TColour = (0x3A, 0x40, 0x4C, 0xFF)

    # A button drawn in code: its box, pressed, disabled, its outline and disabled outline, and the
    # menu arrow (a chevron) and while disabled.
    button_background: TColour = (0x33, 0x38, 0x42, 0xFF)
    button_pressed: TColour = (0x27, 0x2B, 0x33, 0xFF)
    button_disabled_background: TColour = (0x26, 0x29, 0x30, 0xFF)
    button_outline: TColour = (0x4F, 0x56, 0x63, 0xFF)
    button_disabled_outline: TColour = (0x36, 0x3B, 0x45, 0xFF)
    arrow: TColour = (0xC8, 0xCD, 0xD5, 0xFF)
    arrow_disabled: TColour = (0x5A, 0x60, 0x6B, 0xFF)
    # The drawn button's corner radius, in design units.
    button_radius: float = 3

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
        self, dc: DrawingContext, position: Position, size: Size, *, enabled: bool, pressed: bool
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
