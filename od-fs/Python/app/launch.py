"""Starting a configuration: its ROMs, its WHDLoad archive's run directory, the emulation, and
the error shown when it cannot be started."""

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field

import _fsuae_main  # type: ignore
from fsuae import hardware, launches, messages
from fsuae.gui.notificationservice import NotificationService
from fsuae.gui.notificationtype import NotificationType
from fsuae.rundirectory import create_run_dir, delete_run_dir
from fsuae.servicecontainer import ServiceContainer
from fsuae.services.pathservice import PathService
from fsuae.services.settingsservice import SettingsService
from fsuae.startconfig import restart_with_options
from fsuae.svgicon import SvgIcon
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
from uae.config.roms import MODEL_ROMS, missing_model_roms, with_model_roms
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

# Run directories of the WHDLoad archives started, deleted when FS-UAE exits.
_run_dirs: list[str] = []

# Called when a configuration has been started (the UI's windows hide, app/uiwindows.py).
_start_listeners: list[Callable[[], None]] = []

# Whether the current launch was started with Start in the default front end.
_front_end_start = False

# Width of error notifications (the description is wrapped to fit).
ERROR_NOTIFICATION_WIDTH = 560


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


def show_start_error(notification_service: NotificationService, error: StartError) -> None:
    """Show an error notification that stays until FS-UAE is closed."""
    try:
        notification_service.create_notification(
            NotificationType.START_ERROR,
            error.title,
            error.description,
            SvgIcon("src/svg/alert.svg"),
            duration=0,
            width=ERROR_NOTIFICATION_WIDTH,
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


def start_configuration(
    config: Configuration,
    path: str | None,
    options: list[tuple[str, str]] | None = None,
    *,
    base_dir: str | None = None,
    file: ConfigurationFile | None = None,
    front_end: bool = False,
) -> None:
    """Starts the configuration as a new launch and makes it live (front_end: with Start in the
    default front end). Relative paths in it are from its base directory: base_dir when given (a
    copy keeps its source file's), else its file's directory; with neither, from the working
    directory, which FS-UAE never changes. Options given are sent as they are (a file's own), else
    its expanded options. Either way, an Auto MIDI output is sent as the output the global settings
    choose for it. The launch keeps the configuration's file identity (file, else one for path and
    base_dir as of now). Raises `StartError` if it cannot be started; nothing is made live then."""
    global _launch_file, _front_end_start
    if file is None:
        file = ConfigurationFile(path, None, config.revision, base_dir=base_dir)
    if base_dir is None and path:
        base_dir = base_directory(path)
    own_options = options is not None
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
            )
            options.append(("filesystem2", f"rw,DH0:{VOLUME_NAME}:{hard_drive_dir},0"))
        else:
            # The emulation core mounts an archive as a read-only volume.
            options.append(("filesystem2", f"ro,DH0:DH0:{hard_drive},0"))

    ports = ServiceContainer.instance().uae_config.port_devices
    live = launches.start(config, messages.ChannelSender(), ports)
    _launch_file = (config, file)
    _front_end_start = front_end
    if own_options:
        _first_report_is_the_files(config, live, file)
    restart_with_options(options, live.launch, base_dir)
    # The devices for the ports; DeviceRobotService connects them ("auto" lets it choose).
    # REVIEW: The ports' modes are not applied: FS-UAE 5 cannot switch a port's mode yet
    # (change_port_device_mode is disabled in fsuae-events.cpp).
    for port in PORTS:
        ports.set_port_device(port, PortDevice(port).get(config) or AUTO_DEVICE)
    for listener in list(_start_listeners):
        listener()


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
    """The base directory of a configuration loaded from path: the file's directory, absolute (a
    relative path is from the working directory)."""
    return os.path.dirname(os.path.abspath(path))


def expanded_options(config: Configuration) -> list[tuple[str, str]]:
    """The configuration's expanded options, with the base model's ROMs; raises `StartError` if one
    is missing."""
    model_id = config.base_model.id
    options = config.expand()
    found = hardware.find_model_roms(model_id)
    if missing_model_roms(model_id, options, found):
        logger.warning("Not starting: %s is missing", MODEL_ROMS[model_id].name)
        raise _missing_roms_error(model_id)
    return with_model_roms(options, found)


def start_problem(config: Configuration) -> StartError | None:
    """What keeps the configuration from starting (a blocking problem, which Start would raise),
    or None: for now, the base model's ROMs missing."""
    model_id = config.base_model.id
    if missing_model_roms(model_id, config.expand(), hardware.find_model_roms(model_id)):
        return _missing_roms_error(model_id)
    return None


def _missing_roms_error(model_id: str) -> StartError:
    # Another ROM is the user's explicit choice, in a ROM setting the window does not have yet.
    name = MODEL_ROMS[model_id].name
    kickstart_dir = PathService.instance().kickstart_dir
    return StartError(
        "Kickstart ROM missing", f"{name} is missing. Add the ROM to {kickstart_dir}."
    )


def start_uae_file(path: str) -> None:
    """Starts a .uae file (given on the command line) as a configuration, loaded as the
    configuration window loads one. The session gets the file's own options in its order
    (config_version included, which UAE reads to interpret older files), not the expanded ones.
    Raises `StartError` (after logging why) if it cannot be started."""
    # Relative to the directory FS-UAE was started in, also when the window F12 opens on it saves.
    path = os.path.abspath(path)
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
    start_configuration(config, path, options, file=file)


def start_whdload_archive(path: str) -> None:
    """Starts a WHDLoad archive (given on the command line) in a new configuration for it, as the
    configuration window's menu opens one. Raises `StartError` if it cannot be started (also when
    its slave and WHDLoad arguments cannot be found in it)."""
    path = os.path.abspath(path)
    try:
        arguments = detect_whdload_arguments(path)
    except Exception as e:
        _log_whdload_error(path, e)
        services = ServiceContainer.instance()
        raise StartError(*whdload_error_message(path, e, services.path.kickstart_dir)) from e
    config = whdload_configuration(path, arguments)
    file = ConfigurationFile(saved_revision=config.revision, name=os.path.basename(path))
    start_configuration(config, None, file=file)


def prepare_whdload_archive(
    path: str, services: ServiceContainer, arguments: str, whdload_version: str = ""
) -> str:
    """Build a run directory with a WHDLoad archive's hard drive, booting the slave with the WHDLoad
    arguments (whdload_args, with PRELOAD added unless the global whdload_preload is 0) and the
    WHDLoad version ("" for the default); returns the hard drive directory.

    Raises `StartError` (after logging why) if the archive cannot be started; the run directory
    is removed again in that case. Otherwise, the run directory is deleted when FS-UAE exits,
    after the emulation thread has stopped.
    """
    run_dir = None
    try:
        archive_name = os.path.splitext(os.path.basename(path))[0]
        run_dir = create_run_dir(services.path.cache_dir, archive_name)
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
        if run_dir is not None:
            delete_run_dir(run_dir)
        title, description = whdload_error_message(path, e, services.path.kickstart_dir)
        raise StartError(title, description) from e
    logger.info("WHDLoad run directory: %s", run_dir)
    # Called on the main thread at exit, only once emulation has stopped and been joined (so the
    # core has flushed and closed the hard drive), on every quit path. Every archive started in
    # this FS-UAE run has its run directory.
    _run_dirs.append(run_dir)
    _fsuae_main.set_exit_handler(_delete_run_dirs)
    return drive.hard_drive_dir


def _log_whdload_error(path: str, error: Exception) -> None:
    if isinstance(error, (WHDLoadRunError, OSError)):
        logger.error("Cannot start %s: %s", path, error)
    else:
        logger.exception("Cannot start %s: unexpected error", path)


def _delete_run_dirs() -> None:
    for run_dir in _run_dirs:
        delete_run_dir(run_dir)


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
