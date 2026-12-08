"""A test aid for headless runs: FSUAE_TEST_EDITS applies edits to the live configuration at given
times, as a window does, and logs what the store then shows, for od-fs/tests/configreport.

The variable is a comma-separated list of <seconds>:<item>, the seconds counted from when the UI
starts (fractions allowed). The items with the same seconds are handled in one UI frame, in their
order. An item is:

- <key>=<value>[;<key>=<value>...]: one edit of the current launch's configuration, setting each
  UAE option, as a window applies one (checked by the store; while live, one request).
- command:floppy<n>=<path>, command:<name>=<value>: a floppy command, or an option command, sent to
  the session as a request of the current launch, past the store and its check (with a request ID
  of the run's, which the live configuration does not know and logs as the outcome of no request):
  for what the store would refuse, such as an insertion into a disabled drive, or an option the
  core cannot parse.
- action:<name>: posts the input action (uae.inputevent.InputEvent's name, such as
  SPC_DISKSWAPPER_NEXT), as a shortcut in the session does.
- save:<path>: saves the current launch's configuration to the path (.uae, or else .fs-uae), as Save
  does.
- reset: a hard reset (as FSUAE_TEST_SET_OPTIONS's).
- resume: asks fsemu to resume the emulation (as fsemu.pause.Pause does), such as after the pause
  that FSUAE_TEST_PAUSE_AFTER_EVENTS makes (od-fs/bridge.cpp) once a report with events has been
  sent.
- sleep:<seconds>: blocks the UI thread for the seconds, so that it takes no report meanwhile.
- picture: logs the emulation surface's rectangle and its picture rectangle as fsemu last drew them,
  in pixels in the host window, and the drawn and clip rectangles fsapp has for the surface
  ("Picture: (<x>, <y>, <width>, <height>) in the emulation surface at (<x>, <y>, <width>,
  <height>), drawn rectangle <rectangle|None>, clip rectangle <rectangle|None>", or "Picture:
  none, ...").
- on:<key>=<status>:<item>: handles the item in the UI frame in which the current launch's
  configuration next notifies the key with that live status (requested or applied), right after the
  notification, and logs it ("On <key> <status> (reported "<value>"): ..." with the key's value in
  the launch's last report).
- window:<action>: acts through a configuration window (fsuae/configwindow.py), as the user does:
  window:open=<path> opens a window on the file, which the aid then acts on, and window:new one with
  a new configuration, as the dock's New does (FS-UAE starts with none); window:live acts on the
  current launch's configuration's window from then on (as F12 shows it; logs when there is none);
  window:start clicks Start, window:save Save (a window with no file logs that it would ask where),
  window:eject<n> DF<n>'s Eject; window:insert<n>=<path> answers the file picker of DF<n>'s Insert
  button with the path (n is 0 or 1); window:tab=<page> shows the page with that id or title (as its
  category in the sidebar does); window:port<n>=<device> chooses port n's device in its row (a
  connected device's name, "auto" or "none"); window:show logs what the window shows ("Window: title
  "<title>", reason "<reason>", message "<message>"", "Window: DF<n> image "<name>", status
  "<status>", insert <enabled|disabled>" and "Window: port <n> mode "<mode>" <enabled|disabled>,
  device "<device>" <enabled|disabled>" and, for the rows of the CPU & RAM and ROM & chipset pages,
  "Window: <key> "<value>", <explicit|implicit>, <enabled|disabled>").
- floppies:<action>: acts through the Floppies tab of the window the window items act on, as the
  user does: floppies:insert<n>=<path> answers the file picker of DF<n>'s Insert button with the
  path, floppies:pick<n> opens that picker and floppies:answer<n>=<path> answers the one opened
  last, floppies:eject<n> clicks its Eject, floppies:type<n>=<type> chooses its drive type (-1:
  Disabled), floppies:wp<n> clicks its write protection check box, floppies:speed=<value> chooses
  the floppy speed (floppy_speed's value) and floppies:sound<n>=<value> DF<n>'s sound
  (floppy<n>sound's value); floppies:show logs what the tab shows ("Floppies: DF<n> image
  "<name>", type <type>, <write-protected|writable>, status "<status>", insert
  <enabled|disabled>", "Floppies: speed <value>, status "<status>"" and "Floppies: DF<n> sound
  <value>, status "<status>"").
- bar:<action>: acts through the F12 session window (app/sessionwindow.py), as the user does, and
  then logs what it shows: bar:reset, bar:pause, bar:resume, bar:stop and bar:configuration press
  its buttons (pause and resume only when the pause button says so, else they log what it says), and
  bar:show only logs ("Bar: <shown|hidden>, <focused|not focused>, buttons "<label>"[ disabled],
  ..., highlight "<label>"|none, focus "<the focused window's title>"|none"). With no session
  window yet (no F12 since the first Start), each logs that ("Bar: no session window, focus
  ...").
- settings:<action>: acts through the settings window (fsuae/settingswindow.py):
  settings:page=<page> shows it on the page with that id or title (as its sidebar does), and
  settings:show logs the widget with focus in it and, for an editable text field, what it is
  editing ("Settings: focus <class> "<text being edited>", selection <start>-<end>", or "Settings:
  focus none").
- alerts:<action>: acts on the alert service (fsuae/alertservice.py), as the alerts' sources and
  the user do: alerts:add=<sample> raises a sample alert (gamepad: a session warning about the
  current launch; update and rom-folder: general alerts), alerts:event=<sample> records a quiet
  event (screenshot, kickstart), alerts:resolve=<id> and alerts:dismiss=<id> end an open alert,
  and alerts:show logs the open alerts and the history ("Alerts: open <id>, ...; history <n>").
- roms:<action>: acts through the ROM manager (fsuae/roms/rommanagerwindow.py): roms:open=<tab>
  opens it on the tab (kickstart or mt32), over the window the window items act on when there is
  one (as the dock's ROMs tile does);
  roms:import=<path> imports the file or folder as a drop on the import strip does;
  roms:scan=<path> scans the folder from now on as a drop on Scanned folders does, and shows its
  page; roms:rescan=<path> shows the folder's page and scans again as its Rescan button does;
  roms:remove=<path> stops scanning the folder as its Remove folder button does;
  roms:drag=<import|scan|window> shows the window as while a file is dragged over the import
  strip, Scanned folders or elsewhere in the window;
  roms:show logs the ROM types' and folders' statuses, the shown page's ROMs and the result line
  ("ROMs: <item> "<status>", ...", "ROMs: <name>: <Found|Missing>[, needed by <names>]",
  "ROMs: result <text>").

The aid logs each item, and each change of the current launch's configuration it hears: "Store:
<key> = "<value>", <live status>, revision <n>[, reason: <rejection reason>]" for each UAE option
and FS-UAE setting notified. The session's events are in the log as the configuration service takes
them. A value cannot have a comma or a semicolon.
"""

import functools
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass

import _fsapp_surface
import fsemu
import fsemu_c
from fsapp.timerservice import TimerService
from fsgui.choice import Choice
from fsgui.textfield import TextField
from fsgui.widget import Widget
from fsgui.windowmanager import WindowManager
from fsuae import launches, messages, testoptions
from fsuae.alertservice import Alert, AlertAction, AlertService, Scope, Severity
from fsuae.configrows import (
    ChipsetCompatibilityRow,
    CPUModelRow,
    DriveSoundRow,
    FloppyDriveRow,
    FloppySpeedRow,
    SettingRow,
)
from fsuae.configwindow import ConfigurationWindow, FloppiesPage
from fsuae.roms.rommanagerwindow import ROMManagerWindow
from fsuae.services.pathservice import PathService
from fsuae.settingswindow import SettingsWindow
from fsuae.summarypage import FloppyCard, PortRow
from fsuae.testoptions import parse_seconds, parse_timed
from uae.config.configuration import (
    ConfigChange,
    Configuration,
    Edit,
    EditUnavailable,
    KeySet,
    Set,
    SettingKey,
    Subscription,
    is_auto_device,
)
from uae.config.files import save_configuration
from uae.config.liveoperations import last_value
from uae.config.livestate import LiveStatus, next_request_id
from uae.config.session import Command, FloppyCommand, OptionCommand
from uae.inputevent import InputEvent

from app import launch as app_launch
from app import uiwindows
from app.sessionwindow import SessionWindow

logger = logging.getLogger(__name__)

VARIABLE = "FSUAE_TEST_EDITS"
ITEM_FORMAT = (
    "<key>=<value>[;...], command:<floppy<n>=<path>|<name>=<value>>, action:<name>, save:<path>, "
    "reset, resume, sleep:<seconds>, picture, on:<key>=<status>:<item>, "
    "window:<open=<path>|live|start|copy|save|show|tab=<page>|eject<n>|insert<n>=<path>|"
    "port<n>=<device>|menu|choose=<text>>, "
    "floppies:<show|insert<n>=<path>|pick<n>|answer<n>=<path>|eject<n>|type<n>=<type>|wp<n>|"
    "speed=<value>|sound<n>=<value>>, "
    "bar:<reset|pause|resume|stop|configuration|show>, settings:<page=<page>|show>, "
    "alerts:<add=<sample>|event=<sample>|resolve=<id>|dismiss=<id>|show> or "
    "roms:<open=<tab>|import=<path>|scan=<path>|rescan=<path>|remove=<path>|drag=<target>|show>"
)
COMMAND_PREFIX = "command:"
ACTION_PREFIX = "action:"
SAVE_PREFIX = "save:"
SLEEP_PREFIX = "sleep:"
PICTURE = "picture"
RESUME = "resume"
ON_PREFIX = "on:"
LIVE_STATUSES: tuple[LiveStatus, ...] = ("requested", "applied")


@dataclass(frozen=True)
class EditItem:
    options: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class CommandItem:
    command: Command


@dataclass(frozen=True)
class ActionItem:
    action: InputEvent


@dataclass(frozen=True)
class SaveItem:
    path: str


@dataclass(frozen=True)
class ResetItem:
    pass


@dataclass(frozen=True)
class ResumeItem:
    pass


@dataclass(frozen=True)
class SleepItem:
    seconds: float


@dataclass(frozen=True)
class PictureItem:
    pass


@dataclass(frozen=True)
class OnItem:
    key: str
    status: LiveStatus
    item: "Item"


@dataclass(frozen=True)
class ControlItem:
    """An action through a window's controls: target is "window", "floppies", "bar" (the session
    window), "settings", "alerts" (the alert service) or "roms" (the ROM manager); number is the
    drive's or port's, and value what follows "=" (a path, a device, a tab's title or a page's, a
    menu item's text, a drive type, a speed, a sound, a sample alert, an alert's id, a ROM manager
    tab, a path to import or a folder to scan, or a drop target).
    """

    target: str
    action: str
    number: int = 0
    value: str = ""


type Item = (
    EditItem
    | CommandItem
    | ActionItem
    | SaveItem
    | ResetItem
    | ResumeItem
    | SleepItem
    | PictureItem
    | OnItem
    | ControlItem
)


@dataclass(frozen=True)
class ControlAction:
    """What a control item does, and what follows its name: a drive's or port's number (one of
    numbers), and =<value> when it takes a value."""

    run: Callable[[ControlItem], None]
    numbers: str = ""
    value: bool = False


# --------------------------------------------------------------------------------------------------
# A configuration window (window:)

# The configuration window the window items act on.
_window: ConfigurationWindow | None = None


def _current_window() -> ConfigurationWindow | None:
    if _window is None or _window.is_destroyed():
        logger.warning("Window: no window (%s)", VARIABLE)
        return None
    return _window


def _floppy_rows(window: ConfigurationWindow) -> list[FloppyCard]:
    """The Summary page's floppy cards."""
    return [row for page in window.pages for row in page.rows if isinstance(row, FloppyCard)]


def _window_open(item: ControlItem) -> None:
    global _window
    _window = ConfigurationWindow.open_file(item.value)
    _window.show()


def _window_new(item: ControlItem) -> None:
    global _window
    _window = ConfigurationWindow.new()
    _window.show()
    logger.info('Window: new, "%s"', _window.get_title())


def _window_live(item: ControlItem) -> None:
    global _window
    config = launches.current_configuration()
    window = ConfigurationWindow.find(config) if config is not None else None
    if window is None:
        logger.info("Window: the current launch's configuration has no window (%s)", VARIABLE)
        return
    _window = window


def _window_start(item: ControlItem) -> None:
    if window := _current_window():
        window.start()


def _window_save(item: ControlItem) -> None:
    window = _current_window()
    if window is None:
        return
    if window.file.path is None:
        logger.info("Window: no file, Save would ask where (%s)", VARIABLE)
        return
    window.save()
    logger.info("Window: saved %s (%s)", window.file.path, VARIABLE)


def _window_show(item: ControlItem) -> None:
    window = _current_window()
    if window is None:
        return
    logger.info(
        'Window: title "%s", reason "%s", message "%s"',
        window.get_title(),
        "" if window.live_reason.is_hidden() else window.live_reason.get_text(),
        "" if window.message.is_hidden() else window.message.get_text(),
    )
    for row in _floppy_rows(window):
        logger.info(
            'Window: DF%d image "%s", status "%s", insert %s',
            row.drive.drive,
            row.file_label.get_text(),
            _row_status(row),
            _enabled(row.insert_button),
        )
    hardware = [
        row
        for page in window.pages
        for row in page.rows
        if isinstance(row, CPUModelRow | ChipsetCompatibilityRow)
    ]
    for option_row in hardware:
        logger.info(
            'Window: %s "%s", %s, %s',
            option_row.option.key,
            option_row.choice.item_data(option_row.choice.index),
            "explicit" if option_row.is_explicit() else "implicit",
            _enabled(option_row.choice),
        )
    for port_row in _port_rows(window):
        logger.info(
            'Window: port %d mode "%s" %s, device "%s" %s',
            port_row.port_number,
            port_row.mode_text(),
            _enabled(port_row.choice),
            _shown_text(port_row.device_choice),
            _enabled(port_row.device_choice),
        )


def _port_rows(window: ConfigurationWindow) -> list[PortRow]:
    rows = [row for page in window.pages for row in page.rows if isinstance(row, PortRow)]
    return sorted(rows, key=lambda row: row.port_number)


def _enabled(widget: Widget) -> str:
    return "enabled" if widget.enabled else "disabled"


def _shown_text(choice: Choice) -> str:
    return choice.items[choice.index].text


def _row_status(row: SettingRow) -> str:
    return row.status


def _window_port(item: ControlItem) -> None:
    window = _current_window()
    if window is None:
        return
    choice = _port_rows(window)[item.number].device_choice
    device = "" if is_auto_device(item.value) else item.value
    index = choice.find_index_by_data(device)
    if index is None or not choice.enabled:
        logger.info("Window: port %d cannot choose %s now (%s)", item.number, item.value, VARIABLE)
        return
    choice.selected.emit(index)


def _window_eject(item: ControlItem) -> None:
    if window := _current_window():
        _floppy_rows(window)[item.number].eject_button.on_left_click()


def _window_insert(item: ControlItem) -> None:
    window = _current_window()
    if window is None:
        return
    row = _floppy_rows(window)[item.number]
    if not row.insert_button.enabled:
        logger.info("Window: DF%d's Insert is disabled (%s)", item.number, VARIABLE)
        return
    row.insert(item.value)


def _window_tab(item: ControlItem) -> None:
    window = _current_window()
    if window is None:
        return
    if not window.show_page(item.value):
        logger.warning('Window: no page "%s" (%s)', item.value, VARIABLE)


# --------------------------------------------------------------------------------------------------
# The Floppies tab of a configuration window (floppies:)


def _floppies_rows[T: SettingRow](kind: type[T]) -> list[T]:
    """The rows of this kind on the Floppies tab of the window the window items act on."""
    window = _current_window()
    if window is None:
        return []
    pages = [page for page in window.pages if page.title == FloppiesPage.title]
    return [row for page in pages for row in page.rows if isinstance(row, kind)]


def _choose(choice: Choice, value: str) -> None:
    """Chooses the item with this value from the choice's menu, as the user does."""
    index = choice.find_index_by_data(value)
    if index is None:
        logger.warning('Floppies: no choice "%s" (%s)', value, VARIABLE)
        return
    choice.selected.emit(index)


def _floppies_show(item: ControlItem) -> None:
    for row in _floppies_rows(FloppyDriveRow):
        logger.info(
            'Floppies: DF%d image "%s", type %s, %s, status "%s", insert %s',
            row.drive.drive,
            row.name_label.get_text(),
            row.type_choice.item_data(row.type_choice.index),
            "write-protected" if row.write_protect_check_box.checked else "writable",
            _row_status(row),
            _enabled(row.insert_button),
        )
    for speed in _floppies_rows(FloppySpeedRow):
        logger.info(
            'Floppies: speed %s, status "%s"',
            speed.choice.item_data(speed.choice.index),
            _row_status(speed),
        )
    for sound in _floppies_rows(DriveSoundRow):
        logger.info(
            'Floppies: DF%d sound %s, status "%s"',
            sound.drive,
            sound.choice.item_data(sound.choice.index),
            _row_status(sound),
        )


def _floppies_drive(item: ControlItem) -> FloppyDriveRow | None:
    rows = _floppies_rows(FloppyDriveRow)
    return rows[item.number] if rows else None


def _floppies_insert(item: ControlItem) -> None:
    row = _floppies_drive(item)
    if row is None:
        return
    if not row.insert_button.enabled:
        logger.info("Floppies: DF%d's Insert is disabled (%s)", item.number, VARIABLE)
        return
    row.insert(item.value)


# The answers of the file pickers opened with floppies:pick<n>, by drive.
_picked: dict[int, Callable[[str], None]] = {}


def _floppies_pick(item: ControlItem) -> None:
    row = _floppies_drive(item)
    if row is None:
        return
    if not row.insert_button.enabled:
        logger.info("Floppies: DF%d's Insert is disabled (%s)", item.number, VARIABLE)
        _picked.pop(item.number, None)
        return
    _picked[item.number] = row.picker()


def _floppies_answer(item: ControlItem) -> None:
    answer = _picked.get(item.number)
    if answer is None:
        logger.info("Floppies: DF%d has no picker open (%s)", item.number, VARIABLE)
        return
    answer(item.value)


def _floppies_eject(item: ControlItem) -> None:
    if row := _floppies_drive(item):
        row.eject_button.on_left_click()


def _floppies_type(item: ControlItem) -> None:
    if row := _floppies_drive(item):
        _choose(row.type_choice, item.value)


def _floppies_write_protect(item: ControlItem) -> None:
    if row := _floppies_drive(item):
        row.write_protect_check_box.on_left_click()


def _floppies_speed(item: ControlItem) -> None:
    for row in _floppies_rows(FloppySpeedRow):
        _choose(row.choice, item.value)


def _floppies_sound(item: ControlItem) -> None:
    rows = _floppies_rows(DriveSoundRow)
    if rows:
        _choose(rows[item.number].choice, item.value)


# --------------------------------------------------------------------------------------------------
# The F12 session window (bar:)


def _focus_title() -> str:
    """The title of the window with the keyboard focus, quoted, or none."""
    focused = WindowManager.get().focused_window
    return f'"{focused.get_title()}"' if focused is not None else "none"


def _session_window() -> SessionWindow | None:
    ui = uiwindows.current()
    return ui.session_window() if ui is not None else None


def _bar_show(item: ControlItem) -> None:
    bar = _session_window()
    if bar is None:
        logger.info("Bar: no session window, focus %s", _focus_title())
        return
    buttons = ", ".join(
        f'"{button.text}"' + ("" if button.enabled else " disabled") for button in bar.buttons
    )
    highlighted = bar.highlighted()
    logger.info(
        "Bar: %s, %s, buttons %s, highlight %s, focus %s",
        "shown" if bar.visible else "hidden",
        "focused" if bar.focused else "not focused",
        buttons,
        f'"{highlighted}"' if highlighted is not None else "none",
        _focus_title(),
    )


def _bar_press(item: ControlItem, label: str | None = None) -> None:
    """Presses the bar's button for the item (the pause button only when it says label)."""
    bar = _session_window()
    if bar is None:
        logger.info("Bar: no session window (%s)", VARIABLE)
        return
    button = {
        "reset": bar.reset_button,
        "pause": bar.pause_button,
        "resume": bar.pause_button,
        "stop": bar.stop_button,
        "configuration": bar.configuration_button,
    }[item.action]
    if label is not None and button.text != label:
        logger.info('Bar: the pause button says "%s" (%s)', button.text, VARIABLE)
    else:
        button.on_left_click()
    _bar_show(item)


# --------------------------------------------------------------------------------------------------
# The settings window (settings:)


def _settings_page(item: ControlItem) -> None:
    window = SettingsWindow.instance()
    window.show()
    if not window.show_page(item.value):
        logger.warning('Settings: no page "%s" (%s)', item.value, VARIABLE)


def _settings_show(item: ControlItem) -> None:
    widget = SettingsWindow.instance().focus_widget
    if widget is None:
        logger.info("Settings: focus none")
    elif isinstance(widget, TextField):
        start, end = widget.selection
        logger.info(
            'Settings: focus %s "%s", selection %d-%d',
            type(widget).__name__,
            widget.edit_text,
            start,
            end,
        )
    else:
        logger.info("Settings: focus %s", type(widget).__name__)


# --------------------------------------------------------------------------------------------------
# The alerts (alerts:)


def _sample_alert(name: str) -> Alert | None:
    """A sample alert, such as the alerts' sources raise."""
    match name:
        case "gamepad":
            live = launches.current()
            return Alert(
                "gamepad-2",
                Severity.WARNING,
                "Gamepad 2 disconnected",
                "Port 2 has no device now. Reconnect the gamepad or choose another device.",
                Scope.SESSION,
                actions=(_sample_action("choose-device", "Choose device\u2026"),),
                launch=live.launch if live is not None else 0,
            )
        case "update":
            return Alert(
                "update",
                Severity.INFO,
                "FS-UAE 5.0.9 is available",
                "You have 5.0.8. The new version fixes floppy sounds and MIDI timing.",
                Scope.GENERAL,
                actions=(_sample_action("download", "Download\u2026"),),
            )
        case "rom-folder":
            path = os.path.join(PathService.instance().base_dir, "Kickstarts")
            return Alert(
                "rom-folder",
                Severity.WARNING,
                "ROM folder not found",
                "FS-UAE looks for Kickstart ROMs in a folder that does not exist.",
                Scope.GENERAL,
                path=path,
                actions=(_sample_action("choose-folder", "Choose folder\u2026"),),
            )
    return None


def _sample_action(name: str, text: str) -> AlertAction:
    return AlertAction(name, text, lambda: logger.info("Alerts: %s (%s)", name, VARIABLE))


def _alerts_add(item: ControlItem) -> None:
    alert = _sample_alert(item.value)
    if alert is None:
        logger.warning('Alerts: no sample alert "%s" (%s)', item.value, VARIABLE)
        return
    AlertService.instance().add(alert)


def _alerts_event(item: ControlItem) -> None:
    alerts = AlertService.instance()
    match item.value:
        case "screenshot":
            path = os.path.join(fsemu.get_screenshots_dir(), "FS-UAE 2026-12-01 14.02.11.png")
            alerts.record(Severity.INFO, "Screenshot saved", os.path.basename(path), path)
        case "kickstart":
            alerts.record(Severity.INFO, "Kickstart 3.1 loaded", "Kickstart 3.1 (40.068), A1200")
        case _:
            logger.warning('Alerts: no sample event "%s" (%s)', item.value, VARIABLE)


def _alerts_show(item: ControlItem) -> None:
    alerts = AlertService.instance()
    open_ids = ", ".join(a.id for a in alerts.alerts) or "none"
    logger.info("Alerts: open %s; history %d", open_ids, len(alerts.history))


# --------------------------------------------------------------------------------------------------
# The ROM manager (roms:)


def _rom_manager() -> ROMManagerWindow | None:
    window = ROMManagerWindow.find()
    if window is None:
        logger.warning("ROMs: no ROM manager (%s)", VARIABLE)
    return window


def _roms_open(item: ControlItem) -> None:
    window = _window if _window is not None and not _window.is_destroyed() else None
    ROMManagerWindow.open(item.value, over=window)


def _roms_import(item: ControlItem) -> None:
    window = _rom_manager()
    if window is not None:
        window.queue_import(item.value)


def _roms_scan(item: ControlItem) -> None:
    window = _rom_manager()
    if window is not None:
        window.queue_scan(item.value)


def _roms_rescan(item: ControlItem) -> None:
    window = _rom_manager()
    if window is not None:
        window.show_folder(item.value)
        window.rescan_shown_folder()


def _roms_remove(item: ControlItem) -> None:
    window = _rom_manager()
    if window is not None:
        window.show_folder(item.value)
        window.remove_shown_folder()


def _roms_drag(item: ControlItem) -> None:
    window = _rom_manager()
    if window is not None:
        window.drag_entered(item.value)


def _roms_show(item: ControlItem) -> None:
    window = _rom_manager()
    if window is None:
        return
    items = ", ".join(
        f'{sidebar_item.category.label} "{sidebar_item.status}"'
        for sidebar_item in window.sidebar.items
    )
    logger.info("ROMs: %s", items)
    for status in window.shown_page().list.statuses:
        needed = f", needed by {', '.join(status.needed_by)}" if status.needed else ""
        found = "Found" if status.found else "Missing"
        logger.info("ROMs: %s: %s%s", status.name, found, needed)
    if not window.result.is_hidden():
        logger.info("ROMs: result %s", window.result.text())


CONTROL_ACTIONS: dict[str, dict[str, ControlAction]] = {
    "window": {
        "open": ControlAction(_window_open, value=True),
        "new": ControlAction(_window_new),
        "live": ControlAction(_window_live),
        "start": ControlAction(_window_start),
        "save": ControlAction(_window_save),
        "show": ControlAction(_window_show),
        "tab": ControlAction(_window_tab, value=True),
        "eject": ControlAction(_window_eject, numbers="01"),
        "insert": ControlAction(_window_insert, numbers="01", value=True),
        "port": ControlAction(_window_port, numbers="01", value=True),
    },
    "floppies": {
        "show": ControlAction(_floppies_show),
        "insert": ControlAction(_floppies_insert, numbers="0123", value=True),
        "pick": ControlAction(_floppies_pick, numbers="0123"),
        "answer": ControlAction(_floppies_answer, numbers="0123", value=True),
        "eject": ControlAction(_floppies_eject, numbers="0123"),
        "type": ControlAction(_floppies_type, numbers="0123", value=True),
        "wp": ControlAction(_floppies_write_protect, numbers="0123"),
        "speed": ControlAction(_floppies_speed, value=True),
        "sound": ControlAction(_floppies_sound, numbers="0123", value=True),
    },
    "bar": {
        "reset": ControlAction(_bar_press),
        "pause": ControlAction(lambda item: _bar_press(item, "Pause")),
        "resume": ControlAction(lambda item: _bar_press(item, "Resume")),
        "stop": ControlAction(_bar_press),
        "configuration": ControlAction(_bar_press),
        "show": ControlAction(_bar_show),
    },
    "settings": {
        "page": ControlAction(_settings_page, value=True),
        "show": ControlAction(_settings_show),
    },
    "alerts": {
        "add": ControlAction(_alerts_add, value=True),
        "event": ControlAction(_alerts_event, value=True),
        "resolve": ControlAction(
            lambda item: AlertService.instance().resolve(item.value), value=True
        ),
        "dismiss": ControlAction(
            lambda item: AlertService.instance().dismiss(item.value), value=True
        ),
        "show": ControlAction(_alerts_show),
    },
    "roms": {
        "open": ControlAction(_roms_open, value=True),
        "import": ControlAction(_roms_import, value=True),
        "scan": ControlAction(_roms_scan, value=True),
        "rescan": ControlAction(_roms_rescan, value=True),
        "remove": ControlAction(_roms_remove, value=True),
        "drag": ControlAction(_roms_drag, value=True),
        "show": ControlAction(_roms_show),
    },
}

# The log lines' names of the targets.
CONTROL_NAMES = {
    "window": "Window",
    "floppies": "Floppies",
    "bar": "Bar",
    "settings": "Settings",
    "alerts": "Alerts",
    "roms": "ROMs",
}


# --------------------------------------------------------------------------------------------------
# Parsing


def parse_control_item(target: str, text: str) -> ControlItem | None:
    """The action through the target's controls in an item's text (after "<target>:"), or None."""
    actions = CONTROL_ACTIONS[target]
    name, equals, value = text.partition("=")
    number = ""
    if name not in actions:
        name, number = name[:-1], name[-1:]
    action = actions.get(name)
    if action is None or (number != "") != bool(action.numbers) or number not in action.numbers:
        return None
    if action.value != bool(equals) or (equals and not value):
        return None
    return ControlItem(target, name, int(number) if number else 0, value)


def parse_command_item(text: str) -> CommandItem | None:
    key, equals, value = text.partition("=")
    if not key or not equals:
        return None
    drive = key.removeprefix("floppy")
    if drive != key and len(drive) == 1 and drive in "0123":
        return CommandItem(FloppyCommand(int(drive), value))
    return CommandItem(OptionCommand(key, value))


def parse_on_item(text: str) -> OnItem | None:
    condition, _, rest = text.partition(":")
    key, _, status = condition.partition("=")
    item = parse_item(rest)
    for known in LIVE_STATUSES:
        if key and status == known and item is not None:
            return OnItem(key, known, item)
    return None


def parse_item(text: str) -> Item | None:
    """The item in an entry's text, or None when it is not one."""
    if text == testoptions.RESET:
        return ResetItem()
    if text == PICTURE:
        return PictureItem()
    if text == RESUME:
        return ResumeItem()
    prefix, colon, rest = text.partition(":")
    if colon and prefix in CONTROL_ACTIONS:
        return parse_control_item(prefix, rest)
    if text.startswith(SAVE_PREFIX):
        path = text.removeprefix(SAVE_PREFIX)
        return SaveItem(path) if path else None
    if text.startswith(ACTION_PREFIX):
        name = text.removeprefix(ACTION_PREFIX)
        return ActionItem(InputEvent[name]) if name in InputEvent.__members__ else None
    if text.startswith(COMMAND_PREFIX):
        return parse_command_item(text.removeprefix(COMMAND_PREFIX))
    if text.startswith(SLEEP_PREFIX):
        seconds = parse_seconds(text.removeprefix(SLEEP_PREFIX))
        return SleepItem(seconds) if seconds is not None else None
    if text.startswith(ON_PREFIX):
        return parse_on_item(text.removeprefix(ON_PREFIX))
    options = []
    for part in text.split(";"):
        key, equals, value = part.partition("=")
        if not key or not equals:
            return None
        options.append((key, value))
    return EditItem(tuple(options))


def parse(value: str) -> dict[float, list[Item]]:
    """The items by their time in seconds."""
    return parse_timed(VARIABLE, value, ITEM_FORMAT, parse_item)


# --------------------------------------------------------------------------------------------------
# Handling


class _StoreLog:
    """Logs the changes of the current launch's configuration, and handles the on: items waiting for
    them."""

    def __init__(self) -> None:
        self._config: Configuration | None = None
        self._subscription: Subscription | None = None
        self._waiting: list[OnItem] = []

    def follow_current(self) -> None:
        config = launches.current_configuration()
        if config is self._config:
            return
        if self._subscription is not None:
            self._subscription.close()
            self._subscription = None
        self._config = config
        if config is not None:
            self._subscription = config.subscribe(
                KeySet.ALL, functools.partial(self._heard, config)
            )

    def wait(self, item: OnItem) -> None:
        self._waiting.append(item)

    def _heard(self, config: Configuration, change: ConfigChange) -> None:
        if change.everything:
            logger.info("Store: every key notified, revision %d", config.revision)
        live = config.live
        for key in sorted(change.options):
            status = live.status(key) if live is not None else "not live"
            reason = live.rejection_reason(key) if live is not None else ""
            logger.info(
                'Store: %s = "%s", %s, revision %d%s',
                key,
                config.get(key) or "",
                status,
                config.revision,
                f", reason: {reason}" if reason else "",
            )
        for setting in sorted(change.settings):
            setting_key = SettingKey(setting)
            logger.info(
                'Store: %s = "%s", %s, revision %d',
                setting,
                config.value(setting_key),
                live.status(setting_key) if live is not None else "not live",
                config.revision,
            )
        if live is None:
            return
        for on in list(self._waiting):
            if on.key in change.options and live.status(on.key) == on.status:
                self._waiting.remove(on)
                logger.info(
                    'On %s %s (reported "%s"): %s (%s)',
                    on.key,
                    on.status,
                    last_value(live.applied, on.key) or "",
                    on.item,
                    VARIABLE,
                )
                handle(self, on.item)


def handle(store_log: _StoreLog, item: Item) -> None:
    config = launches.current_configuration()
    live = launches.current()
    launch = live.launch if live is not None else 0
    match item:
        case EditItem(options):
            if config is None:
                logger.warning("Edit %s: no launch (%s)", options, VARIABLE)
                return
            try:
                config.apply(Edit.of(*(Set(key, value) for key, value in options)))
            except EditUnavailable as e:
                logger.info("Edit %s refused: %s (%s)", options, e.reason, VARIABLE)
                return
            logger.info("Edit %s applied, launch %d (%s)", options, launch, VARIABLE)
        case CommandItem(command):
            request = next_request_id()
            logger.info(
                "Request %d: %r, launch %d, not checked (%s)", request, command, launch, VARIABLE
            )
            messages.ChannelSender().send(command, launch, request)
        case ActionItem(action):
            logger.info("Input action %s (%s)", action.name, VARIABLE)
            fsemu.post(action)
        case SaveItem(path):
            if config is None:
                logger.warning("Save %s: no launch (%s)", path, VARIABLE)
                return
            save_configuration(config, path, "uae" if path.endswith(".uae") else "fs-uae")
            logger.info("Saved %s, launch %d (%s)", path, launch, VARIABLE)
        case ResetItem():
            testoptions.send(testoptions.Reset())
        case ResumeItem():
            logger.info("Resume (%s)", VARIABLE)
            fsemu_c.set_paused(False)
        case SleepItem(seconds):
            logger.info("Sleep %s s (%s)", seconds, VARIABLE)
            time.sleep(seconds)
        case PictureItem():
            shown = fsemu.get_picture_rectangle()
            emulation = fsemu_c.emulation_surface()
            transform = (
                f"drawn rectangle {_fsapp_surface.get_drawn_rectangle(emulation)}, "
                f"clip rectangle {_fsapp_surface.get_clip_rectangle(emulation)}"
            )
            if shown is None:
                logger.info("Picture: none, %s (%s)", transform, VARIABLE)
            else:
                surface, picture = shown
                logger.info(
                    "Picture: %s in the emulation surface at %s, %s (%s)",
                    picture,
                    surface,
                    transform,
                    VARIABLE,
                )
        case OnItem():
            logger.info("On %s %s: waiting (%s)", item.key, item.status, VARIABLE)
            store_log.wait(item)
        case ControlItem(target, action):
            logger.info("%s: %s (%s)", CONTROL_NAMES[target], item, VARIABLE)
            CONTROL_ACTIONS[target][action].run(item)


def handle_items(store_log: _StoreLog, items: list[Item]) -> None:
    store_log.follow_current()
    for item in items:
        handle(store_log, item)


def init(timer_service: TimerService) -> None:
    """Sets the timers for the items FSUAE_TEST_EDITS asks for (none without it), and follows the
    current launch's configuration from now on."""
    value = os.environ.get(VARIABLE, "")
    if not value:
        return
    store_log = _StoreLog()
    store_log.follow_current()
    app_launch.add_start_listener(store_log.follow_current)
    for at, items in parse(value).items():
        timer_service.call_after(at, functools.partial(handle_items, store_log, items))
