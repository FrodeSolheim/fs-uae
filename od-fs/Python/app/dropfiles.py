"""Files dragged over and dropped on FS-UAE's window: a widget under the pointer that takes file
drops (a drive's card on the configuration window's Summary page) gets the drag and the drop;
elsewhere, a file MultiView can show (a picture) opens in MultiView, a playable file (PLAYABLE in
fsuae/playable.py: a WHDLoad archive, floppy images or an RP9 package) or a configuration file
(.fs-uae or .uae, opened as Open opens it) in a configuration window (a refused package, and a
configuration file that cannot be read, are errors), and any other file is reported as one that
cannot be played (ErrorReports: a requester in the workspace). The floppy images dropped together
open in one window, an A500 with them in the swap list, in the order of their names, and the first
in DF0. A file an emulator plugin runs (fsemu.emulatorplugins: a C64, Atari ST, ZX Spectrum or
Amstrad CPC file, a DOS program, a console's game or an arcade game) starts in it at once, as from
the command line. The drop panel (app/droppanel.py) follows the drag (dragging_changed) and lists
PLAYABLE."""

import logging
import os

import _fsapp_surface
from fsapp.api.surface._handover import capsule_of
from fsapp.eventname import EventName
from fsapp.eventservice import Event, EventService
from fsemu.emulatorplugins import emulator_plugin_for_file
from fsgui.scale import get_scale, position_from_pixels
from fsgui.signal import Signal
from fsgui.types import PointerPosition
from fsgui.window import Window
from fsgui.windowmanager import WindowManager
from fsuae.alertservice import Alert, AlertService, Scope, Severity
from fsuae.configwindow import (
    ConfigurationWindow,
    open_floppy_images,
    open_new_configuration,
    open_whdload_archive,
    read_configuration_file,
    rp9_title_configuration,
)
from fsuae.gui.errorrequester import ErrorReports
from fsuae.multiview import can_open as multiview_can_open
from fsuae.multiview.multiviewwindow import open_file as open_in_multiview
from fsuae.playable import CONFIGURATION_FILE, FLOPPY, RP9, WHDLOAD
from fsuae.unplayable import report_unplayable

from app.launch import start_emulator_plugin
from app.uiwindows import UIWindows

logger = logging.getLogger(__name__)


def _target(event: Event) -> tuple[Window | None, PointerPosition]:
    """The fsgui window under a drag or a drop (fs/app/drop.h names its surface), or None, and the
    position in it in design units."""
    surface_id = int(event.get("strdata2") or 0)
    position = position_from_pixels(
        (event.get("floatdata", 0.0), event.get("floatdata2", 0.0)), get_scale()
    )
    if surface_id:
        for window in WindowManager.get().get_windows():
            if window.is_destroyed():
                continue
            if _fsapp_surface.get_id(capsule_of(window.surface.handle)) == surface_id:
                return window, position
    return None, position


class DroppedFiles:
    def __init__(self, ui: UIWindows, event_service: EventService, alerts: AlertService) -> None:
        self._ui = ui
        self._alerts = alerts
        self._dragging = False
        # Whether a drag is under way (from its first position to its end), and the floppy images
        # dropped in it so far, opened together at its end.
        self._in_drag = False
        self._floppies: list[str] = []
        # Emitted when is_dragging() changes.
        self.dragging_changed = Signal[[]]()
        event_service.add_listener(EventName.FSAPP_DROP_FILE, self._on_drop_file)
        event_service.add_listener(EventName.FSAPP_DROP_POSITION, self._on_drop_position)
        event_service.add_listener(EventName.FSAPP_DROP_COMPLETE, self._on_drop_complete)

    def is_dragging(self) -> bool:
        """Whether a file is being dragged over the window where a drop would go to the workspace
        (not to a widget that takes it, such as a drive's card). What is dragged is not known
        before the drop."""
        return self._dragging

    def _set_dragging(self, dragging: bool) -> None:
        if dragging != self._dragging:
            self._dragging = dragging
            self.dragging_changed.emit()

    def _on_drop_position(self, event: Event) -> None:
        self._in_drag = True
        window_manager = WindowManager.get()
        window_manager.handle_drag(*_target(event))
        self._set_dragging(not window_manager.has_drag_target())

    def _on_drop_complete(self, event: Event) -> None:
        WindowManager.get().handle_drag_end()
        self._set_dragging(False)
        self._in_drag = False
        self._open_floppies()

    def _on_drop_file(self, event: Event) -> None:
        path = event.get("strdata", "")
        self._set_dragging(False)
        if WindowManager.get().handle_file_drop(*_target(event), path):
            return
        if multiview_can_open(path):
            if not self._ui.is_shown():
                self._ui.show()
            open_in_multiview(path)
            logger.info("Dropped %s: opened in MultiView", path)
            return
        if not self._play(path, together=self._in_drag):
            report_unplayable(path)

    def open_path(self, path: str) -> bool:
        """Opens the file as a drop on the window plays it (a configuration file, an RP9 package,
        floppy images, a file an emulator plugin runs, a WHDLoad archive), for a file opened from
        the workspace's drawers; returns False, reporting nothing, for any other file."""
        return self._play(path, together=False)

    def _play(self, path: str, *, together: bool) -> bool:
        """Opens or starts the file as a drop does, the floppy images of one drag together
        (together: the drop's end opens them); False for a file that is not played."""
        if CONFIGURATION_FILE.matches(path):
            self._open_configuration_file(path)
            return True
        if RP9.matches(path):
            self._open_rp9_package(path)
            return True
        if FLOPPY.matches(path):
            self._floppies.append(path)
            # A drop with no drag (as the test input's) has no end.
            if not together:
                self._open_floppies()
            return True
        if (plugin := emulator_plugin_for_file(path)) is not None:
            # Started at once, as from the command line (a session running stops first).
            logger.info("Dropped %s: starts in the %s plugin", path, plugin.title)
            start_emulator_plugin(path, plugin)
            return True
        if not WHDLOAD.matches(path):
            return False
        self._show_ui()
        unused = self._unused_window()
        window = open_whdload_archive(path, in_place_of=unused)
        self._log_opened(path, unused, window)
        return True

    def _open_configuration_file(self, path: str) -> None:
        # Read before anything is shown or taken, as Open reads it: a file that cannot be read
        # leaves every window as it was.
        try:
            opened = read_configuration_file(path)
        except OSError as e:
            logger.error("Dropped %s: cannot be read: %s", path, e)
            name = os.path.basename(path)
            ErrorReports.instance().report(
                Alert(
                    f"drop:{path}",
                    Severity.ERROR,
                    f"Cannot open {name}",
                    f"{name} cannot be read ({e.strerror or e}).",
                    Scope.GENERAL,
                    path=path,
                )
            )
            return
        self._show_ui()
        unused = self._unused_window()
        window = open_new_configuration(*opened, in_place_of=unused)
        self._log_opened(path, unused, window)

    def _open_rp9_package(self, path: str) -> None:
        # Read before anything is shown or taken: a refused package leaves every window as it was,
        # and its alert is shown over the emulation while the UI is hidden.
        opened = rp9_title_configuration(path, self._alerts)
        if opened is None:
            logger.info("Dropped %s: refused (see the alert)", path)
            return
        self._show_ui()
        unused = self._unused_window()
        window = open_new_configuration(*opened, in_place_of=unused)
        self._log_opened(path, unused, window)

    def _open_floppies(self) -> None:
        paths = self._floppies
        self._floppies = []
        if not paths:
            return
        self._show_ui()
        unused = self._unused_window()
        window = open_floppy_images(paths, in_place_of=unused)
        self._log_opened(", ".join(paths), unused, window)

    def _show_ui(self) -> None:
        # Shown as F12 shows it, but with no new window: the window opened next takes the focus.
        if not self._ui.is_shown():
            self._ui.show()

    @staticmethod
    def _log_opened(
        path: str, unused: ConfigurationWindow | None, window: ConfigurationWindow
    ) -> None:
        where = "in place of an unused window" if unused else "in a new window"
        logger.info('Dropped %s: opened %s, "%s"', path, where, window.get_title())

    def _unused_window(self) -> ConfigurationWindow | None:
        unused = ConfigurationWindow.unused_windows()
        last = self._ui.last_focused_window()
        if isinstance(last, ConfigurationWindow) and last in unused:
            return last
        return unused[-1] if unused else None
