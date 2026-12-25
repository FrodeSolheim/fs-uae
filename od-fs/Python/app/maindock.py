"""The main window's dock (app/dock.py): its tiles and what they do, shown while the UI is (with the
session window above it), and Mod+D, which gives it the keyboard focus. Games, Demos, Arcade, Disks
and Help do nothing yet, and are disabled. Alerts opens and closes the Alerts panel, and is in the
warning state (app/dock.py) while an open alert is a warning or an error, else shows a dot while
there are open alerts; F12 opens the panel too, when it shows the UI while there are open
alerts the panel has not shown (the in-session alert points at F12 for them). ROMs has the
Kickstart hint (app/kickstarthint.py)."""

from collections.abc import Sequence

import _fsapp
from fsapp.api.surface.v1 import Keycode
from fsgui.signal import Signal
from fsgui.window import Window
from fsgui.windowmanager import WindowManager, set_reserved_bottom
from fsuae.alertservice import Alert, AlertService, Severity
from fsuae.configwindow import ConfigurationWindow, new_configuration, open_configuration_dialog
from fsuae.gui.alertspanel import AlertsPanel, PanelAnchor
from fsuae.gui.alertswindow import AlertsWindow
from fsuae.roms.rommanagerwindow import ROMManagerWindow
from fsuae.services.settingsservice import SettingsService
from fsuae.settingswindow import SettingsWindow
from fsuae.workspace import DOCK_SETTING, dock_shown

from app.dock import DOCK_HEIGHT, TILE_SIZE, Dock, DockItem, DockTile
from app.dock import PADDING as DOCK_PADDING
from app.kickstarthint import KickstartHint
from app.uiwindows import UIWindows

# How far the Alerts panel's box is from the client area's right edge (its bottom edge is
# alertspanel.TILE_GAP above the Alerts tile).
PANEL_MARGIN = 8
NEEDS_ATTENTION = "needs attention"

# The Alerts tile's panel and the Kickstart hint, once the dock is set up (for the test aids).
_alerts_tile: "AlertsTile | None" = None
_kickstart_hint: KickstartHint | None = None


def alerts_tile() -> "AlertsTile | None":
    return _alerts_tile


def kickstart_hint() -> KickstartHint | None:
    return _kickstart_hint


class AlertsTile:
    """The Alerts tile's panel: opened and closed by the tile, which is held while it is open, in
    the warning state while an open alert is a warning or an error, and else has the dot while there
    are open alerts. The panel takes the keyboard focus when it opens, and
    gives it back to the window that had it when the tile or Escape closes it while it still has it;
    it stays open when it loses the focus, and closes when the UI hides. F12 opens it with the UI
    (UIWindows.f12_panel: wanted and open) while an open alert has not been shown in it: once shown
    there, an alert has been seen, and F12 only shows the UI."""

    def __init__(self, alerts: AlertService) -> None:
        self._alerts = alerts
        self._dock: Dock | None = None
        self._tile: DockTile | None = None
        self.panel: AlertsPanel | None = None
        # The window that had the focus when the panel opened.
        self._previous_focus: Window | None = None
        # The open alerts the panel has shown.
        self._shown: set[Alert] = set()

    def attach(self, dock: Dock, tile: DockTile) -> None:
        self._dock = dock
        self._tile = tile
        tile.dot_description = NEEDS_ATTENTION
        self._alerts.changed.connect(self._alerts_changed)
        self._update_tile()

    def _alerts_changed(self) -> None:
        self._update_tile()
        self._note_shown()

    def _update_tile(self) -> None:
        if self._tile is not None:
            alerts = self._alerts.alerts
            self._tile.set_warning(warning_text(alerts))
            self._tile.set_dot(bool(alerts))

    def _note_shown(self) -> None:
        """Forgets the alerts that are no longer open, and while the panel is open, notes the open
        alerts as shown."""
        alerts = set(self._alerts.alerts)
        self._shown &= alerts
        if self.panel is not None:
            self._shown |= alerts

    def wanted(self) -> bool:
        """Whether F12 is to open the panel: it is closed, and an open alert has not been shown in
        it."""
        return self.panel is None and any(a not in self._shown for a in self._alerts.alerts)

    def open(self, previous_focus: Window | None) -> None:
        """Opens the panel, which gives the focus to previous_focus when it closes."""
        if self.panel is None:
            self._open(previous_focus)

    def toggle(self) -> None:
        if self.panel is not None:
            self.panel.dismiss()
            return
        self._open(WindowManager.get().focused_window)

    def _open(self, previous_focus: Window | None) -> None:
        self._previous_focus = previous_focus
        panel = AlertsPanel(self._alerts, self._anchor, self._see_all, self._give_focus_back)
        panel.on_destroy(self._closed)
        self.panel = panel
        self._note_shown()
        panel.show()
        if self._tile is not None:
            self._tile.set_held(True)

    def close(self) -> None:
        """Closes the panel, if it is open."""
        if self.panel is not None:
            self.panel.close()

    def _give_focus_back(self) -> None:
        previous = self._previous_focus
        self._previous_focus = None
        if previous is not None and not previous.is_destroyed() and previous.visible:
            previous.focus()

    def _anchor(self) -> PanelAnchor:
        assert self._dock is not None and self._tile is not None
        x, y = self._dock.get_position()
        tile_x, _ = self._tile.get_position()
        return PanelAnchor(
            right=x + self._dock.get_width() - PANEL_MARGIN,
            tile_top=y + DOCK_PADDING,
            tile_centre=x + tile_x + TILE_SIZE / 2,
        )

    def _closed(self) -> None:
        self.panel = None
        if self._tile is not None:
            self._tile.set_held(False)

    def _see_all(self) -> None:
        AlertsWindow.open(self._alerts)


def warning_text(alerts: Sequence[Alert]) -> str:
    """What the Alerts tile's warning state says: how many open alerts are errors and warnings
    ("1 warning", "2 errors and 1 warning"), or "" for none."""
    counts = (
        (sum(a.severity == Severity.ERROR for a in alerts), "error"),
        (sum(a.severity == Severity.WARNING for a in alerts), "warning"),
    )
    return " and ".join(f"{n} {word}{'' if n == 1 else 's'}" for n, word in counts if n)


def setup_dock(ui: UIWindows, alerts: AlertService) -> Dock:
    """Puts the dock along the bottom of the main window's client area, shown while the UI is
    (zoomed windows stay above it), and registers Mod+D."""
    dock: Dock
    alerts_tile = AlertsTile(alerts)

    def open_configuration() -> None:
        open_configuration_dialog(dock, alerts)

    dock = Dock(
        left=[
            DockItem("New", "New", new_configuration, tooltip="New configuration"),
            DockItem("Open", "Open", open_configuration, tooltip="Open configuration"),
        ],
        centre=[
            DockItem("Games", "Games", None),
            DockItem("Demos", "Demos", None),
            DockItem("Arcade", "Arcade", None),
            DockItem("Disks", "Disks", None),
            DockItem("ROMs", "ROMs", show_rom_manager, tooltip="ROM manager"),
        ],
        right=[
            DockItem("Settings", "Settings", show_settings),
            DockItem("Help", "Help", None),
        ],
        end=[DockItem("Alerts", "Alerts", alerts_tile.toggle)],
    )
    alerts_tile.attach(dock, dock.tile("Alerts"))
    ui.shown_changed.connect(lambda: None if ui.is_shown() else alerts_tile.close())
    ui.f12_panel = alerts_tile
    global _alerts_tile
    _alerts_tile = alerts_tile
    settings = SettingsService.instance()
    # The dock's part of the client area's bottom, which zoomed windows and the drop panel keep
    # clear, while the Workspace menu's Show dock is on.
    shown_changed = Signal[[]]()

    def follow() -> None:
        on = dock_shown(settings)
        dock.set_visible(ui.is_shown() and on)
        set_reserved_bottom(DOCK_HEIGHT if on else 0)
        ui.session_window_margin = DOCK_HEIGHT if on else 0
        if not on:
            alerts_tile.close()
        shown_changed.emit()

    def setting_changed(key: str) -> None:
        if key == DOCK_SETTING:
            follow()

    ui.shown_changed.connect(follow)
    settings.changed.connect(setting_changed)
    global _kickstart_hint
    # Not while the UI is to hide when the start zoom ends: the pill would be in front of the zoom.
    _kickstart_hint = KickstartHint(
        dock,
        dock.tile("ROMs"),
        lambda: ui.is_shown() and not ui.hides_after_zoom() and dock_shown(settings),
        shown_changed,
        show_rom_manager,
    )
    follow()

    def dock_shortcut() -> None:
        """Mod+D: gives the dock the keyboard focus (showing the UI if it is hidden), or from the
        dock, gives it back; nothing while the dock is turned off."""
        if dock.focused:
            dock.leave_keyboard()
            return
        if not dock_shown(settings):
            return
        if not ui.is_shown():
            ui.show()
        dock.enter_keyboard()

    _fsapp.register_shortcut(Keycode.D, _fsapp.SHORTCUT_MOD, dock_shortcut)
    return dock


def show_rom_manager() -> None:
    """Opens the ROM manager, over the configuration window that had the focus last, if any."""
    ROMManagerWindow.open(over=ConfigurationWindow.last_focused())


def show_settings() -> None:
    SettingsWindow.instance().show()
