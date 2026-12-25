"""The configuration window's rows: each row shows a setting, is refreshed once in the next UI frame
after a change of the keys it shows, and turns a user's action into one edit of the configuration.
While the configuration is live, a row's controls are enabled while the store takes the row's edits
(the rows of the live operations' keys), and disabled otherwise; a row says that it is being changed
while one of its keys is requested, and shows a rejection's reason in the window's message line.
Only fsgui and uae are used here; what a row needs from FS-UAE's services is given to it."""

import logging
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import NamedTuple, Protocol

from fsgameutil.whdloadsupport import is_version
from fsgui.button import Button
from fsgui.checkbox import CheckBox
from fsgui.choice import Choice, ChoiceMenu
from fsgui.iconbutton import IconButton
from fsgui.item import Item, same_items
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.listview import ListView
from fsgui.menubutton import open_item_menu
from fsgui.signal import Signal
from fsgui.spacer import Spacer
from fsgui.textfield import TextField
from fsgui.widget import Widget
from uae.config.configuration import (
    Configuration,
    Edit,
    EditUnavailable,
    KeySet,
    Revert,
    RevertSetting,
    SettingKey,
    StoreKey,
)
from uae.config.configurationview import ConfigurationView
from uae.config.liveoperations import DRIVE_DISABLED
from uae.config.settings import (
    CHIPSET_COMPATIBILITIES,
    CPU_MODELS,
    GENERAL_MIDI_DEVICE_SETTING,
    MIDI_AUTO_GENERAL_MIDI,
    MIDI_AUTO_MT32,
    MIDI_CM32L,
    MIDI_DEFAULT_DEVICE,
    MIDI_MT32,
    MIDI_NONE,
    MT32_DEVICE_SETTING,
    WHDLOAD_VERSION_SETTING,
    FloppyDrive,
    FloppyDriveSettings,
    GlobalSettings,
    HardDrive,
    MidiDefaults,
    MidiOutput,
    SharedVolume,
    SoundBoards,
    SwapList,
    UAEOption,
    WHDLoadArguments,
    WHDLoadVersion,
    adds_preload,
    is_model_independent,
    whdload_archive_edit,
    whdload_preload,
)
from uae.config.volumes import SHARED_VOLUME, has_volume

from fsuae.adfviewer.adfviewerwindow import open_file as open_in_adf_viewer
from fsuae.alertservice import Alert
from fsuae.rp9.paths import media_name
from fsuae.startfolders import FileKind
from fsuae.whdload.runpreparation import (
    DEFAULT_WHDLOAD_VERSION,
    WHDLoadRunError,
    detect_whdload_arguments,
)

logger = logging.getLogger(__name__)

LABEL_WIDTH = 100

# The image a floppy row's insertion is checked with.
INSERT_PROBE = "Disk.adf"

# The last item of Insert's menu of the swap list's disks.
CHOOSE_FILE_TEXT = "Choose file…"

# The eject buttons' icon.
EJECT_ICON = "Widgets/eject.svg"

# The floppy rows' Inspect button's icon.
INSPECT_ICON = "Widgets/inspect.svg"

# The width of the buttons that open a file picker, the same in each drive row, so that the file
# names' fields line up.
FILE_BUTTON_WIDTH = 92

# What a row says while one of its keys is requested.
REQUESTED_TEXT = "Changing"


class Setting(Protocol):
    @property
    def keys(self) -> KeySet: ...
    def is_explicit(self, config: Configuration) -> bool: ...
    def revert_edit(self, config: Configuration) -> Edit: ...


class RowWindow(Protocol):
    def show_message(self, text: str) -> None: ...

    def report_error(self, alert: Alert) -> None:
        """Reports an error in answer to what the user did in the window, such as an image the
        ADF Viewer cannot open (ErrorReports.report)."""
        ...

    def choose_file(
        self,
        on_accept: Callable[[str], None],
        *,
        kind: FileKind,
        file_type: tuple[str, str] | None = None,
        directory: str | None = None,
    ) -> None:
        """Asks the user for a file of this kind to open, and calls on_accept with its path if one
        is chosen. file_type is the type of file offered (its name and its extensions, separated by
        semicolons), directory the folder the dialog starts in instead of the kind's start folder
        (start_folder)."""
        ...

    def base_directory(self) -> str | None:
        """Where the configuration's relative paths are from, or None."""
        ...


class WideLabel(Label):
    """A label at least this wide (Label does not use set_min_width)."""

    def __init__(self, text: str, width: float) -> None:
        super().__init__(text)
        self._width = width

    def calculate_min_width(self) -> float:
        return max(super().calculate_min_width(), self._width)


class SettingRow(Widget):
    """A row with a setting's label, its controls and, while the setting is marked explicit, a
    button that makes it implicit again (the model's value)."""

    # The other keys the row shows.
    display_keys = KeySet()
    # Whether a control expands to the row's width (else the controls keep their own widths, and the
    # Default button is at the row's end).
    expanding = False
    # Whether the row shows its status in its status label, and its Default button while it is
    # marked (a card shows its status its own way, show_status, and has no Default button).
    shows_status_and_default = True

    def __init__(
        self, config: Configuration, setting: Setting, window: RowWindow, label: str
    ) -> None:
        super().__init__()
        self.config = config
        self.setting = setting
        self.window = window
        # While live: that the row is being changed, or why it takes no edits.
        self.status_label: Label
        self.revert_button: Button
        # What the row says of its status now (status_text).
        self.status = ""
        self.create_layout(label)
        # Each key's rejection reason last shown in the window's message line.
        self._rejections: dict[StoreKey, str] = {}
        keys = setting.keys.union(self.display_keys)
        # Through a view, which also hears what a report of the configuration's launch changes:
        # what the session has decides which edits the store takes.
        self._view = ConfigurationView()
        self._view.follow(config)
        self._subscription = self._view.subscribe(keys, lambda _change: self.mark_stale())
        self.mark_stale()

    def create_layout(self, label: str) -> None:
        """The row's widgets: by default its label, its controls (create_controls), the status label
        and the Default button, in a line. A row that shows neither (shows_status_and_default) still
        makes them, hidden."""
        with HorizontalLayout(gap=8):
            WideLabel(label, LABEL_WIDTH)
            self.create_controls()
            self.status_label = Label("")
            self.status_label.set_hidden(True)
            if not self.expanding:
                Spacer().expand()
            self.revert_button = Button("Default").on_activate(self._revert)

    def create_controls(self) -> None:
        pass

    def row_controls(self) -> list[Widget]:
        """The controls create_controls made that act on the setting."""
        return []

    def controls(self) -> list[Widget]:
        return [*self.row_controls(), self.revert_button]

    def probe_edit(self) -> Edit:
        """An edit like the row's, checked to enable its controls: by default, one of every key the
        row's setting has."""
        keys = self.setting.keys
        return Edit.of(
            *(Revert(key) for key in sorted(keys.options | keys.option_prefixes)),
            *(RevertSetting(key) for key in sorted(keys.settings)),
        )

    def destroy(self) -> None:
        self._subscription.close()
        self._view.follow(None)
        super().destroy()

    def is_explicit(self) -> bool:
        return self.setting.is_explicit(self.config)

    def is_marked(self) -> bool:
        """Whether the row shows its setting as explicit, with its Default button (and marks its
        page): when it is explicit, unless it is made of model-independent options."""
        return self.is_explicit() and not is_model_independent(self.setting.keys)

    def _revert(self) -> None:
        self.apply_edit(self.setting.revert_edit(self.config))

    def apply_edit(self, edit: Edit) -> None:
        """Applies a user's action; a refused edit changes nothing, and its reason is shown."""
        try:
            self.config.apply(edit)
        except EditUnavailable as e:
            # Info, not debug (which the log leaves out): the headless picker test counts these
            # (od-fs/tests/configreport/test_floppies_tab_runs.py).
            logger.info("Edit %r refused: %s", edit, e.reason)
            self.window.show_message(e.reason)

    def on_refresh(self) -> None:
        reason = self.config.check(self.probe_edit())
        controls = self.controls()
        if reason is None:
            for control in controls:
                control.set_enabled(True)
        self.revert_button.set_hidden(not (self.shows_status_and_default and self.is_marked()))
        self.refresh_controls()
        if reason is not None:
            for control in controls:
                control.set_enabled(False)
        self._show_rejections()
        # The reasons every row has (no report yet) are the window's.
        if reason is not None and reason == self.config.check(Edit()):
            reason = None
        status = self.status_text(reason)
        self.status = status
        self.status_label.set_text(status)
        self.status_label.set_hidden(not (self.shows_status_and_default and status))
        self.show_status(status)

    def show_status(self, status: str) -> None:
        """Shows status_text's text, in a row that does not show its status label."""

    def refresh_controls(self) -> None:
        """Shows the configuration's values in the row's controls (refresh_controls may disable
        some; the row disables them all while the store refuses its edits)."""

    def live_keys(self) -> list[StoreKey]:
        """The keys whose live status and rejections the row shows: those it edits."""
        keys = self.setting.keys
        return [*sorted(keys.options), *(SettingKey(key) for key in sorted(keys.settings))]

    def is_requested(self) -> bool:
        return any(self._view.status(key) == "requested" for key in self.live_keys())

    def status_text(self, reason: str | None) -> str:
        """What the row says next to its controls: REQUESTED_TEXT while one of its keys is
        requested, else nothing. reason is why the store refuses the row's edits, unless the window
        shows it (rows with reasons of their own show them)."""
        return REQUESTED_TEXT if self.is_requested() else ""

    def _show_rejections(self) -> None:
        """Shows a key's rejection reason in the window's message line once, when it is new."""
        for key in self.live_keys():
            rejection = self._view.rejection_reason(key)
            if rejection and rejection != self._rejections.get(key, ""):
                self.window.show_message(rejection)
            self._rejections[key] = rejection


class FloppyRow(SettingRow):
    """A floppy drive's image (the Simple page's DF0 and DF1). Insert offers the swap list's disks
    when the configuration has a swap list. Inspect opens the image in the ADF Viewer, also while
    live. While live, the row says "Inserting" or "Ejecting" while the image is requested, or why
    the drive takes no image."""

    expanding = True
    # Insert's menu of the swap list's disks, once opened.
    insert_menu: ChoiceMenu | None = None

    def __init__(
        self, config: Configuration, window: RowWindow, drive: int, setting: Setting | None = None
    ) -> None:
        """setting is what the row reverts and marks explicit, by default the drive's image."""
        self.drive = FloppyDrive(drive)
        super().__init__(config, setting or self.drive, window, f"DF{drive}:")

    def create_controls(self) -> None:
        self.name_label = TextField("").expand()
        self.insert_button = Button("Insert…").on_activate(self._insert)
        self.insert_button.set_min_width(FILE_BUTTON_WIDTH)
        self.eject_button = IconButton(EJECT_ICON, tooltip="Eject").on_activate(self._eject)
        # Not a row control: the viewer only reads, so Inspect works also while the row takes no
        # edits.
        self.inspect_button = IconButton(
            INSPECT_ICON, tooltip="Inspect in the ADF Viewer"
        ).on_activate(self._inspect)
        self.inspect_button.name = f"inspect-df{self.drive.drive}"

    def row_controls(self) -> list[Widget]:
        return [self.insert_button, self.eject_button]

    def probe_edit(self) -> Edit:
        return self.drive.edit(self.config, INSERT_PROBE)

    def _insert(self) -> None:
        self.offer_insert(
            self.insert_button, lambda: self.window.choose_file(self.picker(), kind=FileKind.FLOPPY)
        )

    def offer_insert(self, anchor: Widget, choose_file: Callable[[], None]) -> None:
        """Insert: with a swap list, a menu below anchor of its disks by name, then "Choose
        file…", which calls choose_file (the file picker); without one, choose_file at once. A disk
        chosen is inserted as a file the picker answers is (picker), for the launch the
        configuration had when the menu opened."""
        self.insert_menu = None
        disks = SwapList().get(self.config)
        if not disks:
            choose_file()
            return
        answer = self.picker()
        base_dir = self.window.base_directory()
        items = [Item(media_name(disk, base_dir), data=disk) for disk in disks]
        items.append(Item(CHOOSE_FILE_TEXT))

        def chosen(index: int) -> None:
            disk: str | None = items[index].data
            if disk is None:
                choose_file()
            else:
                answer(disk)

        self.insert_menu = open_item_menu(anchor, items, chosen)

    def picker(self) -> Callable[[str], None]:
        """What a file picker opened now does with the path it answers: it inserts the image, or
        nothing (with a message) when the configuration's launch, or none, has changed by then."""
        live = self.config.live

        def answer(path: str) -> None:
            if self.config.live is not live:
                logger.info("DF%d: %s chosen after a Start, not inserted", self.drive.drive, path)
                self.window.show_message(
                    f"{os.path.basename(path)} was not inserted: the configuration was started "
                    "while the file was being chosen."
                )
                return
            self.insert(path)

        return answer

    def insert(self, path: str) -> None:
        """Inserts the image the file picker answered."""
        self.apply_edit(self.drive.edit(self.config, path))

    def _eject(self) -> None:
        self.apply_edit(self.drive.edit(self.config, ""))

    def _inspect(self) -> None:
        path = self.drive.get(self.config)
        base_dir = self.window.base_directory()
        if base_dir is not None:
            path = os.path.join(base_dir, path)
        open_in_adf_viewer(path, self.window.report_error)

    def refresh_controls(self) -> None:
        _show_file(
            self.drive.get(self.config),
            "Empty",
            self.name_label,
            self.eject_button,
            self.window.base_directory(),
        )
        self.inspect_button.set_enabled(bool(self.drive.get(self.config)))

    def status_text(self, reason: str | None) -> str:
        return self.drive.status_text(self._view, super().status_text(reason) or reason or "")


class FloppyDriveRow(FloppyRow):
    """A floppy drive on the Floppies tab: its image, its type (or disabled) and write protection.
    Disabling an occupied drive ejects it first, in the same edit."""

    TYPES = (
        (DRIVE_DISABLED, "Disabled"),
        ("0", '3.5" DD'),
        ("1", '3.5" HD'),
        ("2", '5.25" (40)'),
        ("7", '5.25" (80)'),
        ("3", '3.5" ESCOM'),
    )

    def __init__(self, config: Configuration, window: RowWindow, drive: int) -> None:
        self.settings = FloppyDriveSettings(drive)
        super().__init__(config, window, drive, self.settings)

    def create_controls(self) -> None:
        # Why the drive takes no image now ("" when it does).
        self._insert_reason = ""
        with VerticalLayout(gap=8).expand():
            with HorizontalLayout(gap=8).fill():
                super().create_controls()
            with HorizontalLayout(gap=8).fill():
                self.type_choice = Choice(self._type_items(""), controlled=True)
                self.on(self.type_choice.selected, self._type_selected)
                self.write_protect_check_box = CheckBox("Write-protected", controlled=True)
                self.on(self.write_protect_check_box.toggled, self._write_protect_toggled)

    def row_controls(self) -> list[Widget]:
        return [*super().row_controls(), self.type_choice, self.write_protect_check_box]

    def probe_edit(self) -> Edit:
        # The drive's type, which the store takes also when the drive takes no image.
        return self.drive.enable_edit(self.config, self.drive.drive_type(self.config))

    def _type_items(self, drive_type: str) -> list[Item]:
        items = [Item(name, data=value) for value, name in self.TYPES]
        if drive_type not in [value for value, _ in self.TYPES]:
            items.append(Item(f"Type {drive_type}", data=drive_type))
        return items

    def _type_selected(self, index: int) -> None:
        drive_type: str = self.type_choice.item_data(index)
        if drive_type != self.drive.drive_type(self.config):
            self.apply_edit(self.drive.type_edit(self.config, drive_type))

    def _write_protect_toggled(self) -> None:
        protected = not self.settings.is_write_protected(self.config)
        self.apply_edit(self.settings.write_protection_edit(self.config, protected))

    def refresh_controls(self) -> None:
        super().refresh_controls()
        drive_type = self.drive.drive_type(self.config)
        _show_choice(self.type_choice, self._type_items(drive_type), drive_type)
        self.write_protect_check_box.set_checked(self.settings.is_write_protected(self.config))
        self.write_protect_check_box.set_enabled(drive_type != DRIVE_DISABLED)
        insert_reason = self.config.check(self.drive.edit(self.config, INSERT_PROBE))
        self.insert_button.set_enabled(insert_reason is None)
        if insert_reason == self.config.check(Edit()):
            insert_reason = None
        self._insert_reason = insert_reason or ""

    def status_text(self, reason: str | None) -> str:
        return super().status_text(reason or self._insert_reason or None)


class HardDriveRow(SettingRow):
    """A hard drive: a WHDLoad archive (more kinds of hard drives to come)."""

    expanding = True

    def __init__(self, config: Configuration, window: RowWindow, drive: int) -> None:
        self.drive = HardDrive(drive)
        super().__init__(config, self.drive, window, f"DH{drive}:")

    def create_controls(self) -> None:
        self.name_label = TextField("").expand()
        self.choose_button = Button("Choose…").on_activate(self._choose)
        self.choose_button.set_min_width(FILE_BUTTON_WIDTH)
        self.remove_button = IconButton(EJECT_ICON, tooltip="Remove").on_activate(self._remove)

    def row_controls(self) -> list[Widget]:
        return [self.choose_button, self.remove_button]

    def _choose(self) -> None:
        self.window.choose_file(self._chosen, kind=FileKind.HARD_DRIVE)

    def _chosen(self, path: str) -> None:
        if self.drive.drive == 0 and path.lower().endswith(".lha"):
            arguments = detected_whdload_arguments(path)
            self.apply_edit(whdload_archive_edit(self.config, path, arguments))
        elif self.drive.drive == 0:
            # Another kind of drive: no WHDLoad game (an earlier archive's arguments go).
            self.apply_edit(
                Edit.combine(
                    self.drive.edit(self.config, path), WHDLoadArguments().revert_edit(self.config)
                )
            )
        else:
            self.apply_edit(self.drive.edit(self.config, path))

    def _remove(self) -> None:
        self.apply_edit(
            Edit.combine(
                self.drive.revert_edit(self.config), WHDLoadArguments().revert_edit(self.config)
            )
        )

    def refresh_controls(self) -> None:
        _show_file(self.drive.get(self.config), "None", self.name_label, self.remove_button)


class OptionChoiceRow(SettingRow):
    """A choice of a UAE option's values; a value the choices do not have is shown as it is."""

    def __init__(
        self,
        config: Configuration,
        window: RowWindow,
        key: str,
        label: str,
        choices: Sequence[tuple[str, str]],
    ) -> None:
        self.option = UAEOption(key)
        self.choices = choices
        super().__init__(config, self.option, window, label)

    def create_controls(self) -> None:
        self.choice = Choice(self._items(""), controlled=True)
        self.on(self.choice.selected, self._selected)

    def row_controls(self) -> list[Widget]:
        return [self.choice]

    def _items(self, value: str) -> list[Item]:
        items = [Item(name, data=data) for data, name in self.choices]
        if value not in [data for data, _ in self.choices]:
            items.append(Item(value, data=value))
        return items

    def _selected(self, index: int) -> None:
        value: str = self.choice.item_data(index)
        if value != self.option.get(self.config):
            self.apply_edit(self.option.edit(self.config, value))

    def refresh_controls(self) -> None:
        value = self.option.get(self.config)
        _show_choice(self.choice, self._items(value), value)


class FloppySpeedRow(OptionChoiceRow):
    """The floppy drives' emulation speed."""

    SPEEDS = (
        ("100", "100% (compatible)"),
        ("200", "200%"),
        ("400", "400%"),
        ("800", "800%"),
        ("0", "Turbo"),
    )

    def __init__(self, config: Configuration, window: RowWindow) -> None:
        super().__init__(config, window, "floppy_speed", "Floppy speed:", self.SPEEDS)


class DriveSoundRow(OptionChoiceRow):
    """A floppy drive's sound."""

    SOUNDS = (("0", "No sound"), ("1", "A500 (built-in)"))

    def __init__(self, config: Configuration, window: RowWindow, drive: int) -> None:
        self.drive = drive
        super().__init__(config, window, f"floppy{drive}sound", f"DF{drive} sound:", self.SOUNDS)


class CPUModelRow(OptionChoiceRow):
    """The CPU (no live operation: greyed out while running)."""

    def __init__(self, config: Configuration, window: RowWindow) -> None:
        super().__init__(config, window, "cpu_model", "CPU:", [(m, m) for m in CPU_MODELS])


class ChipsetCompatibilityRow(OptionChoiceRow):
    """The chipset compatibility (no live operation: greyed out while running)."""

    def __init__(self, config: Configuration, window: RowWindow) -> None:
        choices = [(c, c) for c in CHIPSET_COMPATIBILITIES]
        super().__init__(config, window, "chipset_compatible", "Chipset compatibility:", choices)


def _show_choice(choice: Choice, items: list[Item], value: str) -> None:
    """Shows the value in the choice, with these items (which have it)."""
    if not same_items(items, choice.items):
        choice.set_items(items)
    index = choice.find_index_by_data(value)
    assert index is not None, value
    choice.set_index(index)


def _show_file(
    path: str,
    empty_text: str,
    label: TextField,
    empty_button: Widget,
    base_dir: str | None = None,
) -> None:
    """Shows a drive's file name (a package path's entry's name; relative paths are from base_dir)
    or empty_text, and enables the button that empties the drive while it has a file."""
    label.set_text(media_name(path, base_dir) if path else empty_text)
    empty_button.set_enabled(bool(path))


class SoundBoardEntry(NamedTuple):
    """A sound board the row offers: its name, as in its options, and the name shown."""

    name: str
    friendly_name: str


class BoardList(ListView):
    """The sound boards in the configuration."""

    def calculate_min_width(self) -> float:
        return 220

    def calculate_min_height(self, width: float) -> float:
        return 4 * self.item_height + 2

    def set_boards(self, boards: list[SoundBoardEntry]) -> None:
        items = [Item(board.friendly_name, data=board.name) for board in boards]
        if same_items(items, self.items):
            return
        self.items = []
        for item in items:
            self.add_item(item)
        if self.index is not None and self.index >= len(self.items):
            self.index = 0
        self.refresh()

    def get_selected(self) -> str | None:
        if self.index is None or self.index >= len(self.items):
            return None
        name: str = self.items[self.index].data
        return name


class SoundBoardsRow(SettingRow):
    """The configuration's sound boards, with a choice of the boards to add."""

    def __init__(
        self, config: Configuration, window: RowWindow, boards: Sequence[SoundBoardEntry]
    ) -> None:
        self.friendly_names = {board.name: board.friendly_name for board in boards}
        self.boards = SoundBoards([board.name for board in boards])
        super().__init__(config, self.boards, window, "Sound boards:")

    def create_controls(self) -> None:
        self.list = BoardList()
        with VerticalLayout(gap=8):
            items = [Item(self.friendly_names[n], data=n) for n in self.boards.board_names]
            self.add_choice = Choice(items)
            # The Add button depends on the board chosen.
            self.on(self.add_choice.selected, lambda _index: self.mark_stale())
            with HorizontalLayout(gap=8):
                self.add_button = Button("Add").on_activate(self._add)
                self.remove_button = Button("Remove").on_activate(self._remove)

    def row_controls(self) -> list[Widget]:
        return [self.add_choice, self.add_button, self.remove_button]

    def _add(self) -> None:
        name: str = self.add_choice.item_data(self.add_choice.index)
        self.apply_edit(self.boards.add_edit(self.config, name))

    def _remove(self) -> None:
        name = self.list.get_selected()
        if name is not None:
            self.apply_edit(self.boards.remove_edit(self.config, name))

    def refresh_controls(self) -> None:
        present = self.boards.get(self.config)
        self.list.set_boards([SoundBoardEntry(n, self.friendly_names[n]) for n in present])
        selected = self.add_choice.item_data(self.add_choice.index)
        # Every sound board is single only: a board in the list is not added again.
        self.add_button.set_enabled(selected not in present)
        self.remove_button.set_enabled(bool(present))


def detected_whdload_arguments(path: str) -> str:
    """The WHDLoad arguments detected from a WHDLoad archive (detect_whdload_arguments), or "" (and
    why, logged) when it is not one or cannot be read."""
    try:
        return detect_whdload_arguments(path)
    except (WHDLoadRunError, OSError) as e:
        logger.warning("No WHDLoad arguments for %s: %s", path, e)
        return ""


class WHDLoadRow(SettingRow):
    """The WHDLoad game on DH0 that the configuration boots: the slave and WHDLoad's arguments, as
    FS-UAE Launcher's whdload_args, applied on Return or when focus leaves the field (emptied: no
    WHDLoad game). Detect fills them in again from the archive. Shows when PRELOAD is added to
    them (unless the global whdload_preload is 0). There must be a DH0."""

    display_keys = HardDrive(0).keys
    expanding = True

    def __init__(self, config: Configuration, window: RowWindow, settings: GlobalSettings) -> None:
        self.arguments = WHDLoadArguments()
        self.settings = settings
        super().__init__(config, self.arguments, window, "WHDLoad:")

    def create_controls(self) -> None:
        self.field = TextField(
            "", editable=True, controlled=True, placeholder="Not started with WHDLoad"
        ).expand()
        self.on(self.field.edited, self._edited)
        self.preload_label = Label("+ PRELOAD")
        self.detect_button = Button("Detect").on_activate(self._detect)
        self.detect_button.set_min_width(FILE_BUTTON_WIDTH)

    def row_controls(self) -> list[Widget]:
        return [self.field, self.detect_button]

    def _edited(self, text: str) -> None:
        text = text.strip()
        if text != self.arguments.get(self.config):
            self.apply_edit(self.arguments.edit(self.config, text))
        # An edit refused, or the same, shows the configuration's value again.
        self.field.set_text(self.arguments.get(self.config))

    def _detect(self) -> None:
        path = HardDrive(0).get(self.config)
        base_dir = self.window.base_directory()
        if base_dir is not None:
            # An absolute path stays as it is.
            path = os.path.join(base_dir, path)
        arguments = detected_whdload_arguments(path)
        if not arguments:
            self.window.show_message(
                f"No WHDLoad slave found in {os.path.basename(path)} (see the log file)"
            )
            return
        self.apply_edit(self.arguments.edit(self.config, arguments))

    def refresh_controls(self) -> None:
        arguments = self.arguments.get(self.config)
        self.field.set_text(arguments)
        has_drive = bool(HardDrive(0).get(self.config))
        self.field.set_enabled(has_drive)
        self.detect_button.set_enabled(has_drive)
        self.preload_label.set_hidden(not adds_preload(arguments, whdload_preload(self.settings)))


class SharedVolumeRow(SettingRow):
    """Whether the configuration mounts the Shared folder as the volume Shared: when it starts,
    after its other hard drives (shared_volume = 1, SharedVolume). A configuration that mounts a
    volume called Shared of its own keeps it: the row says so while the box is checked."""

    display_keys = KeySet.of(
        options=("filesystem", "filesystem2", "hardfile", "hardfile2"),
        option_prefixes=("uaehf",),
    )

    def __init__(self, config: Configuration, window: RowWindow) -> None:
        self.shared_volume = SharedVolume()
        super().__init__(config, self.shared_volume, window, "Shared volume:")

    def create_controls(self) -> None:
        self.check_box = CheckBox("Mount the Shared folder as Shared:", controlled=True)
        self.on(self.check_box.toggled, self._toggled)

    def row_controls(self) -> list[Widget]:
        return [self.check_box]

    def _toggled(self) -> None:
        on = not self.shared_volume.get(self.config)
        self.apply_edit(self.shared_volume.edit(self.config, on))

    def has_own_shared_volume(self) -> bool:
        return has_volume(self.config.explicit_options, SHARED_VOLUME)

    def refresh_controls(self) -> None:
        self.check_box.set_checked(self.shared_volume.get(self.config))

    def status_text(self, reason: str | None) -> str:
        text = super().status_text(reason)
        if not text and self.shared_volume.get(self.config) and self.has_own_shared_volume():
            return "This configuration has a Shared volume of its own, which it keeps"
        return text


class FollowedSettings(Protocol):
    """The global settings, which a row follows (such as the outputs the Auto MIDI outputs stand
    for); changed is emitted with a setting's key when it changes."""

    changed: Signal[[str]]

    def get(self, key: str) -> str: ...


def whdload_version_item(version: str) -> Item:
    """A WHDLoad version to choose, marked when it is not a version."""
    if not is_version(version):
        return Item(f"{version} (not a WHDLoad version)", data=version)
    return Item(version, data=version)


class WHDLoadVersionRow(SettingRow):
    """The WHDLoad version the WHDLoad game on DH0 runs with: Default (the global setting's version,
    else FS-UAE's, followed as the setting changes) until one is chosen, or one of the versions
    (newest first). A version that is not one of them (from FS-UAE Launcher's configurations) is
    shown as it is. There must be a DH0."""

    display_keys = HardDrive(0).keys

    def __init__(
        self,
        config: Configuration,
        window: RowWindow,
        versions: Sequence[str],
        settings: FollowedSettings,
    ) -> None:
        self.version = WHDLoadVersion()
        self.versions = list(versions)
        self.settings = settings
        super().__init__(config, self.version, window, "WHDLoad version:")
        self.on(settings.changed, self._setting_changed)

    def _setting_changed(self, key: str) -> None:
        if key == WHDLOAD_VERSION_SETTING:
            self.mark_stale()

    def create_controls(self) -> None:
        self.choice = Choice([], controlled=True)
        self.on(self.choice.selected, self._selected)

    def row_controls(self) -> list[Widget]:
        return [self.choice]

    def _items(self, version: str) -> list[Item]:
        default = self.settings.get(WHDLOAD_VERSION_SETTING) or DEFAULT_WHDLOAD_VERSION
        items = [
            Item(f"Default ({default})", data=""),
            *(whdload_version_item(v) for v in reversed(self.versions)),
        ]
        if version and version not in self.versions:
            items.append(whdload_version_item(version))
        return items

    def _selected(self, index: int) -> None:
        version: str = self.choice.item_data(index)
        if version == self.version.get(self.config):
            return
        if version:
            self.apply_edit(self.version.edit(self.config, version))
        else:
            self.apply_edit(self.version.revert_edit(self.config))

    def refresh_controls(self) -> None:
        version = self.version.get(self.config)
        _show_choice(self.choice, self._items(version), version)
        self.choice.set_enabled(bool(HardDrive(0).get(self.config)))


@dataclass(frozen=True)
class MidiDevices:
    """The host's MIDI output devices, and whether FS-UAE can use any (built with PortMidi)."""

    available: bool
    outputs: list[str]


def midi_output_name(output: str) -> str:
    """What an output is called: the built-in synthesizers by name, and a device by its own."""
    if output == MIDI_MT32:
        return "Built-in MT-32 emulation"
    if output == MIDI_CM32L:
        return "Built-in CM-32L emulation"
    if output in ("", MIDI_NONE):
        return "None"
    if output == MIDI_DEFAULT_DEVICE:
        return "Default MIDI device"
    return output


def midi_device_items(devices: MidiDevices) -> list[Item]:
    """The host's MIDI output devices to choose from, or why there are none (disabled)."""
    if not devices.available:
        return [_disabled_item("No MIDI devices (FS-UAE built without PortMidi)")]
    if not devices.outputs:
        return [_disabled_item("No MIDI output devices found")]
    return [Item(device, data=device) for device in devices.outputs]


def with_missing_output(items: list[Item], output: str) -> list[Item]:
    """The items, with the shown output as not found when it is none of them."""
    if output in [item.data for item in items]:
        return items
    return [*items, Item(f"{midi_output_name(output)} (not found)", data=output)]


def midi_output_items(output: str, devices: MidiDevices, auto: MidiDefaults) -> list[Item]:
    """What a configuration's MIDI output can be, with the shown output: None, the Auto outputs
    (showing the outputs they stand for), the built-in synthesizers and the devices."""
    items = [
        Item("None", data=""),
        Item(f"Auto MT-32 ({midi_output_name(auto.mt32)})", data=MIDI_AUTO_MT32),
        Item(
            f"Auto General MIDI ({midi_output_name(auto.general_midi)})",
            data=MIDI_AUTO_GENERAL_MIDI,
        ),
        Item(midi_output_name(MIDI_MT32), data=MIDI_MT32),
        Item(midi_output_name(MIDI_CM32L), data=MIDI_CM32L),
        *midi_device_items(devices),
    ]
    return with_missing_output(items, output)


class MidiRow(SettingRow):
    """Where MIDI from the serial port goes: nowhere, an Auto output (the output the global settings
    choose for MT-32 or General MIDI music, shown and followed as they change), a built-in
    synthesizer or a MIDI device."""

    def __init__(
        self,
        config: Configuration,
        window: RowWindow,
        devices: MidiDevices,
        settings: FollowedSettings,
    ) -> None:
        self.midi = MidiOutput()
        self.devices = devices
        self.settings = settings
        super().__init__(config, self.midi, window, "MIDI output:")
        self.on(settings.changed, self._setting_changed)

    def _setting_changed(self, key: str) -> None:
        if key in (MT32_DEVICE_SETTING, GENERAL_MIDI_DEVICE_SETTING):
            self.mark_stale()

    def create_controls(self) -> None:
        self.choice = Choice(self._items(""), controlled=True)
        self.on(self.choice.selected, self._selected)

    def row_controls(self) -> list[Widget]:
        return [self.choice]

    def _items(self, output: str) -> list[Item]:
        return midi_output_items(output, self.devices, MidiDefaults.from_settings(self.settings))

    def _selected(self, index: int) -> None:
        output = self.choice.item_data(index)
        if output is not None:
            self.apply_edit(self.midi.edit(self.config, output))

    def refresh_controls(self) -> None:
        output = self.midi.get(self.config)
        _show_choice(self.choice, self._items(output), output)


def _disabled_item(text: str) -> Item:
    return Item(text, data=None).set_enabled(False)
