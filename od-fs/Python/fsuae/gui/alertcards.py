"""The alerts as the workspace shows them, in the Alerts panel (alertspanel.py) and the Alerts
window (alertswindow.py): an open alert is a card with its severity's colours, its title and time,
its body, its path and its actions and Dismiss; an entry of the history is a compact row. Sizes are
design units. The card and the row lay out their own content, so that wrapped text takes its height
at the width it is given (fsgui's horizontal layouts do not)."""

import datetime
import os
from collections.abc import Callable, Sequence

from fsgui.button import BaseButton, Button
from fsgui.drawingcontext import DrawingContext
from fsgui.font import Font, FontWeight
from fsgui.image import Image
from fsgui.resources import get_images_dirs
from fsgui.scale import fitting_pixels, get_scale
from fsgui.theme import FlatStyle
from fsgui.types import Position, Size, TColour
from fsgui.widget import Widget
from fsuae.alertservice import Alert, AlertAction, HistoryEntry, Scope, Severity
from fsuae.filemanager import open_directory
from fsuae.gui.alertoverlay import wrap_lines
from fsuae.gui.theme import FSUAETheme, fsuae_theme

# A card.
CARD_PADDING = 12
OUTLINE = 1
ICON_SIZE = 20
ICON_GAP = 12
CONTENT_GAP = 4
ACTIONS_GAP = 8
BUTTON_GAP = 8
BODY_LINE_HEIGHT = 1.45
TITLE_TIME_GAP = 8

# A history row.
ROW_PADDING = (8, 12)
ROW_GAP = 12
ROW_ICON_SIZE = 18

# A section heading.
HEADING_PADDING = (0, 4, 4, 4)

EMPTY_PADDING = 24

TITLE_FONT = Font("UI", 13, FontWeight.BOLD)
TIME_FONT = Font("UI", 12)
BODY_FONT = Font("UI", 13)
# REVIEW: JetBrains Mono, as FS-UAE has it (no NL variant).
PATH_FONT = Font("JetBrainsMono/JetBrainsMono", 12)
BUTTON_FONT = Font("UI", 13, FontWeight.SEMI_BOLD)
LINK_FONT = Font("UI", 13, FontWeight.SEMI_BOLD)
DISMISS_FONT = Font("UI", 13)
HEADING_FONT = Font("UI", 12, FontWeight.SEMI_BOLD, letter_spacing=0.06)
ROW_TITLE_FONT = Font("UI", 13, FontWeight.SEMI_BOLD)
DETAIL_FONT = Font("UI", 12)

# The action buttons: fsgui's flat buttons, 32 high, white in a 1 unit #afb2b8 outline.
BUTTON_STYLE = FlatStyle()

SESSION_HEADING = "This session"
GENERAL_HEADING = "General"
EARLIER_HEADING = "Earlier"

# The parts of a path shown, from its end.
PATH_PARTS = 3


def card_colours(theme: FSUAETheme, severity: Severity) -> tuple[TColour, TColour, TColour]:
    """A card's background, outline and icon colour for the severity."""
    match severity:
        case Severity.INFO:
            return theme.info_card
        case Severity.WARNING:
            return theme.warning_card
        case Severity.ERROR:
            return theme.error_card


def format_time(time: float, now: float) -> str:
    """When something happened, as an alert shows it: the time of day today, else the date."""
    when = datetime.datetime.fromtimestamp(time)
    if when.date() == datetime.datetime.fromtimestamp(now).date():
        return when.strftime("%H:%M")
    return f"{when.day} {when.strftime('%b')}"


def shorten_path(path: str) -> str:
    """The path's last PATH_PARTS parts, after an ellipsis when there are more."""
    separator = "\\" if "\\" in path and "/" not in path else "/"
    parts = [part for part in path.replace("\\", "/").split("/") if part]
    if len(parts) <= PATH_PARTS:
        return path
    return "…" + separator + separator.join(parts[-PATH_PARTS:])


def line_height(font: Font) -> float:
    """A line of the font's text, as a one-line label is high."""
    return font.measure_text("Åg")[1]


def wrap(text: str, font: Font, width: float) -> list[str]:
    """The text in lines that fit in the pixels width has (as a wrapped label measures it)."""
    pixels = fitting_pixels(width, get_scale())
    return wrap_lines(text, lambda s: font.font.measure(s)[0] <= pixels)


def draw_text(
    dc: DrawingContext,
    text: str,
    font: Font,
    colour: TColour,
    position: Position,
    size: Size,
    *,
    right: bool = False,
    elide: bool = False,
) -> None:
    """The text on one line, its capitals centred in the box, at its left (or right) edge."""
    dc.set_font(font)
    dc.set_text_colour(colour)
    if not right:
        dc.draw_text_centred(text, position, size, elide=elide)
        return
    x, y, width, height = dc.rect_to_view_pixels(position, size)
    text_width = font.font.measure(text)[0]
    dc.pixel_view.draw_text_centred(text, (x + width - text_width, y), (text_width, height))


_icons: dict[tuple[Severity, int, TColour], Image] = {}


def severity_icon(severity: Severity, pixels: int, colour: TColour) -> Image:
    """The severity's sign (Alerts/<severity>.svg: strokes in a 20 unit box) at pixels square."""
    key = (severity, pixels, colour)
    image = _icons.get(key)
    if image is None:
        path = _find_image(f"Alerts/{severity.name.lower()}.svg")
        image = Image.from_svg(path, (pixels, pixels)).tint(*colour)
        _icons[key] = image
    return image


def draw_icon(
    dc: DrawingContext, severity: Severity, colour: TColour, position: Position, size: float
) -> None:
    x, y, _, _ = dc.rect_to_view_pixels(position, (size, size))
    image = severity_icon(severity, round(size * get_scale()), colour)
    dc.pixel_view.draw_image(image, (x, y))


def _find_image(name: str) -> str:
    for images_dir in get_images_dirs():
        path = os.path.join(images_dir, name)
        if os.path.exists(path):
            return path
    raise FileNotFoundError(name)


class LinkButton(BaseButton):
    """A button that is its text: a link (SemiBold, the accent's colour, underlined while the
    pointer is over it), or with underline, always underlined in the text's colour."""

    def __init__(
        self,
        text: str,
        on_activate: Callable[[], None],
        *,
        font: Font = LINK_FONT,
        underline: bool = False,
        name: str | None = None,
        parent: Widget | None = None,
    ) -> None:
        super().__init__(on_activate=on_activate, name=name, parent=parent)
        self.font = font
        self.text = text
        self.underline = underline

    def calculate_min_width(self) -> float:
        return self.font.measure_text(self.text)[0]

    def calculate_min_height(self, width: float) -> float:
        return line_height(self.font)

    def _colour(self) -> TColour:
        theme = fsuae_theme(self.theme)
        return theme.primary_text if self.underline else theme.accent_foreground

    def on_paint(self) -> None:
        dc = self.create_dc()
        colour = self._colour()
        draw_text(dc, self.text, self.font, colour, (0, 0), self.size)
        if self.underline or self.is_mouse_hovering():
            x, y, width, height = dc.rect_to_view_pixels((0, 0), self.size)
            font = self.font.font
            cap_height, _ = font.vertical_metrics()
            baseline = y + (height - cap_height) // 2 + cap_height
            thickness = max(round(get_scale()), 1)
            pixels = dc.pixel_view
            pixels.set_fill_colour(colour)
            pixels.draw_filled_rectangle(
                (x, baseline + thickness), (font.measure(self.text)[0], thickness)
            )


class SectionHeading(Widget):
    """A section's heading, in capitals, space above it (above) and a link at its right."""

    def __init__(
        self,
        text: str,
        *,
        above: float = 0,
        link: tuple[str, Callable[[], None], str] | None = None,
    ) -> None:
        super().__init__(name=f"heading-{text.lower()}")
        self.text = text
        self.above = above
        self.link: LinkButton | None = None
        if link is not None:
            link_text, on_activate, name = link
            self.link = LinkButton(link_text, on_activate, name=name, parent=self)

    def _row_height(self) -> float:
        height = line_height(HEADING_FONT)
        if self.link is not None:
            height = max(height, self.link.calculate_min_height(0))
        return height

    def calculate_min_width(self) -> float:
        return 0

    def calculate_min_height(self, width: float) -> float:
        top, _, bottom, _ = HEADING_PADDING
        return self.above + top + self._row_height() + bottom

    def layout_children(self) -> None:
        if self.link is not None:
            _, right, _, _ = HEADING_PADDING
            width = self.link.calculate_min_width()
            self.link.move((self.width - right - width, self.above + HEADING_PADDING[0]))
            self.link.set_size_internal((width, self._row_height()))

    def describe_text(self) -> str:
        return self.text

    def on_paint(self) -> None:
        dc = self.create_dc()
        top, right, _, left = HEADING_PADDING
        colour = fsuae_theme(self.theme).secondary_text
        draw_text(
            dc,
            self.text.upper(),
            HEADING_FONT,
            colour,
            (left, self.above + top),
            (self.width - left - right, self._row_height()),
        )


class EmptyState(Widget):
    """A line of text, centred, with space above and below it."""

    def __init__(self, text: str, *, centred: bool = True, padding: float = EMPTY_PADDING) -> None:
        super().__init__(name="empty")
        self.text = text
        self.centred = centred
        self.space = padding

    def calculate_min_width(self) -> float:
        return 0

    def calculate_min_height(self, width: float) -> float:
        return 2 * self.space + line_height(BODY_FONT)

    def describe_text(self) -> str:
        return self.text

    def on_paint(self) -> None:
        dc = self.create_dc()
        dc.set_font(BODY_FONT)
        dc.set_text_colour(fsuae_theme(self.theme).secondary_text)
        dc.draw_text_centred(
            self.text,
            (0, self.space),
            (self.width, line_height(BODY_FONT)),
            horizontally=self.centred,
        )


class PathLabel(Widget):
    """A path on one line, shortened to its last parts; the whole path is its tooltip (fsgui has no
    tooltips yet)."""

    def __init__(self, path: str, parent: Widget) -> None:
        super().__init__(font=PATH_FONT, parent=parent, name="path")
        self.path = path
        self.tooltip = path
        self.text = shorten_path(path)

    def describe_text(self) -> str:
        return self.text

    def on_paint(self) -> None:
        dc = self.create_dc()
        colour = fsuae_theme(self.theme).secondary_text
        draw_text(dc, self.text, PATH_FONT, colour, (0, 0), self.size, elide=True)


class AlertCard(Widget):
    """An open alert: its sign, and beside it its title with the time at the right, its body, its
    path and a row of its actions, with Dismiss at the far right. Named alert-<id> for the
    automation channel, its buttons by their actions' names and dismiss."""

    def __init__(self, alert: Alert, now: float, on_dismiss: Callable[[str], None]) -> None:
        super().__init__(name=f"alert-{alert.id}")
        self.alert = alert
        self.time = format_time(alert.time, now)
        self.path_label = PathLabel(alert.path, self) if alert.path else None
        with self:
            self.buttons = [self._button(action) for action in alert.actions]
        self.dismiss_button = LinkButton(
            "Dismiss",
            lambda: on_dismiss(alert.id),
            font=DISMISS_FONT,
            underline=True,
            name="dismiss",
            parent=self,
        )
        self._lines_cache: tuple[float, float, list[str]] | None = None

    def _button(self, action: AlertAction) -> Button:
        button = Button(action.text, style=BUTTON_STYLE, font=BUTTON_FONT, name=action.name)
        button.on_activate(action.run)
        return button

    def describe_text(self) -> str:
        return self.alert.title

    def _content_left(self) -> float:
        return OUTLINE + CARD_PADDING + ICON_SIZE + ICON_GAP

    def _content_width(self, width: float) -> float:
        return max(width - self._content_left() - CARD_PADDING - OUTLINE, 0)

    def _body_lines(self, width: float) -> list[str]:
        scale = get_scale()
        cache = self._lines_cache
        if cache is None or cache[0] != width or cache[1] != scale:
            lines = wrap(self.alert.body, BODY_FONT, self._content_width(width))
            cache = (width, scale, lines)
            self._lines_cache = cache
        return cache[2]

    def _rows(self, width: float) -> list[tuple[str, float, float]]:
        """The content's rows (title, body, path, actions) at the width: their tops and heights,
        from the content's top."""
        rows: list[tuple[str, float, float]] = []
        y = 0.0

        def add(kind: str, height: float, gap: float = CONTENT_GAP) -> None:
            nonlocal y
            if rows:
                y += gap
            rows.append((kind, y, height))
            y += height

        add("title", line_height(TITLE_FONT))
        lines = self._body_lines(width)
        if lines:
            add("body", len(lines) * BODY_FONT.size * BODY_LINE_HEIGHT)
        if self.path_label is not None:
            add("path", line_height(PATH_FONT))
        add("actions", BUTTON_STYLE.height, ACTIONS_GAP)
        return rows

    def calculate_min_width(self) -> float:
        return 0

    def calculate_min_height(self, width: float) -> float:
        _, top, height = self._rows(width)[-1]
        content = max(top + height, ICON_SIZE)
        return 2 * (OUTLINE + CARD_PADDING) + content

    def layout_children(self) -> None:
        left = self._content_left()
        top = OUTLINE + CARD_PADDING
        width = self._content_width(self.width)
        for kind, y, height in self._rows(self.width):
            if kind == "path" and self.path_label is not None:
                self.path_label.move((left, top + y))
                self.path_label.set_size_internal((width, height))
            elif kind == "actions":
                x = left
                for button in self.buttons:
                    button_width = button.calculate_min_width()
                    button.move((x, top + y))
                    button.set_size_internal((button_width, height))
                    x += button_width + BUTTON_GAP
                dismiss_width = self.dismiss_button.calculate_min_width()
                self.dismiss_button.move((left + width - dismiss_width, top + y))
                self.dismiss_button.set_size_internal((dismiss_width, height))

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        background, outline, icon = card_colours(theme, self.alert.severity)
        dc.set_fill_colour(background)
        dc.set_pen_colour(outline)
        dc.draw_filled_rectangle_with_outline((0, 0), self.size)
        top = OUTLINE + CARD_PADDING
        draw_icon(dc, self.alert.severity, icon, (OUTLINE + CARD_PADDING, top), ICON_SIZE)
        left = self._content_left()
        width = self._content_width(self.width)
        for kind, y, height in self._rows(self.width):
            if kind == "title":
                time_width = TIME_FONT.measure_text(self.time)[0]
                draw_text(
                    dc,
                    self.time,
                    TIME_FONT,
                    theme.secondary_text,
                    (left, top + y),
                    (width, height),
                    right=True,
                )
                draw_text(
                    dc,
                    self.alert.title,
                    TITLE_FONT,
                    theme.primary_text,
                    (left, top + y),
                    (max(width - time_width - TITLE_TIME_GAP, 0), height),
                    elide=True,
                )
            elif kind == "body":
                line = BODY_FONT.size * BODY_LINE_HEIGHT
                for i, text in enumerate(self._body_lines(self.width)):
                    draw_text(
                        dc,
                        text,
                        BODY_FONT,
                        theme.alert_body_text,
                        (left, top + y + i * line),
                        (width, line),
                    )


class HistoryRow(Widget):
    """An entry of the history: its sign, its title with a line of detail (how it ended, and its
    body) below, the time and, for an entry with a path, Show in folder."""

    def __init__(self, entry: HistoryEntry, now: float, index: int) -> None:
        super().__init__(name=f"history-{index}")
        self.entry = entry
        self.time = format_time(entry.time, now)
        parts = [part for part in (entry.ending.value, entry.body) if part]
        self.detail = " · ".join(parts)
        self.button: Button | None = None
        if entry.path:
            self.button = Button(
                "Show in folder",
                style=BUTTON_STYLE,
                font=BUTTON_FONT,
                name="show-in-folder",
                parent=self,
            )
            self.button.on_activate(lambda: show_in_folder(entry.path))

    def describe_text(self) -> str:
        return self.entry.title

    def _text_height(self) -> float:
        return line_height(ROW_TITLE_FONT) + line_height(DETAIL_FONT)

    def _inner_height(self) -> float:
        height = max(self._text_height(), ROW_ICON_SIZE)
        if self.button is not None:
            height = max(height, BUTTON_STYLE.height)
        return height

    def calculate_min_width(self) -> float:
        return 0

    def calculate_min_height(self, width: float) -> float:
        return 2 * (OUTLINE + ROW_PADDING[0]) + self._inner_height()

    def _right_parts(self) -> tuple[float, float]:
        """The x of the time and of the button (the right edge when there is none)."""
        right = self.width - OUTLINE - ROW_PADDING[1]
        if self.button is not None:
            right -= self.button.calculate_min_width()
            button_x = right
            right -= ROW_GAP
        else:
            button_x = right
        time_x = right - TIME_FONT.measure_text(self.time)[0]
        return time_x, button_x

    def layout_children(self) -> None:
        if self.button is not None:
            _, button_x = self._right_parts()
            height = BUTTON_STYLE.height
            self.button.move((button_x, (self.height - height) / 2))
            self.button.set_size_internal((self.button.calculate_min_width(), height))

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        dc.set_fill_colour(theme.card_background)
        dc.set_pen_colour(theme.divider)
        dc.draw_filled_rectangle_with_outline((0, 0), self.size)
        left = OUTLINE + ROW_PADDING[1]
        draw_icon(
            dc,
            self.entry.severity,
            theme.alert_body_text,
            (left, (self.height - ROW_ICON_SIZE) / 2),
            ROW_ICON_SIZE,
        )
        time_x, _ = self._right_parts()
        text_x = left + ROW_ICON_SIZE + ROW_GAP
        text_width = max(time_x - ROW_GAP - text_x, 0)
        title_height = line_height(ROW_TITLE_FONT)
        y = (self.height - self._text_height()) / 2
        draw_text(
            dc,
            self.entry.title,
            ROW_TITLE_FONT,
            theme.primary_text,
            (text_x, y),
            (text_width, title_height),
            elide=True,
        )
        draw_text(
            dc,
            self.detail,
            DETAIL_FONT,
            theme.secondary_text,
            (text_x, y + title_height),
            (text_width, line_height(DETAIL_FONT)),
            elide=True,
        )
        draw_text(
            dc,
            self.time,
            TIME_FONT,
            theme.secondary_text,
            (time_x, 0),
            (TIME_FONT.measure_text(self.time)[0], self.height),
        )


def show_in_folder(path: str) -> None:
    """Opens the folder, or the folder the file is in, in the platform's file manager."""
    open_directory(path if os.path.isdir(path) else os.path.dirname(path))


def open_sections(
    alerts: Sequence[Alert],
    now: float,
    on_dismiss: Callable[[str], None],
    *,
    first_link: tuple[str, Callable[[], None], str] | None = None,
    general_above: float = 0,
) -> list[Widget]:
    """The open alerts' sections, each only if it has alerts: This session, then General
    (general_above more space above its heading), with first_link on the first heading. Made in
    the layout being built."""
    widgets: list[Widget] = []
    for scope, heading, above in (
        (Scope.SESSION, SESSION_HEADING, 0.0),
        (Scope.GENERAL, GENERAL_HEADING, general_above),
    ):
        section = [a for a in alerts if a.scope == scope]
        if not section:
            continue
        link = first_link if not widgets else None
        widgets.append(SectionHeading(heading, above=above if widgets else 0, link=link).fill())
        for alert in section:
            widgets.append(AlertCard(alert, now, on_dismiss).fill())
    return widgets
