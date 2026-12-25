"""The hint pill, a notice that points at what it is about (the Kickstart hint's,
app/kickstarthint.py, and the alpha pill, app/alphapill.py): one line, a title in bold and the
rest of the text, between a warning sign and a close button, on the notice colours, with a tail
pointing down or up at a point.

Its window is the pill, translucent for its fully rounded ends, with a rounded shadow drawn by
fsapp and its tail an adornment in front of it (fsuae/gui/tail.py); neither takes clicks, so a
press beside the pill or on its tail goes to what is under it. It cannot take the keyboard focus.
The text is a button with an action (a click on it, not on the close button), or plain.

It is as long as its text needs, but no longer than the client area allows with EDGE_MARGIN on
both sides; then the text is cut short with an ellipsis before the close button, and the whole
text kept for a tooltip."""

import math
import os
from collections.abc import Callable

from fsapp.api.surface.v1 import Band
from fsgui.borderlesswindow import BorderlessWindow
from fsgui.button import CustomButton
from fsgui.font import Font, FontWeight
from fsgui.image import Image
from fsgui.path import Path
from fsgui.resources import get_images_dirs
from fsgui.scale import scaled
from fsgui.theme import BoxShadow
from fsgui.types import TColour
from fsgui.widget import Widget
from fsgui.windowmanager import WindowManager, get_client_size
from fsuae.gui.tail import TAIL_SIZE, TILE_GAP, Tail, TailDirection
from fsuae.gui.theme import fsuae_theme

# In design units. The pill: its height (its ends fully rounded), its padding left and right, and
# the gap between its parts.
HEIGHT = 36
PADDING_LEFT = 12
PADDING_RIGHT = 6
GAP = 8
# The warning sign (Dock/Hint-warning.svg, 16 units with strokes of 1.8) and the close button (its
# square, and its X: Dock/Hint-close.svg, 10 units with strokes of 1.6).
ICON_SIZE = 16
CLOSE_SIZE = 24
CLOSE_ICON_SIZE = 10
FOCUS_RING_WIDTH = 2
# The least space between the pill and the client area's left and right edges.
EDGE_MARGIN = 8
# The shadow, as CSS's box-shadow: 0 8px 22px at this alpha (of the theme's shadow colour), its
# corners rounded as the pill's ends.
SHADOW_ALPHA = 0.2
SHADOW_OFFSET = 8
SHADOW_BLUR = 22

TITLE_FONT = Font("Inter/Inter", 13, FontWeight.BOLD)
TEXT_FONT = Font("Inter/Inter", 13)
ELLIPSIS = "…"


def elided(text: str, width: int, measure: Callable[[str], int]) -> str:
    """The text, or as much of it as fits in width pixels followed by an ellipsis (with measure
    giving a text's width in pixels); only the ellipsis if nothing more fits."""
    if measure(text) <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if measure(text[:middle].rstrip() + ELLIPSIS) <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + ELLIPSIS


class DismissButton(CustomButton):
    """The pill's close button: the X, with a round background under the pointer and pressed, and
    the focus ring while its owner makes it a focus stop with the ring (the Kickstart hint's in the
    dock's focus ring)."""

    def __init__(self, parent: Widget, name: str, on_activate: Callable[[], None]) -> None:
        super().__init__(on_activate=on_activate, parent=parent, size=(CLOSE_SIZE, CLOSE_SIZE))
        self.name = name
        self.accessible_name = "Dismiss"
        self.tooltip = "Dismiss"
        self.focus_ring = False
        self._icon_path = find_image("Dock/Hint-close.svg")
        self._icons: dict[tuple[int, TColour], Image] = {}

    def describe_text(self) -> str:
        return self.accessible_name

    def set_focus_ring(self, focus_ring: bool) -> None:
        if focus_ring != self.focus_ring:
            self.focus_ring = focus_ring
            self.refresh()

    def on_paint(self) -> None:
        theme = fsuae_theme(self.theme)
        dc = self.create_dc()
        radius = CLOSE_SIZE / 2
        if self.is_mouse_hovering():
            pressed = self.is_mouse_pressed()
            dc.set_fill_colour(theme.notice_close_pressed if pressed else theme.notice_close_hover)
            dc.fill_path(Path().circle(radius, radius, radius))
        if self.focus_ring:
            inset = FOCUS_RING_WIDTH / 2
            dc.stroke_path(
                Path().circle(radius, radius, radius - inset),
                FOCUS_RING_WIDTH,
                colour=theme.accent_foreground,
            )
        view = dc.pixel_view
        width, height = int(view.size[0]), int(view.size[1])
        pixels = scaled(CLOSE_ICON_SIZE)
        view.draw_image(
            _tinted(self._icons, self._icon_path, pixels, theme.notice_text),
            ((width - pixels) // 2, (height - pixels) // 2),
        )


class PillText(CustomButton):
    """The pill's sign and text as a button, which the pill draws."""

    def __init__(self, parent: Widget, name: str, on_activate: Callable[[], None]) -> None:
        super().__init__(on_activate=on_activate, parent=parent)
        self.name = name

    def on_paint(self) -> None:
        pass


class HintPill(BorderlessWindow):
    """The pill, its widgets named <name>-text and <name>-dismiss. Its owner sets the text
    (set_text) and places it (place), and shows and hides it."""

    # A press neither raises it nor takes the focus.
    raise_on_press = False

    def __init__(
        self,
        title: str,
        name: str,
        dismiss: Callable[[], None],
        *,
        on_activate: Callable[[], None] | None = None,
        tail: TailDirection = TailDirection.DOWN,
        band: Band = Band.PANEL,
    ) -> None:
        super().__init__(title, size=(100, HEIGHT), band=band)
        self.get_surface().set_translucent(True)
        self.set_focusable(False)
        self.title = ""
        self.text = ""
        # The tail's centre, from the pill's left edge (where it points).
        self.tail_x = 0.0
        self._direction = tail
        self._tail = Tail(self, tail)
        self.text_button = (
            PillText(self, f"{name}-text", on_activate) if on_activate is not None else None
        )
        self.dismiss_button = DismissButton(self, f"{name}-dismiss", dismiss)
        # For a tooltip while the text is cut short (fsgui has no tooltips yet).
        self.tooltip = ""
        self._icon_path = find_image("Dock/Hint-warning.svg")
        self._icons: dict[tuple[int, TColour], Image] = {}
        self.on(WindowManager.get().default_theme_changed, self.mark_dirty)

    def set_text(self, title: str, text: str) -> None:
        """The title, in bold, and the rest of the text after it."""
        if (title, text) != (self.title, self.text):
            self.title, self.text = title, text
            self.mark_dirty()

    def pill_width(self) -> float:
        """The width the whole text needs."""
        text_width = TITLE_FONT.measure_text(self.title)[0] + TEXT_FONT.measure_text(self.text)[0]
        return math.ceil(
            PADDING_LEFT + ICON_SIZE + GAP + text_width + GAP + CLOSE_SIZE + PADDING_RIGHT
        )

    def place(self, aim_x: float, aim_y: float, gap: float = TILE_GAP) -> None:
        """Points the tail at aim_x, aim_y (client area design units): the pill's edge facing it
        (the bottom edge for a downward tail, the top edge for an upward one) gap from aim_y,
        centred on aim_x but kept in the client area, the tail on the straight part of its edge
        and as near aim_x as that allows."""
        client_width, _ = get_client_size()
        width = min(self.pill_width(), max(client_width - 2 * EDGE_MARGIN, 0))
        left = aim_x - width / 2
        left = max(min(left, client_width - EDGE_MARGIN - width), EDGE_MARGIN)
        if self._direction == TailDirection.DOWN:
            top = aim_y - gap - HEIGHT
        else:
            top = aim_y + gap
        lowest = HEIGHT / 2 + TAIL_SIZE / 2
        self.tail_x = max(min(aim_x - left, width - lowest), lowest)
        size = (width, HEIGHT)
        if self.get_size() != size:
            self.set_size(size)
        position = (left, top)
        if self.get_position() != position:
            self.move(position)
        self.mark_dirty()

    def on_resize(self) -> None:
        close_x = self.get_size()[0] - PADDING_RIGHT - CLOSE_SIZE
        self.dismiss_button.set_position((close_x, (HEIGHT - CLOSE_SIZE) / 2))
        if self.text_button is not None:
            self.text_button.set_position((0, 0))
            self.text_button.set_size((close_x, HEIGHT))

    def get_shadow(self) -> BoxShadow | None:
        return BoxShadow(
            offset=(0, SHADOW_OFFSET),
            blur=SHADOW_BLUR,
            colour=fsuae_theme(self.theme).shadow,
            alpha=SHADOW_ALPHA,
            corner_radius=HEIGHT / 2,
        )

    def on_paint(self) -> None:
        theme = fsuae_theme(self.theme)
        dc = self.create_window_dc()
        dc.set_fill_colour((0, 0, 0, 0))
        dc.draw_filled_rectangle((0, 0), self.get_window_size())
        width = self.get_size()[0]
        radius = HEIGHT / 2
        dc.set_fill_colour(theme.notice_outline)
        dc.fill_path(Path().rounded_rectangle(0, 0, width, HEIGHT, (radius,) * 4))
        dc.set_fill_colour(theme.notice_background)
        inner = radius - 1
        dc.fill_path(Path().rounded_rectangle(1, 1, width - 2, HEIGHT - 2, (inner,) * 4))
        self._tail.update(self.tail_x, theme.notice_outline, theme.notice_background)

        view = dc.pixel_view
        _, view_top, _, view_height = dc.rect_to_view_pixels((0, 0), (width, HEIGHT))
        icon_x, _, icon_pixels, _ = dc.rect_to_view_pixels(
            (PADDING_LEFT, 0), (ICON_SIZE, ICON_SIZE)
        )
        view.draw_image(
            _tinted(self._icons, self._icon_path, icon_pixels, theme.notice_icon),
            (icon_x, view_top + (view_height - icon_pixels) // 2),
        )
        # Both runs on one baseline, their capitals centred in the pill.
        title_font, text_font = TITLE_FONT.font, TEXT_FONT.font
        cap_height, text_baseline = text_font.vertical_metrics()
        _, title_baseline = title_font.vertical_metrics()
        baseline = view_top + (view_height - cap_height) // 2 + cap_height
        text_x = icon_x + icon_pixels + scaled(GAP)
        close_x, _, _, _ = dc.rect_to_view_pixels(self.dismiss_button.get_position(), (0, 0))
        available = max(close_x - scaled(GAP) - text_x, 0)

        title_width = title_font.measure(self.title)[0]
        if width >= self.pill_width():
            title, text = self.title, self.text
        elif title_width + text_font.measure(ELLIPSIS)[0] <= available:
            title = self.title
            text = elided(self.text, available - title_width, lambda s: text_font.measure(s)[0])
        else:
            title = elided(self.title, available, lambda s: title_font.measure(s)[0])
            text = ""
        self.tooltip = "" if (title, text) == (self.title, self.text) else self.title + self.text

        view.set_text_colour(theme.notice_text)
        view.set_font(TITLE_FONT)
        view.draw_text(title, (text_x, baseline - title_baseline))
        if text:
            view.set_font(TEXT_FONT)
            view.draw_text(text, (text_x + title_font.measure(title)[0], baseline - text_baseline))


def _tinted(
    icons: dict[tuple[int, TColour], Image], path: str, pixels: int, colour: TColour
) -> Image:
    key = (pixels, colour)
    icon = icons.get(key)
    if icon is None:
        icon = Image.from_svg(path, (pixels, pixels)).tint(*colour)
        icons[key] = icon
    return icon


def find_image(name: str) -> str:
    for images_dir in get_images_dirs():
        path = os.path.join(images_dir, name)
        if os.path.exists(path):
            return path
    raise FileNotFoundError(name)
