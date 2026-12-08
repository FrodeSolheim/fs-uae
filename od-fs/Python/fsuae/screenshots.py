"""Where taken screenshots go: the global setting screenshots_output_dir (FS-UAE Launcher's key,
shared with FS-UAE 3), handed to fsemu, which saves the screenshots. Not set, they go to the
default screenshots directory, Screenshots in the base directory (which fsuae gives fsemu at
startup)."""

from collections.abc import Callable

from fsuae.services.settingsservice import SettingsService

SCREENSHOTS_OUTPUT_DIR = "screenshots_output_dir"


def follow_screenshots_output_dir(
    settings: SettingsService, set_output_dir: Callable[[str], None]
) -> None:
    """Hands screenshots_output_dir ("" when not set) to set_output_dir
    (fsemu.set_screenshots_output_dir) now and whenever it changes."""

    def on_changed(key: str) -> None:
        if key == SCREENSHOTS_OUTPUT_DIR:
            set_output_dir(settings.get(SCREENSHOTS_OUTPUT_DIR))

    set_output_dir(settings.get(SCREENSHOTS_OUTPUT_DIR))
    settings.changed.connect(on_changed)
