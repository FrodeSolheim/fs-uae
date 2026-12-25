"""Whether controllers work while FS-UAE's window does not have focus: the global setting
controllers_in_background ("1" when they do, "0" when they do not, and not set for the default,
which is SDL's and its environment variable's), handed to fsemu, which gives it to SDL. A change
applies at once."""

from collections.abc import Callable

from fsuae.services.settingsservice import SettingsService

CONTROLLERS_IN_BACKGROUND_SETTING = "controllers_in_background"


def follow_controllers_in_background(
    settings: SettingsService, set_in_background: Callable[[bool | None], None]
) -> None:
    """Hands controllers_in_background to set_in_background (fsemu.set_controllers_in_background)
    now and whenever it changes: None when it is not set (or is neither 1 nor 0)."""

    def apply() -> None:
        value = settings.get(CONTROLLERS_IN_BACKGROUND_SETTING)
        set_in_background({"1": True, "0": False}.get(value))

    def on_changed(key: str) -> None:
        if key == CONTROLLERS_IN_BACKGROUND_SETTING:
            apply()

    apply()
    settings.changed.connect(on_changed)
