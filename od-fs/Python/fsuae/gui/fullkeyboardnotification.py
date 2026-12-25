import sys

from fsapp.eventservice import Event, EventService
from fsuae.alertservice import Severity
from fsuae.gui.notificationservice import NotificationService
from fsuae.gui.notificationtype import NotificationType

# The shortcut modifier's name (fsapp's Mod).
SHORTCUT_MOD = "Cmd" if sys.platform == "darwin" else "Alt"


def mouse_grabbed_description(full_keyboard: bool) -> str:
    """How to let go of the mouse grab, which in full keyboard emulation is F12+G, not Mod+G."""
    modifier = "F12" if full_keyboard else SHORTCUT_MOD
    return f"{modifier}+G or middle click to release"


class FullKeyboardNotification:
    """Says over the emulation when full keyboard emulation is turned on or off, as the mouse grab's
    notification does, on the app event that fsapp pushes when it changes (FSAPP_FULL_KEYBOARD, with
    intdata 1 when on and 0 when off; -1, off with the session's end, only hides the notification;
    fs/app/main.h), and keeps the mouse grab's notification
    saying which shortcut lets go of the grab."""

    def __init__(
        self, notification_service: NotificationService, event_service: EventService
    ) -> None:
        self._notification_service = notification_service
        self._full_keyboard = False
        event_service.add_listener("FSAPP_FULL_KEYBOARD", self._on_full_keyboard)

    def _on_full_keyboard(self, event: Event) -> None:
        intdata = event.get("intdata", 0)
        full_keyboard = intdata == 1
        if full_keyboard == self._full_keyboard:
            return
        self._full_keyboard = full_keyboard
        service = self._notification_service
        if intdata == -1:
            # Off with the session's end: nothing to say, since it cannot be turned on without one.
            service.hide_notification(NotificationType.FULL_KEYBOARD)
        elif full_keyboard:
            service.create_notification(
                NotificationType.FULL_KEYBOARD,
                "Full keyboard emulation on",
                f"All keys go to the Amiga, {SHORTCUT_MOD} too. F12+K to turn it off",
                severity=Severity.INFO,
            )
        else:
            service.create_notification(
                NotificationType.FULL_KEYBOARD,
                "Full keyboard emulation off",
                f"{SHORTCUT_MOD}+K to turn it on again",
                severity=Severity.INFO,
                duration=3,
            )
        if intdata != -1:
            service.show_notification(NotificationType.FULL_KEYBOARD)
        service.create_notification(
            NotificationType.MOUSE_GRABBED,
            "Mouse cursor grabbed",
            mouse_grabbed_description(full_keyboard),
            severity=Severity.INFO,
        )
