"""The drop panel: a soft panel in the middle of the workspace that invites the user to drop a game
or disk on FS-UAE's window. It shows FS-UAE's icon, a title and the kinds of files a drop plays
(fsuae/playable.py's PLAYABLE, their extensions in a monospaced font). It has no buttons: a drop
anywhere on the window goes to the workspace (app/dropfiles.py), and the panel is only the cue.

It is a translucent top-level in the background band, like the icons on the backdrop: above the
emulator window and behind every other window, which cover it. It is shown while the workspace is
and no session runs, centred in the client area above the dock, and follows its size. While a file
is dragged over the window (not over a widget that takes it, such as a drive's card), its
background is more opaque and its title says "Release to play" in the accent. What is dragged is
not known before the drop: a file that cannot be played is reported when it is dropped
(dropfiles)."""

import os
from collections.abc import Callable
from dataclasses import dataclass

from fsapp import fsapp
from fsapp.api.surface.v1 import Band
from fsgui.borderlesswindow import BorderlessWindow
from fsgui.drawingcontext import DrawingContext
from fsgui.font import Font, FontWeight
from fsgui.image import Image
from fsgui.path import Path
from fsgui.scale import fitting_pixels, get_scale, size_to_pixels, wrapped_line_height
from fsgui.signal import Signal
from fsgui.types import TColour
from fsgui.windowmanager import WindowManager, get_client_size, get_reserved_bottom
from fsuae.gui.theme import fsuae_theme
from fsuae.playable import PLAYABLE

# In design units.
WIDTH = 560
PADDING = (32, 32, 24, 32)  # top, right, bottom, left
GAP = 12
# Below the icon.
ICON_GAP = 24
CORNER_RADIUS = 16
TEXT_WIDTH = 480
TEXT_LINE_HEIGHT = 20
# The icon's body (the rounded tile, 104 of its SVG's 128 units, centred) is ICON_SIZE square.
ICON_PATH = ("Icons", "FS-UAE", "Scalable.svg")
ICON_SIZE = 96
ICON_BODY = 104 / 128

# The panel's background: the theme's surface background at this opacity, idle and while a file is
# dragged over the window.
IDLE_OPACITY = 0.33
DRAG_OPACITY = 0.85

TITLE_FONT = Font("Inter/Inter", 16, FontWeight.BOLD)
TEXT_FONT = Font("Inter/Inter", 13)
EXTENSION_FONT = Font("JetBrainsMono/JetBrainsMono", 12)

IDLE_TITLE = "Drop a game or disk here to play"
DRAG_TITLE = "Release to play"


@dataclass(frozen=True)
class Run:
    """Text in one style: in the extension font (and the primary text colour) or the text font."""

    text: str
    extension: bool = False


def format_runs() -> list[Run]:
    """The text under the title, from the playable kinds: "WHDLoad games (.lha) and Amiga Forever
    packages (.rp9). FS-UAE picks a suitable Amiga for it.", the extensions as runs of their own."""
    runs: list[Run] = []
    for i, kind in enumerate(PLAYABLE):
        if i > 0:
            runs.append(Run(" and " if i == len(PLAYABLE) - 1 else ", "))
        runs.append(Run(f"{kind.name} ("))
        for j, extension in enumerate(kind.extensions):
            if j > 0:
                runs.append(Run(", "))
            runs.append(Run(extension, extension=True))
        runs.append(Run(")"))
    runs.append(Run(". FS-UAE picks a suitable Amiga for it."))
    return runs


# A word: the runs between two spaces (such as "(", ".lha" and ")," for "(.lha),"), each with its
# width in pixels.
Word = list[tuple[Run, int]]


def words(runs: list[Run]) -> list[list[Run]]:
    """The runs split at spaces into words, each word's parts in their own styles."""
    result: list[list[Run]] = [[]]
    for run in runs:
        parts = run.text.split(" ")
        for i, part in enumerate(parts):
            if i > 0:
                result.append([])
            if part:
                result[-1].append(Run(part, run.extension))
    return [word for word in result if word]


def wrap(
    runs: list[Run], width: int, measure: Callable[[Run], int], space: int
) -> list[list[Word]]:
    """The words of the runs in lines at most width pixels wide (a word wider than that has a line
    of its own), with measure giving a run's width and space the width of a space, in pixels."""
    lines: list[list[Word]] = [[]]
    line_width = 0
    for word_runs in words(runs):
        word = [(run, measure(run)) for run in word_runs]
        word_width = sum(w for _, w in word)
        if lines[-1] and line_width + space + word_width > width:
            lines.append([])
            line_width = 0
        line_width += (space if lines[-1] else 0) + word_width
        lines[-1].append(word)
    return lines


def line_width(line: list[Word], space: int) -> int:
    return sum(w for word in line for _, w in word) + space * (len(line) - 1)


class DropPanel(BorderlessWindow):
    # A press neither raises it nor takes the focus from a window in front.
    raise_on_press = False

    def __init__(
        self,
        shown: Callable[[], bool],
        dragging: Callable[[], bool],
        dragging_changed: Signal[[]],
    ) -> None:
        super().__init__("Drop", size=(WIDTH, 100), band=Band.BACKGROUND)
        self.get_surface().set_translucent(True)
        self._shown = shown
        self._dragging = dragging
        self._icon_path = os.path.join(fsapp.resources_dir, *ICON_PATH)
        self._icons: dict[tuple[int, int], Image] = {}
        self.on(dragging_changed, self._on_dragging_changed)
        self.on(WindowManager.get().client_size_changed, self.place)
        self.on(WindowManager.get().default_theme_changed, self.mark_dirty)
        self.place()

    def _on_dragging_changed(self) -> None:
        self.mark_dirty()

    def follow_shown(self) -> None:
        """Shown while shown() is true."""
        visible = self._shown()
        self.set_visible(visible)
        if visible:
            # Above the emulator window, which leaving the panel band after a start zoom can put in
            # front of it in the background band.
            self.raise_()

    def title(self) -> str:
        return DRAG_TITLE if self._dragging() else IDLE_TITLE

    def content_height(self) -> float:
        """The panel's height in design units, from its content at the scale."""
        scale = get_scale()
        title_height = TITLE_FONT.measure_text(IDLE_TITLE)[1]
        lines = self._lines()
        text_height = len(lines) * wrapped_line_height(TEXT_LINE_HEIGHT, scale) / scale
        return PADDING[0] + ICON_SIZE + ICON_GAP + title_height + GAP + text_height + PADDING[2]

    def place(self) -> None:
        """Centred in the client area above the dock (at its top when there is no room)."""
        width, height = get_client_size()
        available = height - get_reserved_bottom()
        panel_height = self.content_height()
        self.set_size((WIDTH, panel_height))
        self.move((max((width - WIDTH) / 2, 0), max((available - panel_height) / 2, 0)))

    def _lines(self) -> list[list[Word]]:
        text_font = TEXT_FONT.font
        extension_font = EXTENSION_FONT.font

        def measure(run: Run) -> int:
            return (extension_font if run.extension else text_font).measure(run.text)[0]

        width = fitting_pixels(TEXT_WIDTH, get_scale())
        return wrap(format_runs(), width, measure, text_font.measure(" ")[0])

    def _icon(self, size: tuple[int, int]) -> Image:
        icon = self._icons.get(size)
        if icon is None:
            icon = Image.from_svg(self._icon_path, size)
            self._icons = {size: icon}
        return icon

    def on_paint(self) -> None:
        theme = fsuae_theme(self.theme)
        dc = self.create_window_dc()
        width, height = self.get_window_size()
        dc.set_fill_colour((0, 0, 0, 0))
        dc.draw_filled_rectangle((0, 0), (width, height))
        opacity = DRAG_OPACITY if self._dragging() else IDLE_OPACITY
        r, g, b, a = theme.surface_background
        dc.set_fill_colour((r, g, b, round(a * opacity)))
        dc.fill_path(Path().rounded_rectangle(0, 0, width, height, (CORNER_RADIUS,) * 4))

        y: float = PADDING[0]
        self._paint_icon(dc, width, y)
        y += ICON_SIZE + ICON_GAP

        dc.set_font(TITLE_FONT)
        dc.set_text_colour(theme.accent if self._dragging() else theme.primary_text)
        title_height = TITLE_FONT.measure_text(IDLE_TITLE)[1]
        dc.draw_text_centred(self.title(), (0, y), (width, title_height), horizontally=True)
        y += title_height + GAP

        self._paint_text(dc, y, theme.chrome_version_text, theme.primary_text)

    def _paint_icon(self, dc: DrawingContext, width: float, y: float) -> None:
        # The whole SVG canvas, so that its body is ICON_SIZE, centred on the body's box.
        canvas = ICON_SIZE / ICON_BODY
        pixels = size_to_pixels((canvas, canvas), get_scale())
        margin = (canvas - ICON_SIZE) / 2
        dc.draw_image(self._icon(pixels), ((width - canvas) / 2, y - margin))

    def _paint_text(
        self, dc: DrawingContext, top: float, colour: TColour, extension_colour: TColour
    ) -> None:
        """The playable kinds, wrapped and centred, each line TEXT_LINE_HEIGHT high with its text
        centred in it (as CSS's line-height), the runs on the text font's baseline."""
        view = dc.pixel_view
        text_font = TEXT_FONT.font
        extension_font = EXTENSION_FONT.font
        _, text_baseline = text_font.vertical_metrics()
        _, extension_baseline = extension_font.vertical_metrics()
        text_height = text_font.measure(" ")[1]
        space = text_font.measure(" ")[0]
        line_height = wrapped_line_height(TEXT_LINE_HEIGHT, dc.scale)
        x0, y0, panel_width, _ = dc.rect_to_view_pixels((0, top), (self.get_window_size()[0], 0))
        y = y0
        for line in self._lines():
            baseline = y + (line_height - text_height) // 2 + text_baseline
            x = x0 + (panel_width - line_width(line, space)) // 2
            for i, word in enumerate(line):
                if i > 0:
                    x += space
                for run, run_width in word:
                    if run.extension:
                        view.set_font(EXTENSION_FONT)
                        view.set_text_colour(extension_colour)
                        view.draw_text(run.text, (x, baseline - extension_baseline))
                    else:
                        view.set_font(TEXT_FONT)
                        view.set_text_colour(colour)
                        view.draw_text(run.text, (x, baseline - text_baseline))
                    x += run_width
            y += line_height


def setup_drop_panel(
    shown: Callable[[], bool],
    shown_changed: Signal[[]],
    dragging: Callable[[], bool],
    dragging_changed: Signal[[]],
) -> DropPanel:
    """Puts the drop panel on the workspace, shown while shown() is true (the workspace is, with no
    session), from when shown_changed is emitted (or follow_shown is called)."""
    panel = DropPanel(shown, dragging, dragging_changed)
    shown_changed.connect(panel.follow_shown)
    panel.follow_shown()
    return panel
