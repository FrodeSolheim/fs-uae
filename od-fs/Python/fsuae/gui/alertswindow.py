"""The Alerts window (See all, including earlier): the open alerts in sections (This session, then
General, with Dismiss all on the first heading's row), or a line that nothing needs attention, and
then the history (Earlier), newest first. One window at most, a dialog of the workspace (no zoom or
depth gadget), placed centred near the top of the client area. Sizes are design units."""

from fsgui.layout import VerticalLayout
from fsgui.scrollarea import ScrollArea
from fsgui.theme import get_default_theme
from fsgui.widget import Widget
from fsgui.windowmanager import get_client_size
from fsuae.alertservice import AlertService
from fsuae.gui.alertcards import (
    EARLIER_HEADING,
    EmptyState,
    HistoryRow,
    SectionHeading,
    open_sections,
)
from fsuae.gui.alertspanel import DISMISS_ALL_TEXT
from fsuae.gui.workspacewindow import WorkspaceWindow

# The window's size with its title bar.
WINDOW_SIZE = (720, 600)
# How far the window's outer edge is from the client area's top.
WINDOW_TOP = 24
CONTENT_PADDING = (16, 24, 16, 24)
ITEM_GAP = 12
EARLIER_ABOVE = 12

NOTHING_OPEN_TEXT = "Nothing needs your attention."


class AlertsWindow(WorkspaceWindow):
    """Named alerts-window for the automation channel."""

    has_zoom_gadget = False
    has_back_gadget = False

    _instance: "AlertsWindow | None" = None

    @classmethod
    def open(cls, alerts: AlertService) -> "AlertsWindow":
        """The Alerts window, made if there is none, shown, raised and focused."""
        if cls._instance is None:
            window = cls(alerts)
            window.on_destroy(cls._forget)
            cls._instance = window
        return cls._instance.show()

    @classmethod
    def find(cls) -> "AlertsWindow | None":
        return cls._instance

    @classmethod
    def _forget(cls) -> None:
        cls._instance = None

    def __init__(self, alerts: AlertService) -> None:
        width, height = WINDOW_SIZE
        super().__init__("Alerts", size=(width, height - get_default_theme().title_bar_height))
        self.name = "alerts-window"
        self._alerts = alerts
        client_width, _ = get_client_size()
        window_width, _ = self.get_window_size()
        self.move_window((max((client_width - window_width) / 2, 0), WINDOW_TOP))
        VerticalLayout()
        self.scroll = ScrollArea(padding=CONTENT_PADDING).expand().fill()
        self.list: Widget | None = None
        self.on(alerts.changed, self._update)
        self._update()

    def _update(self) -> None:
        """Makes the content again from the open alerts and the history."""
        alerts = self._alerts.alerts
        history = self._alerts.history
        now = self._alerts.now()
        if self.list is not None:
            self.list.destroy()
        with self.scroll:
            self.list = Widget(name="list")
        with self.list, VerticalLayout(gap=ITEM_GAP):
            if alerts:
                open_sections(
                    alerts,
                    now,
                    self._alerts.dismiss,
                    first_link=(DISMISS_ALL_TEXT, self._alerts.dismiss_all, "dismiss-all"),
                )
            else:
                EmptyState(NOTHING_OPEN_TEXT, centred=False, padding=0).fill()
            if history:
                SectionHeading(EARLIER_HEADING, above=EARLIER_ABOVE).fill()
                for index, entry in enumerate(history):
                    HistoryRow(entry, now, index).fill()
