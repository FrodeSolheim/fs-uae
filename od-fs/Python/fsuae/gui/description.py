"""A description: the line or two of explanation under a setting or a choice, smaller than the
widgets' text and in the secondary text colour, wherever FS-UAE's windows have one (the Settings
window, the crash window); and a path in a description's place, on one line (PathDescription)."""

from fsgui.font import UI_DESCRIPTION_FONT_SIZE, Font
from fsgui.label import Label
from fsuae.gui.theme import secondary_text

# The descriptions' font, at their own size (fsgui/font.py).
DESCRIPTION_FONT = Font("UI", UI_DESCRIPTION_FONT_SIZE)


class Description(Label):
    """A description, wrapped, in the secondary text colour, in DESCRIPTION_FONT."""

    def __init__(self, text: str = "") -> None:
        super().__init__(text, font=DESCRIPTION_FONT, wrap=True, text_color=secondary_text)


class PathDescription(Label):
    """A path as a description (a folder under its name): in DESCRIPTION_FONT and the secondary
    text colour as a description, but always on one line, its start cut off after an ellipsis
    when it does not fit, so that its last folders show."""

    def __init__(self, path: str = "") -> None:
        super().__init__(path, font=DESCRIPTION_FONT, elide_start=True, text_color=secondary_text)
