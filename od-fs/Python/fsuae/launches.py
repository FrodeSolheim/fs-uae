"""The launches and the current launch. Each configuration started is a launch, numbered from 1; the
number goes with the configuration to the core, which stamps the configuration reports with the
launch whose configuration the session runs with. The started configuration itself is live while its
launch is current: the launch's LiveState is attached to it.

A launch goes through the phases preparing, starting, running, stopping, finishing and ended, logged
as they change. Whatever prepares a launch registers its finishing steps with it
(`Launch.add_finishing_step`, such as deleting a WHDLoad archive's run directory); they run once
each, in registration order, when the launch finishes: once its session has stopped
(`session_stopped`), at once when its preparing fails (`preparing_failed`), or at exit
(`finish_at_exit`).

Every Start goes through `request_start`, with a function that prepares a new launch and starts its
session (or ends the launch when preparing fails). With no session, it runs at once. With a session
running, the current launch goes to stopping (its live configuration refuses live changes) and the
core is told to stop the session (`Core.stop_session`); the Start becomes the pending launch. When
the core's stopped event of the current launch comes (`session_stopped`), the launch finishes and
ends (its configuration is no longer live), and then the pending launch runs. Stop (`stop`) stops
the session with no pending launch: when the launch has ended, `stopped` is emitted. A Start while
stopping or finishing replaces the pending launch: only the last one runs. Nothing about a new
configuration is checked or prepared before the running session has stopped.

A stuck stop: when the stopped event has not come STOP_TIMEOUT seconds after the stop command (a
timer on the UI thread), the launch stays in stopping and its finishing steps do not run (its files
may still be in use), the pending launch is dropped, and `stop_stuck` is emitted (the app raises an
error alert). No session starts after it in this run: `request_start` refuses every Start. At exit,
the stuck launch's finishing steps are skipped, and the startup sweep of stale run directories
removes what is left at the next start."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from fsgui.signal import Signal
from uae.config.configuration import ConfigChange, Configuration, KeySet
from uae.config.liveoperations import DeviceAssignment
from uae.config.livestate import LiveState
from uae.config.mediamap import MediaMap
from uae.config.session import CommandSender

logger = logging.getLogger(__name__)


class Phase(Enum):
    PREPARING = "preparing"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    FINISHING = "finishing"
    ENDED = "ended"


class Launch:
    """One launch: its number, its phase, and its finishing steps. Its configuration and LiveState
    are set once its session is started. Its phase changes (`enter`, `finish`) are the lifecycle's,
    made by this module's functions only."""

    def __init__(self, number: int) -> None:
        self.number = number
        self.phase = Phase.PREPARING
        self.config: Configuration | None = None
        self.live: LiveState | None = None
        # The paths its session gets for media in its configuration, set while preparing it.
        self.media: MediaMap | None = None
        self._finishing_steps: list[Callable[[], None]] = []
        logger.info("Launch %d: %s", number, self.phase.value)

    def add_finishing_step(self, step: Callable[[], None]) -> None:
        """Registers step to run when the launch finishes, after the steps registered before it."""
        self._finishing_steps.append(step)

    @property
    def session_running(self) -> bool:
        """Whether its session has been started and not told to stop (starting or running)."""
        return self.phase in (Phase.STARTING, Phase.RUNNING)

    def enter(self, phase: Phase) -> None:
        """Goes to the phase (logged)."""
        self.phase = phase
        logger.info("Launch %d: %s", self.number, phase.value)

    def finish(self) -> None:
        """Runs the finishing steps (each once; one that raises is logged and the next one runs),
        and ends the launch."""
        self.enter(Phase.FINISHING)
        steps, self._finishing_steps = self._finishing_steps, []
        for step in steps:
            try:
                step()
            except Exception:
                logger.exception("Launch %d: a finishing step failed", self.number)
        self.enter(Phase.ENDED)


class Core(Protocol):
    """The emulation core, as the launch lifecycle sees it."""

    def stop_session(self, launch: int) -> None:
        """Stops the launch's session; the core answers with the session's stopped event, which
        comes to `session_stopped`."""


class Timer(Protocol):
    def cancel(self) -> None: ...


class Timers(Protocol):
    """The UI thread's timers (fsapp.timerservice.TimerService), as the lifecycle uses them."""

    def call_after(self, delay: float, callback: Callable[[], object]) -> Timer: ...


class _NoCore:
    """No core: before app_init sets one (in unit tests)."""

    def stop_session(self, launch: int) -> None:
        logger.debug("No core to stop launch %d's session", launch)


class _NoTimers:
    """No timers: before app_init sets them (in unit tests), a stop is never found stuck."""

    def call_after(self, delay: float, callback: Callable[[], object]) -> Timer:
        return _NoTimer()


class _NoTimer:
    def cancel(self) -> None:
        pass


# How long a session has to stop after the stop command, in seconds: the time the main thread gives
# the emulation thread at exit.
STOP_TIMEOUT = 10.0


@dataclass
class _State:
    """The lifecycle's state in this run."""

    # The current launch: from the start of its session until it has ended.
    current: Launch | None = None
    # The pending launch: a Start that waits while the current launch stops and finishes.
    pending: Callable[[], None] | None = None
    # The stop timer of the current launch while it stops.
    stop_timer: Timer | None = None
    # The launch whose session did not stop in time: no session starts after it in this run.
    stuck: Launch | None = None


_core: Core = _NoCore()
_timers: Timers = _NoTimers()
_last_launch = 0
_state = _State()

# Emitted with the new launch's number when a launch starts.
started: Signal[[int]] = Signal()
# Emitted with the launch's number when its session did not stop in time.
stop_stuck: Signal[[int]] = Signal()
# Emitted with the launch when it has ended after its session stopped, with no pending launch to
# start after it (Stop): no session runs then.
stopped: Signal[[Launch]] = Signal()


def set_core(core: Core) -> None:
    """The core the lifecycle stops sessions with (app_init sets the command channel's)."""
    global _core
    _core = core


def set_timers(timers: Timers) -> None:
    """The timers the lifecycle times stops with (app_init sets the UI thread's)."""
    global _timers
    _timers = timers


def request_start(begin: Callable[[], None]) -> bool:
    """Starts a launch: begin prepares a new launch (`prepare`) and starts its session (`start`),
    or ends it if preparing fails (`preparing_failed`). With no session, begin runs now. With a
    session running, the current launch stops first, and begin is the pending launch, run once the
    current launch has finished (`session_stopped`); while it is stopping or finishing, begin
    replaces the pending launch. Returns False, with begin not run, when a session did not stop in
    time in this run (a stuck stop): no session starts after it."""
    if _state.stuck is not None:
        logger.warning("Start refused: launch %d's session did not stop", _state.stuck.number)
        return False
    if _state.current is None:
        begin()
        return True
    if _state.pending is not None:
        logger.info("Pending launch replaced")
    else:
        logger.info("Pending launch: waits for launch %d to stop and finish", _state.current.number)
    _state.pending = begin
    if _state.current.session_running:
        _stop(_state.current)
    return True


def stop() -> None:
    """Stops the current launch's session, with no launch to start after it (the session window's
    Stop): `stopped` is emitted once it has ended. Nothing when no session runs."""
    if _state.current is not None and _state.current.session_running:
        _stop(_state.current)


def _stop(launch: Launch) -> None:
    """The launch goes to stopping: its live configuration refuses live changes, and the core is
    told to stop its session, which has STOP_TIMEOUT seconds to stop."""
    launch.enter(Phase.STOPPING)
    if launch.live is not None:
        launch.live.set_stopping()
    _state.stop_timer = _timers.call_after(STOP_TIMEOUT, lambda: _stop_timed_out(launch))
    _core.stop_session(launch.number)


def _cancel_stop_timer() -> None:
    if _state.stop_timer is not None:
        _state.stop_timer.cancel()
        _state.stop_timer = None


def _stop_timed_out(launch: Launch) -> None:
    """The launch's session has not stopped in time: the launch stays in stopping, without
    finishing, the pending launch is dropped, and no session starts after it in this run."""
    _state.stop_timer = None
    if launch is not _state.current or launch.phase is not Phase.STOPPING:
        return
    logger.error(
        "Launch %d's session did not stop in %g seconds: it stays stopping, without finishing, "
        "and no session starts in this run",
        launch.number,
        STOP_TIMEOUT,
    )
    _state.stuck = launch
    if _state.pending is not None:
        logger.info("Pending launch dropped: launch %d's session did not stop", launch.number)
        _state.pending = None
    stop_stuck.emit(launch.number)


def session_stopped(number: int) -> None:
    """The core's stopped event of the launch's session: when it is the current launch's, the launch
    finishes and ends, and then the pending launch, if any, runs. A stopped event of another launch
    is ignored (logged)."""
    current = _state.current
    if current is None or current.number != number:
        logger.info(
            "Stopped event of launch %d ignored: the current launch is %s",
            number,
            "none" if current is None else current.number,
        )
        return
    _cancel_stop_timer()
    if current.phase is not Phase.STOPPING:
        logger.warning(
            "Launch %d's session stopped while %s, not stopping", number, current.phase.value
        )
    _end(current)
    begin, _state.pending = _state.pending, None
    if begin is not None:
        logger.info("Starting the pending launch")
        begin()
    else:
        stopped.emit(current)


def prepare() -> Launch:
    """A new launch, numbered, in preparing: register its finishing steps with it while preparing,
    then start it (`start`), or end it if preparing fails (`preparing_failed`). Called by the
    function given to `request_start`."""
    global _last_launch
    _last_launch += 1
    return Launch(_last_launch)


def start(
    config: Configuration,
    sender: CommandSender | None = None,
    devices: DeviceAssignment | None = None,
    *,
    launch: Launch | None = None,
) -> LiveState:
    """Makes config live as the launch (a new one if None), whose requests go through sender, and
    whose ports' devices are set in devices (the device assignment), and makes it the current
    launch; returns its LiveState. There must be no current launch (`request_start` sees to it).
    Call it when the configuration is sent to the session, not before it can fail."""
    if launch is None:
        launch = prepare()
    if _state.current is not None:
        raise ValueError(
            f"Launch {_state.current.number} is current: it must end before another starts"
        )
    live = LiveState(launch.number, sender, devices, launch.media)
    config.attach(live)
    launch.config = config
    launch.live = live
    launch.enter(Phase.STARTING)
    _state.current = launch
    _follow_first_report(launch, live)
    logger.info("Current launch: %d", live.launch)
    started.emit(live.launch)
    return live


def _follow_first_report(launch: Launch, live: LiveState) -> None:
    """The launch goes to running with its session's first report."""

    def reported(_change: ConfigChange) -> None:
        if not live.reported:
            return
        subscription.close()
        if launch.phase is Phase.STARTING:
            launch.enter(Phase.RUNNING)

    subscription = live.subscribe(KeySet.ALL, reported)


def preparing_failed(launch: Launch) -> None:
    """The launch's preparing failed before a session started: its finishing steps run now (such as
    removing a half-made run directory), and it ends."""
    if launch.phase is not Phase.PREPARING:
        logger.warning("Launch %d is %s, not preparing", launch.number, launch.phase.value)
        return
    _end(launch)


def finish_at_exit() -> None:
    """At exit, once the emulation has stopped: a pending launch is dropped, and the current launch
    finishes, unless its session did not stop in time (a stuck stop): its finishing steps are
    skipped then, as when the emulation does not stop at exit, and the startup sweep of stale run
    directories removes what is left at the next start. The lifecycle is then as at the start of
    the run."""
    _cancel_stop_timer()
    if _state.pending is not None:
        logger.info("Pending launch dropped at exit")
        _state.pending = None
    current = _state.current
    if current is not None and current is _state.stuck:
        logger.info(
            "Launch %d's finishing steps skipped at exit: its session did not stop in time",
            current.number,
        )
        if current.config is not None:
            current.config.detach()
        _state.current = None
    elif current is not None:
        _end(current)
    _state.stuck = None


def _end(launch: Launch) -> None:
    """Finishes the launch, if not done yet, and ends it: the current launch stops being current
    (its configuration is no longer live) once its finishing steps have run."""
    if launch.phase in (Phase.FINISHING, Phase.ENDED):
        return
    launch.finish()
    if launch is _state.current:
        _state.current = None
        if launch.config is not None:
            launch.config.detach()


def current() -> LiveState | None:
    """The current launch's LiveState (also while it stops and finishes), or None with no current
    launch."""
    return _state.current.live if _state.current is not None else None


def session_running() -> bool:
    """Whether the current launch's session has been started and not told to stop."""
    return _state.current is not None and _state.current.session_running


def current_configuration() -> Configuration | None:
    """The current launch's configuration, or None with no current launch."""
    return _state.current.config if _state.current is not None else None
