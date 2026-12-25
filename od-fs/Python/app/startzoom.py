"""The start zoom: when the user starts a configuration with Start in the default front end, the
emulator window gets a title bar and borders, its client area at 1x in the middle of the host window
between the title bar's space (in fullscreen) and the dock (as the configuration window is), and
zooms as a whole to where the picture is shown (app/startzoomplan.py). The emulation surface keeps
filling the host window, with the picture where fsemu fits it, and is drawn through a drawn
rectangle that maps that target onto the client area, clipped to it, in each UI frame. The emulator
window's sidebars, in the bars around the target, fade in over the motion, over the front end and in
front of the decorations, which zoom in under them; the decorations fade out after the motion and
are then destroyed, and the backdrop, opaque behind the picture for the rest of the session,
replaces the sidebars."""

import logging
import os
import time
from collections.abc import Callable

import fsemu
from fsapp.api.surface import surface_api
from fsapp.eventservice import Event, EventService
from fsgui.easing import ease_in_out_cubic
from fsgui.scale import get_scale, to_pixels
from fsgui.signal import Signal
from fsgui.types import PixelRect
from fsgui.windowmanager import get_client_origin
from fsuae import launches, monitorknobs
from fsuae.emulatorwindow import EmulatorWindow
from uae.config.settings import VideoStandard

from app import startzoomplan
from app.dock import DOCK_HEIGHT

logger = logging.getLogger(__name__)

DURATION_VARIABLE = "FSUAE_START_ZOOM_DURATION"
HOLD_VARIABLE = "FSUAE_START_ZOOM_HOLD"
ENABLED_VARIABLE = "FSUAE_START_ZOOM"


def enabled() -> bool:
    """Whether Start in the default front end zooms. Off for now: the emulator window goes straight
    to the zoom's end result, as for other starts, unless FSUAE_START_ZOOM is 1."""
    return os.environ.get(ENABLED_VARIABLE) == "1"


def current_is_ntsc() -> bool:
    config = launches.current_configuration()
    return config is not None and VideoStandard().get(config) == "ntsc"


def current_crop(ntsc: bool) -> tuple[int, int]:
    """The crop of the current launch's monitor knobs (its configuration's, else the global
    settings', else the defaults) in its video standard."""
    config = launches.current_configuration()
    options: dict[str, str] = {}
    if config is not None:
        for key in monitorknobs.CONFIG_KEYS:
            value = config.get(key)
            if value is not None:
                options[key] = value
    knobs = monitorknobs.resolve(options, monitorknobs.global_setting)
    return monitorknobs.crop_size(knobs.size(ntsc), ntsc)


class StartZoom:
    """The start zoom, cancelled when the session ends (the emulator window goes back to borderless
    and filling the host window, with no backdrop), and planned again when the host window is
    resized, during the zoom with its progress kept and after it with the window moved to the new
    target at once."""

    def __init__(
        self,
        emulator_window: EmulatorWindow,
        event_service: EventService,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._window = emulator_window
        self._events = event_service
        self._clock = clock
        self._duration = startzoomplan.duration_from_environment(os.environ.get(DURATION_VARIABLE))
        self._hold = startzoomplan.duration_from_environment(
            os.environ.get(HOLD_VARIABLE), startzoomplan.DEFAULT_HOLD
        )
        # The zoom's course, from Start until the emulator window is restored.
        self._course: startzoomplan.Course | None = None
        self._crop = startzoomplan.PAL_CROP
        self._ntsc = False
        self._on_end: Callable[[], None] | None = None
        # Emitted when the motion has changed (a step, the end, a cancel).
        self.moved = Signal[[]]()
        self._api = surface_api(1)
        self._ui_frame = self._api.on_ui_frame(self._on_ui_frame)
        emulator_window.fill_rect_changed.connect(self._on_fill_rect_changed)
        event_service.add_listener(fsemu.SESSION_ENDED_EVENT, self._on_session_ended)
        event_service.add_listener(fsemu.FIRST_FRAME_EVENT, self._on_first_frame)

    def close(self) -> None:
        """Stops following the UI frames, the host window's size and the session."""
        self._ui_frame.cancel()
        self._window.fill_rect_changed.disconnect(self._on_fill_rect_changed)
        self._events.remove_listener(self._on_session_ended, fsemu.SESSION_ENDED_EVENT)
        self._events.remove_listener(self._on_first_frame, fsemu.FIRST_FRAME_EVENT)

    def is_running(self) -> bool:
        return self._course is not None and not self._course.done

    def motion(self, ahead: float = 0.0) -> float | None:
        """The zoom's eased progress from 0 to 1 (1 after its end), at its last step or seconds
        ahead of it, until the emulator window is restored, else None."""
        return None if self._course is None else self._course.motion(ahead)

    def start(self, on_end: Callable[[], None]) -> None:
        """Starts the zoom for the current launch; on_end is called when it has ended."""
        self._ntsc = current_is_ntsc()
        self._crop = current_crop(self._ntsc)
        decorations = self._window.begin_start_zoom()
        host = self._window.fill_rect()
        target = self._target(host)
        self._course = startzoomplan.Course(
            host,
            target,
            self._crop[1] * get_scale(),
            decorations.frame_pixels(),
            self._duration,
            ease_in_out_cubic,
            self._hold,
            to_pixels(DOCK_HEIGHT, get_scale()),
            self._reserved_top(host),
        )
        self._on_end = on_end
        start = self._course.client_rect()
        logger.info(
            "Start zoom: from %s to %s in the host window's %s, %g s after %g s",
            start,
            target,
            host,
            self._duration,
            self._hold,
        )
        self._window.show_start_zoom(start)
        self._window.place_start_zoom(start, target)
        self._window.show_sidebars(target, 0.0)
        self._api.request_ui_frame()

    def skip(self) -> None:
        """A start without a zoom: the emulator window as after one, borderless with the backdrop
        opaque."""
        self.cancel()
        self._window.show_backdrop(1.0)

    def cancel(self) -> None:
        """Ends a zoom without its end, and puts the emulator window back as after a session:
        borderless, filling the host window, with no backdrop."""
        self._course = None
        self._on_end = None
        self._window.restore()
        self.moved.emit()

    def lower(self) -> None:
        """F12 or Mod+B: during the zoom the emulator window goes behind the UI at once, and the
        zoom and the sidebars' fade go on there."""
        if self.is_running():
            self._window.lower()

    def _reserved_top(self, host: PixelRect) -> int:
        """The host rectangle's top pixels above the client area (the title bar's space, which the
        emulator window covers in fullscreen)."""
        return max(to_pixels(get_client_origin()[1], get_scale()) - host[1], 0)

    def _target(self, host: PixelRect) -> PixelRect:
        return fsemu.fit_picture(host, self._crop, monitorknobs.pixel_aspect_ratio(self._crop))

    def _on_session_ended(self, event: Event) -> None:
        # REVIEW: Every session end quits FS-UAE today (the main loop ends first), so this is seen
        # only once sessions can end without quitting.
        if self._course is not None:
            logger.info("Start zoom: the session has ended, the emulator window is borderless")
        self.cancel()

    def _on_first_frame(self, event: Event) -> None:
        if self._course is not None:
            self._window.on_first_frame()

    def _on_fill_rect_changed(self) -> None:
        """The host window has been resized (in fsgui's UI frame, before this object's): the zoom is
        planned again, and the window placed in this UI frame."""
        course = self._course
        if course is None:
            return
        host = self._window.fill_rect()
        course.replan(host, self._target(host), self._reserved_top(host))
        client = course.client_rect()
        logger.info("Start zoom: planned again for the host window's %s, now at %s", host, client)
        self._place(course)
        if self._window.decorations() is not None:
            self._window.show_sidebars(course.plan.target, course.fade())

    def _place(self, course: startzoomplan.Course) -> None:
        """Places the window at the course's client rectangle, the emulation surface's target drawn
        onto it until the zoom is done."""
        target = None if course.done else course.plan.target
        self._window.place_start_zoom(course.client_rect(), target)

    def _on_ui_frame(self) -> None:
        course = self._course
        if course is None or (course.done and self._window.decorations() is None):
            return
        now = self._clock()
        if course.done:
            course.step(now)
            self._fade_decorations(course)
            return
        course.step(now)
        self._place(course)
        self._window.show_sidebars(course.plan.target, course.fade())
        self.moved.emit()
        if not course.done:
            self._api.request_ui_frame()
            return
        self._window.lower()
        logger.info(
            "Start zoom: ended after %.3f s, the client area at %s, the host window's %s",
            course.elapsed(now),
            self._window.client_rect(),
            self._window.fill_rect(),
        )
        on_end, self._on_end = self._on_end, None
        if on_end is not None:
            on_end()
        self._fade_decorations(course)

    def _fade_decorations(self, course: startzoomplan.Course) -> None:
        """After the motion: the decorations at their opacity until faded, then destroyed, and the
        backdrop then replaces the sidebars."""
        opacity = course.decorations_opacity()
        if opacity <= 0.0:
            self._window.destroy_decorations()
            self._window.show_backdrop(1.0)
            self._window.hide_sidebars()
            return
        self._window.set_decorations_opacity(opacity)
        self._api.request_ui_frame()
