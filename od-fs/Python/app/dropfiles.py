"""Files dragged over and dropped on FS-UAE's window: a widget under the pointer that takes file
drops (a drive's card on the configuration window's Summary page) gets the drag and the drop;
elsewhere, a file MultiView can show (a picture) opens in MultiView, a WHDLoad archive (.lha) in a
configuration window, and any other file is logged and ignored."""

import logging

import _fsapp_surface
from fsapp.eventname import EventName
from fsapp.eventservice import Event, EventService
from fsapp.surfaceapi._handover import capsule_of
from fsgui.scale import get_scale, position_from_pixels
from fsgui.types import PointerPosition
from fsgui.window import Window
from fsgui.windowmanager import WindowManager
from fsuae.configwindow import ConfigurationWindow, open_whdload_archive
from fsuae.multiview import can_open as multiview_can_open
from fsuae.multiview.multiviewwindow import open_file as open_in_multiview

from app.uiwindows import UIWindows

logger = logging.getLogger(__name__)


def _target(event: Event) -> tuple[Window | None, PointerPosition]:
    """The fsgui window under a drag or a drop (fsapp-drop.h names its surface), or None, and the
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
    def __init__(self, ui: UIWindows, event_service: EventService) -> None:
        self._ui = ui
        event_service.add_listener(EventName.FSAPP_DROP_FILE, self._on_drop_file)
        event_service.add_listener(EventName.FSAPP_DROP_POSITION, self._on_drop_position)
        event_service.add_listener(EventName.FSAPP_DROP_COMPLETE, self._on_drop_complete)

    def _on_drop_position(self, event: Event) -> None:
        WindowManager.get().handle_drag(*_target(event))

    def _on_drop_complete(self, event: Event) -> None:
        WindowManager.get().handle_drag_end()

    def _on_drop_file(self, event: Event) -> None:
        path = event.get("strdata", "")
        if WindowManager.get().handle_file_drop(*_target(event), path):
            return
        if multiview_can_open(path):
            if not self._ui.is_shown():
                self._ui.show(new_window=False)
            open_in_multiview(path)
            logger.info("Dropped %s: opened in MultiView", path)
            return
        if not path.lower().endswith(".lha"):
            logger.info("Dropped %s: not a WHDLoad archive (.lha), ignored", path)
            return
        # Shown as F12 shows it, but with no new window: the archive's window, opened next, takes
        # the focus.
        if not self._ui.is_shown():
            self._ui.show(new_window=False)
        unused = self._unused_window()
        window = open_whdload_archive(path, in_place_of=unused)
        where = "in place of an unused window" if unused else "in a new window"
        logger.info('Dropped %s: opened %s, "%s"', path, where, window.get_title())

    def _unused_window(self) -> ConfigurationWindow | None:
        unused = ConfigurationWindow.unused_windows()
        last = self._ui.last_focused_window()
        if isinstance(last, ConfigurationWindow) and last in unused:
            return last
        return unused[-1] if unused else None
