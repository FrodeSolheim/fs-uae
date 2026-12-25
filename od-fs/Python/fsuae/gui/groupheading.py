"""A group's heading: the capitals over a group of settings ("APPEARANCE", "DATA FOLDER"), as the
Settings window's pages have them."""

from fsgui.font import Font
from fsgui.label import Label
from fsuae.gui.theme import primary_text

# 13 bold, spaced 0.06 em, in capitals by the label's style, so that the text translates as written.
GROUP_HEADING_FONT = Font("UI", 13, Font.BOLD, letter_spacing=0.06)


class GroupHeading(Label):
    """A group's heading, in GROUP_HEADING_FONT, in capitals, in the primary text colour."""

    def __init__(self, text: str) -> None:
        super().__init__(text, font=GROUP_HEADING_FONT, text_color=primary_text, upper=True)
