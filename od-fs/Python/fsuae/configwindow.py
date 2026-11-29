"""The configuration window, a first cut: a window per open configuration, with a sidebar of
categories (configsidebar.py) that shows each one's page, explicit settings marked with a button
that reverts them, and a bottom bar with Save (and Save as…, Revert to saved) and Start
(configbottombar.py). Prototype quality where the design is undecided."""

import logging
import os
from collections.abc import Callable

from app.dock import DOCK_HEIGHT
from app.filedialog import FileDialog
from app.launch import (
    ConfigurationFile,
    StartError,
    base_directory,
    start_configuration,
    start_problem,
)
from fsapp.surfaceapi.v1 import Keycode, KeyDown, Navigation, NavigationEvent
from fsemu.inputdeviceservice import InputDeviceService
from fsgui.heading import Heading
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.scrollarea import ScrollArea
from fsgui.spacer import Spacer
from fsgui.widget import Widget
from fsgui.windowmanager import get_client_size
from uae.config.basemodels import DEFAULT_MODEL_ID
from uae.config.configuration import (
    ConfigChange,
    Configuration,
    Edit,
    EditUnavailable,
    KeySet,
    Replace,
    port_device_key,
    port_mode_key,
)
from uae.config.files import Format, load_configuration, save_configuration
from uae.config.liveoperations import FLOPPY_DRIVES
from uae.config.problems import Problem, port_problems
from uae.config.settings import CD_MODELS, whdload_configuration

from fsuae import hardware
from fsuae.configbottombar import BottomBar
from fsuae.configrows import (
    ChipsetCompatibilityRow,
    CPUModelRow,
    FloppyDriveRow,
    FloppySpeedRow,
    HardDriveRow,
    MidiDevices,
    MidiRow,
    SettingRow,
    SoundBoardEntry,
    SoundBoardsRow,
    WHDLoadRow,
    WHDLoadVersionRow,
    detected_whdload_arguments,
)
from fsuae.configsidebar import CATEGORIES, Sidebar
from fsuae.gui.workspacewindow import WorkspaceWindow
from fsuae.machinebar import ColumnLabel, MachineBar
from fsuae.services.pathservice import PathService
from fsuae.services.settingsservice import SettingsService
from fsuae.summarypage import CDCard, FloppyCard, PortRow
from fsuae.whdload.runpreparation import whdload_versions

logger = logging.getLogger(__name__)

# What the open dialog offers.
CONFIGURATION_FILE_TYPE = ("FS-UAE configurations", "fs-uae;uae")

# High enough for the machine bar and the Floppies page with the live window's reason line (wrapped)
# and a message of two lines, and low enough for the first window to end above the session window at
# 1024x768 in fullscreen.
WINDOW_SIZE = (860, 548)

# How far down and right each window opened while others are open is from the one before.
CASCADE_STEP = 24

# Around the page beside the sidebar (top, right, bottom, left), and around the message line and
# the window's menu below it.
CONTENT_PADDING = (16, 24, 16, 24)
PROBLEM_BANNER_HEIGHT = 48

# Why some rows are disabled while the configuration is live (those of keys no live operation owns).
LIVE_WINDOW_REASON = "Greyed-out settings cannot be changed while the configuration is running."


class Page(Widget):
    """A category's page of settings (its id and title are the category's); it is explicit when any
    of its shown rows is."""

    id = ""
    title = ""
    gap = 8

    def __init__(self, window: "ConfigurationWindow") -> None:
        super().__init__()
        self.window = window
        self.config = window.config
        self.rows: list[SettingRow] = []
        VerticalLayout(gap=self.gap)
        self.create_rows()

    def create_rows(self) -> None:
        pass

    def add_row(self, row: SettingRow, *, hidden: bool = False) -> None:
        """Adds the row; a hidden row is made (and refreshed) but not shown, for a row that is
        temporarily left out of the window."""
        self.rows.append(row)
        row.fill()
        if hidden:
            row.set_hidden(True)

    def add_not_made_yet(self) -> None:
        """What a page not made yet shows: its title, and that there is nothing on it."""
        Heading(self.title)
        Label("Nothing here yet.")

    def is_marked(self) -> bool:
        """Whether the page's tab is marked: when one of its shown rows is."""
        return any(row.is_marked() for row in self.rows if not row.is_hidden())


class SummaryPage(Page):
    """The drives (summarypage.py's cards: the floppy drives, or the CD-ROM drive on the CD models)
    and the joystick ports."""

    id = "summary"
    title = "Summary"
    gap = 12

    def create_rows(self) -> None:
        self.drives_heading = ColumnLabel("Floppy drives")
        self.floppy_cards = [FloppyCard(self.config, self.window, drive) for drive in (0, 1)]
        self.cd_card = CDCard(self.config, self.window, 0)
        for card in (*self.floppy_cards, self.cd_card):
            self.add_row(card)
        # The extra gap above the second section.
        Spacer()
        ColumnLabel("Joystick ports")
        # Port 1 first, as on the Amiga.
        self.add_row(PortRow(self.config, self.window, 1))
        self.add_row(PortRow(self.config, self.window, 0))
        # A new base model can change the drives.
        self._subscription = self.config.subscribe(KeySet(), lambda _change: self.mark_stale())
        self.mark_stale()

    def on_refresh(self) -> None:
        cd = self.config.base_model.id in CD_MODELS
        self.drives_heading.set_text("CD-ROM drive" if cd else "Floppy drives")
        self.cd_card.set_hidden(not cd)
        for card in self.floppy_cards:
            card.set_hidden(cd)

    def destroy(self) -> None:
        self._subscription.close()
        super().destroy()


class HardDrivesPage(Page):
    id = "hd"
    title = "Hard drives"

    def create_rows(self) -> None:
        self.add_row(HardDriveRow(self.config, self.window, 0))
        self.add_row(WHDLoadRow(self.config, self.window, SettingsService.instance()))
        versions = whdload_versions(PathService.instance().resources_dir)
        self.add_row(WHDLoadVersionRow(self.config, self.window, versions))


class FloppiesPage(Page):
    id = "floppies"
    title = "Floppy drives"

    def create_rows(self) -> None:
        for drive in FLOPPY_DRIVES:
            self.add_row(FloppyDriveRow(self.config, self.window, drive))
        # The drives' sounds (DriveSoundRow) are left out for now.
        self.add_row(FloppySpeedRow(self.config, self.window))


class CPUPage(Page):
    id = "cpu"
    title = "CPU & RAM"

    def create_rows(self) -> None:
        # Temporarily hidden: the page is shown as one not made yet.
        self.add_row(CPUModelRow(self.config, self.window), hidden=True)
        self.add_not_made_yet()


class ChipsetPage(Page):
    id = "chipset"
    title = "ROM & chipset"

    def create_rows(self) -> None:
        # Temporarily hidden: the page is shown as one not made yet.
        self.add_row(ChipsetCompatibilityRow(self.config, self.window), hidden=True)
        self.add_not_made_yet()


class AudioPage(Page):
    id = "audio"
    title = "Audio"

    def create_rows(self) -> None:
        # Temporarily hidden.
        self.add_row(SoundBoardsRow(self.config, self.window, sound_boards()), hidden=True)
        self.add_row(MidiRow(self.config, self.window, midi_devices(), SettingsService.instance()))


class PlaceholderPage(Page):
    """A category whose page is not made yet: its title."""

    def __init__(self, window: "ConfigurationWindow", id: str, title: str) -> None:
        self.id = id
        self.title = title
        super().__init__(window)

    def create_rows(self) -> None:
        self.add_not_made_yet()


PAGE_CLASSES: dict[str, type[Page]] = {
    page.id: page
    for page in (SummaryPage, FloppiesPage, HardDrivesPage, CPUPage, ChipsetPage, AudioPage)
}


def sound_boards() -> list[SoundBoardEntry]:
    """The sound boards the window offers: not those for a bridgeboard (PCI, ISA), for now."""
    return [
        SoundBoardEntry(b.name, b.friendly_name)
        for b in hardware.list_sound_boards()
        if b.bus in ("zorro2", "zorro3", "clockport")
    ]


def midi_devices() -> MidiDevices:
    if not hardware.has_midi_devices():
        return MidiDevices(available=False, outputs=[])
    return MidiDevices(available=True, outputs=hardware.list_midi_output_devices())


class ConfigurationWindow(WorkspaceWindow):
    """A window for one open configuration. Several can be open; each edits its own configuration,
    which Start makes live (the configuration itself, no copy). While it is live, the window says
    so, only the rows of the live operations' keys take edits (requests to the session), and Edit a
    copy opens another window with a copy of it."""

    _windows: list["ConfigurationWindow"] = []

    def __init__(self, config: Configuration, file: ConfigurationFile | None = None) -> None:
        """file is the configuration's file identity (app/launch.py), shared: Save and Save As
        update it. With none, the configuration has no file and is unmodified as it is."""
        self.config = config
        self.file = file if file is not None else ConfigurationFile(saved_revision=config.revision)
        warnings = self.file.warnings
        super().__init__(self._make_title(), size=WINDOW_SIZE)
        self._place()

        VerticalLayout()
        # The model, its variant and the video standard, from edge to edge under the title bar.
        self.machine_bar = MachineBar(config, self).fill()
        body = Widget().expand().fill()
        with body, HorizontalLayout():
            self.sidebar = Sidebar(CATEGORIES).fill()
            # The page, scrolled when it is higher than the space.
            self.content_area = ScrollArea(padding=CONTENT_PADDING).expand().fill()
            with self.content_area:
                content = Widget()
        self.on(self.sidebar.selected, self._select_page)
        with content, VerticalLayout(gap=12):
            if warnings:
                Label(f"{len(warnings)} settings could not be read; see the log.").fill()
            # A refused edit's reason, and what Save or Start has to say.
            self.message = Label(wrap=True)
            self.message.set_hidden(True)
            self.pages: list[Page] = [
                PAGE_CLASSES[c.id](self)
                if c.id in PAGE_CLASSES
                else PlaceholderPage(self, c.id, c.label)
                for c in CATEGORIES
            ]
            for page in self.pages:
                page.fill()
        # Where the problem banner goes, taking its height from the content area.
        self.problem_banner = ProblemBanner().fill()
        self.problem_banner.set_hidden(True)
        self.bottom_bar = BottomBar(
            save=self.save,
            save_as=self.save_as,
            revert=self.revert_to_saved,
            start=self._start_clicked,
        ).fill()
        # While live: why rows are disabled, next to Save.
        self.live_reason = self.bottom_bar.reason_label

        # The configuration's problems that do not block Start, for the problem banner.
        self.warnings: list[Problem] = []
        devices = InputDeviceService.instance()
        self.on(devices.device_added, lambda _device: self.mark_stale())
        self.on(devices.device_removed, lambda _device: self.mark_stale())

        self._select_page(0)
        self._subscription = config.subscribe(KeySet.ALL, self._on_config_changed)
        self.mark_stale()
        self._windows.append(self)

    @classmethod
    def new(cls) -> "ConfigurationWindow":
        return cls(Configuration())

    @classmethod
    def open_file(cls, path: str) -> "ConfigurationWindow":
        loaded, format = load_configuration(path)
        config = loaded.configuration
        return cls(
            config, ConfigurationFile(path, format, config.revision, warnings=list(loaded.warnings))
        )

    @classmethod
    def find(cls, config: Configuration | None) -> "ConfigurationWindow | None":
        """The configuration's open window, if it has one."""
        return next((w for w in cls._windows if w.config is config and not w.is_destroyed()), None)

    @classmethod
    def unused_windows(cls) -> list["ConfigurationWindow"]:
        """The open windows that are unused (is_unused), oldest first."""
        return [w for w in cls._windows if not w.is_destroyed() and w.is_unused()]

    def is_unused(self) -> bool:
        """Whether the window has a new configuration with nothing set in it (or everything set
        reverted): no file identity, the default model, nothing explicit, and not live."""
        file = self.file
        config = self.config
        return (
            file.path is None
            and file.name is None
            and file.base_dir is None
            and config.live is None
            and config.base_model.id == DEFAULT_MODEL_ID
            and not config.explicit_options
            and not config.explicit_fs_settings
        )

    def _place(self) -> None:
        """Centred in the client area above the dock (between the host window's title bar and the
        dock), each window opened while others are open a step further down and right."""
        client_width, client_height = get_client_size()
        width, height = self.get_window_size()
        step = CASCADE_STEP * (len(self._windows) % 6)
        left = max((client_width - width) / 2, 0) + step
        top = max((client_height - DOCK_HEIGHT - height) / 2, 0) + step
        self.move_window((round(left), round(top)))

    def base_directory(self) -> str | None:
        """Where the configuration's relative paths are from: its file's directory, or else the
        one it was given."""
        return base_directory(self.file.path) if self.file.path else self.file.base_dir

    def _make_title(self) -> str:
        name = self.file.display_name()
        if self.config.live is not None:
            name += " (running)"
        modified = self.config.revision != self.file.saved_revision
        return f"{name} *" if modified else name

    def show_page(self, name: str) -> bool:
        """Shows the page with this id or title, as a press on its category does; False if there is
        none."""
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
        # The sidebar is all that takes the keys so far; Return starts when its focus ring is not
        # shown (Start is the default button).
        match event.value:
            case Navigation.UP:
                self.sidebar.move_focus(-1)
            case Navigation.DOWN:
                self.sidebar.move_focus(1)
            case Navigation.FIRST | Navigation.LAST:
                self.sidebar.focus_first_or_last(event.value == Navigation.LAST)
            case Navigation.ACCEPT if self.sidebar.has_focus_ring():
                self.sidebar.accept_focus()
            case Navigation.ACCEPT:
                self._start_clicked()
            case Navigation.BACK:
                self.sidebar.hide_focus_ring()
            case _:
                pass

    def on_key_down(self, event: KeyDown) -> None:
        if event.keycode == Keycode.SPACE and not event.repeat and self.sidebar.has_focus_ring():
            self.sidebar.accept_focus()

    def _on_config_changed(self, _change: ConfigChange) -> None:
        self.message.set_hidden(True)
        self.mark_stale()

    def on_refresh(self) -> None:
        self.sidebar.set_marks([p.is_marked() for p in self.pages])
        self.set_title(self._make_title())
        live = self.config.live is not None
        self.live_reason.set_text(self.config.check(Edit()) or LIVE_WINDOW_REASON if live else "")
        self.live_reason.set_hidden(not live)
        modified = self.config.revision != self.file.saved_revision
        self.bottom_bar.set_modified(modified and self.file.path is not None)
        problem = start_problem(self.config)
        self.bottom_bar.start_button.set_blocked(problem is not None)
        self.problem_banner.set_problem(problem.description if problem is not None else None)
        # REVIEW: Not shown yet: the problem banner is to show them.
        connected = [device.name for device in InputDeviceService.instance().devices]
        self.warnings = port_problems(self.config, connected)

    def show_message(self, text: str) -> None:
        self.message.set_text(text)
        self.message.set_hidden(False)
        # Where it shows, at the top of the page.
        self.content_area.scroll_to(0)

    def choose_file(
        self,
        on_accept: Callable[[str], None],
        *,
        file_type: tuple[str, str] | None = None,
        directory: str | None = None,
    ) -> None:
        FileDialog(
            self,
            on_accept=lambda dialog: on_accept(dialog.get_file()),
            file_type=file_type,
            directory=directory,
        ).show()

    def _start_clicked(self) -> None:
        if self.bottom_bar.start_button.enabled:
            self.start()

    def start(self) -> None:
        try:
            start_configuration(
                self.config,
                self.file.path,
                base_dir=self.base_directory(),
                file=self.file,
                front_end=True,
            )
        except StartError as e:
            self.show_message(e.description)

    def save(self) -> None:
        if self.file.path is None or self.file.format is None:
            self.save_as()
            return
        self._save_to(self.file.path, self.file.format)

    def save_as(self) -> None:
        def on_accept(dialog: FileDialog) -> None:
            path = dialog.get_file()
            if not path.lower().endswith(".fs-uae"):
                path += ".fs-uae"
            self._save_to(path, "fs-uae")

        FileDialog(self, on_accept=on_accept, save=True).show()

    def revert_to_saved(self) -> None:
        """Makes the configuration what its file has (as one edit, which a live configuration
        may refuse)."""
        path = self.file.path
        if path is None:
            return
        try:
            saved = load_configuration(path)[0].configuration
        except OSError as e:
            logger.error("Could not read %s: %s", path, e)
            self.show_message(f"Could not read {path}.")
            return
        replace = Replace(
            saved.base_model.id,
            tuple(saved.explicit_options),
            tuple(saved.explicit_fs_settings.items()),
        )
        try:
            self.config.apply(Edit.of(replace))
        except EditUnavailable as e:
            self.show_message(e.reason)
            return
        self.file.saved_revision = self.config.revision
        self.mark_stale()

    def _save_to(self, path: str, format: Format) -> None:
        try:
            save_configuration(self.config, path, format)
        except OSError as e:
            logger.error("Could not save %s: %s", path, e)
            return
        logger.info("Saved %s", path)
        self.file.path = path
        self.file.format = format
        not_saved = not_saved_in_uae_file(self.config) if format == "uae" else []
        if not_saved:
            # The file does not have what the window shows: still modified.
            them = "them" if len(not_saved) > 1 else "it"
            self.show_message(
                f"Not saved in the .uae file: {', '.join(not_saved)}. "
                f"Save as... keeps {them} in an .fs-uae file."
            )
        else:
            self.file.saved_revision = self.config.revision
        self.mark_stale()

    def destroy(self) -> None:
        # Here, not in on_close: a window can be destroyed without being closed.
        self._subscription.close()
        if self in self._windows:
            self._windows.remove(self)
        super().destroy()


class ProblemBanner(Widget):
    """The place of the banner for a configuration's problem, above the bottom bar.
    REVIEW: A stand-in until the banner is made: the blocking problem's text, plain."""

    def __init__(self) -> None:
        super().__init__(padding=(0, CONTENT_PADDING[1], 0, CONTENT_PADDING[3]))
        with VerticalLayout():
            Spacer().expand()
            self.label = Label()
            Spacer().expand()

    def calculate_min_height(self, width: float) -> float:
        return PROBLEM_BANNER_HEIGHT

    def set_problem(self, text: str | None) -> None:
        self.set_hidden(text is None)
        if text is not None and self.label.get_text() != text:
            self.label.set_text(text)


# What the FS-UAE settings are called where Save says that a .uae file cannot keep them.
FS_SETTING_NAMES = {
    port_device_key(0): "the port 0 device",
    port_mode_key(0): "the port 0 mode",
    port_device_key(1): "the port 1 device",
    port_mode_key(1): "the port 1 mode",
    "hard_drive_0": "the WHDLoad archive",
    "whdload_args": "the WHDLoad arguments",
    "whdload_version": "the WHDLoad version",
}


def not_saved_in_uae_file(config: Configuration) -> list[str]:
    """The names of the configuration's explicit FS-UAE settings, which a .uae file has no place
    for."""
    explicit = config.explicit_fs_settings
    return [name for key, name in FS_SETTING_NAMES.items() if key in explicit]


def new_configuration() -> None:
    """Opens a window with a new configuration."""
    ConfigurationWindow.new().show()


def open_configuration_dialog(parent: Widget) -> None:
    """Asks for a .fs-uae or .uae file and opens it in a configuration window."""

    def on_accept(dialog: FileDialog) -> None:
        path = dialog.get_file()
        try:
            ConfigurationWindow.open_file(path).show()
        except OSError as e:
            logger.error("Could not open %s: %s", path, e)

    FileDialog(parent, on_accept=on_accept, file_type=CONFIGURATION_FILE_TYPE).show()


def open_whdload_archive(
    path: str, in_place_of: ConfigurationWindow | None = None
) -> ConfigurationWindow:
    """Opens a new configuration for the WHDLoad archive in a window named after the archive (with
    no file: Save asks for one), shown and focused: where in_place_of was, which is closed, when
    given. The WHDLoad arguments are the ones detected from the archive, or none (and the reason is
    logged) when it is not a WHDLoad archive or cannot be read."""
    config = whdload_configuration(path, detected_whdload_arguments(path))
    file = ConfigurationFile(saved_revision=config.revision, name=os.path.basename(path))
    window = ConfigurationWindow(config, file)
    if in_place_of is not None:
        window.move(in_place_of.get_position())
        in_place_of.close()
    window.show()
    return window
