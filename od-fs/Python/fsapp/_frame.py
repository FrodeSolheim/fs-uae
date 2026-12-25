import ctypes
import logging
from functools import partial

import _fsapp
import sdl3

from fsapp import _automation, surfaceevent
from fsapp.api.surface import _uiframe
from fsapp.event import FSAppEvent
from fsapp.eventname import EventName
from fsapp.eventservice import EventService
from fsapp.timerservice import TimerService

logger = logging.getLogger(__name__)

frame_counter = 0

# FIXME: log to logging!!
# traceback.print_exc()

# FIXME: How to show errors, how to stop execution?
# FIXME: Maybe a way to report errors to the main thread and let it display
# errors?
# FIXME: Maybe let the main thread show a recoverable error dialog? or
# and error occurred "tooltip"/notification or something

event_mapping = {
    sdl3.SDL_EVENT_GAMEPAD_ADDED: EventName.SDL_EVENT_GAMEPAD_ADDED,
    sdl3.SDL_EVENT_GAMEPAD_REMAPPED: EventName.SDL_EVENT_GAMEPAD_REMAPPED,
    sdl3.SDL_EVENT_GAMEPAD_REMOVED: EventName.SDL_EVENT_GAMEPAD_REMOVED,
    sdl3.SDL_EVENT_JOYSTICK_ADDED: EventName.SDL_EVENT_JOYSTICK_ADDED,
    sdl3.SDL_EVENT_JOYSTICK_REMOVED: EventName.SDL_EVENT_JOYSTICK_REMOVED,
}


def handle_user_event(event: sdl3.SDL_UserEvent, event_service: EventService):
    print("handle_user_event")
    print(event.code)
    str_value = ""
    if event.data2 is not None:
        c_string: ctypes.c_char_p = ctypes.cast(event.data2, ctypes.c_char_p)
        if c_string.value is None:
            logger.warning("ctypes c_char_p value was None")
        else:
            str_value = c_string.value.decode("UTF-8")
    int_value: int = event.data1
    print(repr(int_value))
    print(repr(str_value))

    event_name = FSAppEvent(event.code).name

    event_service = EventService.instance()
    event_service.broadcast({"type": event_name, "intdata": int_value, "strdata": str_value})


def handle_event(event: sdl3.SDL_Event, event_service: EventService):
    if event.type == sdl3.SDL_EVENT_USER:
        handle_user_event(event.user, event_service)
    else:
        try:
            event_name = event_mapping[event.type]
        except KeyError:
            pass
        else:
            event_service.broadcast_sdl_event(event_name, event)


def frame2():
    # global frame_counter
    # frame_counter += 1
    # print("Frame", frame_counter)

    # FIXME: event handling subscription...

    import fsapp_events

    events = fsapp_events.get()
    notification_service = EventService.instance()
    for event in events:
        notification_service.broadcast(event)

    # The shortcuts registered from Python (_fsapp.register_shortcut) that were pressed, and the
    # menu input (_fsapp.register_menu_input).
    for callback in _fsapp.take_shortcut_callbacks():
        try:
            callback()
        except Exception:
            logger.exception("Error in the shortcut callback %r", callback)

    # The surface events (key, navigation, focus and pointer events), to the surfaces' handlers.
    surfaceevent.deliver()

    events: list[sdl3.SDL_Event] = []

    event_capsules = _fsapp.get_events()  # type: ignore
    for event_capsule in event_capsules:
        event_c_pointer = _fsapp.get_event_pointer(event_capsule)
        pointer = ctypes.cast(event_c_pointer, ctypes.POINTER(sdl3.SDL_Event))
        event = pointer.contents

        # Tie capsule lifetime to event struct lifetime
        event._capsule = event_capsule

        events.append(event)

    event_service = EventService.instance()
    for event in events:
        handle_event(event, event_service)

    simulate_slow_frames = False
    if simulate_slow_frames:
        logger.info("Simulating slow frame")
        import time

        time.sleep(0.02)


def frame() -> int | None:
    """The UI frame's work, which the UI thread runs in each UI frame (fs/app/pythonthread.h).

    Runs the due timers, then the app events, the callbacks of the shortcuts pressed, the surface
    events (fsapp.surfaceevent), the copied SDL events (hotplug and user events), the surface API
    objects' UI frame callbacks (fsgui's frame among them), the automation channel's ui.* commands
    (fsapp._automation, taken first so that they come after the events before them), and then the
    timers that have become due meanwhile (such as one due at once, set by an event handler), so
    that they run in the UI frame of what set them, before fsapp ends the UI frame and collects its
    record. Returns the next timer's time on the clock (SDL's, in microseconds), or None, so that
    the UI thread's sleep ends then.
    """
    timer_service = TimerService.get()
    # The automation channel's ui.* commands, taken before the UI frame's events are (the events
    # before a command were queued before it), and handled after fsgui's frame has run.
    commands = _automation.take()
    # Each step in a try of its own, so that an exception in one (such as in an event's delivery)
    # does not skip the others: the UI frame callbacks run every UI frame.
    for step in (
        timer_service.run_due,
        frame2,
        _uiframe.run,
        partial(_automation.handle, commands),
        timer_service.run_due,
    ):
        try:
            step()
        except Exception:
            logger.exception("Exception handled during frame processing")
    return timer_service.get_next_time_us()
