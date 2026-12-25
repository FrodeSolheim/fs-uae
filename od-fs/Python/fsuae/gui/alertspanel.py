"""The Alerts panel: the open alerts, opened from the dock's Alerts tile. A top-level in the panel
band (as the session window), in front of the UI's windows, that takes the keyboard focus when it
opens: Escape (navigation's back) closes it, and so does the tile; losing the focus does not (the
user can work in other windows with it open). fsgui's popups are not used: a popup stacks only
above its own tree (the dock's, below the UI's windows) and gets keys only while its tree has the
focus, which the dock does not take from a click. Its window is its box, opaque, with its shadow
drawn by fsapp all round it; the box's right edge is at the anchor's, its bottom edge TILE_GAP
above the tile's top edge, with a tail pointing at the tile (fsuae/gui/tail.py, an adornment in
front of the window). Neither the shadow nor the tail takes clicks, so the tile under them takes
its own. Its height follows its content up to PANEL_MAX_HEIGHT, above which the list scrolls.
Below the list, a strip with See all (the Alerts window) and Dismiss all. Sizes are design units."""

from collections.abc import Callable
from dataclasses import dataclass

from fsapp.api.surface.v1 import Band, Navigation, NavigationEvent
from fsgui.borderlesswindow import BorderlessWindow
from fsgui.layout import VerticalLayout
from fsgui.scrollarea import ScrollArea
from fsgui.theme import BoxShadow
from fsgui.widget import Widget
from fsuae.alertservice import AlertService
from fsuae.gui.alertcards import EmptyState, LinkButton, open_sections
from fsuae.gui.tail import TAIL_HALF, TILE_GAP, Tail
from fsuae.gui.theme import fsuae_theme

PANEL_WIDTH = 480
PANEL_MAX_HEIGHT = 700
OUTLINE = 1
LIST_PADDING = 12
ITEM_GAP = 8
GENERAL_ABOVE = 8
STRIP_HEIGHT = 48
STRIP_PADDING = 16
# As CSS's box-shadow: 0 12px 30px rgba(26, 30, 39, 0.35).
SHADOW = BoxShadow(offset=(0, 12), blur=30, colour=(0x1A, 0x1E, 0x27), alpha=0.35)


@dataclass(frozen=True)
class PanelAnchor:
    """Where the panel goes, in client area design units: its box's right edge, and the top edge
    and the centre of the tile it points at."""

    right: float
    tile_top: float
    tile_centre: float


EMPTY_TEXT = "No alerts – everything’s fine."
SEE_ALL_TEXT = "See all, including earlier"
DISMISS_ALL_TEXT = "Dismiss all"


class PanelStrip(Widget):
    """The strip below the list: See all at the left, Dismiss all at the right (while there are
    open alerts), on the panel background with a divider above."""

    def __init__(self, on_see_all: Callable[[], None], on_dismiss_all: Callable[[], None]) -> None:
        super().__init__(name="strip")
        self.see_all = LinkButton(SEE_ALL_TEXT, on_see_all, name="see-all", parent=self)
        self.dismiss_all = LinkButton(
            DISMISS_ALL_TEXT, on_dismiss_all, name="dismiss-all", parent=self
        )

    def calculate_min_width(self) -> float:
        return 0

    def calculate_min_height(self, width: float) -> float:
        return STRIP_HEIGHT

    def layout_children(self) -> None:
        for link, right in ((self.see_all, False), (self.dismiss_all, True)):
            width = link.calculate_min_width()
            height = link.calculate_min_height(width)
            x = self.width - STRIP_PADDING - width if right else STRIP_PADDING
            link.move((x, OUTLINE + (self.height - OUTLINE - height) / 2))
            link.set_size_internal((width, height))

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        dc.set_fill_colour(theme.panel_background)
        dc.draw_filled_rectangle((0, 0), self.size)
        dc.set_fill_colour(theme.divider)
        dc.draw_filled_rectangle((0, 0), (self.width, OUTLINE))


class AlertsPanel(BorderlessWindow):
    """The open alerts in sections (This session, then General), or a line that there are none.
    anchor gives where it goes; it follows the alerts while open. on_close is called when Escape or
    the tile (dismiss) closes it while it has the focus, to give the focus back. Named alerts-panel
    for the automation channel."""

    raise_on_press = False

    def __init__(
        self,
        alerts: AlertService,
        anchor: Callable[[], PanelAnchor],
        on_see_all: Callable[[], None],
        on_close: Callable[[], None] = lambda: None,
    ) -> None:
        super().__init__("Alerts", band=Band.PANEL)
        self.name = "alerts-panel"
        self._on_close = on_close
        self._alerts = alerts
        self._anchor = anchor
        self.padding = (OUTLINE, OUTLINE, OUTLINE, OUTLINE)
        # Where the tail's centre is, from the box's left edge.
        self.tail_x = 0.0
        self._tail = Tail(self)
        VerticalLayout()
        self.scroll = ScrollArea(padding=LIST_PADDING).expand().fill()
        self.list: Widget | None = None
        self.strip = PanelStrip(self._see_all, alerts.dismiss_all).fill()
        self._on_see_all = on_see_all
        self.on(alerts.changed, self._update)
        self._update()

    def _see_all(self) -> None:
        self.close()
        self._on_see_all()

    def dismiss(self) -> None:
        """Closes the panel (Escape, the tile), and gives the focus back if it has it."""
        if not self.is_destroyed():
            focused = self.focused
            self.close()
            if focused:
                self._on_close()

    def _update(self) -> None:
        """Makes the list again from the open alerts, and sizes and places the panel for it."""
        alerts = self._alerts.alerts
        if self.list is not None:
            self.list.destroy()
        with self.scroll:
            self.list = Widget(name="list")
        with self.list, VerticalLayout(gap=ITEM_GAP):
            if not alerts:
                EmptyState(EMPTY_TEXT).fill()
            open_sections(
                alerts, self._alerts.now(), self._alerts.dismiss, general_above=GENERAL_ABOVE
            )
        self.strip.dismiss_all.set_hidden(not alerts)
        self.place()

    def box_height(self) -> float:
        """The box's height: the list's (up to the most) and the strip's, in the outline."""
        list_width = PANEL_WIDTH - 2 * (OUTLINE + LIST_PADDING)
        assert self.list is not None
        content = self.list.calculate_min_height(list_width) + 2 * LIST_PADDING
        most = PANEL_MAX_HEIGHT - 2 * OUTLINE - STRIP_HEIGHT
        return 2 * OUTLINE + min(content, most) + STRIP_HEIGHT

    def place(self) -> None:
        """Sizes the panel for its list and places it at the anchor, the tail at the tile's centre
        (kept on the box's bottom edge, clear of its outline at the sides)."""
        box_width, box_height = PANEL_WIDTH, self.box_height()
        anchor = self._anchor()
        box_left = anchor.right - box_width
        lowest = TAIL_HALF + 2 * OUTLINE
        self.tail_x = max(min(anchor.tile_centre - box_left, box_width - lowest), lowest)
        self.move((box_left, anchor.tile_top - TILE_GAP - box_height))
        self.set_size((box_width, box_height))

    def get_shadow(self) -> BoxShadow | None:
        return SHADOW

    def on_paint(self) -> None:
        dc = self.create_window_dc()
        size = self.get_window_size()
        theme = fsuae_theme(self.theme)
        dc.set_pen_colour(theme.workspace_outline)
        dc.set_fill_colour(theme.card_background)
        dc.draw_filled_rectangle_with_outline((0, 0), size)
        # The strip's background, which the tail joins.
        self._tail.update(self.tail_x, theme.workspace_outline, theme.panel_background)

    def on_navigation(self, event: NavigationEvent) -> None:
        match event.value:
            case Navigation.BACK | Navigation.MENU:
                self.dismiss()
            case _:
                pass
