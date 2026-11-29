"""The stale widgets (Widget.mark_stale), refreshed in fsgui's UI frame before the windows are laid
out and painted."""

import logging
from typing import TYPE_CHECKING

from .internal.api import get_api

if TYPE_CHECKING:
    from .widget import Widget
    from .window import Window

logger = logging.getLogger(__name__)

# Ordered, so that widgets are refreshed in the order they were marked.
_stale: dict["Widget", None] = {}
# While refreshing, a UI frame is requested once, at the end, for what is left.
_refreshing = False


def _is_shown(widget: "Widget") -> bool:
    window = widget.get_window_or_none()
    return window is not None and window.visible


def mark(widget: "Widget") -> None:
    if widget in _stale:
        return
    _stale[widget] = None
    if not _refreshing and _is_shown(widget):
        get_api().request_ui_frame()


def discard(widget: "Widget") -> None:
    _stale.pop(widget, None)


def has_stale_widgets(window: "Window") -> bool:
    return any(widget.get_window_or_none() is window for widget in _stale)


def refresh() -> None:
    """Refreshes the stale widgets in shown windows, once each, also those that a refresh marks
    stale. A widget marked again after its refresh, and those in hidden windows, wait."""
    global _refreshing
    refreshed: set[Widget] = set()
    _refreshing = True
    try:
        while ready := [w for w in _stale if w not in refreshed and _is_shown(w)]:
            for widget in ready:
                # Destroyed by an earlier refresh.
                if widget not in _stale:
                    continue
                del _stale[widget]
                refreshed.add(widget)
                try:
                    widget.on_refresh()
                except Exception:
                    logger.exception("Error refreshing %r", widget)
    finally:
        _refreshing = False
    if any(_is_shown(widget) for widget in _stale):
        get_api().request_ui_frame()
