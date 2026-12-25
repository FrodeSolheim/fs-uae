from fsapp.eventservice import Event, EventService
from fsuae import monitorknobs
from fsuae.alertservice import Severity
from fsuae.gui.notificationservice import NotificationService
from fsuae.gui.notificationtype import NotificationType

FIT_POLICY_EVENT = "FSEMU_FIT_POLICY"
FILTER_EVENT = "FSEMU_FILTER"
MONITOR_EVENT = "FSEMU_MONITOR"

DURATION = 3

# By the names fsemu sends (fs/emu/layout.h).
FIT_POLICIES = {
    "fit": ("Scaling: normal", "As large as fits, in the right shape"),
    "lines": ("Scaling: lines", "Even lines, in the right shape"),
    "integer": ("Scaling: integer", "Even pixels, close to the right shape"),
    "stretch": ("Scaling: stretch", "Fills the window"),
}
FILTERS = {
    "linear": ("Filter: linear", "Smooth"),
    "sharp": ("Filter: sharp", "Even pixels, blended only at their edges"),
    "nearest": ("Filter: nearest", "Hard pixels, uneven unless the scaling is integer"),
}


def _signed(value: int) -> str:
    """A knob's value, with a minus sign for a negative one."""
    return f"−{-value}" if value < 0 else str(value)


def monitor_text(data: str) -> tuple[str, str] | None:
    """The alert for a monitor knob's event (fs/emu/layout.h, FSEMU_LAYOUT_MONITOR_EVENT): "position
    <h> <v>", or "size <pal|ntsc> <h> <v>"; None for anything else."""
    words = data.split()
    try:
        if len(words) == 3 and words[0] == "position":
            h, v = int(words[1]), int(words[2])
            return (
                f"Picture position: {_signed(h)}, {_signed(v)}",
                "Mod+arrows move the picture",
            )
        if len(words) == 4 and words[0] == "size" and words[1] in ("pal", "ntsc"):
            ntsc = words[1] == "ntsc"
            h, v = int(words[2]), int(words[3])
            width, height = monitorknobs.crop_size((h, v), ntsc)
            return (
                f"Picture size: {_signed(h)}, {_signed(v)}",
                f"Shows {width} × {height} of the {words[1].upper()} picture",
            )
    except ValueError:
        pass
    return None


class PictureNotification:
    """Says in an alert over the emulation how the picture is scaled or filtered, or where the
    monitor knobs are, when a shortcut changes it, on the app events that fsemu pushes
    (fs/emu/layout.h)."""

    def __init__(
        self, notification_service: NotificationService, event_service: EventService
    ) -> None:
        self._notification_service = notification_service
        event_service.add_listener(FIT_POLICY_EVENT, self._on_fit_policy)
        event_service.add_listener(FILTER_EVENT, self._on_filter)
        event_service.add_listener(MONITOR_EVENT, self._on_monitor)

    def _on_fit_policy(self, event: Event) -> None:
        self._show(FIT_POLICIES.get(event.get("strdata", "")))

    def _on_filter(self, event: Event) -> None:
        self._show(FILTERS.get(event.get("strdata", "")))

    def _on_monitor(self, event: Event) -> None:
        self._show(monitor_text(event.get("strdata", "")))

    def _show(self, text: tuple[str, str] | None) -> None:
        if text is None:
            return
        title, description = text
        self._notification_service.create_notification(
            NotificationType.PICTURE,
            title,
            description,
            severity=Severity.INFO,
            duration=DURATION,
        )
        self._notification_service.show_notification(NotificationType.PICTURE)
