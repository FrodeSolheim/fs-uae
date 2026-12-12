"""The settings window: FS-UAE's global settings (those outside the configurations), with a sidebar
of categories as the configuration window's (configsidebar.py), each showing its page. A choice
shows its setting's value, follows it when it changes, and sets it when the user chooses (saved at
once, by the settings service). The Appearance page chooses light or dark, or the system's; the
WHDLoad page chooses the default WHDLoad version and whether PRELOAD is added; the Folders page
shows the data directory and changes it for the next start (in Paths.ini), and shows the directories
FS-UAE uses and opens them in the platform's file manager; the Crash reports page, only in a build
that reports crashes, chooses whether they are sent and what they include; the Advanced page shows
the settings no other page shows (nor another window: the ROM manager's scanned folders), as keys
and values to edit, as FS-UAE Launcher's Advanced page did."""

import logging
import os
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

import _fsapp
import fsemu
from app.filedialog import FileDialog
from fsapp.surfaceapi.v1 import Keycode, KeyDown, Navigation, NavigationEvent
from fsgameutil.whdloadsupport import listed_versions
from fsgui.button import Button
from fsgui.checkbox import CheckBox
from fsgui.choice import Choice
from fsgui.item import Item, same_items
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.progressbar import ProgressBar
from fsgui.scrollarea import ScrollArea
from fsgui.spacer import Spacer
from fsgui.textfield import TextField
from fsgui.widget import Widget
from uae.config.settings import (
    GENERAL_MIDI_DEVICE_SETTING,
    MIDI_CM32L,
    MIDI_DEFAULT_DEVICE,
    MIDI_MT32,
    MIDI_NONE,
    MT32_DEVICE_SETTING,
    WHDLOAD_BUTTON_WAIT_SETTING,
    WHDLOAD_CONFIG_DELAY_SETTING,
    WHDLOAD_PRELOAD_SETTING,
    WHDLOAD_SPLASH_DELAY_SETTING,
    WHDLOAD_VERSION_SETTING,
)

from fsuae.alertservice import Alert, Scope, Severity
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
from fsuae.gui.errorrequester import ErrorRequester
from fsuae.gui.theme import (
    APPEARANCE_SETTING,
    APPEARANCE_VARIABLE,
    content_background,
    get_appearance_variable,
    primary_text,
    secondary_text,
    success,
)
from fsuae.gui.workspacewindow import WorkspaceWindow
from fsuae.machinebar import ColumnLabel
from fsuae.pathsini import (
    PathsIniError,
    next_base_dir,
    paths_ini_file,
    read_base_dir,
    remove_base_dir,
    set_base_dir,
)
from fsuae.roms.romfolders import SETTING as ROM_FOLDERS_SETTING
from fsuae.screenshots import SCREENSHOTS_OUTPUT_DIR
from fsuae.services.pathservice import PathService
from fsuae.services.settingsservice import SettingsService
from fsuae.summarypage import SvgIcon
from fsuae.whdload.downloads import VersionsDownload, VersionsProgress, versions_not_kept
from fsuae.whdload.runpreparation import DEFAULT_WHDLOAD_VERSION

logger = logging.getLogger(__name__)

WINDOW_SIZE = (820, 600)
# Around the page beside the sidebar (top, right, bottom, left), as in the configuration window.
CONTENT_PADDING = (16, 24, 16, 24)
# The MIDI page's labels, wider than the configuration window's.
MIDI_LABEL_WIDTH = 140
# A choice's minimum width, from which it expands to the page's width: not its longest item's (a
# long device name), which would make the page wider than the window. Longer texts are elided.
CHOICE_MIN_WIDTH = 160
CHECK_ICON = "Widgets/check.svg"
# The WHDLoad page's labels: Version, Splash window delay and Time to change options.
WHDLOAD_LABEL_WIDTH = 160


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


# The space between a page's rows; between a setting and its note under it; between one setting
# (with its note) and the next, and after a page's intro; and above a section's heading.
PAGE_GAP = 8
NOTE_GAP = 4
GROUP_GAP = 24
SECTION_GAP = 40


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


def section_heading(text: str) -> ColumnLabel:
    """A page's title or a section's heading, in the configuration window's style, in the primary
    text colour (the pages' grey background makes the secondary one too faint)."""
    return ColumnLabel(text, text_color=primary_text)


class Page(Widget):
    """A category's page of settings (its id and title are the category's), showing the keys."""

    id = ""
    title = ""
    keys: tuple[str, ...] = ()

    def __init__(self, window: "SettingsWindow") -> None:
        super().__init__()
        self.window = window
        self.settings = window.settings
        VerticalLayout(gap=PAGE_GAP)
        section_heading(self.title)
        self.create_rows()

    def create_rows(self) -> None:
        pass


def with_unknown_appearance(items: list[Item], value: str) -> list[Item]:
    """The items, with the value as unknown when it is none of them (which counts as System)."""
    if value in [item.data for item in items]:
        return items
    return [*items, Item(f"{value} (unknown, as System)", data=value)]


class AppearancePage(Page):
    """Whether FS-UAE's windows are light or dark: as the system's appearance is (by default, and
    following it as it changes), or always light or dark. A change shows at once, in every
    window."""

    id = "appearance"
    title = "Appearance"
    keys = (APPEARANCE_SETTING,)

    def create_rows(self) -> None:
        Label(
            "FS-UAE's windows are light or dark as the system's appearance is, and change with "
            "it, or are always the one you choose.",
            wrap=True,
        ).fill()
        group_space()
        items = [
            Item("System", data=""),
            Item("Light", data="light"),
            Item("Dark", data="dark"),
        ]
        with setting_group():
            self.mode = SettingChoice(
                self.settings,
                APPEARANCE_SETTING,
                "Mode:",
                items,
                with_missing=with_unknown_appearance,
            ).fill()
            # The environment variable chooses instead of the setting, which then shows no change.
            variable = get_appearance_variable()
            self.variable_note = Label(
                f"{APPEARANCE_VARIABLE}={os.environ.get(APPEARANCE_VARIABLE, '')} in the "
                "environment chooses the appearance instead, while FS-UAE runs.",
                wrap=True,
                text_color=secondary_text,
            ).fill()
        self.variable_note.set_hidden(not variable)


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


def whdload_delay_item(value: str) -> Item:
    """A WHDLoad splash window delay to choose (1/50 s; "" for WHDLoad's default, -1 for a Start
    button), shown in seconds."""
    if not value:
        return Item("WHDLoad's default", data="")
    try:
        delay = int(value)
    except ValueError:
        delay = -2
    if delay == -1:
        return Item("Until Start is pressed", data=value)
    if delay < -1:
        return Item(f"{value} (not a number from -1)", data=value)
    seconds = delay / 50
    return Item(f"{seconds:g} second{'' if seconds == 1 else 's'}", data=value)


def with_missing_delay(items: list[Item], value: str) -> list[Item]:
    if value in [item.data for item in items]:
        return items
    return [*items, whdload_delay_item(value)]


class WHDLoadPage(Page):
    """The WHDLoad version games run with when their configuration chooses none (FS-UAE's default
    until one is chosen), of the listed versions and those found in the resource roots, newest
    first; whether PRELOAD is added to every game's WHDLoad arguments that do not have it; and the
    options S/WHDLoad.prefs sets: the splash window's time (SplashDelay), the time to choose
    options in it (ConfigDelay), and ButtonWait.

    Pre-download support files: Download (with a check mark, Already downloaded, while it is
    disabled) gets the chosen version's support archives (its release archive and those every game
    needs) into the user resources folder, or with Download all
    WHDLoad versions ticked (not saved) those of every listed version, newest first: copied from
    another resource root (bundled with FS-UAE), downloaded otherwise. It is disabled while the
    user resources folder has everything it would get. The progress and Cancel take the place of
    the button and the check box; a version that fails is skipped, and listed when the rest are
    done. Closing the window cancels it."""

    id = "whdload"
    title = "WHDLoad"
    keys = (
        WHDLOAD_VERSION_SETTING,
        WHDLOAD_PRELOAD_SETTING,
        WHDLOAD_SPLASH_DELAY_SETTING,
        WHDLOAD_CONFIG_DELAY_SETTING,
        WHDLOAD_BUTTON_WAIT_SETTING,
    )

    def create_rows(self) -> None:
        self.roots = list(self.window.resource_roots())
        self.user_resources = Path(self.window.directories.get("user_resources_dir", ""))
        self._download: VersionsDownload | None = None

        def with_missing(items: list[Item], value: str) -> list[Item]:
            if value in [item.data for item in items]:
                return items
            return [*items, whdload_version_item(value)]

        with setting_group():
            self.version = SettingChoice(
                self.settings,
                WHDLOAD_VERSION_SETTING,
                "Version:",
                self._items(),
                label_width=WHDLOAD_LABEL_WIDTH,
                with_missing=with_missing,
            ).fill()
            self.version_note = Label(
                "Games run with this version when their configuration chooses none. A version "
                "that is not on this computer is downloaded the first time a game uses it.",
                wrap=True,
                text_color=secondary_text,
            ).fill()
        group_space()
        with setting_group():
            self.preload = SettingCheckBox(
                self.settings,
                WHDLOAD_PRELOAD_SETTING,
                "Add PRELOAD to every WHDLoad game",
                on_by_default=True,
            ).fill()
            self.preload_note = Label(
                "PRELOAD makes WHDLoad load the game into memory before it starts. When this is "
                "off, games start with the arguments from their icon, which may or may not have "
                "PRELOAD.",
                wrap=True,
                text_color=secondary_text,
            ).fill()
        group_space()
        with setting_group():
            with Widget().fill(), VerticalLayout(gap=PAGE_GAP):
                self.splash_delay = SettingChoice(
                    self.settings,
                    WHDLOAD_SPLASH_DELAY_SETTING,
                    "Splash window delay:",
                    [whdload_delay_item(""), Item("Not shown", data="0")]
                    + [whdload_delay_item(v) for v in ("50", "100", "200", "-1")],
                    label_width=WHDLOAD_LABEL_WIDTH,
                    with_missing=with_missing_delay,
                ).fill()
                self.config_delay = SettingChoice(
                    self.settings,
                    WHDLOAD_CONFIG_DELAY_SETTING,
                    "Time to change options:",
                    [whdload_delay_item(v) for v in ("", "100", "200", "400", "-1")],
                    label_width=WHDLOAD_LABEL_WIDTH,
                    with_missing=with_missing_delay,
                ).fill()
            self.delay_note = Label(
                "WHDLoad's splash window shows the game's name while it starts. For a game with "
                "options (such as trainers or a choice of version), it has buttons to change "
                "them, and stays open for at least the time to change options.",
                wrap=True,
                text_color=secondary_text,
            ).fill()
        group_space()
        with setting_group():
            self.button_wait = SettingCheckBox(
                self.settings,
                WHDLOAD_BUTTON_WAIT_SETTING,
                "Wait for a button press on pictures and music",
            ).fill()
            self.button_wait_note = Label(
                "Games that show a picture or play music while loading wait for a button press "
                "instead of going on by themselves, when their installer supports it.",
                wrap=True,
                text_color=secondary_text,
            ).fill()

        section_space()
        section_heading("Pre-download support files")
        with setting_group():
            self.buttons = Widget().fill()
            with self.buttons, VerticalLayout(gap=PAGE_GAP):
                self.download_all = CheckBox("Download all WHDLoad versions")
                self.on(self.download_all.toggled, self._show_buttons)
                with HorizontalLayout(gap=12):
                    self.download_button = Button("Download").on_activate(self._download_pressed)
                    # While the button is disabled: everything it would get is there.
                    self.downloaded = Widget()
                    with self.downloaded, HorizontalLayout(gap=4):
                        SvgIcon(CHECK_ICON, (16, 16), success)
                        Label("Already downloaded")
            self.progress_box = Widget().fill()
            with self.progress_box, VerticalLayout(gap=4):
                self.progress_label = Label("", elide=True).fill()
                with HorizontalLayout(gap=8):
                    self.progress_bar = ProgressBar(None).expand()
                    self.cancel_button = Button("Cancel").on_activate(self._cancel)
            self.progress_box.set_hidden(True)
            self.download_note = Label(
                "Download puts the files the chosen version needs (WHDLoad itself, SKick, XPK "
                "and OSEmu) in your resources folder now, so that games start without "
                "downloading.",
                wrap=True,
                text_color=secondary_text,
            ).fill()
        self.message = Label("", wrap=True).fill()
        self.message.set_hidden(True)
        self.on(self.settings.changed, self._setting_changed)
        self.window.on_destroy(self._cancel)
        self._show_buttons()

    def _items(self) -> list[Item]:
        return [
            Item(f"FS-UAE's default ({DEFAULT_WHDLOAD_VERSION})", data=""),
            *(whdload_version_item(v) for v in self._listed()),
        ]

    def _listed(self) -> list[str]:
        """The listed versions, newest first."""
        return list(reversed(listed_versions(self.roots)))

    def _not_kept(self, versions: list[str]) -> list[str]:
        return versions_not_kept(versions, user_resources=self.user_resources, roots=self.roots)

    def _chosen(self) -> str:
        return self.settings.get(WHDLOAD_VERSION_SETTING) or DEFAULT_WHDLOAD_VERSION

    def _setting_changed(self, key: str) -> None:
        if key == WHDLOAD_VERSION_SETTING:
            self._show_buttons()

    def _show_buttons(self) -> None:
        downloading = self._download is not None
        self.buttons.set_hidden(downloading)
        self.progress_box.set_hidden(not downloading)
        needed = bool(self._to_download())
        self.download_button.set_enabled(needed)
        self.downloaded.set_hidden(needed)

    def _to_download(self) -> list[str]:
        if self.download_all.checked:
            return self._not_kept(self._listed())
        return self._not_kept([self._chosen()])

    def _download_pressed(self) -> None:
        self._start(self._to_download())

    def _start(self, versions: list[str]) -> None:
        if not versions or self._download is not None:
            return
        self.message.set_hidden(True)
        self.progress_label.set_text("")
        self.progress_bar.set_value(None)
        self._download = VersionsDownload(
            versions,
            roots=self.roots,
            download_root=self.user_resources,
            on_progress=self._progressed,
            on_finished=self._finished,
        )
        self._show_buttons()
        self._download.start()

    def _progressed(self, progress: VersionsProgress) -> None:
        if self.is_destroyed():
            return
        verb = "Copying" if progress.copying else "Downloading"
        text = f"{verb} {progress.archive}"
        if progress.count > 1:
            text += f" ({progress.index + 1} of {progress.count})"
        self.progress_label.set_text(text)
        self.progress_bar.set_value(progress.fraction)

    def _finished(self, failed: list[tuple[str, str]], cancelled: bool) -> None:
        if self.is_destroyed():
            return
        self._download = None
        self.version.set_items(self._items())
        self._show_buttons()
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
# can move out of the data directory.
DIRECTORIES = (
    ("roms_dir", "ROMs"),
    ("kickstarts_dir", "Kickstarts"),
    ("configurations_dir", "Configurations"),
    ("plugins_dir", "Plugins"),
    ("saves_dir", "Saves"),
    ("cache_dir", "Cache"),
    ("logs_dir", "Logs"),
    ("screenshots_dir", "Screenshots"),
    ("shaders_dir", "Shaders"),
    ("user_resources_dir", "Resources"),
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
    "portable": (
        "FS-UAE runs in portable mode: its portable folder is the data folder, so it "
        "cannot be changed here."
    ),
}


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
        self.chosen_for_the_run = CHOSEN_FOR_THE_RUN.get(directories.get("base_dir_source", ""))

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
        self.source_label = Label(
            self.chosen_for_the_run or "", wrap=True, text_color=secondary_text
        ).fill()
        self.source_label.set_hidden(not self.chosen_for_the_run)
        self.default_label = Label(
            f"Default: {self.default_data_dir}", wrap=True, text_color=secondary_text
        ).fill()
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
        paths = {**directories, "kickstarts_dir": kickstarts_dirs[0] if kickstarts_dirs else ""}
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
            self.choice_note = Label(
                "Ask asks after a crash; Always sends without asking; Never does not even keep a "
                "report. A change from Never takes effect the next time FS-UAE starts.",
                wrap=True,
                text_color=secondary_text,
            ).fill()
        group_space()
        with setting_group():
            self.include_log = SettingCheckBox(self.settings, INCLUDE_LOG_SETTING, INCLUDE_LOG_TEXT)
            Label(INCLUDE_LOG_NOTE, wrap=True, text_color=secondary_text).fill()
        group_space()
        with setting_group():
            self.include_memory_dump = SettingCheckBox(
                self.settings, INCLUDE_MEMORY_DUMP_SETTING, INCLUDE_MEMORY_DUMP_TEXT
            )
            Label(INCLUDE_MEMORY_DUMP_NOTE, wrap=True, text_color=secondary_text).fill()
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
    return (AppearancePage, MidiPage, WHDLoadPage, DirectoriesPage, *crash_reports, AdvancedPage)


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
                resource_roots=paths.resource_roots,
                reporting=is_reporting_build(),
                crash_reports_dir=paths.crash_reports_dir,
            )
            window.on_destroy(cls._forget)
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
        resource_roots: Callable[[], Sequence[Path]] = lambda: [],
        reporting: bool = False,
        crash_reports_dir: str = "",
    ) -> None:
        """midi_devices: the host's MIDI devices; list_midi_devices lists them again (Refresh
        devices), and without it they stay as they are. directories and rom_dirs: the directories
        and the ROM search list resolved at startup (PathService.directories and rom_dirs);
        screenshots_dir gives where screenshots go; resource_roots gives the resource roots (the
        WHDLoad versions found in them). reporting: whether this build reports crashes
        (which keeps them in crash_reports_dir), and so has the Crash reports page."""
        self.settings = settings
        self.reporting = reporting
        self.crash_reports_dir = crash_reports_dir
        self.page_classes = page_classes(reporting=reporting)
        self.categories = [Category(page.id, page.title) for page in self.page_classes]
        self.midi_devices = midi_devices
        self.directories = directories
        self.rom_dirs = list(rom_dirs)
        self.screenshots_dir = screenshots_dir
        self.resource_roots = resource_roots
        self._list_midi_devices = list_midi_devices
        super().__init__("Settings", size=WINDOW_SIZE)
        self.style.background_color = content_background
        self.move((200, 80))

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
