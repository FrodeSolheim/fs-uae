"""Version 1 of the window API: FS-UAE's main window, from a plugin's UI half, on the UI thread.

Provisional: version 1 may still change until it is declared stable. FS-UAE implements the
interface (WindowAPI). The module imports in plain Python, so a plugin's logic can be tested outside
FS-UAE with a fake of the interface.

A title a plugin sets is its override: it lasts until the plugin gives it back (None) or the
plugin's UI half is turned off, also from one session to the next. When several plugins set one, the
latest wins, and when it gives it back, the one before it is shown again.
"""

from typing import Protocol


class WindowAPI(Protocol):
    """The window API, version 1, bound to a plugin's UI half."""

    def set_window_title(self, title: str | None) -> None:
        """Shows title as the main window's title (in its title bar, and as the host window's
        title, with FS-UAE's version after it), or with None, FS-UAE's own again."""
        ...


__all__ = ["WindowAPI"]
