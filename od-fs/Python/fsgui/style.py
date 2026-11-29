from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .theme import ThemeColour


class Style:
    def __init__(self) -> None:
        # None: no background of its own; the widget is drawn on what is behind it (a window
        # without one has its theme's window_background). A role follows the widget's theme
        # (Widget.get_background_colour).
        self.background_color: "ThemeColour | None" = None
