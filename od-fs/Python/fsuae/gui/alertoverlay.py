"""The alert overlay: how an alert looks over the emulation and the workspace. In full it has its
severity's sign, the title, the summary and, for an alert with details
behind F12, a footer (the F12 key cap with "Details and actions", the number of other open alerts
and a countdown ring); shrunk into the chip, the sign and the F12 key cap alone. It has no buttons
and takes no input: what can be done about an alert is behind F12. The notification service
(notificationservice.py) shows the alerts and places them.

It is always dark, whatever the theme, and is drawn in the display's pixels at a scale of its own,
the alert scale: the emulator display's height in pixels over REFERENCE_HEIGHT (its height at the
default window size), clamped. Every length below is in alert units (pixels at an alert scale of 1),
scaled and rounded to whole pixels; text is drawn at the scaled size and the signs from their paths.
fsgui's scale only converts the window's pixels to design
units, so the UI scale and the F12 UI do not change it. It is one opaque, square window (a single
quad)."""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from fsapp.api.surface import automation
from fsapp.api.surface.v1 import Font as LoadedFont
from fsapp.api.surface.v1 import LineCap, Role
from fsapp.timerservice import Timer, TimerService
from fsgui.borderlesswindow import BorderlessWindow
from fsgui.drawingcontext import DrawingContext
from fsgui.font import Font, FontWeight
from fsgui.fontmanager import FontManager
from fsgui.path import Path
from fsgui.scale import get_scale
from fsgui.signal import Signal
from fsgui.types import PixelPosition, PixelRect, PixelSize, TColour
from fsuae.alertservice import Severity

# The emulator display's height in pixels at which the alert scale is 1: the default window size.
REFERENCE_HEIGHT = 810
ALERT_SCALE_MIN = 0.75
ALERT_SCALE_MAX = 3.0


# The colour of the stripe and the sign, by severity.
# REVIEW: Information's blue and the error's red are stand-ins until they are designed.
SEVERITY_COLOURS: dict[Severity, TColour] = {
    Severity.INFO: (0x5B, 0xA4, 0xF5, 0xFF),
    Severity.WARNING: (0xF0, 0xBD, 0x1E, 0xFF),
    Severity.ERROR: (0xF0, 0x5A, 0x4F, 0xFF),
}

BACKGROUND: TColour = (0x29, 0x2B, 0x30, 0xFF)
TITLE_COLOUR: TColour = (0xFF, 0xFF, 0xFF, 0xFF)
BODY_COLOUR: TColour = (0xD8, 0xDB, 0xDF, 0xFF)
FOOTER_COLOUR: TColour = (0xAF, 0xB2, 0xB8, 0xFF)
RING_TRACK_COLOUR: TColour = (0x49, 0x4B, 0x4F, 0xFF)
RING_PROGRESS_COLOUR: TColour = (0xA9, 0xAA, 0xAC, 0xFF)


@dataclass(frozen=True)
class KeyCapColours:
    border: TColour
    text: TColour


FULL_KEY_CAP = KeyCapColours(border=(0x8E, 0x92, 0x98, 0xFF), text=(0xFF, 0xFF, 0xFF, 0xFF))
CHIP_KEY_CAP = KeyCapColours(border=(0x70, 0x74, 0x7B, 0xFF), text=BODY_COLOUR)

# From the emulator display's top and right edges.
MARGIN = 16
STRIPE_WIDTH = 4

FULL_WIDTH = 480
# Top, right, bottom and left; the left inside the stripe.
FULL_PADDING = (16, 24, 20, 16)
SIGN_SIZE = 28
COLUMN_GAP = 12
BODY_GAP = 8
BODY_LINE_HEIGHT = 13 * 1.5
FOOTER_GAP = 16
FOOTER_HEIGHT = 20
FOOTER_ITEM_GAP = 8
RING_SIZE = 16
RING_RADIUS = 6
RING_WIDTH = 2

CHIP_HEIGHT = 60
CHIP_PADDING = 16
CHIP_GAP = 12

KEY_CAP_TEXT = "F12"
KEY_CAP_HEIGHT = 20
KEY_CAP_PADDING = 6
KEY_CAP_BORDER = 1
KEY_CAP_BOTTOM_BORDER = 2
KEY_CAP_RADIUS = 2

DETAILS_TEXT = "Details and actions"

# The severities' signs in a 20 x 20 view box, stroked with round caps: lines, and circles (centre
# and radius). The warning sign's triangle is three lines, whose round caps draw the round joins a
# stroked triangle would have.
# REVIEW: The information and error signs (a circle with an i, a circle with an exclamation mark)
# are stand-ins until they are designed.
SIGN_VIEW_BOX = 20
SIGN_STROKE_WIDTH = 1.6
Line = tuple[tuple[float, float], tuple[float, float]]
Circle = tuple[float, float, float]
SIGN_LINES: dict[Severity, tuple[Line, ...]] = {
    Severity.INFO: (((10, 9.5), (10, 14)), ((10, 6.5), (10.01, 6.5))),
    Severity.WARNING: (
        ((10, 2.5), (18.5, 17)),
        ((18.5, 17), (1.5, 17)),
        ((1.5, 17), (10, 2.5)),
        ((10, 8), (10, 12)),
        ((10, 14.5), (10.01, 14.5)),
    ),
    Severity.ERROR: (((10, 6), (10, 10.5)), ((10, 13.5), (10.01, 13.5))),
}
SIGN_CIRCLES: dict[Severity, tuple[Circle, ...]] = {
    Severity.INFO: ((10, 10, 7.5),),
    Severity.WARNING: (),
    Severity.ERROR: ((10, 10, 7.5),),
}


@dataclass(frozen=True)
class FontSpec:
    name: str
    size: float
    weight: FontWeight


TITLE_FONT = FontSpec("UI", 15, FontWeight.BOLD)
BODY_FONT = FontSpec("UI", 13, FontWeight.NORMAL)
FOOTER_FONT = FontSpec("UI", 12, FontWeight.NORMAL)
# REVIEW: JetBrains Mono, as FS-UAE has it (no NL variant); F12 has no ligatures either way.
KEY_CAP_FONT = FontSpec("JetBrainsMono/JetBrainsMono", 11, FontWeight.BOLD)


@dataclass(frozen=True)
class AlertContent:
    """What the full alert shows. With details, the alert has details and actions behind F12, and
    a footer that says so, with more, the number of other open alerts."""

    severity: Severity
    title: str
    summary: str
    more: int = 0
    details: bool = False


class Display(Protocol):
    """The emulator display (fsuae/emulatorwindow.py's EmulatorWindow), in pixels relative to the
    client area."""

    fill_rect_changed: Signal[[]]

    def get_surface_position(self) -> PixelPosition: ...

    def get_surface_size(self) -> PixelSize: ...


def alert_scale(display_height: int) -> float:
    """The alert scale for an emulator display of the height in pixels."""
    return min(max(display_height / REFERENCE_HEIGHT, ALERT_SCALE_MIN), ALERT_SCALE_MAX)


class _PixelFont(Font):
    """A font at a size in pixels, for the drawing context; not at fsgui's scale."""

    def __init__(self, spec: FontSpec, pixels: int) -> None:
        super().__init__(spec.name, round(spec.size), spec.weight)
        self._spec = spec
        self._pixels = pixels

    @property
    def font(self) -> LoadedFont:
        return FontManager.get().get_with_cache(
            self._spec.name, self._pixels, self._spec.weight, optical_size=self._spec.size
        )


def round_alert_units(units: float, scale: float) -> int:
    """A length in alert units in whole pixels at the alert scale."""
    return math.floor(units * scale + 0.5)


class _Metrics:
    """Alert units in whole pixels at an alert scale."""

    def __init__(self, scale: float) -> None:
        self.scale = scale

    def px(self, units: float) -> int:
        return round_alert_units(units, self.scale)

    def line(self, units: float) -> int:
        """A border's width: at least one pixel."""
        return max(self.px(units), 1)

    def span(self, start: float, length: float) -> tuple[int, int]:
        """A span's start and length in pixels, its two edges rounded."""
        first = self.px(start)
        return first, self.px(start + length) - first

    def font(self, spec: FontSpec) -> _PixelFont:
        return _PixelFont(spec, max(self.px(spec.size), 1))


@dataclass(frozen=True)
class _Text:
    text: str
    font: _PixelFont
    colour: TColour
    # The box the text's capitals are centred in vertically.
    box: PixelRect


@dataclass(frozen=True)
class _KeyCap:
    rect: PixelRect
    border: int
    bottom_border: int
    radius: float
    colours: KeyCapColours
    font: _PixelFont


@dataclass(frozen=True)
class _Layout:
    """Where everything goes, in pixels relative to the window."""

    size: PixelSize
    stripe_width: int
    severity: Severity
    sign: PixelRect
    texts: tuple[_Text, ...]
    key_cap: _KeyCap | None
    # The countdown ring's box, in the full alert with details.
    ring: PixelRect | None


def _key_cap(m: _Metrics, x: int, y: int, colours: KeyCapColours) -> _KeyCap:
    font = m.font(KEY_CAP_FONT)
    border = m.line(KEY_CAP_BORDER)
    width = font.font.measure(KEY_CAP_TEXT)[0] + 2 * m.px(KEY_CAP_PADDING) + 2 * border
    return _KeyCap(
        (x, y, width, m.px(KEY_CAP_HEIGHT)),
        border,
        m.line(KEY_CAP_BOTTOM_BORDER),
        KEY_CAP_RADIUS * m.scale,
        colours,
        font,
    )


def _elided(text: str, font: _PixelFont, width: int) -> str:
    """The text, or as much of it as fits in width pixels followed by an ellipsis."""

    def fits(s: str) -> bool:
        return font.font.measure(s)[0] <= width

    if fits(text):
        return text
    end = len(text)
    while end > 0 and not fits(text[:end].rstrip() + "…"):
        end -= 1
    return text[:end].rstrip() + "…"


def full_layout(scale: float, content: AlertContent, *, ring: bool = False) -> _Layout:
    """The full alert's layout; with details, a ring if asked for."""
    m = _Metrics(scale)
    top, right, bottom, left = FULL_PADDING
    sign_x = STRIPE_WIDTH + left
    text_x = sign_x + SIGN_SIZE + COLUMN_GAP
    text_left, text_width = m.span(text_x, FULL_WIDTH - right - text_x)
    texts: list[_Text] = []

    title_font = m.font(TITLE_FONT)
    row_top, row_height = m.span(top, SIGN_SIZE)
    title = _elided(content.title, title_font, text_width)
    texts.append(
        _Text(title, title_font, TITLE_COLOUR, (text_left, row_top, text_width, row_height))
    )
    y: float = top + SIGN_SIZE

    if content.summary:
        body_font = m.font(BODY_FONT)
        lines = wrap_lines(content.summary, lambda s: body_font.font.measure(s)[0] <= text_width)
        y += BODY_GAP
        for line in lines:
            line_top, line_height = m.span(y, BODY_LINE_HEIGHT)
            box = (text_left, line_top, text_width, line_height)
            texts.append(_Text(line, body_font, BODY_COLOUR, box))
            y += BODY_LINE_HEIGHT

    key_cap = None
    ring_rect = None
    if content.details:
        y += FOOTER_GAP
        key_cap, ring_rect = _footer(m, content, texts, text_left, text_width, y, ring)
        y += FOOTER_HEIGHT
    y += bottom

    return _Layout(
        size=(m.px(FULL_WIDTH), m.px(y)),
        stripe_width=m.px(STRIPE_WIDTH),
        severity=content.severity,
        sign=(m.px(sign_x), row_top, *_square(m, SIGN_SIZE)),
        texts=tuple(texts),
        key_cap=key_cap,
        ring=ring_rect,
    )


def _footer(
    m: _Metrics,
    content: AlertContent,
    texts: list[_Text],
    text_left: int,
    text_width: int,
    y: float,
    ring: bool,
) -> tuple[_KeyCap, PixelRect | None]:
    """The footer's key cap and ring, adding its texts."""
    footer_top, footer_height = m.span(y, FOOTER_HEIGHT)
    key_cap = _key_cap(m, text_left, footer_top, FULL_KEY_CAP)
    footer_font = m.font(FOOTER_FONT)
    gap = m.px(FOOTER_ITEM_GAP)
    details_x = text_left + key_cap.rect[2] + gap
    details_width = footer_font.font.measure(DETAILS_TEXT)[0]
    box = (details_x, footer_top, details_width, footer_height)
    texts.append(_Text(DETAILS_TEXT, footer_font, FOOTER_COLOUR, box))
    ring_size = m.px(RING_SIZE)
    ring_x = text_left + text_width - ring_size
    ring_rect = (ring_x, footer_top + (footer_height - ring_size) // 2, ring_size, ring_size)
    if content.more > 0:
        more = f"+{content.more} more"
        more_width = footer_font.font.measure(more)[0]
        more_x = ring_x - gap - more_width
        box = (more_x, footer_top, more_width, footer_height)
        texts.append(_Text(more, footer_font, FOOTER_COLOUR, box))
    return key_cap, ring_rect if ring else None


def chip_layout(scale: float, severity: Severity) -> _Layout:
    m = _Metrics(scale)
    sign_x = STRIPE_WIDTH + CHIP_PADDING
    sign_y = (CHIP_HEIGHT - SIGN_SIZE) / 2
    key_cap_x = m.px(sign_x + SIGN_SIZE + CHIP_GAP)
    key_cap_y = m.px((CHIP_HEIGHT - KEY_CAP_HEIGHT) / 2)
    key_cap = _key_cap(m, key_cap_x, key_cap_y, CHIP_KEY_CAP)
    return _Layout(
        size=(key_cap_x + key_cap.rect[2] + m.px(CHIP_PADDING), m.px(CHIP_HEIGHT)),
        stripe_width=m.px(STRIPE_WIDTH),
        severity=severity,
        sign=(m.px(sign_x), m.px(sign_y), *_square(m, SIGN_SIZE)),
        texts=(),
        key_cap=key_cap,
        ring=None,
    )


def _square(m: _Metrics, units: float) -> tuple[int, int]:
    size = m.px(units)
    return size, size


def _draw_text(dc: DrawingContext, text: _Text) -> None:
    """The text with its capitals centred vertically in its box (as fsgui centres text)."""
    x, y, _, height = text.box
    cap_height, baseline = text.font.font.vertical_metrics()
    dc.set_font(text.font)
    dc.text_colour = text.colour
    dc.draw_text(text.text, (x, y + (height - cap_height) // 2 + cap_height - baseline))


def _draw_sign(dc: DrawingContext, rect: PixelRect, severity: Severity) -> None:
    x, y, size, _ = rect
    k = size / SIGN_VIEW_BOX
    path = Path()
    for (ax, ay), (bx, by) in SIGN_LINES[severity]:
        path.move_to(x + ax * k, y + ay * k).line_to(x + bx * k, y + by * k)
    for cx, cy, radius in SIGN_CIRCLES[severity]:
        path.circle(x + cx * k, y + cy * k, radius * k)
    colour = SEVERITY_COLOURS[severity]
    dc.stroke_path(path, SIGN_STROKE_WIDTH * k, cap=LineCap.ROUND, colour=colour)


def _draw_key_cap(dc: DrawingContext, key_cap: _KeyCap) -> None:
    x, y, width, height = key_cap.rect
    radius = key_cap.radius
    border, bottom = key_cap.border, key_cap.bottom_border
    dc.fill_colour = key_cap.colours.border
    dc.fill_path(Path().rounded_rectangle(x, y, width, height, (radius,) * 4))
    inner_top = max(radius - border, 0)
    inner_bottom = max(radius - bottom, 0)
    inner = (x + border, y + border, width - 2 * border, height - border - bottom)
    dc.fill_colour = BACKGROUND
    dc.fill_path(
        Path().rounded_rectangle(*inner, (inner_top, inner_top, inner_bottom, inner_bottom))
    )
    text_width = key_cap.font.font.measure(KEY_CAP_TEXT)[0]
    box = (inner[0] + (inner[2] - text_width) // 2, inner[1], text_width, inner[3])
    _draw_text(dc, _Text(KEY_CAP_TEXT, key_cap.font, key_cap.colours.text, box))


def arc_path(cx: float, cy: float, radius: float, start: float, sweep: float) -> Path:
    """An arc of the circle from the angle start, sweep radians clockwise (on the screen, where y
    grows downwards), as cubic curves of at most a quarter circle each."""
    path = Path().move_to(cx + radius * math.cos(start), cy + radius * math.sin(start))
    segments = max(math.ceil(sweep / (math.pi / 2) - 1e-9), 1)
    step = sweep / segments
    k = 4 / 3 * math.tan(step / 4) * radius
    a0 = start
    for _ in range(segments):
        a1 = a0 + step
        x0, y0 = cx + radius * math.cos(a0), cy + radius * math.sin(a0)
        x1, y1 = cx + radius * math.cos(a1), cy + radius * math.sin(a1)
        path.cubic_to(
            x0 - k * math.sin(a0),
            y0 + k * math.cos(a0),
            x1 + k * math.sin(a1),
            y1 - k * math.cos(a1),
            x1,
            y1,
        )
        a0 = a1
    return path


def _draw_ring(dc: DrawingContext, rect: PixelRect, scale: float, progress: float) -> None:
    """The countdown ring, filled clockwise from 12 o'clock up to progress (0 to 1)."""
    x, y, size, _ = rect
    cx, cy = x + size / 2, y + size / 2
    radius = RING_RADIUS * scale
    width = RING_WIDTH * scale
    dc.stroke_path(Path().circle(cx, cy, radius), width, colour=RING_TRACK_COLOUR)
    if progress > 0:
        sweep = 2 * math.pi * min(progress, 1.0)
        path = arc_path(cx, cy, radius, -math.pi / 2, sweep)
        dc.stroke_path(path, width, colour=RING_PROGRESS_COLOUR)


class AlertOverlay(BorderlessWindow):
    """An alert's window: an overlay, above every band but the chrome's, taking no input, showing
    the alert in full (show_full) or the chip (show_chip) at the alert scale the notification
    service lays it out at (lay_out), where the service places it (place); hidden until shown. Named
    alert-<id> for the automation channel, which also sees what it shows (describe_surface)."""

    def __init__(self, id: str, timers: TimerService, on_rescale: Callable[[], None]) -> None:
        super().__init__(role=Role.OVERLAY)
        self.set_focusable(False)
        self.id = id
        self.name = f"alert-{id}"
        self._timers = timers
        # Called when the UI scale has changed, to lay the alerts out again.
        self._on_rescale = on_rescale
        # The full alert's content, or None for the chip (of the severity).
        self._content: AlertContent | None = None
        self._severity = Severity.WARNING
        # The countdown: its start on the clock (microseconds) and its duration in seconds, and the
        # timer that redraws the ring at its next step.
        self._countdown: tuple[int, float] | None = None
        self._ring_timer: Timer | None = None
        self._scale = 1.0
        self._layout: _Layout | None = None

    def is_full(self) -> bool:
        return self.visible and self._content is not None

    def is_chip(self) -> bool:
        return self.visible and self._content is None

    def content(self) -> AlertContent | None:
        """The full alert's content, or None for the chip."""
        return self._content

    def severity(self) -> Severity:
        """The severity shown, in full or as the chip."""
        return self._content.severity if self._content is not None else self._severity

    def set_full(self, content: AlertContent) -> None:
        """The alert in full, with the countdown where start_countdown last started it."""
        self._content = content

    def set_chip(self, severity: Severity) -> None:
        self._content = None
        self._severity = severity
        self.stop_countdown()

    def start_countdown(self, duration: float) -> None:
        """Starts the countdown ring again: full after duration seconds."""
        self._countdown = (self._timers.now_us(), duration)
        self._schedule_ring()
        self.mark_dirty()

    def stop_countdown(self) -> None:
        self._countdown = None
        if self._ring_timer is not None:
            self._ring_timer.cancel()
            self._ring_timer = None

    def progress(self) -> float:
        """How much of the countdown has passed, from 0 to 1."""
        if self._countdown is None:
            return 0.0
        start_us, duration = self._countdown
        if duration <= 0:
            return 1.0
        return min(max((self._timers.now_us() - start_us) / (duration * 1_000_000), 0.0), 1.0)

    def lay_out(self, scale: float) -> PixelSize:
        """Lays the alert out at the alert scale; its size in pixels."""
        self._scale = scale
        if self._content is not None:
            ring = self._countdown is not None
            self._layout = full_layout(scale, self._content, ring=ring)
        else:
            self._layout = chip_layout(scale, self._severity)
        self.mark_dirty()
        return self._layout.size

    def place(self, position: PixelPosition) -> None:
        """Places the alert, laid out, with its top left at position (pixels relative to the client
        area), and shows it."""
        assert self._layout is not None
        # The window's pixels in design units, which fsgui rounds back to the same pixels.
        ui_scale = get_scale()
        width, height = self._layout.size
        self.move((position[0] / ui_scale, position[1] / ui_scale))
        self.set_size((width / ui_scale, height / ui_scale))
        if not self.visible:
            self.set_visible(True)

    def hide(self) -> None:
        self.stop_countdown()
        if self.visible:
            self.set_visible(False)

    def destroy(self) -> None:
        self.stop_countdown()
        super().destroy()

    def _schedule_ring(self) -> None:
        """Redraws the ring at its next step: about one pixel of its circumference each."""
        if self._ring_timer is not None:
            self._ring_timer.cancel()
            self._ring_timer = None
        if self._countdown is None:
            return
        start_us, duration = self._countdown
        steps = max(math.ceil(2 * math.pi * RING_RADIUS * self._scale), 1)
        step_us = duration * 1_000_000 / steps
        passed = self._timers.now_us() - start_us
        step = math.floor(passed / step_us) + 1 if step_us > 0 else steps
        if step > steps:
            return
        self._ring_timer = self._timers.call_at(start_us + math.ceil(step * step_us), self._on_ring)

    def _on_ring(self) -> None:
        self._ring_timer = None
        self.mark_dirty()
        self._schedule_ring()

    def rescale(self) -> None:
        self._on_rescale()

    def on_paint(self) -> None:
        layout = self._layout
        if layout is None:
            return
        dc = self.create_window_dc().pixel_view
        width, height = layout.size
        dc.fill_colour = BACKGROUND
        dc.draw_filled_rectangle((0, 0), (width, height))
        dc.fill_colour = SEVERITY_COLOURS[layout.severity]
        dc.draw_filled_rectangle((0, 0), (layout.stripe_width, height))
        _draw_sign(dc, layout.sign, layout.severity)
        for text in layout.texts:
            _draw_text(dc, text)
        if layout.key_cap is not None:
            _draw_key_cap(dc, layout.key_cap)
        if layout.ring is not None:
            _draw_ring(dc, layout.ring, self._scale, self.progress())

    def describe_surface(self, context: automation.DescribeContext) -> dict[str, Any]:
        description = super().describe_surface(context)
        description["alert"] = "full" if self._content is not None else "chip"
        description["id"] = self.id
        description["severity"] = self.severity().name.lower()
        if self._content is not None:
            description["title"] = self._content.title
            description["summary"] = self._content.summary
            description["more"] = self._content.more
        return description


def wrap_lines(text: str, fits: Callable[[str], bool]) -> list[str]:
    """Split text into lines that fit, with fits saying whether a line fits: at line breaks and at
    spaces; a word that is too wide on its own (such as a long path) is broken after a "/" or "\\"
    if possible, otherwise anywhere."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        lines.extend(_wrap_paragraph(paragraph, fits))
    return lines


def _wrap_paragraph(text: str, fits: Callable[[str], bool]) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}" if line else word
        if fits(candidate):
            line = candidate
            continue
        if line:
            lines.append(line)
        line = word
        while not fits(line):
            # Break the word at the last fitting separator, or else at the last fitting character
            # (the first, when not even that fits).
            end = max(len(line) - 1, 1)
            while end > 1 and not fits(line[:end]):
                end -= 1
            separator = max(line.rfind("/", 0, end), line.rfind("\\", 0, end))
            if separator > 0:
                end = separator + 1
            lines.append(line[:end])
            line = line[end:]
    if line:
        lines.append(line)
    return lines
