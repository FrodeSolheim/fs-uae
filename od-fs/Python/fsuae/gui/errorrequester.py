"""Errors in answer to something the user just did, such as a file the ADF Viewer cannot open:
while the F12 workspace is shown, a requester (after the Amiga's) says so at once, and the error
goes to the alerts' history as a quiet event, since OK has acknowledged it; while it is hidden, the
error is an open alert instead (fsuae/alertservice.py). Errors that come without the user asking (a
session that did not stop, missing MT-32 ROMs) stay alerts. The Clock's alarm, which the user asked
for in advance and must not miss, is reported the same way, with its information sign."""

import logging
from collections.abc import Callable
from typing import ClassVar, Self

from fsapp.api.surface.v1 import Keycode, KeyDown
from fsgui.button import Button
from fsgui.font import Font
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.spacer import Spacer
from fsgui.widget import Widget
from fsuae.alertservice import Alert, AlertService
from fsuae.gui.alertcards import (
    PATH_FONT,
    card_colours,
    draw_icon,
    draw_text,
    line_height,
    show_in_folder,
    wrap,
)
from fsuae.gui.theme import fsuae_theme
from fsuae.gui.workspacewindow import WorkspaceWindow

logger = logging.getLogger(__name__)

# In design units.
WIDTH = 440
PADDING = 20
GAP = 16
SIGN_SIZE = 24
SIGN_GAP = 12
BODY_FONT = Font("UI", 13)
BODY_LINE_HEIGHT = 19
PATH_GAP = 6
MIN_TEXT_WIDTH = 200


class _Message(Widget):
    """The alert's severity sign (in its card's icon colour) and beside it the body, wrapped to the
    width it is laid out to, and below it the path (if any) on one line, elided. It lays out its
    own text: fsgui's horizontal layouts do not give wrapped text its height."""

    def __init__(self, alert: Alert) -> None:
        super().__init__()
        self.alert = alert

    def _lines(self, width: float) -> list[str]:
        return wrap(self.alert.body, BODY_FONT, max(width - SIGN_SIZE - SIGN_GAP, 0))

    def describe_text(self) -> str:
        """The body, and the path on a line of its own."""
        return "\n".join(text for text in (self.alert.body, self.alert.path) if text)

    def calculate_min_width(self) -> float:
        return SIGN_SIZE + SIGN_GAP + MIN_TEXT_WIDTH

    def _text_height(self, width: float) -> float:
        height: float = len(self._lines(width)) * BODY_LINE_HEIGHT
        if self.alert.path:
            height += PATH_GAP + line_height(PATH_FONT)
        return height

    def calculate_min_height(self, width: float) -> float:
        return max(SIGN_SIZE, self._text_height(width))

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        _, _, colour = card_colours(theme, self.alert.severity)
        draw_icon(dc, self.alert.severity, colour, (0, 0), SIGN_SIZE)
        left = SIGN_SIZE + SIGN_GAP
        text_width = self.width - left
        lines = self._lines(self.width)
        for i, line in enumerate(lines):
            draw_text(
                dc,
                line,
                BODY_FONT,
                theme.primary_text,
                (left, i * BODY_LINE_HEIGHT),
                (text_width, BODY_LINE_HEIGHT),
            )
        if self.alert.path:
            draw_text(
                dc,
                self.alert.path,
                PATH_FONT,
                theme.secondary_text,
                (left, len(lines) * BODY_LINE_HEIGHT + PATH_GAP),
                (text_width, line_height(PATH_FONT)),
                elide=True,
            )


class ErrorRequester(WorkspaceWindow):
    """The alert in a small workspace window, titled with its title: its sign and body, the file's
    name (for an alert with a path), Show in folder and OK. It takes the keyboard focus; Return,
    Enter and Escape close it. One window per alert id: the same error again raises it."""

    has_zoom_gadget = False
    has_back_gadget = False

    _open: ClassVar[dict[str, "ErrorRequester"]] = {}

    @classmethod
    def open(cls, alert: Alert) -> "ErrorRequester":
        window = cls._open.get(alert.id)
        if window is None or window.is_destroyed():
            window = cls(alert)
            cls._open[alert.id] = window
        window.show()
        return window

    def __init__(self, alert: Alert) -> None:
        super().__init__(alert.title)
        self.alert = alert
        self.padding = (PADDING, PADDING, PADDING, PADDING)
        VerticalLayout(gap=GAP)
        _Message(alert).fill()
        with HorizontalLayout(gap=8):
            Spacer(expand=True)
            if alert.path:
                Button("Show in folder", name="show-in-folder").on_activate(
                    lambda: show_in_folder(alert.path)
                )
            self.ok_button = Button("OK", name="ok").on_activate(self.close)
        self.resize_to_fit_content(WIDTH)
        self.centre_in_workspace()

    def on_close(self) -> None:
        if ErrorRequester._open.get(self.alert.id) is self:
            del ErrorRequester._open[self.alert.id]

    def on_key_down(self, event: KeyDown) -> None:
        if event.repeat:
            return
        if event.keycode in (Keycode.RETURN, Keycode.KP_ENTER, Keycode.ESCAPE):
            self.close()
        else:
            super().on_key_down(event)


class ErrorReports:
    """Reports errors in answer to something the user just did: a requester while the workspace is
    shown (workspace_shown()), recorded in the history; an open alert while it is hidden."""

    _instance: ClassVar["ErrorReports | None"] = None

    @classmethod
    def instance(cls) -> "ErrorReports":
        assert cls._instance is not None, "no ErrorReports"
        return cls._instance

    def set_instance(self) -> Self:
        ErrorReports._instance = self
        return self

    def __init__(
        self,
        alerts: AlertService,
        workspace_shown: Callable[[], bool],
        show: Callable[[Alert], object] = ErrorRequester.open,
    ) -> None:
        self.alerts = alerts
        self.workspace_shown = workspace_shown
        self.show = show

    def report(self, alert: Alert) -> None:
        if self.workspace_shown():
            logger.info("Error requester: %s", alert.title)
            self.show(alert)
            self.alerts.record(alert.severity, alert.title, alert.body, alert.path)
        else:
            self.alerts.add(alert)
