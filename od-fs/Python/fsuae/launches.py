"""The launches and the current launch. Each configuration started is a launch, numbered from 1; the
number goes with the configuration to the core, which stamps the configuration reports with the
launch whose configuration the session runs with. The started configuration itself is live while its
launch is current: the launch's LiveState is attached to it.

A launch goes through the phases preparing, starting, running, stopping, finishing and ended, logged
as they change. Whatever prepares a launch registers its finishing steps with it
(`Launch.add_finishing_step`, from any thread, such as deleting a WHDLoad archive's run directory);
they run once each, in registration order, when the launch finishes: once its session has stopped
(`session_stopped`), at once when its preparing fails (`preparing_failed`), or at exit
(`finish_at_exit`). A step that keeps what the session changed (saving an RP9 title's disks) is
registered as needing a session: a launch whose session never started skips it, and only removes
its own files.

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
removes what is left at the next start.

Preparing: the launch being prepared (from `prepare` until its session starts or it ends) runs its
slow work on a worker thread of its own (`run_work`) while no session runs, and its configuration
refuses every edit meanwhile (`Launch.refuse_edits`). What comes back to the UI thread for it
(`handed_back`), its progress included, goes on only while it is the launch being prepared. Cancel,
Stop and a newer Start set it aside at once, also while its work is blocked: its configuration takes
edits again, its work stops at its next check (`Launch.check_cancelled`), and it finishes once its
work has ended; a newer Start does not wait for it. At exit, the launches being prepared or set
aside finish if their work ends within STOP_TIMEOUT in all, else their finishing steps are skipped
(the worker may still be writing), and the startup sweep removes what is left at the next start."""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol, TypeVar

from fsgui.signal import Signal
from uae.config.configuration import ConfigChange, Configuration, KeySet
from uae.config.liveoperations import DeviceAssignment
from uae.config.livestate import LiveState
from uae.config.mediamap import MediaMap
from uae.config.session import CommandSender

logger = logging.getLogger(__name__)

T = TypeVar("T")

# Why a configuration refuses edits while a launch of it is prepared.
PREPARING_REASON = "The configuration is being prepared"


class LaunchCancelled(Exception):
    """The launch was cancelled while it was prepared: raised by its preparing work
    (`Launch.check_cancelled`) to stop. Not an error: it is not shown."""

    def __init__(self, number: int) -> None:
        super().__init__(f"Launch {number} was cancelled")
        self.number = number


@dataclass(frozen=True)
class Progress:
    """How far a launch's preparing has come: the step, named for the user ("Unpacking
    Game.lha"), and the fraction of it done, from 0 to 1, or None when the total is not known."""

    step: str
    fraction: float | None = None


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
        # What the user knows the launch by (its configuration's name), for messages.
        self.name = ""
        # The emulator plugin whose session the launch runs (fsemu.emulatorplugins: its name), or
        # None for a configuration (`start_without_configuration`).
        self.plugin: str | None = None
        # Each step, and whether it runs only if the launch's session started.
        self._finishing_steps: list[tuple[Callable[[], None], bool]] = []
        self._session_started = False
        # Steps may be registered from a launch's preparing work, on another thread.
        self._finishing_lock = threading.Lock()
        # The worker thread of its preparing work, once started (run_work), and whether the work
        # runs (set on the worker thread when it ends, before its result is handed back).
        self.worker: WorkerThread | None = None
        self._working = False
        self._cancelled = threading.Event()
        # The configuration that refuses edits while the launch is prepared (refuse_edits).
        self._refusing: Configuration | None = None
        # Its preparing's latest progress on the UI thread, and the report not yet handed back
        # there (report_progress, from the worker thread).
        self.progress: Progress | None = None
        self._progress_lock = threading.Lock()
        self._unsent_progress: Progress | None = None
        logger.info("Launch %d: %s", number, self.phase.value)

    def add_finishing_step(self, step: Callable[[], None], *, needs_session: bool = False) -> None:
        """Registers step to run when the launch finishes, after the steps registered before it.
        With needs_session, it runs only if the launch's session started (it keeps what the session
        changed); a launch that ends while preparing skips it."""
        with self._finishing_lock:
            self._finishing_steps.append((step, needs_session))

    @property
    def working(self) -> bool:
        """Whether its preparing work runs on its worker thread."""
        return self._working

    def start_work(
        self,
        work: Callable[[], T],
        done: Callable[[T], None],
        failed: Callable[[Exception], None],
    ) -> None:
        """Runs work on a worker thread of its own, named for it, and hands its result to done, or
        the exception it raised to failed (`handed_back`). No work of it may be running."""
        if self._working:
            raise ValueError(f"Launch {self.number}'s preparing work runs already")

        def run() -> None:
            try:
                result = work()
            except Exception as e:
                error = e
                hand_back = handed_back(self, "a failure", lambda: failed(error))
            else:
                hand_back = handed_back(self, "a result", lambda: done(result))
            finally:
                # Before handing back: the UI thread then sees the work ended.
                self._working = False
            _workers.call_from_thread(hand_back)

        self._working = True
        self.worker = _workers.start(f"launch-{self.number}", run)

    def refuse_edits(self, config: Configuration) -> None:
        """config refuses every edit (PREPARING_REASON) while the launch is prepared, so that what
        its window shows is what the session gets: until the session starts (live changes as usual
        then), or the launch fails or is set aside."""
        if self._refusing is config:
            return
        self.allow_edits()
        self._refusing = config
        config.set_refusal(PREPARING_REASON)

    def allow_edits(self) -> None:
        """The configuration that refuses edits (refuse_edits), if any, takes them again."""
        config, self._refusing = self._refusing, None
        if config is not None:
            config.set_refusal(None)

    def set_cancelled(self) -> None:
        """Its preparing work sees the cancel at its next check (check_cancelled)."""
        self._cancelled.set()

    def check_cancelled(self) -> None:
        """Raises `LaunchCancelled` if the launch was cancelled; its preparing work calls it (from
        any thread) between steps and between files."""
        if self._cancelled.is_set():
            raise LaunchCancelled(self.number)

    def report_progress(self, step: str, fraction: float | None = None) -> None:
        """Reports how far its preparing work has come (from any thread): the step, named for the
        user, and the fraction of it done (None when the total is not known). The reports reach the
        UI thread in order (`progressed`), only the latest of those made before the UI thread takes
        them, while the launch is the one being prepared."""
        with self._progress_lock:
            queued = self._unsent_progress is not None
            self._unsent_progress = Progress(step, fraction)
        if not queued:
            _workers.call_from_thread(handed_back(self, "progress", self._progress_handed_back))

    def _progress_handed_back(self) -> None:
        with self._progress_lock:
            progress, self._unsent_progress = self._unsent_progress, None
        if progress is not None:
            self.progress = progress
            progressed.emit(self, progress)

    @property
    def session_running(self) -> bool:
        """Whether its session has been started and not told to stop (starting or running)."""
        return self.phase in (Phase.STARTING, Phase.RUNNING)

    def enter(self, phase: Phase) -> None:
        """Goes to the phase (logged)."""
        self.phase = phase
        if phase is Phase.STARTING:
            self._session_started = True
        logger.info("Launch %d: %s", self.number, phase.value)

    def finish(self) -> None:
        """Runs the finishing steps (each once; one that raises is logged and the next one runs),
        and ends the launch."""
        self.enter(Phase.FINISHING)
        with self._finishing_lock:
            steps, self._finishing_steps = self._finishing_steps, []
        for step, needs_session in steps:
            if needs_session and not self._session_started:
                logger.debug("Launch %d: a finishing step skipped: no session started", self.number)
                continue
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
    """The UI thread's timers (fsapp.timerservice.TimerService)."""

    def call_after(self, delay: float, callback: Callable[[], object]) -> Timer: ...


class WorkerThread(Protocol):
    """A worker thread running a launch's preparing work (threading.Thread)."""

    def is_alive(self) -> bool: ...

    def join(self, timeout: float | None = None) -> None: ...


class Workers(Protocol):
    """The worker threads that run the launches' preparing work, and the way back to the UI
    thread."""

    def start(self, name: str, work: Callable[[], None]) -> WorkerThread:
        """Runs work on a new daemon thread with the name."""
        ...

    def call_from_thread(self, callback: Callable[[], object]) -> None:
        """Calls callback on the UI thread (from a worker thread)."""
        ...


class ThreadWorkers:
    """Daemon threads, and call_from_thread (in FS-UAE, TimerService.call_from_thread, which wakes
    the UI thread)."""

    def __init__(self, call_from_thread: Callable[[Callable[[], object]], None]) -> None:
        self._call_from_thread = call_from_thread

    def start(self, name: str, work: Callable[[], None]) -> WorkerThread:
        thread = threading.Thread(target=work, name=name, daemon=True)
        thread.start()
        return thread

    def call_from_thread(self, callback: Callable[[], object]) -> None:
        self._call_from_thread(callback)


class _EndedThread:
    def is_alive(self) -> bool:
        return False

    def join(self, timeout: float | None = None) -> None:
        pass


class _InlineWorkers:
    """No worker threads: before app_init sets them (in unit tests), the preparing work runs at
    once on the calling thread, and its result is handed back at once."""

    def start(self, name: str, work: Callable[[], None]) -> WorkerThread:
        work()
        return _EndedThread()

    def call_from_thread(self, callback: Callable[[], object]) -> None:
        callback()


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
    # The launch being prepared: from `prepare` until its session starts or it ends.
    preparing: Launch | None = None
    # Launches set aside while prepared (by a newer Start), which finish once their work has ended.
    set_aside: list[Launch] = field(default_factory=list)


_core: Core = _NoCore()
_timers: Timers = _NoTimers()
_workers: Workers = _InlineWorkers()
_last_launch = 0
_state = _State()

# Emitted with the new launch's number when a launch starts.
started: Signal[[int]] = Signal()
# Emitted with the launch's number when its session did not stop in time.
stop_stuck: Signal[[int]] = Signal()
# Emitted with the launch when it has ended after its session stopped, with no pending launch to
# start after it (Stop): no session runs then.
stopped: Signal[[Launch]] = Signal()
# Emitted with the launch being prepared when it is cancelled (set aside at once), and whether a
# newer Start replaces it (else no launch is prepared after it: Cancel, Stop).
cancelled: Signal[[Launch, bool]] = Signal()
# Emitted on the UI thread with the launch being prepared and its progress (Launch.report_progress).
progressed: Signal[[Launch, Progress]] = Signal()
# Emitted when the launch being prepared changes (`preparing`): a launch begins to be prepared, its
# session starts, it fails or it is cancelled.
preparing_changed: Signal[[]] = Signal()


def set_core(core: Core) -> None:
    """The core the lifecycle stops sessions with (app_init sets the command channel's)."""
    global _core
    _core = core


def set_timers(timers: Timers) -> None:
    """The timers the lifecycle times stops with (app_init sets the UI thread's)."""
    global _timers
    _timers = timers


def workers() -> Workers:
    """The worker threads (also for other work done off the UI thread, such as the Settings
    window's downloads)."""
    return _workers


def set_workers(workers: Workers) -> None:
    """The worker threads that run the launches' preparing work (app_init sets ThreadWorkers with
    the UI thread's timer service)."""
    global _workers
    _workers = workers


def request_start(begin: Callable[[], None]) -> bool:
    """Starts a launch: begin prepares a new launch (`prepare`) and starts its session (`start`),
    or ends it if preparing fails (`preparing_failed`). With no session, begin runs now. With a
    session running, the current launch stops first, and begin is the pending launch, run once the
    current launch has finished (`session_stopped`); while it is stopping or finishing, begin
    replaces the pending launch. A launch being prepared is cancelled first (set aside: what comes
    back for it is dropped, and it finishes once its work has ended), and begin runs at once,
    without waiting for its work. Returns False, with begin not run, when a session did not stop
    in time in this run (a stuck stop): no session starts after it."""
    if _state.stuck is not None:
        logger.warning("Start refused: launch %d's session did not stop", _state.stuck.number)
        return False
    if _state.preparing is not None:
        _cancel(_state.preparing, replaced=True)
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
    Stop): `stopped` is emitted once it has ended. While a launch is prepared, cancels it
    (`cancel`). Nothing when no session runs and no launch is prepared."""
    if _state.current is not None and _state.current.session_running:
        _stop(_state.current)
    elif _state.preparing is not None:
        cancel()


def cancel() -> Launch | None:
    """Cancels the launch being prepared, with no launch prepared after it (Cancel), and returns
    it; None when no launch is prepared. It is set aside at once, also while its work is blocked:
    no longer the launch being prepared, its configuration takes edits again, `cancelled` is
    emitted, and what is handed back for it is dropped. Its work sees the cancel at its next check
    (`Launch.check_cancelled`), and the launch finishes once its work has ended (at once if none
    runs)."""
    launch = _state.preparing
    if launch is not None:
        _cancel(launch, replaced=False)
    return launch


def preparing() -> Launch | None:
    """The launch being prepared: from the Start (once a running session has stopped) until its
    session starts, it fails or it is cancelled."""
    return _state.preparing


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
    """A new launch, numbered, in preparing, the launch being prepared: register its finishing
    steps with it while preparing, then start it (`start`), or end it if preparing fails
    (`preparing_failed`). Called by the function given to `request_start`."""
    global _last_launch
    _last_launch += 1
    launch = Launch(_last_launch)
    _set_preparing(launch)
    return launch


def _set_preparing(launch: Launch | None) -> None:
    if launch is not _state.preparing:
        _state.preparing = launch
        preparing_changed.emit()


def _stop_preparing(launch: Launch) -> None:
    """The launch is no longer the one being prepared, if it was, and its configuration takes edits
    again."""
    if launch is _state.preparing:
        _set_preparing(None)
    launch.allow_edits()


def run_work(
    launch: Launch,
    work: Callable[[], T],
    done: Callable[[T], None],
    failed: Callable[[Exception], None],
) -> None:
    """Runs the launch's preparing work on a worker thread of its own, named for it; work touches no
    UI-thread state (it may register finishing steps). Its result goes to done, or the exception it
    raised to failed, on the UI thread, while the launch is still the one being prepared
    (`handed_back`). The launch must be the one being prepared, with no work running; done may run
    the next round of its work, on a new thread, though the last one may still be ending."""
    if launch is not _state.preparing:
        raise ValueError(f"Launch {launch.number} is not being prepared")
    launch.start_work(work, done, failed)


def handed_back(launch: Launch, what: str, callback: Callable[[], None]) -> Callable[[], None]:
    """callback, for what is handed back to the UI thread for the launch while it is prepared (its
    work's result or failure, the ROM scan's callback): it runs only while the launch is the one
    being prepared. Otherwise it is dropped (logged at debug level), and a launch set aside
    finishes, its work having ended."""

    def hand_back() -> None:
        if launch is _state.preparing:
            callback()
            return
        logger.debug("Launch %d: %s dropped: not the launch being prepared", launch.number, what)
        if launch in _state.set_aside and not launch.working:
            _state.set_aside.remove(launch)
            _end(launch)

    return hand_back


def _cancel(launch: Launch, *, replaced: bool) -> None:
    """The launch being prepared is cancelled and set aside: it no longer refuses edits, and
    finishes at once if its work does not run, else once its work has ended (its result or failure
    comes back, and is dropped)."""
    logger.info(
        "Launch %d cancelled%s", launch.number, ": a newer Start replaces it" if replaced else ""
    )
    launch.set_cancelled()
    _stop_preparing(launch)
    if launch.working:
        _state.set_aside.append(launch)
    else:
        _end(launch)
    cancelled.emit(launch, replaced)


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
    _stop_preparing(launch)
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


def start_without_configuration(launch: Launch, plugin: str) -> None:
    """Makes the prepared launch, which runs an emulator plugin's session (plugin is its name), the
    current launch, without a configuration: no LiveState, and none to edit while it runs. Its
    session runs at once (the core sends no report for it), and stops as a configuration's does,
    with the core's stopped event. There must be no current launch (`request_start` sees to it)."""
    if _state.current is not None:
        raise ValueError(
            f"Launch {_state.current.number} is current: it must end before another starts"
        )
    _stop_preparing(launch)
    launch.plugin = plugin
    launch.enter(Phase.STARTING)
    launch.enter(Phase.RUNNING)
    _state.current = launch
    logger.info("Current launch: %d (the %s plugin)", launch.number, plugin)
    started.emit(launch.number)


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
    _stop_preparing(launch)
    _end(launch)


def finish_at_exit() -> None:
    """At exit, once the emulation has stopped: a pending launch is dropped, and the current launch
    finishes, unless its session did not stop in time (a stuck stop): its finishing steps are
    skipped then, as when the emulation does not stop at exit, and the startup sweep of stale run
    directories removes what is left at the next start. The launch being prepared and those set
    aside finish once their preparing work has ended, waited for up to STOP_TIMEOUT seconds in all;
    the finishing steps of one whose work has not ended by then are skipped (it may still be
    writing). The lifecycle is then as at the start of the run."""
    _cancel_stop_timer()
    if _state.pending is not None:
        logger.info("Pending launch dropped at exit")
        _state.pending = None
    _finish_prepared_at_exit()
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


def _finish_prepared_at_exit() -> None:
    prepared = [*_state.set_aside]
    if _state.preparing is not None:
        prepared.append(_state.preparing)
    _set_preparing(None)
    _state.set_aside = []
    for launch in prepared:
        launch.set_cancelled()
        launch.allow_edits()
    deadline = time.monotonic() + STOP_TIMEOUT
    for launch in prepared:
        if launch.worker is not None and launch.worker.is_alive():
            launch.worker.join(max(deadline - time.monotonic(), 0.0))
        if launch.working:
            logger.info(
                "Launch %d's finishing steps skipped at exit: its preparing work has not ended",
                launch.number,
            )
            continue
        _end(launch)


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
    launch, or one without a configuration (an emulator plugin's: `current_launch`)."""
    return _state.current.live if _state.current is not None else None


def current_launch() -> Launch | None:
    """The current launch (also while it stops and finishes), with or without a configuration, or
    None: whether a session is there, for the UI."""
    return _state.current


def session_running() -> bool:
    """Whether the current launch's session has been started and not told to stop."""
    return _state.current is not None and _state.current.session_running


def running_launch_number() -> int | None:
    """The number of the current launch while its session runs (session_running), else None."""
    current = _state.current
    return current.number if current is not None and current.session_running else None


def current_configuration() -> Configuration | None:
    """The current launch's configuration, or None with no current launch."""
    return _state.current.config if _state.current is not None else None
