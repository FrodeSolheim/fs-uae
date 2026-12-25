import atexit
import functools
import logging
import os
import sys

import _fsapp_channel  # type: ignore
import _fsuae_main  # type: ignore
import fsemu
from fsapp.eventservice import EventService
from fsapp.timerservice import TimerService
from fsemu import mameromsets
from fsemu.emulatorplugins import MAME, emulator_plugin_for_file
from fsemu.inputdeviceservice import InputDeviceService
from fsemu.inputportservice import InputPortService
from fsemu.pause import Pause
from fsgui.windowmanager import WindowManager

# from fsuae.input.inputdevicewindow import InputDeviceWindow
from fsuae import crashreporter, hardware, launches, prerelease, testoptions
from fsuae.alertservice import AlertService, Severity
from fsuae.amigacontext import AmigaContext
from fsuae.api.plugin import _uihost, _uiparts
from fsuae.backgroundcontrollers import follow_controllers_in_background
from fsuae.crashwindow import CrashWindow
from fsuae.fsuaemainwindow import FSUAEMainWindow
from fsuae.gui.errorrequester import ErrorReports
from fsuae.gui.fullkeyboardnotification import FullKeyboardNotification, mouse_grabbed_description
from fsuae.gui.inputgrabnotification import InputGrabNotification
from fsuae.gui.insessionalert import InSessionAlert
from fsuae.gui.notificationservice import NotificationService
from fsuae.gui.notificationtype import NotificationType
from fsuae.gui.picturenotification import PictureNotification
from fsuae.gui.theme import follow_settings
from fsuae.input.devicerobotservice import DeviceRobotService
from fsuae.messages import set_fsuae_channel
from fsuae.multiview import can_open as multiview_can_open
from fsuae.multiview.multiviewwindow import open_file as open_in_multiview
from fsuae.performanceoverlay import follow_performance_overlay
from fsuae.roms.romservice import ROMService
from fsuae.rosettawarning import check_rosetta
from fsuae.rp9.paths import is_rp9_file
from fsuae.rundirectory import remove_stale_run_dirs
from fsuae.screenshots import follow_screenshots_output_dir
from fsuae.servicecontainer import ServiceContainer
from fsuae.services.pathservice import PathService
from fsuae.services.reportservice import ReportService
from fsuae.services.settingsservice import SettingsService
from fsuae.shader import SessionShader
from fsuae.uaeconfigservice import UAEConfigService
from fsuae.unplayable import cd_image_problem, is_cd_image
from fsuae.whdload.downloads import cancel_downloads_at_exit, remove_old_partial_downloads
from fsuae.windowdecorations import follow_title_bar_settings, native_window_decorations
from fsuae.windowsize import startup_window_size
from fsuae.workspace import DROP_PANEL_SETTING, init_fsuae_workspace
from fsuae.workspace import drop_panel_shown as workspace_drop_panel_shown
from fsuae.workspace.folders import set_drop_opener

from app import testedits, testlaunches
from app.alphapill import setup_alpha_pill
from app.commandline import file_argument
from app.dock import setup_title_bar_shadow
from app.dropfiles import DroppedFiles
from app.droppanel import setup_drop_panel
from app.launch import (
    ChannelCore,
    HeldStartErrors,
    StartError,
    show_cancelled_start,
    show_start_error,
    show_stuck_stop,
    start_emulator_plugin,
    start_rp9_package,
    start_uae_file,
    start_whdload_archive,
)
from app.maindock import setup_dock
from app.map_ports import map_ports
from app.menus import setup_menus
from app.pluginbackend import PluginBackend
from app.preparingpanel import PreparingPanelController
from app.startzoom import StartZoom
from app.uiwindows import UIWindows

logger = logging.getLogger(__name__)


def on_exit() -> None:
    import _fsapp  # type: ignore

    _fsapp.quit()  # type: ignore


def finish_at_exit() -> None:
    launches.finish_at_exit()
    cancel_downloads_at_exit()


def app_init() -> None:
    atexit.register(on_exit)

    # The Python plugins are chosen once a run, for both their halves, before a session can start
    # (their UI halves are loaded last). A failure here must not stop start-up.
    try:
        _uihost.choose()
    except Exception:
        logger.exception("Could not choose the Python plugins")

    fullscreen = False
    for arg in sys.argv:
        if arg == "--fullscreen":
            fullscreen = True

    # Before the main window, whose size is a setting.
    services = ServiceContainer().set_instance()
    services.path = PathService(
        _fsuae_main.get_directories(), _fsuae_main.get_rom_dirs(), _fsuae_main.get_plugin_folders
    ).set_instance()
    services.settings = SettingsService(services.path.settings_file).set_instance()

    # Must create main window before starting emulation (at least currently)
    # due to fsemu_video_init being called when we do this.
    _main_window = FSUAEMainWindow(
        startup_window_size(services.settings),
        fullscreen=fullscreen,
        native_decorations=native_window_decorations(services.settings),
    )
    follow_title_bar_settings(services.settings, _main_window)

    channel = _fsapp_channel.create()
    set_fsuae_channel(channel)
    _fsuae_main.init(channel)

    _window_manager = WindowManager.get()

    services.event = EventService.instance()
    # The open alerts and the history; the session's expire when another launch starts.
    services.alerts = AlertService().set_instance()
    launches.started.connect(services.alerts.launch_started)
    # The Intel version on a Mac with Apple silicon: a warning with a link to the download page.
    check_rosetta(services.alerts)
    # The launch lifecycle stops sessions through the command channel.
    launches.set_core(ChannelCore())
    # A session that does not stop in time (launches.STOP_TIMEOUT, on the UI thread's timers): an
    # error alert, and no session starts after it in this run.
    launches.set_timers(TimerService.get())
    # A launch's preparing work runs on a worker thread of its own, and its result comes back to
    # the UI thread through the timer service, which wakes it.
    launches.set_workers(launches.ThreadWorkers(TimerService.get().call_from_thread))
    launches.stop_stuck.connect(functools.partial(show_stuck_stop, services.alerts))
    # A launch cancelled while prepared (Cancel, Stop, a newer Start): "Start cancelled" in the
    # alerts history, not an error.
    launches.cancelled.connect(functools.partial(show_cancelled_start, services.alerts))
    # Called on the main thread at exit, on every quit path, only once the emulation has stopped
    # and been joined (so the core has flushed and closed the current launch's files, such as a
    # WHDLoad archive's hard drive) and this thread has ended: a pending launch is dropped, and the
    # current launch runs its finishing steps, deleting its run directory (not when its session
    # did not stop in time); a launch being prepared (or set aside) finishes once its preparing work
    # has ended, waited for up to launches.STOP_TIMEOUT. When the emulation did not stop, it is not
    # called, and the sweep of stale run directories at the next start removes what is left.
    # The Settings window's downloads of WHDLoad versions are cancelled, and waited for a moment,
    # so that they remove their partial files.
    _fsuae_main.set_exit_handler(finish_at_exit)
    # UaeService?
    services.uae_config = UAEConfigService(services.event, services.alerts).set_instance()
    # DeviceService? Maybe to generic
    services.input_devices = InputDeviceService(services.event).set_instance()
    # PortService? Maybe to generic
    services.input_ports = InputPortService().set_instance()
    # Each session's shader key, else the shader setting (followed while the session runs), sets
    # (or removes) the emulation surface's pass chain, with an alert when it cannot be used.
    SessionShader(
        services.event,
        services.alerts,
        services.path.shader_dirs,
        settings=services.settings,
        running_launch=launches.running_launch_number,
    ).set_instance()
    follow_screenshots_output_dir(services.settings, fsemu.set_screenshots_output_dir)
    follow_controllers_in_background(services.settings, fsemu.set_controllers_in_background)
    follow_performance_overlay(services.settings, services.event, fsemu.set_performance_gui)
    # The appearance setting chooses the theme from now on, before the first UI frame.
    follow_settings(services.settings)
    services.rom = ROMService(
        services.path,
        hardware.is_known_rom,
        hardware.add_rom,
        rom_id=hardware.rom_id,
        clear_roms=hardware.clear_roms,
        settings=services.settings,
        call_from_thread=TimerService.get().call_from_thread,
    )

    # Remove run directories left behind by sessions that did not end cleanly (crashes). Only
    # those whose owner process has ended are removed, so this is safe with other FS-UAE
    # instances running. A failure here must not stop start-up.
    try:
        remove_stale_run_dirs(services.path.cache_dir)
    except Exception:
        logger.exception("Could not remove stale run directories")
    # Partial downloads of WHDLoad support archives left behind by an earlier run (a launch's
    # worker that did not end before quitting, a crash), older than a day: younger ones may be
    # another FS-UAE's download in progress.
    try:
        remove_old_partial_downloads(services.path.user_resources_dir)
    except Exception:
        logger.exception("Could not remove old partial downloads")

    # A crash of the session before: its log and its crash report are kept in the crash reports
    # folder by a worker thread, and the crash window opens when it is done, in a UI frame after
    # this start-up, so last, over the other windows. A failure there does not stop start-up. In a
    # reporting build, the reports marked to be sent are then sent by the same thread.
    report_service = ReportService(
        services.path, TimerService.get(), services.settings, crashreporter.get_dsn()
    ).set_instance()
    report_service.start(CrashWindow.open)

    # On a worker thread, into the core's ROM list when done; a start waits for it (app/launch.py),
    # also that of a file given on the command line, below.
    services.rom.start_scan()

    # fsemu's pause state, followed from now on, for the session window.
    pause = Pause(services.event).set_instance()

    # Set up before a file given on the command line is started: every Start hides the UI.
    start_zoom = StartZoom(_main_window.emulator_window, services.event)
    ui = UIWindows.setup(_main_window.emulator_window, pause, start_zoom=start_zoom)
    _main_window.follow_ui(ui)
    setup_dock(ui, services.alerts)
    if not native_window_decorations(services.settings):
        setup_title_bar_shadow(ui.is_shown, ui.shown_changed)
    dropped_files = DroppedFiles(ui, services.event, services.alerts)
    # A file opened from the workspace's drawers that its tools do not open plays as a drop.
    set_drop_opener(dropped_files.open_path)

    # A file given on the command line is started: a WHDLoad archive in a new configuration for
    # it, as the configuration window's menu opens one, an RP9 package in a new configuration for
    # its title, and a .uae file as the configuration window opens one. Each is first looked up on
    # disk on its launch's worker thread (the file read, or the archive's arguments detected), so
    # its session starts after start-up. Otherwise nothing is started: the user starts a
    # configuration from the configuration window. If the file cannot be started (also when it does
    # not exist), the error is reported (show_start_error): errors held until that can be done
    # (further down), and later ones (a launch that fails after start-up) at once.
    # A file MultiView can show (a picture, recognised by its contents) is not started but shown,
    # further down, in place of the configuration window.
    start_errors = HeldStartErrors()
    multiview_path: str | None = None
    # The input ports exist before any start, which maps them (app/launch.py).
    map_ports(services)
    # An arcade game is known by the list of them in the MAME plugin.
    mameromsets.set_module_finder(lambda: _fsuae_main.find_emulator_plugin(MAME.name))
    file = file_argument(sys.argv)
    if file is not None:
        if file.lower().endswith(".lha"):
            start_whdload_archive(file, start_errors.add)
        elif is_rp9_file(file):
            start_rp9_package(file, start_errors.add)
        elif file.endswith(".uae"):
            start_uae_file(file, start_errors.add)
        elif (plugin := emulator_plugin_for_file(file)) is not None:
            # Another emulator runs the file (fsemu.emulatorplugins), as a launch without a
            # configuration, which starts at once.
            start_emulator_plugin(file, plugin, start_errors.add)
        elif is_cd_image(file):
            # An Amiga disc, or one that is not recognised
            start_errors.add(
                StartError(f"Cannot play {os.path.basename(file)}", cd_image_problem(file))
            )
        elif multiview_can_open(file):
            multiview_path = file

    # The main loop must render the GUI without waiting for emulation video, until a configuration
    # is started: no configuration starts during start-up.
    _fsuae_main.run_without_emulation()

    # Create Amiga Context after mapping ports. FIXME: Better AmigaContext creation later
    ctx = AmigaContext(services)
    # FIXME: Disallow / remove this later
    AmigaContext._instance = ctx  # type: ignore

    services.device_robot = DeviceRobotService(
        # [ctx.ports[1], ctx.ports[0], ctx.ports[2], ctx.ports[3]],
        [ctx.ports[0], ctx.ports[1], ctx.ports[2], ctx.ports[3]],
        [
            ctx.port_devices.joystick_port_1,
            ctx.port_devices.joystick_port_0,
            ctx.port_devices.joystick_port_2,
            ctx.port_devices.joystick_port_3,
        ],
        services.uae_config.port_devices,
        services.input_ports,
        services.input_devices,
        TimerService.get(),
    )

    def workspace_shown() -> bool:
        return ui.is_shown() and not ui.hides_after_zoom()

    init_fsuae_workspace(
        workspace_shown,
        ui.shown_changed,
        services.settings,
        services.path.base_dir,
        services.path.cache_dir,
    )

    def no_session_shown() -> bool:
        return workspace_shown() and launches.current_launch() is None

    def drop_panel_shown() -> bool:
        # And the Workspace menu's Backdrop > Show drop panel.
        return no_session_shown() and workspace_drop_panel_shown(services.settings)

    drop_panel = setup_drop_panel(
        drop_panel_shown,
        ui.shown_changed,
        dropped_files.is_dragging,
        dropped_files.dragging_changed,
    )
    # Stop with the workspace already shown (F12) does not show it again: the launch's end too.
    launches.stopped.connect(lambda launch: drop_panel.follow_shown())
    services.settings.changed.connect(
        lambda key: drop_panel.follow_shown() if key == DROP_PANEL_SETTING else None
    )
    # In alpha builds, below the title bar's ALPHA pill while the drop panel would be shown (also
    # with the drop panel turned off).
    alpha_pill = setup_alpha_pill(
        prerelease,
        no_session_shown,
        ui.shown_changed,
        services.settings,
        _main_window.prerelease_pill_rect,
        _main_window.prerelease_pill_changed,
    )
    if alpha_pill is not None:
        launches.stopped.connect(lambda launch: alpha_pill.follow())
    # While a launch has been prepared for more than a moment: its step, its progress and Cancel.
    PreparingPanelController(TimerService.get())
    setup_menus(workspace_shown, ui.shown_changed)
    testoptions.init(TimerService.get())
    testlaunches.init(TimerService.get(), start_uae_file)
    testedits.init(TimerService.get())

    from fsuae.clock import setup_clock_app

    setup_clock_app(services)

    # InputDeviceService must have been created first
    # InputDeviceWindow.instance().show()

    # Initialize notification service
    # The alerts stay below the title bar where it covers the emulator display (in fullscreen).
    notification_service = NotificationService(
        _main_window.emulator_window, TimerService.get(), _main_window
    ).set_instance()

    print("---------------------------------------------------------------------------------------")

    notification_service.create_notification(
        NotificationType.MOUSE_GRABBED,
        "Mouse cursor grabbed",
        mouse_grabbed_description(False),
        severity=Severity.INFO,
    )

    InputGrabNotification(notification_service, services.event)
    FullKeyboardNotification(notification_service, services.event)
    PictureNotification(notification_service, services.event)
    # A new alert in full over the emulation while the workspace is hidden, then the chip.
    InSessionAlert(services.alerts, notification_service, ui, TimerService.get())
    # Errors in answer to what the user did: a requester while the workspace is shown.
    ErrorReports(services.alerts, workspace_shown).set_instance()
    # notification_service.show_notification(NotificationType.MOUSE_GRABBED)
    print("---------------------------------------------------------------------------------------")

    start_errors.show_from_now(show_start_error)
    # Otherwise the workspace starts empty, with the drop panel, and New and Open on the dock.
    if multiview_path is not None:
        open_in_multiview(multiview_path)

    # What the plugins' UI halves change through the picture and window APIs, and the sessions' ends
    # they hear of through the session API (their starts: app/launch.py).
    _uiparts.set_backend(PluginBackend(_main_window))
    services.event.add_listener(fsemu.SESSION_ENDED_EVENT, lambda _: _uiparts.session_ended())

    # Last, so that their surfaces are created in front of the UI's own.
    try:
        _uihost.start()
    except Exception:
        logger.exception("Could not load the Python plugins' UI halves")
