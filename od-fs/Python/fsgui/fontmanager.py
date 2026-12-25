import glob
import os
from typing import Optional

from fsapp.api.surface.v1 import Font as LoadedFont

from .font import UI_TITLE_FONT_SIZE, Font, FontWeight
from .internal.api import get_api
from .resources import get_fonts_dirs

# The UI's font (Font's name "UI"): Inter, from Inter/InterVariable.ttf.
UI_FONT_NAME = "Inter/Inter"


class FontManager:
    _instance: Optional["FontManager"] = None

    @classmethod
    def get(cls):
        if cls._instance is None:
            cls._instance = FontManager("__sentinel__")
        return cls._instance

    def __init__(self, sentinel: str):
        if sentinel != "__sentinel__":
            raise Exception("Missing __sentinel__")

        self._font_cache: dict[tuple[str, int, FontWeight, float, float, bool], LoadedFont] = {}

    @property
    def medium_font_14(self):
        return Font(UI_FONT_NAME, 14, FontWeight.MEDIUM)

    @property
    def semi_bold_font_14(self):
        return Font(UI_FONT_NAME, 14, FontWeight.SEMI_BOLD)

    @property
    def bold_font_14(self):
        return Font(UI_FONT_NAME, 14, FontWeight.BOLD)

    def get_with_cache(
        self,
        name: str,
        size: int,
        weight: FontWeight = FontWeight.NORMAL,
        *,
        optical_size: float = 0,
        letter_spacing: float = 0,
        hinting: bool = True,
    ) -> LoadedFont:
        """The font loaded at size in pixels, cached per name, pixel size, weight, optical size and
        letter spacing in pixels and hinting (see Font): the variable font <name>Variable.ttf or
        <name>[<axes>].ttf if there is one, at the weight and optical size, or else the file
        <name>-<weight>.ttf."""
        if name == "UI":
            name = UI_FONT_NAME
        # REVIEW: Temporary trial: all text unhinted.
        hinting = False

        cache_key = (name, size, weight, optical_size, letter_spacing, hinting)
        try:
            return self._font_cache[cache_key]
        except KeyError:
            pass

        weight_name = _WEIGHT_NAMES[weight]
        font_path = _find_variable_font(name) or _find_font(f"{name}-{weight_name}.ttf")
        if font_path is None:
            raise FileNotFoundError(f"{name}-{weight_name}.ttf")

        font = get_api().load_font(
            font_path,
            size,
            weight=weight.value,
            optical_size=optical_size,
            letter_spacing=letter_spacing,
            hinting=hinting,
        )
        self._font_cache[cache_key] = font
        return font

    def get_bold_ui_font(self) -> Font:
        """The font of windows' titles (fsgui/windowtitlebar.py), at UI_TITLE_FONT_SIZE."""
        return Font(UI_FONT_NAME, UI_TITLE_FONT_SIZE, FontWeight.SEMI_BOLD)

    def get_ui_font(self) -> Font:
        return Font("UI")

    def get_title_font_temp(self) -> Font:
        # return self.semi_bold_font_16
        return self.bold_font_14

    # # FIXME: size: int or float?
    # def get_font(self, name: str, size: int, weight: FontWeight):
    #     cache_key = (name, size, weight)
    #     # cached_font = self._font_cache.get(cache_key)
    #     # if cached_font:
    #     #     return cached_font
    #     try:
    #         return self._font_cache[cache_key]
    #     except KeyError:
    #         # _fsapp_font.load(name, size)
    #         pass


# The weights' names in static font files' names.
_WEIGHT_NAMES = {
    FontWeight.NORMAL: "Regular",
    FontWeight.MEDIUM: "Medium",
    FontWeight.SEMI_BOLD: "SemiBold",
    FontWeight.BOLD: "Bold",
    FontWeight.EXTRA_BOLD: "ExtraBold",
    FontWeight.BLACK: "Black",
}


def _find_variable_font(name: str) -> str | None:
    """The path of the family's variable font, named <name>Variable.ttf (as Inter names it) or
    <name>[<axes>].ttf (as Google Fonts and JetBrains Mono name it: JetBrainsMono[wght].ttf), in
    the first fonts directory that has one."""
    for fonts_dir in get_fonts_dirs():
        path = os.path.join(fonts_dir, f"{name}Variable.ttf")
        if os.path.exists(path):
            return path
        paths = sorted(glob.glob(glob.escape(os.path.join(fonts_dir, name)) + "[[]*].ttf"))
        if paths:
            return paths[0]
    return None


def _find_font(file_name: str) -> str | None:
    """The path of the font file in the first fonts directory that has it."""
    for fonts_dir in get_fonts_dirs():
        path = os.path.join(fonts_dir, file_name)
        if os.path.exists(path):
            return path
    return None
