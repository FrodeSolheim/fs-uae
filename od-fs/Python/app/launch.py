"""Starting a configuration: its ROMs, its WHDLoad archive's run directory, the disks its package
paths name (unpacked into a run directory), the emulation, and the error shown when it cannot be
started. Every Start goes through the launch lifecycle
(fsuae.launches.request_start): with a session running, it stops first, and the configuration is
loaded, checked and prepared only once the running session has stopped and its launch has
finished.

A launch is prepared in three parts: planned on the UI thread from what is in memory (once the ROM
scan running, if any, is done), its jobs (WHDLoadDriveJob, RP9MediaJob: plain values only) run in
order on the launch's worker thread (launches.run_work), and its session is started back on the UI
thread. Nothing on the UI thread touches the file system while planning: each lookup on disk (a
file's configuration root, reading a .uae file or an RP9 package's manifest, detecting a WHDLoad
archive's arguments) is a round of work on the worker thread (a _Lookup), and planning goes on back
on the UI thread with its result; which media options are package paths is looked up by the RP9
media job. A launch with nothing to look up and no job starts at once. The UI stays shown until the
session starts. Cancel, Stop or a newer Start cancels the launch being prepared (launches.cancel):
its jobs check for it between steps and files, and it is recorded as "Start cancelled", not shown
as an error."""

import logging
import os
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Generic, Protocol, TypeVar

import _fsuae_main
import fsemu
from fsemu.emulatorplugins import MEDNAFEN, EmulatorPlugin
from fsemu.mednafenfiles import console_for_file, missing_firmware
from fsgameutil.resources import resource_roots
from fsgameutil.whdloadsupport import (
    DEFAULT_TABLE,
    RESOURCE_DIR,
    DownloadProgress,
    Fetch,
    SupportArchiveDownloadFailed,
    SupportArchiveMissing,
    SupportFileError,
    SupportTable,
    WHDLoadSupportError,
    ensure_support_archives,
)
from fsgui.signal import Signal
from fsuae import hardware, launches, messages, startconfig
from fsuae.alertservice import Alert, AlertService, Scope, Severity
from fsuae.api.plugin import _uiparts
from fsuae.checkpoints import Checkpoints
from fsuae.gui.errorrequester import ErrorReports
from fsuae.roms.rom import ROM
from fsuae.rp9.configuration import package_configuration
from fsuae.rp9.media import (
    UnpackedMedia,
    may_name_packages,
    package_media,
    save_changed_disks,
    unpack_media,
)
from fsuae.rp9.opening import error_message as rp9_error_message
from fsuae.rp9.opening import log_error as log_rp9_error
from fsuae.rp9.package import RP9Error, RP9Package, read_package
from fsuae.rundirectory import create_run_dir, delete_run_dir
from fsuae.servicecontainer import ServiceContainer
from fsuae.services.pathservice import PathService
from fsuae.services.settingsservice import SettingsService
from fsuae.services.windowsservice import WindowsService
from fsuae.startconfig import restart_with_options
from fsuae.whdload.downloads import support_downloads
from fsuae.whdload.runpreparation import (
    DEFAULT_WHDLOAD_VERSION,
    NO_PREFS,
    VOLUME_NAME,
    DamagedArchiveError,
    KickstartMissingError,
    NotAWHDLoadArchiveError,
    SlaveNotFoundError,
    SupportFilesError,
    WHDLoadPrefs,
    WHDLoadRunError,
    WHDLoadVersionMissingError,
    detect_whdload_arguments,
    prepare_whdload_drive,
    whdload_version_in_effect,
)
from fsuae.workspace.folders import make_folder, shared_folder
from uae.config.configuration import ConfigChange, Configuration, KeySet
from uae.config.files import Format, parse_uae, read_configuration_text, uae_file_options
from uae.config.liveoperations import AUTO_DEVICE, PORTS
from uae.config.livestate import FIRST_REPORT_KEYS, LiveState
from uae.config.mediamap import MediaMap
from uae.config.roms import AROS, missing_model_rom, with_model_roms
from uae.config.root import configuration_base_directory, is_uae_file, other_programs_locations
from uae.config.settings import (
    WHDLOAD_VERSION_SETTING,
    HardDrive,
    MidiDefaults,
    PortDevice,
    SharedVolume,
    WHDLoadArguments,
    WHDLoadVersion,
    resolve_midi_options,
    whdload_configuration,
    whdload_prefs_settings,
    whdload_preload,
)
from uae.config.volumes import shared_volume_option

from app import map_ports

logger = logging.getLogger(__name__)

T = TypeVar("T")

# Called when a configuration has been started (the UI's windows hide, app/uiwindows.py).
_start_listeners: list[Callable[[], None]] = []
# Called when a Start has failed, which leaves no session (the UI shows, app/uiwindows.py).
_start_failure_listeners: list[Callable[[], None]] = []

# Emitted with the missing ROM's name when a configuration has been started with AROS in its
# place, after the warning alert is raised (the Kickstart hint, app/kickstarthint.py, leaves the
# rest to the alert).
started_with_aros: Signal[[str]] = Signal()

# Whether the current launch was started with Start in the default front end.
_front_end_start = False


@dataclass
class ConfigurationFile:
    """A configuration's file identity: its file (path and format, none for a configuration not
    saved yet), the name shown while it has no file, the directory its relative paths are from
    while it has no file (a copy keeps its source file's), its revision when it was last loaded or
    saved, and the settings that could not be read. Its window keeps it, and so does the launch that
    started the configuration, so a window opened on the live configuration again (the configuration
    window was closed, or it was started from the command line) saves to the same file and is
    modified from the same revision; Save and Save As update it."""

    path: str | None = None
    format: Format | None = None
    saved_revision: int = 0
    name: str | None = None
    base_dir: str | None = None
    warnings: list[str] = field(default_factory=list)
    # The base directory found for a path, (path, base directory), so that it is found and logged
    # once per file.
    _found_base: tuple[str, str] | None = field(default=None, init=False, repr=False, compare=False)

    def base_directory(self) -> str | None:
        """Where the configuration's relative paths are from: the base directory of its file
        (base_directory), found and logged once per file, else base_dir."""
        if not self.path:
            return self.base_dir
        if not self.base_directory_known():
            self.found_base_directory(self.path, base_directory(self.path))
        assert self._found_base is not None
        return self._found_base[1]

    def base_directory_known(self) -> bool:
        """Whether base_directory needs no lookup on disk (it has no file, or its file's base
        directory has been found)."""
        return not self.path or (self._found_base is not None and self._found_base[0] == self.path)

    def found_base_directory(self, path: str, directory: str) -> None:
        """The base directory found for the file at path (base_directory, on a launch's worker
        thread), which base_directory returns while path is its file."""
        self._found_base = (path, directory)

    def base_directory_for(self, path: str) -> str:
        """The base directory the configuration would have saved to path, not logged: saved_to
        logs it once the configuration is saved there."""
        return configuration_base_directory(path, _known_locations())[0]

    def saved_to(self, path: str, format: Format) -> None:
        """The configuration was saved to path in format, its file from now on: its base directory
        is found and logged."""
        self.path = path
        self.format = format
        self.base_directory()

    def display_name(self) -> str:
        """The name its window shows: its file's name, else its name, else "Unnamed
        configuration"."""
        if self.path:
            return os.path.basename(self.path)
        return self.name or "Unnamed configuration"


# The current launch's configuration and its file identity.
_launch_file: tuple[Configuration, ConfigurationFile] | None = None


def launch_file(config: Configuration) -> ConfigurationFile | None:
    """The file identity the configuration was started with, while it is the current launch's."""
    if _launch_file is not None and _launch_file[0] is config:
        return _launch_file[1]
    return None


class StartError(Exception):
    """A configuration cannot be started; shown in its window, or reported (show_start_error)."""

    def __init__(self, title: str, description: str) -> None:
        super().__init__(f"{title}: {description}")
        self.title = title
        self.description = description


class ChannelCore:
    """The emulation core as the launch lifecycle sees it (launches.Core, set in app_init): the stop
    command goes through the command channel, or to the plugin runner for an emulator plugin's
    session (which does not read the channel while it runs), and a paused emulation is resumed,
    since the commands and the plugin wait while it is paused, so that the session stops."""

    def stop_session(self, launch: int) -> None:
        if _is_plugin_launch(launch):
            _fsuae_main.stop_emulator_plugin(launch)
        else:
            messages.stop_session(launch)
        fsemu.resume_if_paused()


def _is_plugin_launch(number: int) -> bool:
    current = launches.current_launch()
    return current is not None and current.number == number and current.plugin is not None


def reset_session() -> None:
    """Resets the current launch's session (the session window's Reset): a hard reset of the Amiga,
    or of an emulator plugin's machine."""
    current = launches.current_launch()
    if current is not None and current.plugin is not None:
        _fsuae_main.reset_emulator_plugin(current.number)
    else:
        messages.hard_reset()


# The alert of a session that did not stop in time, and the error of a Start after it.
STUCK_STOP_ALERT_ID = "session-did-not-stop"
STUCK_STOP_TITLE = "The session did not stop"
STUCK_STOP_BODY = (
    "The emulation session did not stop in time, and its files may still be in use. Restart FS-UAE "
    "to start another configuration."
)
STUCK_STOP_START_ERROR = StartError(
    "Cannot start",
    "The session before did not stop, so no other configuration can be started. Restart FS-UAE.",
)


def show_stuck_stop(alerts: AlertService, launch: int) -> None:
    """The launch's session did not stop in time (launches.stop_stuck, connected in app_init): an
    error alert says so, and the start failure listeners are called, since the pending Start, if
    any, will not start (the UI shows)."""
    alerts.add(
        Alert(STUCK_STOP_ALERT_ID, Severity.ERROR, STUCK_STOP_TITLE, STUCK_STOP_BODY, Scope.GENERAL)
    )
    _call_start_failure_listeners()


def show_cancelled_start(alerts: AlertService, launch: launches.Launch, replaced: bool) -> None:
    """The launch being prepared was cancelled (launches.cancelled, connected in app_init): "Start
    cancelled" is recorded in the alerts history, not shown as an error. With no newer Start
    replacing it (Cancel, Stop), the start failure listeners are called, since no session runs now
    (the UI shows)."""
    alerts.record(Severity.INFO, "Start cancelled", launch.name)
    if not replaced:
        _call_start_failure_listeners()


def show_start_error(error: StartError) -> None:
    """Reports a Start's error that has no other place to show it, as an error in answer to what the
    user did (fsuae/gui/errorrequester.py): a requester while the workspace is shown, as it is after
    a failed Start, else an open alert. The alerts' history has it either way."""
    ErrorReports.instance().report(
        Alert(
            f"start:{error}",
            Severity.ERROR,
            error.title,
            error.description,
            Scope.GENERAL,
        )
    )


def started_from_front_end() -> bool:
    """Whether the current launch was started with Start in the default front end (its
    configuration window), not from the command line or a test aid."""
    return _front_end_start


def add_start_listener(listener: Callable[[], None]) -> None:
    _start_listeners.append(listener)


def remove_start_listener(listener: Callable[[], None]) -> None:
    if listener in _start_listeners:
        _start_listeners.remove(listener)


def add_start_failure_listener(listener: Callable[[], None]) -> None:
    _start_failure_listeners.append(listener)


def remove_start_failure_listener(listener: Callable[[], None]) -> None:
    if listener in _start_failure_listeners:
        _start_failure_listeners.remove(listener)


# What is shown of a Start that failed: its StartError.
ErrorHandler = Callable[[StartError], None]


class HeldStartErrors:
    """The start errors of a file given on the command line, which is started before they can be
    reported (show_start_error): add (an ErrorHandler) holds them until show_from_now, which shows
    those held and, from then on, every new one at once (a failure after start-up)."""

    def __init__(self) -> None:
        self._held: list[StartError] = []
        self._show: ErrorHandler | None = None

    def add(self, error: StartError) -> None:
        if self._show is None:
            self._held.append(error)
        else:
            self._show(error)

    def show_from_now(self, show: ErrorHandler) -> None:
        self._show = show
        held, self._held = self._held, []
        for error in held:
            show(error)


@dataclass
class SessionInput:
    """What a launch's session is started with, as its preparing work makes it: the options, and
    the media map of the copies made for package paths."""

    options: list[tuple[str, str]]
    media: MediaMap | None = None


class Job(Protocol):
    """A part of a launch's preparing work, which runs on the launch's worker thread: it holds
    plain values only (no services, no configuration), may register finishing steps with the
    launch, reports its progress (`Launch.report_progress`: "Unpacking Game.lha" and a fraction,
    for the preparing panel), checks for a cancel (`Launch.check_cancelled`) between steps and
    files, adds what it makes to the session's input, and raises `StartError` (after logging why)
    if the launch cannot be started."""

    def run(self, launch: launches.Launch, session: SessionInput) -> None: ...


@dataclass
class _Plan:
    """A launch planned on the UI thread: its configuration, the options planned so far, and the
    jobs that make the rest on the worker thread."""

    config: Configuration
    options: list[tuple[str, str]]
    own_options: bool
    base_dir: str | None
    file: ConfigurationFile
    front_end: bool
    # The base model's ROM that is missing, with AROS in its place; "" for none.
    missing_rom: str = ""
    jobs: list[Job] = field(default_factory=list)


@dataclass
class _Lookup(Generic[T]):
    """A lookup on disk while a launch is planned: look_up runs on the launch's worker thread
    (touching no UI-thread state; it raises `StartError`, after logging why, if the launch cannot
    be started), and then plans on with its result on the UI thread, returning the plan or the next
    lookup."""

    look_up: Callable[[], T]
    then: Callable[[T], "_Plan | _Lookup[Any]"]


@dataclass(frozen=True)
class LaunchFolders:
    """The data folders a launch's jobs use, as they were when it was planned."""

    cache_dir: str = ""
    kickstart_dir: str = ""
    # Saves in the data directory (FS-UAE 3's Data/Saves is not used).
    saves_dir: str = ""
    user_resources_dir: str = ""
    plugin_folders: tuple[str, ...] = ()
    resources_dir: str = ""

    @classmethod
    def of(cls, paths: PathService) -> "LaunchFolders":
        return cls(
            cache_dir=paths.cache_dir,
            kickstart_dir=paths.kickstart_dir,
            saves_dir=paths.saves_dir,
            user_resources_dir=paths.user_resources_dir,
            plugin_folders=tuple(paths.plugin_folders()),
            resources_dir=paths.resources_dir,
        )

    def resource_roots(self) -> list[Path]:
        """The resource roots, as PathService.resource_roots; it looks on disk, so it is for the
        launch's worker thread."""
        return resource_roots(
            user_resources=Path(self.user_resources_dir),
            plugin_folders=[Path(folder) for folder in self.plugin_folders],
            bundled_resources=Path(self.resources_dir),
        )


@contextmanager
def _start_errors(describe: Callable[[Exception], StartError]) -> Iterator[None]:
    """An exception raised in it becomes the `StartError` describe makes of it (describe logs
    why); a cancel is passed on."""
    try:
        yield
    except launches.LaunchCancelled:
        raise
    except Exception as e:
        raise describe(e) from e


def _checkpoints(launch: launches.Launch, step: str) -> Checkpoints:
    """The launch's cancel check, and its progress reported as step."""
    return Checkpoints(
        launch.check_cancelled, lambda fraction: launch.report_progress(step, fraction)
    )


def _request_start(
    plan: Callable[[], _Plan | _Lookup[Any]],
    on_error: ErrorHandler | None,
    config: Configuration | None = None,
    *,
    name: str = "",
) -> None:
    """Starts a launch through the launch lifecycle, planned by plan once the ROM scan running, if
    any, is done; its configuration (config, given or planned) refuses edits meanwhile. If
    preparing fails, the launch ends and the error goes to on_error (else show_start_error);
    after a stuck stop, the Start fails with STUCK_STOP_START_ERROR. name is what the user knows
    the launch by, recorded when it is cancelled."""

    def begin() -> None:
        launch = launches.prepare()
        launch.name = name
        if config is not None:
            launch.refuse_edits(config)
        ServiceContainer.instance().rom.when_scanned(
            launches.handed_back(
                launch, "the ROM scan's callback", lambda: _plan_launch(launch, plan, on_error)
            )
        )

    if not launches.request_start(begin):
        _start_failed(STUCK_STOP_START_ERROR, on_error)


def _plan_launch(
    launch: launches.Launch,
    plan: Callable[[], _Plan | _Lookup[Any]],
    on_error: ErrorHandler | None,
) -> None:
    """Plans the launch, a lookup's work at a time on its worker thread (each result handed back
    while it is the launch being prepared), and runs its jobs on its worker thread, then starts its
    session."""
    try:
        planned = plan()
    except Exception as e:
        # Not raised further: a pending launch is prepared while the core's events are routed
        # (UAEConfigService.route), which must go on with them.
        _preparing_failed(launch, e, on_error)
        return
    except BaseException:
        launches.preparing_failed(launch)
        raise
    if isinstance(planned, _Lookup):
        lookup = planned
        launches.run_work(
            launch,
            lookup.look_up,
            lambda result: _plan_launch(launch, lambda: lookup.then(result), on_error),
            lambda e: _preparing_failed(launch, e, on_error),
        )
        return
    launch.refuse_edits(planned.config)
    session = SessionInput(list(planned.options))
    if not planned.jobs:
        _start_session(launch, planned, session)
        return
    jobs = planned.jobs

    def work() -> None:
        for job in jobs:
            launch.check_cancelled()
            job.run(launch, session)

    launches.run_work(
        launch,
        work,
        lambda _: _start_session(launch, planned, session),
        lambda e: _preparing_failed(launch, e, on_error),
    )


def _preparing_failed(
    launch: launches.Launch, error: Exception, on_error: ErrorHandler | None
) -> None:
    """The launch's preparing failed: it ends, and the error is shown (an unexpected one, not a
    `StartError`, is logged with its traceback). A cancel is not an error: it ends the launch,
    shown as nothing."""
    if isinstance(error, launches.LaunchCancelled):
        logger.info("Launch %d: preparing cancelled", launch.number)
        launches.preparing_failed(launch)
        return
    if not isinstance(error, StartError):
        logger.error(
            "Launch %d: preparing failed with an unexpected error", launch.number, exc_info=error
        )
        error = _unexpected_start_error(error)
    launches.preparing_failed(launch)
    _start_failed(error, on_error)


def _start_failed(error: StartError, on_error: ErrorHandler | None) -> None:
    """A Start has failed, with no session running now: the start failure listeners are called
    (the UI shows), and the error goes to on_error (else show_start_error)."""
    _call_start_failure_listeners()
    (on_error or show_start_error)(error)


def _call_start_failure_listeners() -> None:
    for listener in list(_start_failure_listeners):
        listener()


def _unexpected_start_error(error: Exception) -> StartError:
    return StartError(
        "Cannot start configuration",
        f"Unexpected error ({type(error).__name__}: {error}). See the log file.",
    )


def start_configuration(
    config: Configuration,
    path: str | None,
    options: list[tuple[str, str]] | None = None,
    *,
    base_dir: str | None = None,
    file: ConfigurationFile | None = None,
    front_end: bool = False,
    on_error: ErrorHandler | None = None,
) -> None:
    """Starts the configuration as a new launch and makes it live (front_end: with Start in the
    default front end), through the launch lifecycle: at once with no session, else once the
    running session has stopped and its launch has finished (a newer Start replaces this one
    meanwhile). Relative paths in it are from its base directory: base_dir when given (a copy keeps
    its source file's), else its file's directory; with neither, from the working directory, which
    FS-UAE never changes. Options given are sent as they are (a file's own), else its expanded
    options. Either way, an Auto MIDI output is sent as the output the global settings choose for
    it. The launch keeps the configuration's file identity (file, else one for path and base_dir as
    of now). If it cannot be started, nothing is made live, no session runs, the new launch's
    finishing steps run (a half-made run directory is removed), and the `StartError` goes to
    on_error (else to show_start_error), at once or after the stop."""
    if file is None:
        file = ConfigurationFile(path, None, config.revision, base_dir=base_dir)
    identity = file
    _request_start(
        lambda: _plan(config, path, options, base_dir, identity, front_end),
        on_error,
        config,
        name=identity.display_name(),
    )


def _plan(
    config: Configuration,
    path: str | None,
    options: list[tuple[str, str]] | None,
    base_dir: str | None,
    file: ConfigurationFile,
    front_end: bool,
) -> _Plan | _Lookup[str]:
    """Plans the launch of the configuration (see start_configuration); with no base_dir, its
    file's base directory is looked up on the launch's worker thread first, unless already found.
    Raises `StartError`."""
    file_path = file.path
    if base_dir is None and file_path is not None and not file.base_directory_known():
        known = _known_locations()

        def found(base: str) -> _Plan | _Lookup[Any]:
            file.found_base_directory(file_path, base)
            return _plan(config, path, options, base, file, front_end)

        return _Lookup(lambda: base_directory(file_path, known), found)
    if base_dir is None:
        base_dir = file.base_directory()
    own_options = options is not None
    planned_options, jobs = _planned_options(config, options, base_dir)
    missing = ""
    if not own_options and dict(planned_options).get("kickstart_rom_file") == AROS:
        # AROS in place of a missing ROM, not the configuration's own choice.
        missing = missing_rom(config)
    return _Plan(config, planned_options, own_options, base_dir, file, front_end, missing, jobs)


def _start_session(launch: launches.Launch, planned: _Plan, session: SessionInput) -> None:
    """Makes the prepared launch's configuration live, and starts its session."""
    global _launch_file, _front_end_start
    config = planned.config
    ports = ServiceContainer.instance().uae_config.port_devices
    launch.media = session.media
    live = launches.start(config, messages.ChannelSender(), ports, launch=launch)
    # The Amiga's input mapping, in place of an emulator plugin's that ran before.
    map_ports.apply_mapping(None)
    _launch_file = (config, planned.file)
    _front_end_start = planned.front_end
    if planned.own_options:
        _first_report_is_the_files(config, live, planned.file)
    # The plugins' UI halves may add options (the session API's on_session_starting).
    _uiparts.session_starting(session.options, planned.base_dir)
    restart_with_options(session.options, live.launch, planned.base_dir)
    # The devices for the ports; DeviceRobotService connects them ("auto" lets it choose).
    # REVIEW: The ports' modes are not applied: FS-UAE 5 cannot switch a port's mode yet
    # (change_port_device_mode is disabled in fs/uae/events.cpp).
    for port in PORTS:
        ports.set_port_device(port, PortDevice(port).get(config) or AUTO_DEVICE)
    for listener in list(_start_listeners):
        listener()
    # After the listeners, which hide the workspace: an alert raised while it is shown counts as
    # seen there, and the in-session alert would show only its chip.
    if planned.missing_rom:
        AlertService.instance().add(aros_alert(planned.missing_rom))
        started_with_aros.emit(planned.missing_rom)


def _planned_options(
    config: Configuration,
    options: list[tuple[str, str]] | None,
    base_dir: str | None,
) -> tuple[list[tuple[str, str]], list[Job]]:
    """Plans the launch of the configuration: the options to send (options given as they are,
    else its expanded options; an Auto MIDI output resolved), and the jobs that add its hard drive,
    for a WHDLoad archive in a run directory that the launch deletes when it finishes, and, when a
    media option may be a package path, put copies of the disks its package paths name, unpacked
    into another such run directory, in their place."""
    if options is None:
        options = expanded_options(config)
    else:
        options = list(options)
    options = resolve_midi_options(options, MidiDefaults.from_settings(SettingsService.instance()))
    services = ServiceContainer.instance()
    jobs: list[Job] = []

    hard_drive = HardDrive(0).get(config)
    if hard_drive:
        if base_dir is not None:
            # An absolute path stays as it is.
            hard_drive = os.path.join(base_dir, hard_drive)
        whdload_args = WHDLoadArguments().get(config)
        if whdload_args:
            with _start_errors(_whdload_start_error(hard_drive, services.path.kickstart_dir)):
                version = whdload_version_in_effect(
                    WHDLoadVersion().get(config),
                    SettingsService.instance().get(WHDLOAD_VERSION_SETTING),
                )
            fetch, support_table = support_downloads()
            jobs.append(
                WHDLoadDriveJob(
                    hard_drive,
                    whdload_args,
                    version,
                    preload=whdload_preload(SettingsService.instance()),
                    prefs=WHDLoadPrefs(*whdload_prefs_settings(SettingsService.instance())),
                    roms=list(services.rom.roms),
                    folders=LaunchFolders.of(services.path),
                    fetch=fetch,
                    support_table=support_table,
                )
            )
        else:
            # The emulation core mounts an archive as a read-only volume.
            options.append(("filesystem2", f"ro,DH0:DH0:{hard_drive},0"))
    if may_name_packages(options):
        jobs.append(RP9MediaJob(base_dir, LaunchFolders.of(services.path)))
    if SharedVolume().get(config):
        # Last, after the jobs that add hard drives: the volume comes after the others.
        jobs.append(SharedVolumeJob(services.path.base_dir))
    return options, jobs


def _first_report_is_the_files(
    config: Configuration, live: LiveState, file: ConfigurationFile
) -> None:
    """For a launch of a file's own options: the values its first report brings into the store
    (FIRST_REPORT_KEYS, where the base model the store inferred for the file differs from what the
    core made of what the file leaves out) are what the file means, not changes, so an unmodified
    file stays unmodified. A change made in the session before or with the first report still
    counts."""
    started_revision = config.revision

    def heard(change: ConfigChange) -> None:
        if config.live is live and not live.reported and config.revision == started_revision:
            return
        subscription.close()
        if config.live is not live or not live.reported or change.settings:
            return
        if file.saved_revision == started_revision and change.options <= set(FIRST_REPORT_KEYS):
            file.saved_revision = config.revision

    subscription = config.subscribe(KeySet.ALL, heard)


def base_directory(path: str, known_locations: dict[str, str] | None = None) -> str:
    """The base directory of a configuration loaded from path (a relative path is from the working
    directory), absolute: for a .uae file its configuration root when it is in one (FS-UAE's data
    directory and WinUAE's and Amiberry's known locations are ones; known_locations, else
    _known_locations, which reads UI-thread state), else the file's directory, which is logged; for
    an .fs-uae file the file's directory. It looks in folders and reads files."""
    if known_locations is None:
        known_locations = _known_locations()
    directory, root = configuration_base_directory(path, known_locations)
    if root is not None:
        logger.info("Configuration root: %s (%s)", root.path, root.reason)
    elif is_uae_file(path):
        logger.info("No configuration root, using the file's directory: %s", directory)
    return directory


def _known_locations() -> dict[str, str]:
    """The folders that are configuration roots whatever is in them, with the reasons logged."""
    public_documents = None
    if sys.platform == "win32":
        try:
            public_documents = WindowsService.instance().get_common_documents_dir()
        except (OSError, RuntimeError):
            logger.warning("Could not find the public Documents folder", exc_info=True)
    known = other_programs_locations(sys.platform, os.environ, public_documents)
    known[PathService.instance().base_dir] = "FS-UAE data directory"
    return known


def expanded_options(config: Configuration) -> list[tuple[str, str]]:
    """The configuration's expanded options, with the base model's ROMs, or the built-in AROS in
    their place when one is missing (logged)."""
    model_id = config.base_model.id
    options = config.expand()
    found = hardware.find_model_roms(model_id)
    missing = missing_model_rom(model_id, options, found)
    if missing:
        logger.warning("%s is missing: starting with AROS in its place", missing)
    return with_model_roms(model_id, options, found)


def missing_rom(config: Configuration) -> str:
    """The name of the configuration's first missing base model ROM, which AROS replaces when it
    starts; "" when none is missing or the configuration names its Kickstart."""
    model_id = config.base_model.id
    return missing_model_rom(model_id, config.expand(), hardware.find_model_roms(model_id))


def aros_alert(missing: str) -> Alert:
    """The warning that a session started with AROS in place of the missing ROM. It stays until the
    user dismisses it, also after the session."""
    return Alert(
        f"aros-in-place-of:{missing}",
        Severity.WARNING,
        f"{missing} missing",
        "Started with the AROS replacement Kickstart. AROS runs many Amiga programs, but some "
        "games and programs need the original Kickstart. Import the ROM in ROMs to use it.",
        Scope.GENERAL,
    )


def start_problem(config: Configuration) -> StartError | None:
    """What keeps the configuration from starting (a blocking problem, which Start would raise),
    or None: none yet, since AROS takes the place of a missing base model ROM."""
    return None


def start_uae_file(path: str, on_error: ErrorHandler | None = None) -> None:
    """Starts a .uae file (given on the command line) as a configuration, loaded as the
    configuration window loads one, through the launch lifecycle (as start_configuration; the file
    is read once the running session has stopped). The session gets the file's own options in its
    order (config_version included, which UAE reads to interpret older files), not the expanded
    ones. A `StartError` (logged) goes to on_error, else to show_start_error."""
    # Relative to the directory FS-UAE was started in, also when the window F12 opens on it saves.
    path = os.path.abspath(path)
    _request_start(lambda: _plan_uae_file(path), on_error, name=os.path.basename(path))


def _plan_uae_file(path: str) -> _Lookup[str]:
    """The file is read on the launch's worker thread, and its configuration made on the UI thread
    (its base directory is then looked up as the configuration window's)."""

    def read() -> str:
        # REVIEW: The file is read as UTF-8 (invalid bytes replaced), as the configuration window
        # reads it; the old path read it in the locale's encoding, which differs on Windows.
        try:
            return read_configuration_text(path)
        except FileNotFoundError as e:
            logger.error("Cannot start %s: %s", path, e)
            raise StartError("Configuration not found", f"{path} does not exist.") from e
        except OSError as e:
            logger.error("Cannot start %s: %s", path, e)
            raise StartError(
                "Cannot read configuration", f"{path} cannot be read ({e.strerror or e})."
            ) from e

    def then(text: str) -> _Plan | _Lookup[Any]:
        loaded = parse_uae(text)
        config = loaded.configuration
        file = ConfigurationFile(path, "uae", config.revision, warnings=loaded.warnings)
        return _plan(config, path, uae_file_options(text), None, file, False)

    return _Lookup(read, then)


def start_emulator_plugin(
    path: str, plugin: EmulatorPlugin, on_error: ErrorHandler | None = None
) -> None:
    """Starts the file in an emulator plugin (fsemu.emulatorplugins: a C64 file in VICE, an Atari ST
    file in Hatari, a ZX Spectrum file in Fuse, an Amstrad CPC file in Caprice32, a DOS program in
    DOSBox, a console's game in Mednafen, an arcade game in MAME) as a launch without a
    configuration, through the launch lifecycle (as start_configuration: with a session running, it
    stops first). The input ports and the keyboard are mapped to the plugin's actions while it runs.
    Without the plugin, or the BIOS file that a console needs, a `StartError` (logged) goes to
    on_error, else to show_start_error, before anything is stopped: a session that runs goes on."""
    # Relative to the directory FS-UAE was started in.
    path = os.path.abspath(path)
    roms_dir = ServiceContainer.instance().path.roms_dir

    def refuse(error: StartError) -> None:
        if launches.current_launch() is None and launches.preparing() is None:
            _start_failed(error, on_error)
        else:
            # Nothing has been stopped: the session goes on, with the UI as it is.
            (on_error or show_start_error)(error)

    not_found = StartError(
        f"{plugin.title} plugin not found",
        f"{plugin.files} run in {plugin.title}, which is a plugin: put it in "
        "FS-UAE's Plugins folder.",
    )
    module = _fsuae_main.find_emulator_plugin(plugin.name)
    if module is None:
        logger.error("Cannot start %s: the %s plugin was not found", path, plugin.title)
        refuse(not_found)
        return
    if plugin is MEDNAFEN and (missing := missing_firmware(path, roms_dir)) is not None:
        logger.error("Cannot start %s: %s not found in %s", path, missing.name, roms_dir)
        refuse(
            StartError(
                f"{missing.console} BIOS file not found",
                f"{os.path.basename(path)} needs the BIOS file {missing.name}: put it in "
                f"FS-UAE's ROMs folder ({roms_dir}), or in a folder of its own there, such as "
                f"{missing.console}.",
            )
        )
        return
    # The keys depend on the console.
    console = console_for_file(path) if plugin is MEDNAFEN else None

    def begin() -> None:
        global _launch_file, _front_end_start
        launch = launches.prepare()
        launch.name = os.path.basename(path)
        if not startconfig.start_emulator_plugin(
            plugin.name, module, roms_dir, path, launch.number
        ):
            logger.error("Cannot start %s in the %s plugin: %r", path, plugin.title, module)
            launches.preparing_failed(launch)
            _start_failed(not_found, on_error)
            return
        launches.start_without_configuration(launch, plugin.name)
        map_ports.apply_mapping(plugin, console)
        _launch_file = None
        _front_end_start = False
        for listener in list(_start_listeners):
            listener()

    if not launches.request_start(begin):
        _start_failed(STUCK_STOP_START_ERROR, on_error)


def start_whdload_archive(path: str, on_error: ErrorHandler | None = None) -> None:
    """Starts a WHDLoad archive (given on the command line) in a new configuration for it, as the
    configuration window's menu opens one, through the launch lifecycle (as start_configuration;
    the archive is read once the running session has stopped). A `StartError` (also when its slave
    and WHDLoad arguments cannot be found in it) goes to on_error, else to an error
    notification."""
    path = os.path.abspath(path)
    _request_start(lambda: _plan_whdload_archive_file(path), on_error, name=os.path.basename(path))


def _plan_whdload_archive_file(path: str) -> _Lookup[str]:
    """The archive's arguments are detected on the launch's worker thread; its configuration is
    made from them on the UI thread."""
    kickstart_dir = ServiceContainer.instance().path.kickstart_dir

    def detect() -> str:
        with _start_errors(_whdload_start_error(path, kickstart_dir)):
            return detect_whdload_arguments(path)

    def then(arguments: str) -> _Plan | _Lookup[Any]:
        config = whdload_configuration(path, arguments)
        file = ConfigurationFile(saved_revision=config.revision, name=os.path.basename(path))
        return _plan(config, None, None, None, file, False)

    return _Lookup(detect, then)


@dataclass
class WHDLoadDriveJob:
    """Downloads the WHDLoad support archives missing from the resource roots with fetch (kept in
    the user resources folder for the next launch; with no fetch, a missing one is an error), then
    builds a run directory with the archive's hard drive and adds it to the session's options. The
    run directory's deletion is registered as a finishing step as soon as it is made."""

    archive: str
    arguments: str
    version: str = DEFAULT_WHDLOAD_VERSION
    preload: bool = True
    prefs: WHDLoadPrefs = NO_PREFS
    roms: list[ROM] = field(default_factory=list)
    folders: LaunchFolders = LaunchFolders()
    fetch: Fetch | None = None
    support_table: SupportTable = DEFAULT_TABLE

    def run(self, launch: launches.Launch, session: SessionInput) -> None:
        roots = self.folders.resource_roots()
        self._ensure_support_archives(launch, roots)
        with _start_errors(_whdload_start_error(self.archive, self.folders.kickstart_dir)):
            archive_name = os.path.splitext(os.path.basename(self.archive))[0]
            run_dir = create_run_dir(self.folders.cache_dir, archive_name)
            launch.add_finishing_step(lambda: delete_run_dir(run_dir))
            drive = prepare_whdload_drive(
                self.archive,
                run_dir,
                self.roms,
                roots,
                self.arguments,
                preload=self.preload,
                prefs=self.prefs,
                whdload_version=self.version,
                support_table=self.support_table,
                checkpoints=_checkpoints(launch, f"Unpacking {os.path.basename(self.archive)}"),
            )
        logger.info("WHDLoad run directory: %s", run_dir)
        session.options.append(("filesystem2", f"rw,DH0:{VOLUME_NAME}:{drive.hard_drive_dir},0"))

    def _ensure_support_archives(self, launch: launches.Launch, roots: list[Path]) -> None:
        folder = Path(self.folders.user_resources_dir) / RESOURCE_DIR
        source = ""

        def downloading(progress: DownloadProgress) -> None:
            nonlocal source
            launch.check_cancelled()
            if progress.url != source:
                source = progress.url
                logger.info("Downloading %s", source)
            fraction = progress.done / progress.total if progress.total else None
            launch.report_progress(f"Downloading {progress.archive}", fraction)

        describe = _whdload_start_error(
            self.archive, self.folders.kickstart_dir, download_folder=str(folder)
        )

        def missing_or_failed(e: Exception) -> StartError:
            if isinstance(e, SupportArchiveMissing):
                return describe(SupportFilesError(str(e), e))
            return describe(e)

        with _start_errors(missing_or_failed):
            downloaded = ensure_support_archives(
                self.version,
                roots=roots,
                download_root=Path(self.folders.user_resources_dir),
                fetch=self.fetch,
                progress=downloading,
                table=self.support_table,
            )
        for path in downloaded:
            logger.info("Downloaded %s", path)


def _whdload_start_error(
    path: str, kickstart_dir: str, *, download_folder: str = ""
) -> Callable[[Exception], StartError]:
    """What a WHDLoad archive's error becomes (for _start_errors): logged, then the `StartError`
    of whdload_error_message."""

    def describe(error: Exception) -> StartError:
        _log_whdload_error(path, error)
        message = whdload_error_message(path, error, kickstart_dir, download_folder=download_folder)
        return StartError(*message)

    return describe


def _log_whdload_error(path: str, error: Exception) -> None:
    if isinstance(error, (WHDLoadRunError, WHDLoadSupportError, OSError)):
        logger.error("Cannot start %s: %s", path, error)
    else:
        logger.exception("Cannot start %s: unexpected error", path)


def whdload_error_message(
    path: str, error: Exception, kickstart_dir: str, *, download_folder: str = ""
) -> tuple[str, str]:
    """The title and description of the start error for a WHDLoad archive;
    download_folder is where a support archive that could not be downloaded goes."""
    name = os.path.basename(path)
    if isinstance(error, NotAWHDLoadArchiveError):
        return "Not a WHDLoad archive", f"{name} cannot be started because {error.reason}."
    if isinstance(error, KickstartMissingError):
        return (
            "Kickstart ROM missing",
            f"{name} needs {error.kickstart.name}. "
            f"Add the ROM to {kickstart_dir} and start FS-UAE again.",
        )
    if isinstance(error, WHDLoadVersionMissingError):
        where = (
            "the WHDLoad page of the Settings window"
            if error.from_setting
            else "the configuration's Hard drives page"
        )
        return (
            "Not a WHDLoad version",
            f"{name} is set to run with WHDLoad {error.version}, which is not a WHDLoad version. "
            f"Choose another version in {where}.",
        )
    if isinstance(error, SupportFilesError) and isinstance(error.error, SupportArchiveMissing):
        missing = error.error
        return (
            "WHDLoad file missing",
            f"{name} needs {missing.name}, which FS-UAE does not have. Download it from "
            f"{missing.urls[0]} and put it in {missing.folder}, or choose another WHDLoad "
            "version in the configuration's Hard drives page.",
        )
    if isinstance(error, SupportArchiveDownloadFailed):
        tried = "; ".join(f"{url} ({reason})" for url, reason in error.attempts)
        return (
            "WHDLoad file could not be downloaded",
            f"{name} needs {error.name}, which FS-UAE could not download from any source: "
            f"{tried}. Download it yourself and put it in {download_folder}, or choose another "
            "WHDLoad version in the configuration's Hard drives page.",
        )
    if isinstance(error, SupportFilesError) and isinstance(error.error, SupportFileError):
        return (
            "Damaged WHDLoad file",
            f"{name} cannot be started because {error.error.path} is damaged or not the right "
            f"file ({error.error.reason}).",
        )
    if isinstance(error, SlaveNotFoundError):
        return (
            "WHDLoad slave not found",
            f"{name} has no slave {error.slave}. Check the WHDLoad arguments in the "
            "configuration's Hard drives page.",
        )
    if isinstance(error, DamagedArchiveError):
        return (
            "Damaged WHDLoad archive",
            f"{name} cannot be started because {error.member} cannot be read ({error.reason}).",
        )
    if isinstance(error, (WHDLoadRunError, OSError)):
        return "Cannot start WHDLoad archive", f"{name}: {error}"
    return (
        "Cannot start WHDLoad archive",
        f"{name}: unexpected error ({type(error).__name__}: {error}). See the log file.",
    )


def start_rp9_package(path: str, on_error: ErrorHandler | None = None) -> None:
    """Starts an RP9 package (given on the command line) in a new configuration for its title,
    named after it, through the launch lifecycle (as start_configuration; the package is read once
    the running session has stopped). A package that is refused (not a valid package, a newer
    RetroPlatform Player, what FS-UAE cannot run yet, a Kickstart not found) is a `StartError`
    (logged), which goes to on_error, else to show_start_error."""
    path = os.path.abspath(path)
    _request_start(lambda: _plan_rp9_package_file(path), on_error, name=os.path.basename(path))


def _plan_rp9_package_file(path: str) -> _Lookup[RP9Package]:
    """The package's manifest is read on the launch's worker thread; its Kickstart is found in the
    ROM list and its configuration made on the UI thread."""
    kickstart_dir = ServiceContainer.instance().path.kickstart_dir

    def refused(error: Exception) -> StartError:
        log_rp9_error(logger, "Cannot start", path, error)
        return StartError(*rp9_error_message(path, error, kickstart_dir))

    def read() -> RP9Package:
        with _start_errors(refused):
            return read_package(path)

    def then(package: RP9Package) -> _Plan | _Lookup[Any]:
        with _start_errors(refused):
            config = package_configuration(package, hardware.find_rom)
        file = ConfigurationFile(saved_revision=config.revision, name=package.title)
        return _plan(config, None, None, None, file, False)

    return _Lookup(read, then)


@dataclass
class SharedVolumeJob:
    """Mounts the data folder's Shared folder (found whatever its case, made if it is missing) as
    the volume Shared:, after the session's other hard drives (shared_volume_option); nothing when
    the configuration has a volume called Shared of its own, which it keeps."""

    data_dir: str

    def run(self, launch: launches.Launch, session: SessionInput) -> None:
        folder = shared_folder(self.data_dir)
        option = shared_volume_option(session.options, folder)
        if option is None:
            logger.info("Shared volume: the configuration has a Shared volume of its own")
            return
        make_folder(folder)
        logger.info("Shared volume: %s = %s", *option)
        session.options.append(option)


@dataclass
class RP9MediaJob:
    """Puts copies, unpacked into a run directory (deleted when the launch finishes, as
    WHDLoadDriveJob's), in place of the package paths in the session's media options (relative ones
    from base_dir); with none, it does nothing. A disk with a saved copy in its title's save
    directory is unpacked from there, and the disks the session changed are saved there when the
    launch finishes, only if its session started (a newer launch of the title may have saved there
    meanwhile)."""

    base_dir: str | None
    folders: LaunchFolders = LaunchFolders()

    def run(self, launch: launches.Launch, session: SessionInput) -> None:
        media = package_media(session.options, self.base_dir)
        if not media:
            return
        first_package = next(iter(media.values())).package
        unpacked_media: list[UnpackedMedia] = []

        def save_disks() -> None:
            for unpacked in unpacked_media:
                save_changed_disks(unpacked)

        def describe(e: Exception) -> StartError:
            path = e.path if isinstance(e, RP9Error) else first_package
            log_rp9_error(logger, "Cannot start", path, e)
            return StartError(*rp9_error_message(path, e, self.folders.kickstart_dir))

        launch.add_finishing_step(save_disks, needs_session=True)
        with _start_errors(describe):
            run_dir = create_run_dir(
                self.folders.cache_dir, os.path.splitext(os.path.basename(first_package))[0]
            )
            launch.add_finishing_step(lambda: delete_run_dir(run_dir))
            unpacked = unpack_media(
                session.options,
                media,
                run_dir,
                self.folders.saves_dir,
                checkpoints=_checkpoints(launch, "Unpacking disks"),
            )
            unpacked_media.append(unpacked)
        logger.info("RP9 run directory: %s", run_dir)
        session.options = unpacked.options
        # While live, the session gets the copies and everything else the package paths.
        session.media = MediaMap(unpacked.copies)
