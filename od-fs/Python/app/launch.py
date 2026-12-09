"""Starting a configuration: its ROMs, its WHDLoad archive's run directory, the disks its package
paths name (unpacked into a run directory), the emulation, and the error shown when it cannot be
started. Every Start goes through the launch lifecycle
(fsuae.launches.request_start): with a session running, it stops first, and the configuration is
loaded, checked and prepared only once the running session has stopped and its launch has
finished."""

import logging
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field

import fsemu
from fsgui.signal import Signal
from fsuae import hardware, launches, messages
from fsuae.alertservice import Alert, AlertService, Scope, Severity
from fsuae.gui.notificationservice import NotificationService
from fsuae.gui.notificationtype import NotificationType
from fsuae.rp9.media import UnpackedMedia, package_media, save_changed_disks, unpack_media
from fsuae.rp9.opening import error_message as rp9_error_message
from fsuae.rp9.opening import log_error as log_rp9_error
from fsuae.rp9.opening import title_configuration as rp9_title_configuration
from fsuae.rp9.package import RP9Error
from fsuae.rp9.paths import PackagePath
from fsuae.rundirectory import create_run_dir, delete_run_dir
from fsuae.servicecontainer import ServiceContainer
from fsuae.services.pathservice import PathService
from fsuae.services.settingsservice import SettingsService
from fsuae.services.windowsservice import WindowsService
from fsuae.startconfig import restart_with_options
from fsuae.whdload.runpreparation import (
    VOLUME_NAME,
    DamagedArchiveError,
    KickstartMissingError,
    NotAWHDLoadArchiveError,
    SlaveNotFoundError,
    WHDLoadRunError,
    WHDLoadVersionMissingError,
    detect_whdload_arguments,
    prepare_whdload_drive,
)
from uae.config.configuration import ConfigChange, Configuration, KeySet
from uae.config.files import Format, load_uae_file
from uae.config.liveoperations import AUTO_DEVICE, PORTS
from uae.config.livestate import FIRST_REPORT_KEYS, LiveState
from uae.config.mediamap import MediaMap
from uae.config.roms import AROS, missing_model_rom, with_model_roms
from uae.config.root import configuration_base_directory, is_uae_file, other_programs_locations
from uae.config.settings import (
    HardDrive,
    MidiDefaults,
    PortDevice,
    WHDLoadArguments,
    WHDLoadVersion,
    resolve_midi_options,
    whdload_configuration,
    whdload_preload,
)

logger = logging.getLogger(__name__)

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
        if self._found_base is None or self._found_base[0] != self.path:
            self._found_base = (self.path, base_directory(self.path))
        return self._found_base[1]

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
    """A configuration cannot be started; shown in its window, or as an error notification."""

    def __init__(self, title: str, description: str) -> None:
        super().__init__(f"{title}: {description}")
        self.title = title
        self.description = description


class ChannelCore:
    """The emulation core as the launch lifecycle sees it (launches.Core, set in app_init): the stop
    command goes through the command channel, and a paused emulation is resumed, since the commands
    wait while it is paused, so that the session stops."""

    def stop_session(self, launch: int) -> None:
        messages.stop_session(launch)
        fsemu.resume_if_paused()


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


def show_start_error(notification_service: NotificationService, error: StartError) -> None:
    """Show an error alert that stays until FS-UAE is closed."""
    try:
        notification_service.create_notification(
            NotificationType.START_ERROR,
            error.title,
            error.description,
            severity=Severity.ERROR,
            duration=0,
        )
        notification_service.show_notification(NotificationType.START_ERROR)
    except Exception:
        logger.exception("Could not show the error notification")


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


def show_error_notification(error: StartError) -> None:
    """Shows a Start's error that has no other place to show it as an error notification (as
    show_start_error)."""
    show_start_error(NotificationService.instance(), error)


@dataclass
class _Prepared:
    """A prepared launch: what its session is started with."""

    config: Configuration
    options: list[tuple[str, str]]
    own_options: bool
    base_dir: str | None
    file: ConfigurationFile
    front_end: bool
    # The base model's ROM that is missing, with AROS in its place; "" for none.
    missing_rom: str = ""


def _request_start(
    prepare: Callable[[launches.Launch], _Prepared], on_error: ErrorHandler | None
) -> None:
    """Starts a launch through the launch lifecycle: prepare prepares the new launch (raising
    `StartError` if it cannot be started), then its session is started. If preparing fails (with a
    `StartError`, or an unexpected error, logged with its traceback), the launch ends (its finishing
    steps run), the start failure listeners are called (no session runs now) and the error goes to
    on_error (else an error notification). After a stuck stop
    (launches.stop_stuck), nothing is prepared: the Start fails with STUCK_STOP_START_ERROR."""

    def begin() -> None:
        # The base models' ROMs are those of the ROM scan running, if any (at start, a rescan).
        ServiceContainer.instance().rom.wait_for_scan()
        launch = launches.prepare()
        try:
            prepared = prepare(launch)
        except StartError as e:
            launches.preparing_failed(launch)
            _start_failed(e, on_error)
            return
        except Exception as e:
            # Not raised further: a pending launch is prepared while the core's events are routed
            # (UAEConfigService.route), which must go on with them.
            logger.exception("Launch %d: preparing failed with an unexpected error", launch.number)
            launches.preparing_failed(launch)
            _start_failed(_unexpected_start_error(e), on_error)
            return
        except BaseException:
            launches.preparing_failed(launch)
            raise
        _start_session(launch, prepared)

    if not launches.request_start(begin):
        _start_failed(STUCK_STOP_START_ERROR, on_error)


def _start_failed(error: StartError, on_error: ErrorHandler | None) -> None:
    """A Start has failed, with no session running now: the start failure listeners are called
    (the UI shows), and the error goes to on_error (else an error notification)."""
    _call_start_failure_listeners()
    (on_error or show_error_notification)(error)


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
    on_error (else it is shown as an error notification), at once or after the stop."""
    if file is None:
        file = ConfigurationFile(path, None, config.revision, base_dir=base_dir)
    identity = file
    _request_start(
        lambda launch: _prepare(config, path, options, base_dir, identity, front_end, launch),
        on_error,
    )


def _prepare(
    config: Configuration,
    path: str | None,
    options: list[tuple[str, str]] | None,
    base_dir: str | None,
    file: ConfigurationFile,
    front_end: bool,
    launch: launches.Launch,
) -> _Prepared:
    """Prepares the launch of the configuration (see start_configuration). Raises `StartError`."""
    if base_dir is None:
        base_dir = file.base_directory()
    own_options = options is not None
    prepared_options = _prepared_options(config, options, base_dir, launch)
    missing = ""
    if not own_options and dict(prepared_options).get("kickstart_rom_file") == AROS:
        # AROS in place of a missing ROM, not the configuration's own choice.
        missing = missing_rom(config)
    return _Prepared(config, prepared_options, own_options, base_dir, file, front_end, missing)


def _start_session(launch: launches.Launch, prepared: _Prepared) -> None:
    """Makes the prepared launch's configuration live, and starts its session."""
    global _launch_file, _front_end_start
    config = prepared.config
    ports = ServiceContainer.instance().uae_config.port_devices
    live = launches.start(config, messages.ChannelSender(), ports, launch=launch)
    _launch_file = (config, prepared.file)
    _front_end_start = prepared.front_end
    if prepared.own_options:
        _first_report_is_the_files(config, live, prepared.file)
    restart_with_options(prepared.options, live.launch, prepared.base_dir)
    # The devices for the ports; DeviceRobotService connects them ("auto" lets it choose).
    # REVIEW: The ports' modes are not applied: FS-UAE 5 cannot switch a port's mode yet
    # (change_port_device_mode is disabled in fs/uae/events.cpp).
    for port in PORTS:
        ports.set_port_device(port, PortDevice(port).get(config) or AUTO_DEVICE)
    for listener in list(_start_listeners):
        listener()
    # After the listeners, which hide the workspace: an alert raised while it is shown counts as
    # seen there, and the in-session alert would show only its chip.
    if prepared.missing_rom:
        AlertService.instance().add(aros_alert(prepared.missing_rom))
        started_with_aros.emit(prepared.missing_rom)


def _prepared_options(
    config: Configuration,
    options: list[tuple[str, str]] | None,
    base_dir: str | None,
    new_launch: launches.Launch,
) -> list[tuple[str, str]]:
    """Prepares the launch of the configuration: the options to send (options given as they are,
    else its expanded options; an Auto MIDI output resolved), with its hard drive, for a WHDLoad
    archive in a run directory that the launch deletes when it finishes, and with copies of the
    disks its package paths name, unpacked into another such run directory. Raises
    `StartError`."""
    if options is None:
        options = expanded_options(config)
    else:
        options = list(options)
    options = resolve_midi_options(options, MidiDefaults.from_settings(SettingsService.instance()))

    hard_drive = HardDrive(0).get(config)
    if hard_drive:
        if base_dir is not None:
            # An absolute path stays as it is.
            hard_drive = os.path.join(base_dir, hard_drive)
        whdload_args = WHDLoadArguments().get(config)
        if whdload_args:
            hard_drive_dir = prepare_whdload_archive(
                hard_drive,
                ServiceContainer.instance(),
                whdload_args,
                WHDLoadVersion().get(config),
                launch=new_launch,
            )
            options.append(("filesystem2", f"rw,DH0:{VOLUME_NAME}:{hard_drive_dir},0"))
        else:
            # The emulation core mounts an archive as a read-only volume.
            options.append(("filesystem2", f"ro,DH0:DH0:{hard_drive},0"))
    media = package_media(options, base_dir)
    if media:
        options = prepare_rp9_media(options, media, ServiceContainer.instance(), launch=new_launch)
    return options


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


def base_directory(path: str) -> str:
    """The base directory of a configuration loaded from path (a relative path is from the working
    directory), absolute: for a .uae file its configuration root when it is in one (FS-UAE's base
    directory and WinUAE's and Amiberry's known locations are ones), else the file's directory,
    which is logged; for an .fs-uae file the file's directory."""
    directory, root = configuration_base_directory(path, _known_locations())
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
    known[PathService.instance().base_dir] = "FS-UAE base directory"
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
    ones. A `StartError` (logged) goes to on_error, else to an error notification."""
    # Relative to the directory FS-UAE was started in, also when the window F12 opens on it saves.
    path = os.path.abspath(path)
    _request_start(lambda launch: _prepare_uae_file(path, launch), on_error)


def _prepare_uae_file(path: str, launch: launches.Launch) -> _Prepared:
    # REVIEW: The file is read as UTF-8 (invalid bytes replaced), as the configuration window
    # reads it; the old path read it in the locale's encoding, which differs on Windows.
    try:
        loaded, options = load_uae_file(path)
    except FileNotFoundError as e:
        logger.error("Cannot start %s: %s", path, e)
        raise StartError("Configuration not found", f"{path} does not exist.") from e
    except OSError as e:
        logger.error("Cannot start %s: %s", path, e)
        raise StartError(
            "Cannot read configuration", f"{path} cannot be read ({e.strerror or e})."
        ) from e
    config = loaded.configuration
    file = ConfigurationFile(path, "uae", config.revision, warnings=loaded.warnings)
    return _prepare(config, path, options, None, file, False, launch)


def start_whdload_archive(path: str, on_error: ErrorHandler | None = None) -> None:
    """Starts a WHDLoad archive (given on the command line) in a new configuration for it, as the
    configuration window's menu opens one, through the launch lifecycle (as start_configuration;
    the archive is read once the running session has stopped). A `StartError` (also when its slave
    and WHDLoad arguments cannot be found in it) goes to on_error, else to an error
    notification."""
    path = os.path.abspath(path)
    _request_start(lambda launch: _prepare_whdload_archive_file(path, launch), on_error)


def _prepare_whdload_archive_file(path: str, launch: launches.Launch) -> _Prepared:
    try:
        arguments = detect_whdload_arguments(path)
    except Exception as e:
        _log_whdload_error(path, e)
        services = ServiceContainer.instance()
        raise StartError(*whdload_error_message(path, e, services.path.kickstart_dir)) from e
    config = whdload_configuration(path, arguments)
    file = ConfigurationFile(saved_revision=config.revision, name=os.path.basename(path))
    return _prepare(config, None, None, None, file, False, launch)


def prepare_whdload_archive(
    path: str,
    services: ServiceContainer,
    arguments: str,
    whdload_version: str = "",
    *,
    launch: launches.Launch,
) -> str:
    """Build a run directory with a WHDLoad archive's hard drive, booting the slave with the WHDLoad
    arguments (whdload_args, with PRELOAD added unless the global whdload_preload is 0) and the
    WHDLoad version ("" for the default); returns the hard drive directory.

    The deletion of the run directory is registered as a finishing step of the launch as soon as
    the directory is made, so it is deleted when the launch finishes: once its session has stopped
    (or at exit, after the emulation thread has stopped), or at once when its preparing fails.
    Raises `StartError` (after logging why) if the archive cannot be started; the caller then ends
    the launch (`launches.preparing_failed`), which removes the run directory again.
    """
    try:
        archive_name = os.path.splitext(os.path.basename(path))[0]
        run_dir = create_run_dir(services.path.cache_dir, archive_name)
        launch.add_finishing_step(lambda: delete_run_dir(run_dir))
        drive = prepare_whdload_drive(
            path,
            run_dir,
            services.rom.roms,
            services.path.resources_dir,
            arguments,
            preload=whdload_preload(SettingsService.instance()),
            whdload_version=whdload_version,
        )
    except Exception as e:
        _log_whdload_error(path, e)
        title, description = whdload_error_message(path, e, services.path.kickstart_dir)
        raise StartError(title, description) from e
    logger.info("WHDLoad run directory: %s", run_dir)
    return drive.hard_drive_dir


def _log_whdload_error(path: str, error: Exception) -> None:
    if isinstance(error, (WHDLoadRunError, OSError)):
        logger.error("Cannot start %s: %s", path, error)
    else:
        logger.exception("Cannot start %s: unexpected error", path)


def whdload_error_message(path: str, error: Exception, kickstart_dir: str) -> tuple[str, str]:
    """The title and description of the error notification for a WHDLoad archive."""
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
        return (
            "WHDLoad version not available",
            f"{name} is set to run with WHDLoad {error.version}, which FS-UAE does not have. "
            "Choose another version in the configuration's Hard drives page.",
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
    (logged), which goes to on_error, else to an error notification."""
    path = os.path.abspath(path)
    _request_start(lambda launch: _prepare_rp9_package_file(path, launch), on_error)


def _prepare_rp9_package_file(path: str, launch: launches.Launch) -> _Prepared:
    try:
        config, title = rp9_title_configuration(path, hardware.find_rom)
    except Exception as e:
        log_rp9_error(logger, "Cannot start", path, e)
        kickstart_dir = ServiceContainer.instance().path.kickstart_dir
        raise StartError(*rp9_error_message(path, e, kickstart_dir)) from e
    file = ConfigurationFile(saved_revision=config.revision, name=title)
    return _prepare(config, None, None, None, file, False, launch)


def prepare_rp9_media(
    options: list[tuple[str, str]],
    media: dict[str, PackagePath],
    services: ServiceContainer,
    *,
    launch: launches.Launch,
) -> list[tuple[str, str]]:
    """The options with copies in place of the package paths in their floppy drives and swap list
    (media: their package_media, not empty), unpacked into a run directory whose deletion is
    registered as a finishing step of the launch as soon as it is made (as
    prepare_whdload_archive's); the launch's media map has the copies for the package paths. A disk
    with a saved copy in its title's save directory (in the saves directory) is unpacked from there,
    and a finishing step registered before the run directory's deletion keeps the disks the session
    changed there (a no-op when preparing fails before the disks are unpacked). Raises `StartError`
    (after logging why) if a package cannot be read or has no entry a package path names."""
    first_package = next(iter(media.values())).package
    # The saves directory is Saves in the base directory (FS-UAE 3's Data/Saves is not used).
    saves_dir = services.path.saves_dir
    unpacked_media: list[UnpackedMedia] = []

    def save_disks() -> None:
        for unpacked in unpacked_media:
            save_changed_disks(unpacked)

    launch.add_finishing_step(save_disks)
    try:
        run_dir = create_run_dir(
            services.path.cache_dir, os.path.splitext(os.path.basename(first_package))[0]
        )
        launch.add_finishing_step(lambda: delete_run_dir(run_dir))
        unpacked = unpack_media(options, media, run_dir, saves_dir)
        unpacked_media.append(unpacked)
    except Exception as e:
        path = e.path if isinstance(e, RP9Error) else first_package
        log_rp9_error(logger, "Cannot start", path, e)
        raise StartError(*rp9_error_message(path, e, services.path.kickstart_dir)) from e
    logger.info("RP9 run directory: %s", run_dir)
    # While live, the session gets the copies and everything else the package paths.
    launch.media = MediaMap(unpacked.copies)
    return unpacked.options
