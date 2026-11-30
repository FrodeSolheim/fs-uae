import atexit
import logging
import sys

import _fsapp_channel  # type: ignore
import _fsuae_main  # type: ignore
import fsemu
from fsapp.eventservice import EventService
from fsapp.timerservice import TimerService
from fsemu.inputdeviceservice import InputDeviceService
from fsemu.inputportservice import InputPortService
from fsemu.pause import Pause
from fsgui.windowmanager import WindowManager

# from fsuae.input.inputdevicewindow import InputDeviceWindow
from fsuae import crashreporter, hardware, testoptions
from fsuae.amigacontext import AmigaContext
from fsuae.configwindow import ConfigurationWindow
from fsuae.crashwindow import CrashWindow
from fsuae.fsuaemainwindow import FSUAEMainWindow
from fsuae.gui.inputgrabnotification import InputGrabNotification
from fsuae.gui.notificationservice import NotificationService
from fsuae.gui.notificationtype import NotificationType
from fsuae.gui.theme import follow_settings
from fsuae.input.devicerobotservice import DeviceRobotService
from fsuae.messages import set_fsuae_channel
from fsuae.multiview import can_open as multiview_can_open
from fsuae.multiview.multiviewwindow import open_file as open_in_multiview
from fsuae.roms.romservice import ROMService
from fsuae.rundirectory import remove_stale_run_dirs
from fsuae.screenshots import follow_screenshots_output_dir
from fsuae.servicecontainer import ServiceContainer
from fsuae.services.pathservice import PathService
from fsuae.services.reportservice import ReportService
from fsuae.services.settingsservice import SettingsService
from fsuae.startconfig import is_emulation_started
from fsuae.svgicon import SvgIcon
from fsuae.uaeconfigservice import UAEConfigService
from fsuae.workspace import init_fsuae_workspace

from app import testedits, testlaunches
from app.dropfiles import DroppedFiles
from app.launch import StartError, show_start_error, start_uae_file, start_whdload_archive
from app.maindock import setup_dock
from app.map_ports import map_ports
from app.startzoom import StartZoom
from app.uiwindows import UIWindows

logger = logging.getLogger(__name__)


def on_exit() -> None:
    import _fsapp  # type: ignore

    _fsapp.quit()  # type: ignore


def app_init() -> None:
    atexit.register(on_exit)

    # FIXME: program name is not part of sys.argv (for some reason), injecting
    # a dummy program name now so later code works as expected.
    sys.argv.insert(0, "fs-uae")

    fullscreen = False
    for arg in sys.argv:
        if arg == "--fullscreen":
            fullscreen = True

    # Must create main window before starting emulation (at least currently)
    # due to fsemu_video_init being called when we do this.
    _main_window = FSUAEMainWindow(fullscreen=fullscreen)

    channel = _fsapp_channel.create()
    set_fsuae_channel(channel)
    _fsuae_main.init(channel)

    _window_manager = WindowManager.get()

    services = ServiceContainer().set_instance()

    services.event = EventService.instance()
    # UaeService?
    services.uae_config = UAEConfigService(services.event).set_instance()
    # DeviceService? Maybe to generic
    services.input_devices = InputDeviceService(services.event).set_instance()
    # PortService? Maybe to generic
    services.input_ports = InputPortService().set_instance()
    services.path = PathService(_fsuae_main.get_directories()).set_instance()
    services.settings = SettingsService(services.path.settings_file).set_instance()
    follow_screenshots_output_dir(services.settings, fsemu.set_screenshots_output_dir)
    # The appearance setting chooses the theme from now on, before the first UI frame.
    follow_settings(services.settings)
    services.rom = ROMService(services.path)

    # Remove run directories left behind by sessions that did not end cleanly (crashes). Only
    # those whose owner process has ended are removed, so this is safe with other FS-UAE
    # instances running. A failure here must not stop start-up.
    try:
        remove_stale_run_dirs(services.path.cache_dir)
    except Exception:
        logger.exception("Could not remove stale run directories")

    # A crash of the session before: its log and its crash report are kept in the crash reports
    # folder by a worker thread, and the crash window opens when it is done, in a UI frame after
    # this start-up, so last, over the other windows. A failure there does not stop start-up. In a
    # reporting build, the reports marked to be sent are then sent by the same thread.
    report_service = ReportService(
        services.path, TimerService.get(), services.settings, crashreporter.get_dsn()
    ).set_instance()
    report_service.start(CrashWindow.open)

    services.rom.scan_kickstart_dirs()

    # Into the core's ROM list here, on the UI thread, before the emulation thread starts, so the
    # configuration window finds the base models' ROMs before anything runs.
    for rom in services.rom.roms:
        hardware.add_rom(rom.path, rom.crc32)

    # fsemu's pause state, followed from now on, for the session window.
    pause = Pause(services.event).set_instance()

    # Set up before a file given on the command line is started: every Start hides the UI.
    start_zoom = StartZoom(_main_window.emulator_window, services.event)
    ui = UIWindows.setup(_main_window.emulator_window, pause, start_zoom=start_zoom)
    _main_window.follow_ui(ui)
    setup_dock(ui)
    DroppedFiles(ui, services.event)

    # A file given on the command line is started at once: a WHDLoad archive in a new configuration
    # for it, as the configuration window's menu opens one, and a .uae file as the configuration
    # window opens one.
    # Its config is handed to the emulation thread before it starts, so the core starts directly
    # with it. Otherwise nothing is started: the user starts a configuration from the configuration
    # window. If the file cannot be started (also when it does not exist), an
    # error notification is shown (further down, once the notification service exists).
    # A file MultiView can show (a picture, recognised by its contents) is not started but shown,
    # further down, in place of the configuration window.
    start_error: StartError | None = None
    multiview_path: str | None = None
    last_arg = sys.argv[-1]
    try:
        if last_arg.lower().endswith(".lha"):
            start_whdload_archive(last_arg)
        elif last_arg.endswith(".uae"):
            start_uae_file(last_arg)
        elif len(sys.argv) > 1 and multiview_can_open(last_arg):
            multiview_path = last_arg
    except StartError as e:
        start_error = e

    if not is_emulation_started():
        # The main loop must render the GUI without waiting for emulation video, until a
        # configuration is started.
        _fsuae_main.run_without_emulation()

    map_ports(services)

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

    init_fsuae_workspace()
    testoptions.init(TimerService.get())
    testlaunches.init(TimerService.get(), start_uae_file)
    testedits.init(TimerService.get())

    from fsuae.misc.clockapp import setup_clock_app

    setup_clock_app(services)

    # InputDeviceService must have been created first
    # InputDeviceWindow.instance().show()

    # Initialize notification service
    notification_service = NotificationService().set_instance()

    shortcut_mod = "Cmd" if sys.platform == "darwin" else "Alt"

    print("---------------------------------------------------------------------------------------")

    notification_service.create_notification(
        NotificationType.MOUSE_GRABBED,
        "Mouse cursor grabbed",
        f"{shortcut_mod}+G or middle click to release",
        SvgIcon("svg-custom/mouse-locked.svg"),
    )

    InputGrabNotification(notification_service, services.event)
    # notification_service.show_notification(NotificationType.MOUSE_GRABBED)
    print("---------------------------------------------------------------------------------------")

    if start_error is not None:
        show_start_error(notification_service, start_error)
    if multiview_path is not None:
        open_in_multiview(multiview_path)
    elif not is_emulation_started():
        # Temporary, until FS-UAE has a real front end.
        ConfigurationWindow.new().show()
