from enum import StrEnum, auto


class NotificationType(StrEnum):
    ASPECT_RATIO = auto()
    MOUSE_GRABBED = auto()
    # Full keyboard emulation turned on or off (fsuae/gui/fullkeyboardnotification.py).
    FULL_KEYBOARD = auto()
    # The picture's scaling or filter, changed by a shortcut (fsuae/gui/picturenotification.py).
    PICTURE = auto()
    # The open alerts, in full or as the chip (fsuae/gui/insessionalert.py).
    ALERTS = auto()
