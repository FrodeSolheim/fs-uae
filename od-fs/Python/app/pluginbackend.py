"""What applies the plugins' overrides (fsuae.api.plugin._uiparts.Backend): the main window's title
(the window API) and the area fit's pictures (the picture API)."""

import fsemu
from fsuae.api.picture import v1 as picture_v1

from app.mainwindow import MainWindow


class PluginBackend:
    def __init__(self, main_window: MainWindow) -> None:
        self._main_window = main_window

    def set_window_title(self, title: str | None) -> None:
        self._main_window.set_title(title)

    def set_picture(self, pal: picture_v1.Picture | None, ntsc: picture_v1.Picture | None) -> None:
        fsemu.set_area_pictures(_area_picture(pal), _area_picture(ntsc))


def _area_picture(picture: picture_v1.Picture | None) -> fsemu.AreaPicture | None:
    """An area fit picture for fsemu (0: FS-UAE's own pixel aspect ratio)."""
    if picture is None:
        return None
    x, y, width, height = picture.area
    return (x, y, width, height, picture.pixel_aspect_ratio or 0.0)
