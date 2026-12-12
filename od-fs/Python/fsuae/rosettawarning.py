"""The warning when the x86_64 (Intel) version of FS-UAE runs under Rosetta on a Mac with Apple
silicon, where the arm64 version runs natively and faster."""

import ctypes
import logging
import sys
from collections.abc import Callable

import _fsapp

from fsuae.alertservice import Alert, AlertAction, AlertService, Scope, Severity

logger = logging.getLogger(__name__)

ALERT_ID = "rosetta"

DOWNLOAD_URL = "https://fs-uae.net/download"


def running_under_rosetta() -> bool:
    """Whether this process is translated by Rosetta: macOS's sysctl.proc_translated is 1. On an
    Intel Mac the name does not exist."""
    if sys.platform != "darwin":
        return False
    try:
        sysctlbyname = ctypes.CDLL(None).sysctlbyname
    except (OSError, AttributeError):
        logger.exception("Could not find sysctlbyname")
        return False
    sysctlbyname.argtypes = [
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_size_t),
        ctypes.c_void_p,
        ctypes.c_size_t,
    ]
    sysctlbyname.restype = ctypes.c_int
    value = ctypes.c_int(0)
    size = ctypes.c_size_t(ctypes.sizeof(value))
    result = sysctlbyname(
        b"sysctl.proc_translated", ctypes.byref(value), ctypes.byref(size), None, 0
    )
    return result == 0 and value.value == 1


def open_download_page() -> None:
    _fsapp.open_url(DOWNLOAD_URL)


def rosetta_alert() -> Alert:
    return Alert(
        ALERT_ID,
        Severity.WARNING,
        "Intel version on Apple silicon",
        "This is FS-UAE for Intel Macs, running slower under Rosetta. "
        "Download FS-UAE for Apple silicon to run it natively.",
        Scope.GENERAL,
        actions=(AlertAction("download", "Download page", open_download_page),),
    )


def check_rosetta(
    alerts: AlertService, under_rosetta: Callable[[], bool] = running_under_rosetta
) -> None:
    """Raises the warning when FS-UAE runs under Rosetta."""
    if under_rosetta():
        alerts.add(rosetta_alert())
