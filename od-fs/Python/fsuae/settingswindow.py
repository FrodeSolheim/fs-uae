"""The settings window: FS-UAE's global settings (those outside the configurations), with a sidebar
of categories as the configuration window's (configsidebar.py), each showing its page. A choice
shows its setting's value, follows it when it changes, and sets it when the user chooses (saved at
once, by the settings service). The Appearance page chooses light or dark, or the system's,
and the main window's size at start; the Performance page turns the performance overlay on; the
Controllers page chooses whether controllers work while FS-UAE's window does not have focus; the
WHDLoad page chooses the default WHDLoad version, whether PRELOAD is added and WHDLoad's splash
window options, and downloads the support files; the Folders page
shows the data directory and changes it for the next start (in Paths.ini), and shows the directories
FS-UAE uses and opens them in the platform's file manager; the Shaders page shows the Shaders
folder and opens it, and chooses the shader preset of configurations without their own (at once);
the Plugins page shows the plugins folder and opens it, and lists the installed plugins with their
versions; the Crash reports page, only in a build that reports crashes, chooses whether they are
sent and what they include; the Advanced page shows the settings no other page shows (nor another
window: the ROM manager's scanned folders), as keys and values to edit, as FS-UAE Launcher's
Advanced page did."""

import logging
import os
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

import _fsapp
import fsemu
from app.filedialog import FileDialog
from fsapp.api.surface.v1 import Keycode, KeyDown, Navigation, NavigationEvent
from fsgameutil.whdloadsupport import listed_versions
from fsgui.button import Button
from fsgui.checkbox import CheckBox
from fsgui.choice import Choice
from fsgui.iconbutton import IconButton
from fsgui.item import Item, same_items
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.scrollarea import ScrollArea
from fsgui.spacer import Spacer
from fsgui.textfield import TextField
from fsgui.widget import Widget
from uae.config.settings import (
    GENERAL_MIDI_DEVICE_SETTING,
    INITIAL_INPUT_GRAB_SETTING,
    INTEGER_SCALING_SETTING,
    MIDI_CM32L,
    MIDI_DEFAULT_DEVICE,
    MIDI_MT32,
    MIDI_NONE,
    MT32_DEVICE_SETTING,
    WHDLOAD_BUTTON_WAIT_SETTING,
    WHDLOAD_CONFIG_DELAY_SETTING,
    WHDLOAD_PRELOAD_SETTING,
    WHDLOAD_SPLASH_DELAY_SETTING,
    WHDLOAD_START_BUTTON_DELAY,
    WHDLOAD_VERSION_SETTING,
    initial_input_grab,
    integer_scaling,
    parse_whdload_delay,
    whdload_delay,
    whdload_delay_default,
    whdload_preload,
)

from fsuae.alertservice import Alert, Scope, Severity
from fsuae.backgroundcontrollers import CONTROLLERS_IN_BACKGROUND_SETTING
from fsuae.configrows import (
    LABEL_WIDTH,
    MidiDevices,
    WideLabel,
    midi_device_items,
    midi_output_name,
    whdload_version_item,
    with_missing_output,
)
from fsuae.configsidebar import Category, Sidebar
from fsuae.configwindow import midi_devices
from fsuae.crashreporter import is_reporting_build
from fsuae.crashreportsettings import (
    CRASH_REPORTS_DOCUMENTATION_URL,
    CRASH_REPORTS_SETTING,
    INCLUDE_LOG_NOTE,
    INCLUDE_LOG_SETTING,
    INCLUDE_LOG_TEXT,
    INCLUDE_MEMORY_DUMP_NOTE,
    INCLUDE_MEMORY_DUMP_SETTING,
    INCLUDE_MEMORY_DUMP_TEXT,
    CrashReports,
)
from fsuae.filemanager import open_directory
from fsuae.gui.description import DESCRIPTION_FONT, Description
from fsuae.gui.errorrequester import ErrorRequester
from fsuae.gui.groupheading import GroupHeading
from fsuae.gui.settingsbox import ROW_LABEL_FONT, SettingRow, SettingsBox
from fsuae.gui.slider import Slider, SliderValue
from fsuae.gui.switches import SMALL_BUTTON_STYLE, ToggleSwitch, TwoWaySwitch
from fsuae.gui.theme import (
    APPEARANCE_SETTING,
    APPEARANCE_VARIABLE,
    body_text,
    content_background,
    get_appearance_variable,
    secondary_text,
    success,
)
from fsuae.gui.themecards import ThemeCards
from fsuae.gui.workspacewindow import WorkspaceWindow
from fsuae.installedplugins import InstalledPlugin, installed_plugins
from fsuae.pathsini import (
    PathsIniError,
    next_base_dir,
    paths_ini_file,
    read_base_dir,
    remove_base_dir,
    set_base_dir,
)
from fsuae.performanceoverlay import (
    OFF,
    PERFORMANCE_OVERLAY_SETTING,
    SIMPLE,
    get_performance_overlay,
)
from fsuae.roms.romfolders import SETTING as ROM_FOLDERS_SETTING
from fsuae.screenshots import SCREENSHOTS_OUTPUT_DIR
from fsuae.services.pathservice import PathService, user_shaders_dir
from fsuae.services.settingsservice import SettingsService
from fsuae.shader import PRESET_SUFFIX, SHADER_SETTING, find_presets, preset_value
from fsuae.summarypage import SvgIcon
from fsuae.whdload.downloads import VersionsDownload, VersionsProgress, versions_not_kept
from fsuae.whdload.runpreparation import DEFAULT_WHDLOAD_VERSION
from fsuae.windowdecorations import (
    NATIVE,
    TITLEBAR_LOGO_SETTING,
    TITLEBAR_VERSION_SETTING,
    WINDOW_DECORATIONS_SETTING,
    parse_window_decorations,
    title_bar_shows_logo,
    title_bar_shows_version,
)
from fsuae.windowsize import (
    DEFAULT_WINDOW_HEIGHT,
    DEFAULT_WINDOW_WIDTH,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    WINDOW_HEIGHT_SETTING,
    WINDOW_WIDTH_SETTING,
    parse_window_length,
)

logger = logging.getLogger(__name__)

WINDOW_SIZE = (820, 600)
# Around the page beside the sidebar (top, right, bottom, left), as in the configuration window.
CONTENT_PADDING = (20, 24, 24, 24)
# The MIDI page's labels, wider than the configuration window's.
MIDI_LABEL_WIDTH = 140
# A choice's minimum width, from which it expands to the page's width: not its longest item's (a
# long device name), which would make the page wider than the window. Longer texts are elided.
CHOICE_MIN_WIDTH = 160
CHECK_ICON = "Widgets/check.svg"
# The Appearance page: the Theme box's padding (top, right, bottom, left) and the space from its
# cards to their description; the space between the title bar's toggle switches; the width of the
# fields of the size at start; the reset's icon.
THEME_BOX_PADDING = (14, 16, 14, 16)
THEME_DESCRIPTION_GAP = 10
TOGGLE_GAP = 22
WINDOW_LENGTH_FIELD_WIDTH = 68
RESET_ICON = "Widgets/reset.svg"
# The space between a row's controls.
CONTROL_GAP = 10
# The WHDLoad page: the version choice's width; the delays' sliders (1/50 s: up to 10 s, in half
# seconds, 2 s a page); the space between the download status's check mark and its text, and the
# space beside Download's text.
VERSION_CHOICE_WIDTH = 110
DELAY_MAXIMUM = 500
DELAY_STEP = 25
DELAY_PAGE = 100
STATUS_ICON_GAP = 6
DOWNLOAD_BUTTON_PADDING = 14
# The Shaders page's choice of a preset; longer paths are elided.
PRESET_CHOICE_WIDTH = 220
# The Controllers page's label: Use without window focus.
CONTROLLERS_LABEL_WIDTH = 180


class SettingChoice(Widget):
    """A label and a choice of a global setting's values: the default's item has the data "", and
    a value that is none of the items is shown as with_missing gives it (as a MIDI output not
    found, by default)."""

    def __init__(
        self,
        settings: SettingsService,
        key: str,
        label: str,
        items: list[Item],
        *,
        label_width: float = LABEL_WIDTH,
        with_missing: Callable[[list[Item], str], list[Item]] = with_missing_output,
    ) -> None:
        super().__init__()
        self.settings = settings
        self.key = key
        self._items = items
        self._with_missing = with_missing
        with HorizontalLayout(gap=8):
            WideLabel(label, label_width)
            self.choice = Choice([], controlled=True).set_min_width(CHOICE_MIN_WIDTH).expand()
        self.on(self.choice.selected, self._selected)
        self.on(settings.changed, self._changed)
        self.mark_stale()

    def set_items(self, items: list[Item]) -> None:
        """Replaces the items to choose from (the host's MIDI devices, refreshed)."""
        self._items = items
        self.mark_stale()

    def _changed(self, key: str) -> None:
        if key == self.key:
            self.mark_stale()

    def _selected(self, index: int) -> None:
        value = self.choice.item_data(index)
        if value is not None:
            self.settings.set(self.key, value)

    def on_refresh(self) -> None:
        value = self.settings.get(self.key)
        items = self._with_missing(self._items, value)
        if not same_items(items, self.choice.items):
            self.choice.set_items(items)
        index = self.choice.find_index_by_data(value)
        assert index is not None, value
        self.choice.set_index(index)


class SettingCheckBox(CheckBox):
    """A check box of a global setting that is "1" when ticked and not set otherwise, or with
    `on_by_default`, not set when ticked and "0" otherwise."""

    def __init__(
        self, settings: SettingsService, key: str, text: str, *, on_by_default: bool = False
    ) -> None:
        super().__init__(text, controlled=True)
        self.settings = settings
        self.key = key
        self.on_by_default = on_by_default
        self.on(self.toggled, self._toggled)
        self.on(settings.changed, self._changed)
        self.mark_stale()

    def _toggled(self) -> None:
        if self.on_by_default:
            self.settings.set(self.key, "0" if self.checked else "")
        else:
            self.settings.set(self.key, "" if self.checked else "1")

    def _changed(self, key: str) -> None:
        if key == self.key:
            self.mark_stale()

    def on_refresh(self) -> None:
        value = self.settings.get(self.key)
        self.set_checked(value != "0" if self.on_by_default else value == "1")


# The space between a page's rows (also from a heading to what is under it); between a setting and
# its note under it; between one setting (with its note) and the next, and after a page's intro;
# and from a section to the next section's heading.
PAGE_GAP = 8
NOTE_GAP = 4
GROUP_GAP = 24
SECTION_GAP = 20


@contextmanager
def setting_group() -> Iterator[None]:
    """A setting and its note under it (in the secondary text colour), NOTE_GAP apart, as one row
    of the page."""
    with Widget().fill(), VerticalLayout(gap=NOTE_GAP):
        yield


def group_space() -> None:
    """Makes the space to the next setting GROUP_GAP (with the page's gap on either side)."""
    Spacer(height=GROUP_GAP - 2 * PAGE_GAP)


def section_space() -> None:
    """Makes the space to the next section's heading SECTION_GAP."""
    Spacer(height=SECTION_GAP - 2 * PAGE_GAP)


def section_heading(text: str) -> GroupHeading:
    """A page's title or a section's heading (fsuae/gui/groupheading.py)."""
    return GroupHeading(text)


class Page(Widget):
    """A category's page of settings (its id and title are the category's), showing the keys."""

    id = ""
    title = ""
    # Whether the page starts with its title as a heading (a page in groups has their headings).
    shows_title = True
    keys: tuple[str, ...] = ()

    def __init__(self, window: "SettingsWindow") -> None:
        super().__init__()
        self.window = window
        self.settings = window.settings
        VerticalLayout(gap=PAGE_GAP)
        if self.shows_title:
            section_heading(self.title)
        self.create_rows()

    def create_rows(self) -> None:
        pass

    def on_show(self) -> None:
        """Called each time the page is shown."""


class WindowLengthField(TextField):
    """The startup window's width or height: empty, with the default as the placeholder, while its
    setting is not set. An empty edit removes the setting, a size is kept (the default too, chosen
    as the user's own size, which stays when the default changes; the reset button empties both
    fields), and an edit that is not a size is put back as it was."""

    def __init__(self, settings: SettingsService, key: str, minimum: int, default: int) -> None:
        super().__init__(
            settings.get(key), editable=True, controlled=True, placeholder=str(default)
        )
        self.settings = settings
        self.key = key
        self.minimum = minimum
        self.default = default
        self.set_min_width(WINDOW_LENGTH_FIELD_WIDTH)
        self.on(self.edited, self._edited)
        self.on(settings.changed, self._setting_changed)

    def _edited(self, text: str) -> None:
        length = parse_window_length(text, self.minimum)
        if length is not None:
            self.settings.set(self.key, str(length))
        elif not text.strip():
            self.settings.set(self.key, "")
        self.set_text(self.settings.get(self.key))

    def _setting_changed(self, key: str) -> None:
        if key == self.key:
            self.set_text(self.settings.get(key))


class AppearancePage(Page):
    """Three groups, each a heading and a box. Theme: the appearance as cards (Match system, Light,
    Dark), applied at once in every window. Main window: its title bar style (FS-UAE's
    own or the desktop's, from the next start), what FS-UAE's own title bar shows (the logo and
    the version, at once; dimmed with the desktop's), and its client size at the next start.
    Picture: integer scaling for the area fit (integer_scaling, on unless 0, which a
    configuration's fs.integer_scaling overrides), from the next start."""

    id = "appearance"
    title = "Appearance"
    shows_title = False
    keys = (
        APPEARANCE_SETTING,
        WINDOW_DECORATIONS_SETTING,
        TITLEBAR_LOGO_SETTING,
        TITLEBAR_VERSION_SETTING,
        WINDOW_WIDTH_SETTING,
        WINDOW_HEIGHT_SETTING,
        INTEGER_SCALING_SETTING,
    )

    def create_rows(self) -> None:
        settings = self.settings
        section_heading("Theme").fill()
        with SettingsBox(padding=THEME_BOX_PADDING, gap=THEME_DESCRIPTION_GAP).fill():
            self.theme_cards = ThemeCards(settings.get(APPEARANCE_SETTING))
            Description("Match system follows your system's light or dark setting.").fill()
            # The environment variable chooses instead of the setting, which then shows no change.
            self.variable_note = Description(
                f"{APPEARANCE_VARIABLE}={os.environ.get(APPEARANCE_VARIABLE, '')} in the "
                "environment chooses the appearance instead, while FS-UAE runs."
            ).fill()
        self.variable_note.set_hidden(not get_appearance_variable())
        self.on(self.theme_cards.chosen, lambda value: settings.set(APPEARANCE_SETTING, value))

        section_space()
        section_heading("Main window").fill()
        with SettingsBox().fill():
            self.title_bar_style = SettingRow(
                "Title bar style", "FS-UAE's own, or your desktop's native one.", tag="Next start"
            ).fill()
            with self.title_bar_style.controls:
                self.decorations = TwoWaySwitch(["FS-UAE", "Native"])
            self.title_bar_parts = SettingRow("Show in the title bar").fill()
            with self.title_bar_parts.controls, HorizontalLayout(gap=TOGGLE_GAP):
                self.titlebar_logo = ToggleSwitch("Logo")
                self.titlebar_version = ToggleSwitch("Version")
            self.size_at_start = SettingRow(
                "Window size at start", "Interior size, scaled with the display."
            ).fill()
            with self.size_at_start.controls:
                self.window_width = WindowLengthField(
                    settings, WINDOW_WIDTH_SETTING, MIN_WINDOW_WIDTH, DEFAULT_WINDOW_WIDTH
                )
                Label("×", text_color=secondary_text)
                self.window_height = WindowLengthField(
                    settings, WINDOW_HEIGHT_SETTING, MIN_WINDOW_HEIGHT, DEFAULT_WINDOW_HEIGHT
                )
                self.reset_size = IconButton(
                    RESET_ICON,
                    tooltip=f"Reset to {DEFAULT_WINDOW_WIDTH} × {DEFAULT_WINDOW_HEIGHT}",
                    on_activate=self._reset_size,
                    style=SMALL_BUTTON_STYLE,
                )

        section_space()
        section_heading("Picture").fill()
        with SettingsBox().fill():
            self.integer_scaling_row = SettingRow(
                "Integer scaling",
                "Whole steps for every Amiga pixel when a plugin or a configuration says what part "
                "of the picture to show. Off fills more of the window.",
                tag="Next start",
            ).fill()
            with self.integer_scaling_row.controls:
                self.integer_scaling = ToggleSwitch("", name="Integer scaling")

        self.on(self.decorations.selected, self._decorations_selected)
        self.on(
            self.integer_scaling.toggled,
            lambda on: settings.set(INTEGER_SCALING_SETTING, "" if on else "0"),
        )
        self.on(
            self.titlebar_logo.toggled,
            lambda on: settings.set(TITLEBAR_LOGO_SETTING, "" if on else "0"),
        )
        self.on(
            self.titlebar_version.toggled,
            lambda on: settings.set(TITLEBAR_VERSION_SETTING, "" if on else "0"),
        )
        self.on(settings.changed, self._setting_changed)
        self._follow_settings()

    def _decorations_selected(self, index: int) -> None:
        self.settings.set(WINDOW_DECORATIONS_SETTING, NATIVE if index == 1 else "")

    def _reset_size(self) -> None:
        self.settings.set(WINDOW_WIDTH_SETTING, "")
        self.settings.set(WINDOW_HEIGHT_SETTING, "")

    def _setting_changed(self, key: str) -> None:
        if key in self.keys:
            self._follow_settings()

    def _follow_settings(self) -> None:
        """Shows what the settings are: the chosen theme, the title bar style, and the title bar's
        parts (dimmed, with their values kept, while the desktop's title bar is chosen)."""
        settings = self.settings
        self.theme_cards.set_value(settings.get(APPEARANCE_SETTING))
        native = parse_window_decorations(settings.get(WINDOW_DECORATIONS_SETTING)) == NATIVE
        self.decorations.set_index(1 if native else 0)
        self.titlebar_logo.set_checked(title_bar_shows_logo(settings))
        self.titlebar_version.set_checked(title_bar_shows_version(settings))
        self.title_bar_parts.set_dimmed(native)
        self.titlebar_logo.set_enabled(not native)
        self.titlebar_version.set_enabled(not native)
        self.title_bar_parts.set_description(
            "Only with the FS-UAE title bar."
            if native
            else "The version shows when there is room for it."
        )
        self.reset_size.set_enabled(
            bool(settings.get(WINDOW_WIDTH_SETTING) or settings.get(WINDOW_HEIGHT_SETTING))
        )
        self.integer_scaling.set_checked(integer_scaling(settings.get))


class PerformanceOverlayCheckBox(SettingCheckBox):
    """Ticked while the setting has a view of the performance overlay on; ticking it turns on the
    simple view."""

    def _toggled(self) -> None:
        self.settings.set(self.key, "" if self.checked else SIMPLE)

    def on_refresh(self) -> None:
        self.set_checked(get_performance_overlay(self.settings) != OFF)


class PerformancePage(Page):
    """Whether the performance overlay is shown. A change applies at once, and the Alt+O shortcut
    changes the setting too."""

    id = "performance"
    title = "Performance"
    keys = (PERFORMANCE_OVERLAY_SETTING,)

    def create_rows(self) -> None:
        shortcut = "Cmd+O" if sys.platform == "darwin" else "Alt+O"
        with setting_group():
            self.overlay = PerformanceOverlayCheckBox(
                self.settings, PERFORMANCE_OVERLAY_SETTING, "Show performance overlay"
            ).fill()
            Description(
                "Shows how each frame was timed, over the emulation, to find the cause of a "
                f"stutter or a delay. {shortcut} goes from the simple view to the detailed one "
                "and to off, and the choice is remembered."
            ).fill()


def with_unknown_controllers_value(items: list[Item], value: str) -> list[Item]:
    """The items, with the value as unknown when it is none of them (which counts as Default)."""
    if value in [item.data for item in items]:
        return items
    return [*items, Item(f"{value} (unknown, as Default)", data=value)]


class ControllersPage(Page):
    """Whether gamepads and joysticks work while FS-UAE's window does not have focus: the default,
    shown with what it is now, or always or never. A change applies at once."""

    id = "controllers"
    title = "Controllers"
    keys = (CONTROLLERS_IN_BACKGROUND_SETTING,)

    def create_rows(self) -> None:
        default = "Yes" if self.window.default_controllers_in_background else "No"
        with setting_group():
            self.in_background = SettingChoice(
                self.settings,
                CONTROLLERS_IN_BACKGROUND_SETTING,
                "Use without window focus:",
                [
                    Item(f"Default ({default})", data=""),
                    Item("Yes", data="1"),
                    Item("No", data="0"),
                ],
                label_width=CONTROLLERS_LABEL_WIDTH,
                with_missing=with_unknown_controllers_value,
            ).fill()
            self.in_background_note = Description(
                "Whether gamepads and joysticks keep working in FS-UAE while you use another "
                "window, or only work while the FS-UAE window has focus."
            ).fill()


class MousePage(Page):
    """Whether an emulation session grabs the mouse (the input grab) when it starts: the
    initial_input_grab setting, on unless 0, which a configuration's fs.initial_input_grab
    overrides. A change applies from the next start."""

    id = "mouse"
    title = "Mouse"
    shows_title = False
    keys = (INITIAL_INPUT_GRAB_SETTING,)

    def create_rows(self) -> None:
        settings = self.settings
        section_heading("Mouse").fill()
        with SettingsBox().fill():
            self.initial_grab_row = SettingRow(
                "Grab the mouse at start",
                "The emulation gets the mouse when it starts, unless a configuration sets "
                "fs.initial_input_grab.",
            ).fill()
            with self.initial_grab_row.controls:
                self.initial_grab = ToggleSwitch("", name="Grab the mouse at start")
        self.on(
            self.initial_grab.toggled,
            lambda on: settings.set(INITIAL_INPUT_GRAB_SETTING, "" if on else "0"),
        )
        self.on(settings.changed, self._setting_changed)
        self._follow_settings()

    def _setting_changed(self, key: str) -> None:
        if key in self.keys:
            self._follow_settings()

    def _follow_settings(self) -> None:
        self.initial_grab.set_checked(initial_input_grab(self.settings.get))


def mt32_items(devices: MidiDevices) -> list[Item]:
    return [
        Item(midi_output_name(MIDI_MT32), data=""),
        Item(midi_output_name(MIDI_CM32L), data=MIDI_CM32L),
        *midi_device_items(devices),
        Item("None", data=MIDI_NONE),
    ]


def general_midi_items(devices: MidiDevices) -> list[Item]:
    return [
        Item(midi_output_name(MIDI_DEFAULT_DEVICE), data=""),
        *midi_device_items(devices),
        Item("None", data=MIDI_NONE),
    ]


class MidiPage(Page):
    """The outputs a configuration's Auto MIDI outputs stand for: the MT-32's (the built-in MT-32
    emulation by default) and General MIDI's (the host's default MIDI device by default). Refresh
    devices lists the host's MIDI devices again (not shown without PortMidi)."""

    id = "midi"
    title = "MIDI"
    keys = (MT32_DEVICE_SETTING, GENERAL_MIDI_DEVICE_SETTING)

    def create_rows(self) -> None:
        devices = self.window.midi_devices
        Label(
            "The MIDI outputs used when a configuration's MIDI output is Auto MT-32 or "
            "Auto General MIDI. A configuration that names an output uses that one.",
            wrap=True,
        ).fill()
        group_space()

        self.mt32 = SettingChoice(
            self.settings,
            MT32_DEVICE_SETTING,
            "MT-32 device:",
            mt32_items(devices),
            label_width=MIDI_LABEL_WIDTH,
        ).fill()
        self.general_midi = SettingChoice(
            self.settings,
            GENERAL_MIDI_DEVICE_SETTING,
            "General MIDI device:",
            general_midi_items(devices),
            label_width=MIDI_LABEL_WIDTH,
        ).fill()
        # Under the choices, lined up with them.
        self.refresh_row = Widget().fill()
        with self.refresh_row, HorizontalLayout(gap=8):
            WideLabel("", MIDI_LABEL_WIDTH)
            self.refresh_button = Button("Refresh devices").on_activate(self.refresh_devices)
        self.refresh_row.set_hidden(not devices.available)

    def refresh_devices(self) -> None:
        """Lists the host's MIDI devices again, for a device connected or removed since the window
        opened. A choice keeps its setting; a device that is gone shows as not found."""
        devices = self.window.refresh_midi_devices()
        self.mt32.set_items(mt32_items(devices))
        self.general_midi.set_items(general_midi_items(devices))


def whdload_delay_text(delay: int, *, zero: str = "") -> str:
    """A WHDLoad delay (1/50 s) as a slider's value shows it: seconds with one decimal ("4.0 s"),
    zero for 0 when given ("Off"), and "Start" for a Start button (-1)."""
    if delay == WHDLOAD_START_BUTTON_DELAY:
        return "Start"
    if delay == 0 and zero:
        return zero
    return f"{delay / 50:.1f} s"


def whdload_version_items(listed: Sequence[str], value: str) -> list[Item]:
    """The versions to choose from: the listed ones, newest first, with FS-UAE's default among
    them, and the setting's value when it is none of them (as it is set)."""
    versions = list(listed)
    if DEFAULT_WHDLOAD_VERSION not in versions:
        versions.insert(0, DEFAULT_WHDLOAD_VERSION)
    if value and value not in versions:
        versions.append(value)
    return [whdload_version_item(v) for v in versions]


class DelayRow(SettingRow):
    """A WHDLoad delay setting (1/50 s): a slider from 0 to 10 seconds in half seconds, its value,
    and a reset to the default. The slider saves at once, while dragging too; at the default the
    setting is removed. A value the slider cannot show (a Start button, set by hand or by an older
    FS-UAE) shows as it is, and is kept until the slider moves."""

    def __init__(
        self, settings: SettingsService, key: str, label: str, description: str, zero: str = ""
    ) -> None:
        super().__init__(label, description)
        self.settings = settings
        self.key = key
        self.zero = zero
        self.default = whdload_delay_default(key)
        with self.controls, HorizontalLayout(gap=CONTROL_GAP):
            self.slider = Slider(0, DELAY_MAXIMUM, DELAY_STEP, DELAY_PAGE, name=label)
            self.value = SliderValue()
            self.reset = IconButton(
                RESET_ICON,
                tooltip=f"Reset to {whdload_delay_text(self.default)}",
                on_activate=lambda: self.settings.set(self.key, ""),
                style=SMALL_BUTTON_STYLE,
            )
        self.on(self.slider.changed, self._slid)

    def _slid(self, delay: int) -> None:
        self.settings.set(self.key, "" if delay == self.default else str(delay))

    def show(self, delay: int, *, enabled: bool = True) -> None:
        """Shows the delay; disabled, dimmed and with no reset (its value kept)."""
        self.slider.set_value(delay)
        self.value.set_text(whdload_delay_text(delay, zero=self.zero))
        self.slider.set_enabled(enabled)
        self.value.set_dimmed(not enabled)
        self.set_dimmed(not enabled)
        self.reset.set_enabled(enabled and delay != self.default)


class WHDLoadPage(Page):
    """Three groups, each a heading and a box, in the Appearance page's style.

    WHDLoad: the version games run with when their configuration chooses none (of the listed
    versions and those found in the resource roots, newest first; FS-UAE's default until one is
    chosen, which the reset button goes back to), whether PRELOAD is added to every game's WHDLoad
    arguments that do not have it, and ButtonWait.

    Splash window: the options S/WHDLoad.prefs sets for the splash window, always written
    (whdload_prefs_settings): Wait for Start button sets SplashDelay to -1 (the Display time row
    dimmed, its slider's value kept while the window is open, and back when it is turned off; the
    Time to change options row dimmed too, its value kept and still written), the splash window's
    time (SplashDelay, Off at 0) and the time to choose options in it (ConfigDelay).

    Support files: Download (disabled, with Downloaded, while the user resources folder has
    everything it would get) gets the chosen version's support archives (its release archive and
    those every game needs) into the user resources folder, or with Include all WHDLoad versions
    on (not saved) those of every listed version, newest first: copied from another resource root
    (bundled with FS-UAE), downloaded otherwise. The status says Downloading… meanwhile; a version
    that fails is skipped, and listed under the box when the rest are done. Closing the window
    cancels it."""

    id = "whdload"
    title = "WHDLoad"
    shows_title = False
    keys = (
        WHDLOAD_VERSION_SETTING,
        WHDLOAD_PRELOAD_SETTING,
        WHDLOAD_SPLASH_DELAY_SETTING,
        WHDLOAD_CONFIG_DELAY_SETTING,
        WHDLOAD_BUTTON_WAIT_SETTING,
    )

    def create_rows(self) -> None:
        settings = self.settings
        self.roots = list(self.window.resource_roots())
        self.user_resources = Path(self.window.directories.get("user_resources_dir", ""))
        self._download: VersionsDownload | None = None
        # The splash delay to go back to when Wait for Start button is turned off ("": the
        # default), while the window is open.
        self._splash_delay_kept = ""
        # The listed versions, newest first: listed again when a download has finished.
        self._versions = self._listed()

        section_heading("WHDLoad").fill()
        with SettingsBox().fill():
            self.version_row = SettingRow(
                "Version", "Used when a game's configuration picks none."
            ).fill()
            with self.version_row.controls, HorizontalLayout(gap=CONTROL_GAP):
                self.version = Choice([], controlled=True).set_min_width(VERSION_CHOICE_WIDTH)
                self.reset_version = IconButton(
                    RESET_ICON,
                    tooltip=f"Reset to FS-UAE's default ({DEFAULT_WHDLOAD_VERSION})",
                    on_activate=lambda: settings.set(WHDLOAD_VERSION_SETTING, ""),
                    style=SMALL_BUTTON_STYLE,
                )
            self.preload_row = SettingRow(
                "Always preload", "Load each game into memory before it starts."
            ).fill()
            with self.preload_row.controls:
                self.preload = ToggleSwitch("", name="Always preload")
            self.button_wait_row = SettingRow(
                "Wait on loading pictures and music",
                "Wait for a button press, when the install supports it.",
            ).fill()
            with self.button_wait_row.controls:
                self.button_wait = ToggleSwitch("", name="Wait on loading pictures and music")

        section_space()
        section_heading("Splash window").fill()
        with SettingsBox().fill():
            self.start_button_row = SettingRow(
                "Wait for Start button", "Keep the info screen open until Start is pressed."
            ).fill()
            with self.start_button_row.controls:
                self.start_button = ToggleSwitch("", name="Wait for Start button")
            self.splash_delay = DelayRow(
                settings,
                WHDLOAD_SPLASH_DELAY_SETTING,
                "Display time",
                "How long the game's info screen shows.",
                zero="Off",
            ).fill()
            self.config_delay = DelayRow(
                settings,
                WHDLOAD_CONFIG_DELAY_SETTING,
                "Time to change options",
                "For games with options, such as trainers.",
            ).fill()

        section_space()
        section_heading("Support files").fill()
        with SettingsBox().fill():
            self.download_row = SettingRow(
                "Download now",
                "WHDLoad, SKick, XPK and OSEmu for the chosen version, so games start without "
                "waiting.",
            ).fill()
            with self.download_row.controls, HorizontalLayout(gap=CONTROL_GAP):
                self.status = Widget()
                with self.status, HorizontalLayout(gap=STATUS_ICON_GAP):
                    self.status_icon = SvgIcon(CHECK_ICON, (16, 16), success)
                    self.status_label = Label("", font=DESCRIPTION_FONT)
                self.download_button = Button(
                    "Download",
                    style=SMALL_BUTTON_STYLE,
                    font=ROW_LABEL_FONT,
                    padding=DOWNLOAD_BUTTON_PADDING,
                ).on_activate(self._download_pressed)
            self.download_all_row = SettingRow(
                "Include all WHDLoad versions", "Download every version, not just the chosen one."
            ).fill()
            with self.download_all_row.controls:
                self.download_all = ToggleSwitch("", name="Include all WHDLoad versions")
        self.message = Description("").fill()
        self.message.set_hidden(True)

        self.on(self.version.selected, self._version_selected)
        self.on(
            self.preload.toggled,
            lambda on: settings.set(WHDLOAD_PRELOAD_SETTING, "" if on else "0"),
        )
        self.on(
            self.button_wait.toggled,
            lambda on: settings.set(WHDLOAD_BUTTON_WAIT_SETTING, "1" if on else ""),
        )
        self.on(self.start_button.toggled, self._start_button_toggled)
        self.on(self.download_all.toggled, lambda _on: self._show_download())
        self.on(settings.changed, self._setting_changed)
        self.window.on_destroy(self._cancel)
        self._follow_settings()

    def _listed(self) -> list[str]:
        """The listed versions, newest first."""
        return list(reversed(listed_versions(self.roots)))

    def _not_kept(self, versions: list[str]) -> list[str]:
        return versions_not_kept(versions, user_resources=self.user_resources, roots=self.roots)

    def _chosen(self) -> str:
        return self.settings.get(WHDLOAD_VERSION_SETTING) or DEFAULT_WHDLOAD_VERSION

    def _version_selected(self, index: int) -> None:
        version = self.version.item_data(index)
        if isinstance(version, str):
            # FS-UAE's default is not written, so that a game follows it when it changes.
            default = version == DEFAULT_WHDLOAD_VERSION
            self.settings.set(WHDLOAD_VERSION_SETTING, "" if default else version)

    def _start_button_toggled(self, on: bool) -> None:
        if on:
            value = self.settings.get(WHDLOAD_SPLASH_DELAY_SETTING)
            self._splash_delay_kept = "" if value == str(WHDLOAD_START_BUTTON_DELAY) else value
            self.settings.set(WHDLOAD_SPLASH_DELAY_SETTING, str(WHDLOAD_START_BUTTON_DELAY))
        else:
            self.settings.set(WHDLOAD_SPLASH_DELAY_SETTING, self._splash_delay_kept)

    def _setting_changed(self, key: str) -> None:
        if key in self.keys:
            self._follow_settings()

    def _follow_settings(self) -> None:
        """Shows what the settings are."""
        settings = self.settings
        value = settings.get(WHDLOAD_VERSION_SETTING)
        items = whdload_version_items(self._versions, value)
        if not same_items(items, self.version.items):
            self.version.set_items(items)
        index = self.version.find_index_by_data(value or DEFAULT_WHDLOAD_VERSION)
        assert index is not None, value
        self.version.set_index(index)
        self.reset_version.set_enabled(self._chosen() != DEFAULT_WHDLOAD_VERSION)

        self.preload.set_checked(whdload_preload(settings))
        self.button_wait.set_checked(settings.get(WHDLOAD_BUTTON_WAIT_SETTING) == "1")

        splash = whdload_delay(settings, WHDLOAD_SPLASH_DELAY_SETTING, warn=False)
        start_button = splash == WHDLOAD_START_BUTTON_DELAY
        self.start_button.set_checked(start_button)
        if start_button:
            splash = parse_whdload_delay(
                WHDLOAD_SPLASH_DELAY_SETTING, self._splash_delay_kept, warn=False
            )
        self.splash_delay.show(splash, enabled=not start_button)
        # The Start button keeps the window open until it is pressed: no time to change options.
        self.config_delay.show(
            whdload_delay(settings, WHDLOAD_CONFIG_DELAY_SETTING, warn=False),
            enabled=not start_button,
        )
        self._show_download()

    def _show_download(self) -> None:
        """The status and Download: Downloading… while it downloads, Downloaded (Download
        disabled) while there is nothing to get, Not downloaded otherwise."""
        downloading = self._download is not None
        needed = not downloading and bool(self._to_download())
        downloaded = not downloading and not needed
        if downloading:
            text = "Downloading…"
        else:
            text = "Downloaded" if downloaded else "Not downloaded"
        self.status_label.set_text(text)
        self.status_label.set_text_color(body_text if downloaded else secondary_text)
        self.status_icon.set_hidden(not downloaded)
        self.download_button.set_enabled(needed)

    def _to_download(self) -> list[str]:
        if self.download_all.checked:
            return self._not_kept(self._versions)
        return self._not_kept([self._chosen()])

    def _download_pressed(self) -> None:
        self._start(self._to_download())

    def _start(self, versions: list[str]) -> None:
        if not versions or self._download is not None:
            return
        self.message.set_hidden(True)
        self._download = VersionsDownload(
            versions,
            roots=self.roots,
            download_root=self.user_resources,
            on_progress=self._progressed,
            on_finished=self._finished,
        )
        self._show_download()
        self._download.start()

    def _progressed(self, progress: VersionsProgress) -> None:
        if self.is_destroyed():
            return
        verb = "Copying" if progress.copying else "Downloading"
        logger.debug("%s %s (%d of %d)", verb, progress.archive, progress.index + 1, progress.count)

    def _finished(self, failed: list[tuple[str, str]], cancelled: bool) -> None:
        if self.is_destroyed():
            return
        self._download = None
        # Versions found in the user resources folder now are listed too.
        self._versions = self._listed()
        self._follow_settings()
        if failed:
            versions = [version for version, _ in failed]
            names = f"WHDLoad {versions[0]}"
            if len(versions) > 3:
                names = f"{len(versions)} WHDLoad versions"
            elif len(versions) > 1:
                names = "WHDLoad " + ", ".join(versions[:-1]) + " and " + versions[-1]
            text = f"{names} could not be downloaded. {failed[0][1]}."
            if len(failed) > 1:
                text = (
                    f"{names} could not be downloaded. {failed[0][0]}: {failed[0][1]}. "
                    "The log file has the others."
                )
            self.message.set_text(text)
        self.message.set_hidden(not failed)

    def _cancel(self) -> None:
        if self._download is not None:
            self._download.cancel()


# The directories the Folders page lists under the data directory, by their get_directories() keys
# (kickstarts_dir is Kickstarts from the ROM search list), with their labels (the UI says folder,
# the keys say dir). The Screenshots row shows where screenshots go, which screenshots_output_dir
# can move out of the data directory. The Shaders row is the user's Shaders folder,
# Resources/Shaders (user_shaders_dir), not the shaders_dir known directory, which FS-UAE 5 does
# not use.
DIRECTORIES = (
    ("roms_dir", "ROMs"),
    ("kickstarts_dir", "Kickstarts"),
    ("configurations_dir", "Configurations"),
    ("plugins_dir", "Plugins"),
    ("saves_dir", "Saves"),
    ("cache_dir", "Cache"),
    ("logs_dir", "Logs"),
    ("screenshots_dir", "Screenshots"),
    ("user_resources_dir", "Resources"),
    ("user_shaders_dir", "Shaders"),
    ("settings_file", "Settings file"),
)
DIRECTORY_LABEL_WIDTH = 120
# What the Folders page says chose the data directory, by get_directories()'s base_dir_source,
# when it was chosen for the run and cannot be changed on the page.
CHOSEN_FOR_THE_RUN = {
    "option": "--base-dir chooses the data folder for this run, so it cannot be changed here.",
    "environment": (
        "FS_UAE_BASE_DIR in the environment chooses the data folder for this run, so it "
        "cannot be changed here."
    ),
}

# What the Folders page says in portable mode, where the portable folder takes the default data
# folder's place: its Paths.ini is the one Change… and Use default change.
PORTABLE = "FS-UAE runs in portable mode, so the portable folder is its default data folder."


class DirectoryRow(Widget):
    """A directory's label, its path, and a button that opens it in the platform's file manager
    (made first when it does not exist yet), or for a file, the folder it is in. Hidden while there
    is no path."""

    def __init__(self, label: str, path: str, *, is_file: bool = False) -> None:
        super().__init__()
        self.label = label
        self.path = ""
        self.is_file = is_file
        with HorizontalLayout(gap=8):
            WideLabel(label, DIRECTORY_LABEL_WIDTH)
            self.path_label = Label("", wrap=True).set_min_width(CHOICE_MIN_WIDTH).expand()
            self.open_button = Button("Open").on_activate(self._open)
        self.set_path(path)

    def set_path(self, path: str) -> None:
        if path != self.path:
            self.path = path
            self.path_label.set_text(path)
        self.set_hidden(not path)

    def _open(self) -> None:
        open_directory(os.path.dirname(self.path) if self.is_file else self.path)


class FolderBox(SettingsBox):
    """A box with one of FS-UAE's folders: its name, its path under it (on one line, its start
    elided), and a button that opens it in the platform's file manager
    (made first when it does not exist yet; disabled while there is no path)."""

    def __init__(self, label: str, path: str) -> None:
        super().__init__()
        self.path = path
        self.row = SettingRow(label, path or "Not known", path=bool(path)).fill()
        with self.row.controls:
            self.open_button = Button("Open").on_activate(lambda: open_directory(self.path))
        self.open_button.set_enabled(bool(path))


def shader_items(presets: Sequence[str]) -> list[Item]:
    """None (the data "": no shader), then the presets found, by their paths in the Shaders
    folders."""
    return [Item("None", data=""), *(Item(preset, data=preset) for preset in presets)]


def with_missing_preset(items: list[Item], value: str) -> list[Item]:
    """The items, with the value after None when it is none of them: an absolute path as it is (a
    preset chosen outside the Shaders folders), else as not found."""
    if value in [item.data for item in items]:
        return items
    text = value if os.path.isabs(value) and os.path.isfile(value) else f"{value} (not found)"
    return [items[0], Item(text, data=value), *items[1:]]


class ShadersPage(Page):
    """The user's Shaders folder (Resources/Shaders), with a button that opens it, and the shader
    setting: the preset of the configurations that do not set fs.shader, chosen from the presets
    found in the Shaders folders (the user's, then the bundled one; listed again each time the page
    is shown), or with Choose… from anywhere. A change applies at once, also to the running
    session (fsuae.shader.SessionShader)."""

    id = "shaders"
    title = "Shaders"
    keys = (SHADER_SETTING,)

    def create_rows(self) -> None:
        self.shader_dirs = list(self.window.shader_dirs)
        self.folder = FolderBox("Shaders folder", user_shaders_dir(self.window.directories)).fill()
        Description(
            "Put RetroArch shader presets (.glslp) here, such as libretro's GLSL collection, in "
            "folders of their own as they come."
        ).fill()
        section_space()
        section_heading("Shader").fill()
        with SettingsBox().fill():
            self.preset_row = SettingRow(
                "Shader preset",
                "Unless a configuration sets fs.shader. Applies at once.",
            ).fill()
            with self.preset_row.controls:
                self.preset = Choice([], controlled=True).set_min_width(PRESET_CHOICE_WIDTH)
                self.choose_button = Button("Choose…").on_activate(self._choose)
        self.presets: list[str] = []
        self.on(self.preset.selected, self._selected)
        self.on(self.settings.changed, self._setting_changed)
        self.mark_stale()

    def on_show(self) -> None:
        presets = find_presets(self.shader_dirs)
        if presets != self.presets:
            self.presets = presets
            self.mark_stale()

    def on_refresh(self) -> None:
        value = self.settings.get(SHADER_SETTING).strip()
        items = with_missing_preset(shader_items(self.presets), value)
        if not same_items(items, self.preset.items):
            self.preset.set_items(items)
        index = self.preset.find_index_by_data(value)
        assert index is not None, value
        self.preset.set_index(index)

    def _selected(self, index: int) -> None:
        value = self.preset.item_data(index)
        if value is not None:
            self.settings.set(SHADER_SETTING, value)

    def _setting_changed(self, key: str) -> None:
        if key == SHADER_SETTING:
            self.mark_stale()

    def _choose(self) -> None:
        folder = next((d for d in self.shader_dirs if d and os.path.isdir(d)), None)
        FileDialog(
            self,
            on_accept=self._chosen,
            file_type=("RetroArch shader presets", PRESET_SUFFIX.lstrip(".")),
            directory=folder,
        ).show()

    def _chosen(self, dialog: FileDialog) -> None:
        files = dialog.get_files()
        if files:
            self.settings.set(SHADER_SETTING, preset_value(files[0], self.shader_dirs))


class PluginRow(SettingRow):
    """An installed plugin: its name, its folder under it (on one line, its start elided), and its
    version at the right; dimmed, with a Replaced tag, when a plugin of the same name before it is
    used instead."""

    def __init__(self, plugin: InstalledPlugin) -> None:
        super().__init__(
            plugin.name,
            plugin.folder,
            tag="Replaced" if plugin.replaced else "",
            path=True,
        )
        self.plugin = plugin
        with self.controls:
            self.version = Label(plugin.version or "No version", text_color=secondary_text)
        self.set_dimmed(plugin.replaced)


class PluginsPage(Page):
    """The plugins folder, with a button that opens it, and the installed plugins: every plugin
    folder in the folders plugins are looked for in (the plugins folder, then those that come with
    FS-UAE), with its version, listed again each time the page is shown."""

    id = "plugins"
    title = "Plugins"

    def create_rows(self) -> None:
        self.folder = FolderBox("Plugins folder", self.window.directories.get("plugins_dir", ""))
        self.folder.fill()
        Description(
            "Extract downloaded plugins here, each in a folder of its own. Plugins that come "
            "with FS-UAE are listed below too; one here replaces one of the same name."
        ).fill()
        section_space()
        section_heading("Installed plugins").fill()
        self.plugins_box = SettingsBox().fill()
        self.none_label = Description("No plugins are installed.").fill()
        self.rows: list[PluginRow] = []

    def on_show(self) -> None:
        plugins = installed_plugins(self.window.plugin_folders())
        if plugins != [row.plugin for row in self.rows]:
            for row in self.rows:
                row.destroy()
            with self.plugins_box:
                self.rows = [PluginRow(plugin).fill() for plugin in plugins]
        self.plugins_box.set_hidden(not self.rows)
        self.none_label.set_hidden(bool(self.rows))


def same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


class DirectoriesPage(Page):
    """The data directory, which Change… and Use default change in the default data directory's
    Paths.ini for the next start (not when it was chosen for the run), and below it every directory
    FS-UAE uses, as resolved at startup, each with a button that opens it. Screenshots shows where
    screenshots go: screenshots_output_dir when it is set, else Screenshots in the data directory
    (followed as the setting changes)."""

    id = "directories"
    title = "Folders"

    def create_rows(self) -> None:
        directories = self.window.directories
        self.base_dir = directories.get("base_dir", "")
        self.default_data_dir = directories.get("default_data_dir", "")
        self.paths_ini = paths_ini_file(self.default_data_dir) if self.default_data_dir else ""
        source = directories.get("base_dir_source", "")
        self.chosen_for_the_run = CHOSEN_FOR_THE_RUN.get(source)
        source_text = self.chosen_for_the_run or (PORTABLE if source == "portable" else "")

        self.text = Label(
            "FS-UAE keeps your files in its data folder. Change… uses another folder from the "
            "next start; nothing is moved, so move your files and Settings.ini yourself if you "
            "want to keep them.",
            wrap=True,
        ).fill()
        section_space()
        # On lines of their own: a horizontal layout does not give wrapped text its height.
        section_heading("Data folder")
        self.base_dir_label = Label(self.base_dir, wrap=True).fill()
        self.next_start_label = Label("", wrap=True).fill()
        self.source_label = Description(source_text).fill()
        self.source_label.set_hidden(not source_text)
        self.default_label = Description(f"Default: {self.default_data_dir}").fill()
        # Only when it is not the data folder in use, whatever chose that one.
        self.default_label.set_hidden(
            not self.default_data_dir or same_path(self.default_data_dir, self.base_dir)
        )
        self.error_label = Label("", wrap=True).fill()
        with HorizontalLayout(gap=8):
            self.base_dir_open_button = Button("Open").on_activate(
                lambda: open_directory(self.base_dir)
            )
            self.change_button = Button("Change…").on_activate(self._change)
            self.use_default_button = Button("Use default").on_activate(self._use_default)
        self._update_base_dir()

        group_space()
        # The ROM search list's folders after the ROMs directory: Kickstarts, when it has it.
        kickstarts_dirs = self.window.rom_dirs[1:]
        paths = {
            **directories,
            "kickstarts_dir": kickstarts_dirs[0] if kickstarts_dirs else "",
            "user_shaders_dir": user_shaders_dir(directories),
        }
        self.rows: dict[str, DirectoryRow] = {}
        for key, label in DIRECTORIES:
            path = paths.get(key, "")
            self.rows[key] = DirectoryRow(label, path, is_file=key == "settings_file").fill()
        self.on(self.settings.changed, self._changed)
        self.mark_stale()

    def _update_base_dir(self, error: str = "") -> None:
        """Shows what Paths.ini now says: the data directory of the next start when it is another
        one, whether Use default has a base_dir to remove, and the error (or the given one)."""
        upcoming = ""
        has_base_dir = False
        if self.paths_ini and not self.chosen_for_the_run:
            try:
                has_base_dir = bool(read_base_dir(self.paths_ini))
                upcoming = next_base_dir(self.default_data_dir)
            except PathsIniError as e:
                error = error or f"Paths.ini is not valid: {e}"
        waiting = bool(upcoming) and not same_path(upcoming, self.base_dir)
        self.next_start_label.set_text(f"From the next start: {upcoming}")
        self.next_start_label.set_hidden(not waiting)
        self.error_label.set_text(error)
        self.error_label.set_hidden(not error)
        can_change = bool(self.paths_ini) and not self.chosen_for_the_run
        self.change_button.set_enabled(can_change)
        self.use_default_button.set_enabled(can_change and has_base_dir)

    def _change_paths_ini(self, change: Callable[[], None]) -> bool:
        """Changes Paths.ini; when it cannot, shows why and returns False."""
        try:
            change()
        except PathsIniError as e:
            self._update_base_dir(f"Paths.ini is not valid, so it was not changed: {e}")
            return False
        except OSError as e:
            self._update_base_dir(f"Could not change {self.paths_ini}: {e.strerror or e}")
            return False
        return True

    def _change(self) -> None:
        FileDialog(self, on_accept=self._chosen, directory=self.base_dir, folder=True).show()

    def _chosen(self, dialog: FileDialog) -> None:
        folders = dialog.get_files()
        if not folders:
            return
        folder = os.path.abspath(folders[0])
        if not self._change_paths_ini(lambda: set_base_dir(self.paths_ini, folder)):
            return
        logger.info("Data directory from the next start: %s (%s)", folder, self.paths_ini)
        self._update_base_dir()
        ErrorRequester.open(
            Alert(
                "base-dir-changed",
                Severity.INFO,
                "Data folder changed",
                "FS-UAE uses the folder as its data folder from the next start. Restart "
                "FS-UAE for the change to take effect. Your files and settings are not moved.",
                Scope.GENERAL,
            )
        )

    def _use_default(self) -> None:
        if not self._change_paths_ini(lambda: remove_base_dir(self.paths_ini)):
            return
        logger.info(
            "Data directory from the next start: the default data directory (%s)", self.paths_ini
        )
        self._update_base_dir()

    def _changed(self, key: str) -> None:
        if key == SCREENSHOTS_OUTPUT_DIR:
            self.mark_stale()

    def on_refresh(self) -> None:
        self.rows["screenshots_dir"].set_path(self.window.screenshots_dir())


def with_crash_reports_value(items: list[Item], value: str) -> list[Item]:
    """The items, with the value as its item's data when it is one of them in another case (which
    counts as that one, as get_crash_reports reads it), or as unknown when it is none of them
    (which counts as Ask)."""
    if value in [item.data for item in items]:
        return items
    try:
        meaning = CrashReports(value.lower())
    except ValueError:
        return [*items, Item(f"{value} (unknown, as Ask)", data=value)]
    # The Ask item's data is "", as Ask is not written.
    return [
        Item(item.text, data=value) if (item.data or CrashReports.ASK) == meaning else item
        for item in items
    ]


# The Crash reports page's label, wider than its text, as the MIDI page's.
CRASH_REPORTS_LABEL_WIDTH = 140


class CrashReportsPage(Page):
    """Whether to send crash reports and what they include, and the crash reports folder; only in a
    build that reports crashes. The rows under the choice start at the page's left edge, as its
    text does, not indented under the choice."""

    id = "crash-reports"
    title = "Crash reports"
    keys = (CRASH_REPORTS_SETTING, INCLUDE_LOG_SETTING, INCLUDE_MEMORY_DUMP_SETTING)

    def create_rows(self) -> None:
        self.text = Label(
            "When FS-UAE has crashed, it can send a crash report to the developer at the next "
            "start, to help find the cause.",
            wrap=True,
        ).fill()
        group_space()
        items = [
            Item("Ask", data=""),
            Item("Always", data=CrashReports.ALWAYS.value),
            Item("Never", data=CrashReports.NEVER.value),
        ]
        with setting_group():
            self.crash_reports = SettingChoice(
                self.settings,
                CRASH_REPORTS_SETTING,
                "Send crash reports:",
                items,
                label_width=CRASH_REPORTS_LABEL_WIDTH,
                with_missing=with_crash_reports_value,
            ).fill()
            self.choice_note = Description(
                "Ask asks after a crash; Always sends without asking; Never does not even keep a "
                "report. A change from Never takes effect the next time FS-UAE starts."
            ).fill()
        group_space()
        with setting_group():
            self.include_log = SettingCheckBox(self.settings, INCLUDE_LOG_SETTING, INCLUDE_LOG_TEXT)
            Description(INCLUDE_LOG_NOTE).fill()
        group_space()
        with setting_group():
            self.include_memory_dump = SettingCheckBox(
                self.settings, INCLUDE_MEMORY_DUMP_SETTING, INCLUDE_MEMORY_DUMP_TEXT
            )
            Description(INCLUDE_MEMORY_DUMP_NOTE).fill()
        group_space()
        with HorizontalLayout(gap=8):
            self.show_folder_button = Button("Show crash reports folder").on_activate(
                self._show_folder
            )
            self.about_button = Button("About crash reports").on_activate(
                lambda: _fsapp.open_url(CRASH_REPORTS_DOCUMENTATION_URL)
            )

    def _show_folder(self) -> None:
        open_directory(self.window.crash_reports_dir)


# The width of the Advanced page's keys, and of its buttons (Remove and Add, so that the fields
# line up).
KEY_WIDTH = 200
BUTTON_WIDTH = 90
# Characters a key cannot have in Settings.ini (configparser's delimiters and section brackets).
KEY_FORBIDDEN = set("=:[]")


class AdvancedSetting(Widget):
    """A setting's key, its value to edit (applied on Return or when focus leaves the field;
    emptied, the setting is removed) and a button that removes it."""

    def __init__(self, settings: SettingsService, key: str) -> None:
        super().__init__()
        self.settings = settings
        self.key = key
        with HorizontalLayout(gap=8):
            WideLabel(key, KEY_WIDTH)
            self.field = TextField(settings.get(key), editable=True, controlled=True)
            self.field.set_min_width(CHOICE_MIN_WIDTH).expand()
            self.remove_button = Button("Remove").on_activate(self._remove)
            self.remove_button.set_min_width(BUTTON_WIDTH)
        self.on(self.field.edited, self._edited)

    def _edited(self, text: str) -> None:
        self.settings.set(self.key, text.strip())
        # A value the settings refused, or put back as it was, shows again.
        self.field.set_text(self.settings.get(self.key))

    def _remove(self) -> None:
        self.settings.set(self.key, "")


class AdvancedPage(Page):
    """The settings no other page or window shows: those FS-UAE Launcher wrote that FS-UAE has no
    other place for yet, and any added here, each with its value to edit, and a row that adds
    one."""

    id = "advanced"
    title = "Advanced"

    def create_rows(self) -> None:
        Label(
            "Settings that no other page shows, as they are in Settings.ini. A value is saved "
            "when you press Return or leave its field; an empty value removes the setting.",
            wrap=True,
        ).fill()
        group_space()
        self.rows_box = Widget().fill()
        with self.rows_box:
            VerticalLayout(gap=8)
        self.rows: list[AdvancedSetting] = []
        with HorizontalLayout(gap=8):
            self.new_key = TextField("", editable=True, placeholder="Key")
            self.new_key.set_min_width(KEY_WIDTH)
            self.new_value = TextField("", editable=True, placeholder="Value")
            self.new_value.set_min_width(CHOICE_MIN_WIDTH).expand()
            self.add_button = Button("Add").on_activate(self._add).set_min_width(BUTTON_WIDTH)
        self.message = Label("", wrap=True).fill()
        self.message.set_hidden(True)
        self.on(self.new_key.submitted, lambda _text: self._add())
        self.on(self.new_value.submitted, lambda _text: self._add())
        self.on(self.settings.changed, lambda _key: self.mark_stale())
        self.mark_stale()

    def shown_keys(self) -> list[str]:
        """The keys the page shows: those set that no other page of the window, nor another window,
        shows (in a build without crash reporting, the crash reports' settings too)."""
        shown_elsewhere = shown_elsewhere_keys(self.window.page_classes)
        return [key for key in self.settings.keys() if key not in shown_elsewhere]

    def on_refresh(self) -> None:
        keys = self.shown_keys()
        if keys != [row.key for row in self.rows]:
            for row in self.rows:
                row.destroy()
            with self.rows_box:
                self.rows = [AdvancedSetting(self.settings, key).fill() for key in keys]
            self.rows_box.set_hidden(not self.rows)
        for row in self.rows:
            row.field.set_text(self.settings.get(row.key))

    def _add(self) -> None:
        """Adds the new key with its value, unless the key cannot be one; the fields are then
        emptied, and a message says what is wrong otherwise."""
        key = self.new_key.edit_text.strip()
        value = self.new_value.edit_text.strip()
        if not key and not value:
            self._show_message("")
            return
        problem = self._key_problem(key)
        if not problem and not value:
            problem = "Enter the value to set."
        self._show_message(problem)
        if problem:
            return
        self.settings.set(key, value)
        self.window.set_focus_widget(None)
        self.new_key.set_text("")
        self.new_value.set_text("")

    def _key_problem(self, key: str) -> str:
        if not key:
            return "Enter the key to set."
        if any(c.isspace() or c in KEY_FORBIDDEN for c in key) or key[0] in "#;":
            return (
                f"{key} cannot be a key: it has a space or one of = : [ ], or starts with # or ;."
            )
        if key.startswith("__"):
            return f"{key} cannot be a key: keys that start with __ are not saved."
        for page_class in self.window.page_classes:
            if key in page_class.keys:
                return f"{key} is set on the {page_class.title} page."
        return ""

    def _show_message(self, text: str) -> None:
        self.message.set_text(text)
        self.message.set_hidden(not text)


def page_classes(*, reporting: bool) -> tuple[type[Page], ...]:
    """The settings window's pages, in the sidebar's order: the Crash reports page only in a build
    that reports crashes."""
    crash_reports: tuple[type[Page], ...] = (CrashReportsPage,) if reporting else ()
    return (
        AppearancePage,
        ShadersPage,
        ControllersPage,
        MousePage,
        MidiPage,
        PerformancePage,
        WHDLoadPage,
        PluginsPage,
        DirectoriesPage,
        *crash_reports,
        AdvancedPage,
    )


def shown_elsewhere_keys(pages: Sequence[type[Page]]) -> frozenset[str]:
    """The keys the pages show (the Advanced page has none of its own), and the keys other windows
    show (the ROM manager's scanned folders)."""
    return frozenset(key for page in pages for key in page.keys) | {ROM_FOLDERS_SETTING}


class SettingsWindow(WorkspaceWindow):
    """FS-UAE's global settings, one window at most."""

    _instance: "SettingsWindow | None" = None

    @classmethod
    def instance(cls) -> "SettingsWindow":
        """The open settings window, made if there is none."""
        if cls._instance is None:
            paths = PathService.instance()
            window = cls(
                SettingsService.instance(),
                midi_devices(),
                paths.directories,
                midi_devices,
                fsemu.get_screenshots_dir,
                rom_dirs=paths.rom_dirs,
                plugin_folders=paths.plugin_folders,
                shader_dirs=paths.shader_dirs,
                resource_roots=paths.resource_roots,
                reporting=is_reporting_build(),
                crash_reports_dir=paths.crash_reports_dir,
                default_controllers_in_background=fsemu.get_default_controllers_in_background(),
            )
            window.on_destroy(cls._forget)
            # Centred when it opens; an open window stays where it is.
            window.centre_in_workspace()
            cls._instance = window
        return cls._instance

    @classmethod
    def _forget(cls) -> None:
        cls._instance = None

    def __init__(
        self,
        settings: SettingsService,
        midi_devices: MidiDevices,
        directories: Mapping[str, str],
        list_midi_devices: Callable[[], MidiDevices] | None = None,
        screenshots_dir: Callable[[], str] = lambda: "",
        *,
        rom_dirs: Sequence[str] = (),
        plugin_folders: Callable[[], Sequence[str]] = lambda: [],
        shader_dirs: Sequence[str] | None = None,
        resource_roots: Callable[[], Sequence[Path]] = lambda: [],
        reporting: bool = False,
        crash_reports_dir: str = "",
        default_controllers_in_background: bool = False,
    ) -> None:
        """midi_devices: the host's MIDI devices; list_midi_devices lists them again (Refresh
        devices), and without it they stay as they are. directories and rom_dirs: the directories
        and the ROM search list resolved at startup (PathService.directories and rom_dirs);
        screenshots_dir gives where screenshots go; resource_roots gives the resource roots (the
        WHDLoad versions found in them); plugin_folders gives the plugin folders, in the order
        plugins are looked for in (PathService.plugin_folders); shader_dirs: the Shaders folders
        (PathService.shader_dirs; by default only the user's). reporting: whether this build
        reports crashes (which keeps them in crash_reports_dir), and so has the Crash reports page.
        default_controllers_in_background: whether controllers work without window focus when the
        setting does not say."""
        self.settings = settings
        self.reporting = reporting
        self.crash_reports_dir = crash_reports_dir
        self.default_controllers_in_background = default_controllers_in_background
        self.page_classes = page_classes(reporting=reporting)
        self.categories = [Category(page.id, page.title) for page in self.page_classes]
        self.midi_devices = midi_devices
        self.directories = directories
        self.rom_dirs = list(rom_dirs)
        self.plugin_folders = plugin_folders
        self.shader_dirs = (
            list(shader_dirs) if shader_dirs is not None else [user_shaders_dir(directories)]
        )
        self.screenshots_dir = screenshots_dir
        self.resource_roots = resource_roots
        self._list_midi_devices = list_midi_devices
        super().__init__("Settings", size=WINDOW_SIZE)
        self.style.background_color = content_background

        HorizontalLayout()
        self.sidebar = Sidebar(self.categories).fill()
        self.content_area = ScrollArea(padding=CONTENT_PADDING).expand().fill()
        with self.content_area:
            content = Widget()
        with content, VerticalLayout():
            self.pages = [page_class(self) for page_class in self.page_classes]
            for page in self.pages:
                page.fill()
        self.on(self.sidebar.selected, self._select_page)
        self._select_page(0)

    def refresh_midi_devices(self) -> MidiDevices:
        """Lists the host's MIDI devices again, through PortMidi, which scans for them when it
        starts: while the emulation has MIDI open, PortMidi stays started and the list is the one
        from when it opened."""
        # REVIEW: PortMidi's macOS backend only sees device changes when Pm_Initialize runs on the
        # thread that first made its CoreMIDI client (portmidi.h, pm_macosxcm_init); the
        # emulation thread's midi_open initialises it too, so this may not see new devices there.
        if self._list_midi_devices is not None:
            self.midi_devices = self._list_midi_devices()
        return self.midi_devices

    def show_page(self, name: str) -> bool:
        """Shows the page with this id or title; False if there is none."""
        for index, page in enumerate(self.pages):
            if name in (page.id, page.title):
                self._select_page(index)
                return True
        return False

    def _select_page(self, index: int) -> None:
        self.sidebar.set_index(index)
        for i, page in enumerate(self.pages):
            page.set_hidden(i != index)
        self.pages[index].on_show()
        self.content_area.scroll_to(0)

    def on_focus(self) -> None:
        super().on_focus()
        self.sidebar.set_window_focused(True)

    def on_blur(self) -> None:
        super().on_blur()
        self.sidebar.set_window_focused(False)

    def on_navigation(self, event: NavigationEvent) -> None:
        match event.value:
            case Navigation.UP:
                self.sidebar.move_focus(-1)
            case Navigation.DOWN:
                self.sidebar.move_focus(1)
            case Navigation.FIRST | Navigation.LAST:
                self.sidebar.focus_first_or_last(event.value == Navigation.LAST)
            case Navigation.ACCEPT if self.sidebar.has_focus_ring():
                self.sidebar.accept_focus()
            case Navigation.BACK:
                self.sidebar.hide_focus_ring()
            case _:
                pass

    def on_key_down(self, event: KeyDown) -> None:
        if event.keycode == Keycode.SPACE and not event.repeat and self.sidebar.has_focus_ring():
            self.sidebar.accept_focus()
