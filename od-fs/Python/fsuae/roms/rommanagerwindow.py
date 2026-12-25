"""The ROM manager: a window that lists the ROMs FS-UAE has, by kind of ROM (the base models'
Kickstart ROMs, and the MT-32 and CM-32L ROMs) and by scanned folder, and that adds ROMs in two
ways. Importing copies the ROMs in files, zip archives and folders into the ROMs folder
(ROMService.import_files): the import strip at the top takes them, dropped on it or chosen with its
buttons. Scanning keeps the files where they are and scans their folder from then on
(ROMService.add_folder): the sidebar's Scanned folders section takes a folder, dropped on it or
chosen with Add folder…. Both apply at once; there is nothing to confirm. One window at most. Sizes
are design units.

While a file is dragged over the window, only the two drop targets take it: the main area is faded,
and a drop anywhere else does nothing. What is dragged (how many files, whether they are folders) is
not known before the drop (SDL gives the paths only then), so a file dropped on Scanned folders is
refused after the drop, with a line that says so.

A missing ROM is shown neutral, unless an open configuration needs it (fsuae/openconfigurations.py,
all of them, the running one too): then it is shown as a warning, its row marked and naming the
configurations, the kind's status line says how many needed ROMs are missing, and opening the
manager scrolls the first of them into view. The dock's ROMs tile is in the warning state while
there is one (needed_missing_roms, app/kickstarthint.py)."""

import logging
import os
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

import _fsapp
from app.filedialog import FileDialog
from fsapp.api.surface.v1 import Keycode, KeyDown, Navigation, NavigationEvent
from fsapp.timerservice import TimerService
from fsgui.button import BaseButton, Button
from fsgui.font import Font
from fsgui.image import Image
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.path import Path
from fsgui.scale import get_scale
from fsgui.scrollarea import ScrollArea
from fsgui.signal import Signal
from fsgui.spacer import Spacer
from fsgui.theme import CONTROL_RADIUS
from fsgui.types import PaddingParam, TColour
from fsgui.widget import Widget
from fsgui.window import Window
from fsgui.windowmanager import get_client_size
from uae.config.basemodels import base_models
from uae.config.roms import ListedRom, listed_roms, needs_model_roms
from uae.config.settings import (
    MIDI_CM32L,
    MIDI_MT32,
    MidiDefaults,
    MidiOutput,
    resolve_midi_output,
)

from fsuae import hardware, mt32warning, openconfigurations
from fsuae.alertservice import Alert, Scope, Severity
from fsuae.configsidebar import Category, SidebarItem, find_image
from fsuae.filemanager import open_directory
from fsuae.gui.alertcards import LinkButton, draw_text, line_height, wrap
from fsuae.gui.errorrequester import ErrorReports
from fsuae.gui.settingsbox import BOX_RADIUS as SETTINGS_BOX_RADIUS
from fsuae.gui.theme import (
    FSUAETheme,
    body_text,
    content_background,
    fsuae_theme,
    primary_text,
    secondary_text,
    window_background,
)
from fsuae.gui.workspacewindow import WorkspaceWindow
from fsuae.openconfigurations import OpenConfiguration
from fsuae.roms.mt32roms import CM32L_MODEL, MT32_MODEL, MT32_ROMS, found_roms, mt32_rom_dir
from fsuae.roms.rom import ROM
from fsuae.roms.romfolders import RomFolder, display_path, same_path
from fsuae.servicecontainer import ServiceContainer
from fsuae.services.pathservice import PathService
from fsuae.services.settingsservice import SettingsService
from fsuae.startfolders import FileKind, remember, start_folder
from fsuae.summarypage import CONTROL_STYLE, SvgIcon

logger = logging.getLogger(__name__)

# The window's content (below the title bar).
WINDOW_SIZE = (840, 560)
SIDEBAR_WIDTH = 220
SIDEBAR_PADDING = 8
CONTENT_PADDING = 16
CONTENT_GAP = 12

INTRO_FONT = Font("UI", 13)
INTRO_LINE_HEIGHT = 1.5
LINK_FONT = Font("UI", 13, Font.SEMI_BOLD)

# The import strip, and the box in it that takes drops.
STRIP_PADDING = (12, 16)
STRIP_BOX_HEIGHT = 56
STRIP_BOX_PADDING = (0, 12, 0, 14)
STRIP_GAP = 12
STRIP_ICON_SIZE = 26
STRIP_TITLE_FONT = Font("UI", 13, Font.SEMI_BOLD)
STRIP_TEXT_FONT = Font("UI", 12)
# The boxes and items as on the Settings window's Appearance page.
BOX_RADIUS = SETTINGS_BOX_RADIUS
# The outline of a drop target while a file is dragged over the window, and over the target.
DRAG_LINE = 2

# The sidebar's sections; the space around each, inside which the Scanned folders section's
# outline is drawn while a file is dragged over the window.
SECTION_PADDING = 4
SECTION_GAP = 4
SECTION_RADIUS = SETTINGS_BOX_RADIUS
HEADING_FONT = Font("UI", 11, Font.SEMI_BOLD, letter_spacing=0.06)
HEADING_PADDING = (8, 8, 4, 12)
DIVIDER_MARGIN = 8
FOLDER_ITEM_HEIGHT = 40
FOLDER_ITEM_PADDING = 4
ADD_FOLDER_HEIGHT = 32
ADD_FOLDER_FONT = Font("UI", 13, Font.SEMI_BOLD)
ITEM_PADDING = 12
ITEM_RADIUS = CONTROL_RADIUS
FOCUS_RING_WIDTH = 2
HINT_HEIGHT = 40
HINT_PADDING = (6, 10)
HINT_GAP = 8
HINT_ICON_SIZE = 16
HINT_FONT = Font("UI", 12, Font.SEMI_BOLD)

ROW_PADDING = (8, 12)
ROW_GAP = 12
ROW_NAME_FONT = Font("UI", 13, Font.SEMI_BOLD)
ROW_DETAIL_FONT = Font("UI", 12)
ROW_PATH_FONT = Font("JetBrainsMono/JetBrainsMono", 11)
PILL_FONT = Font("UI", 12, Font.BOLD)
PILL_PADDING = (4, 8)
EMPTY_FONT = Font("UI", 13)

# The main area's opacity while a file is dragged over the window (it takes no drops).
FADED_OPACITY = 0.45

KICKSTART_TAB = "kickstart"
MT32_TAB = "mt32"

KICKSTART_HELP_URL = (
    "https://github.com/FrodeSolheim/fs-uae/blob/master/od-fs/Docs/Kickstart%20ROMs.md"
)

IMPORT_TITLE = "Drop ROM files or folders here to import them"
IMPORT_RELEASE_TITLE = "Release to import them"
IMPORT_TEXT = ".rom files, zip archives and folders are copied into your ROMs folder"
SCAN_HINT = "Drop a folder here to scan it where it is"
SCAN_RELEASE_HINT = "Release to scan this folder where it is – nothing is copied"
DEFAULT_FOLDER_TOOLTIP = "The default folder can't be removed"

# What a file dragged over the window is over: the window (where a drop does nothing), the import
# strip or the Scanned folders section.
DRAG_WINDOW = "window"
DRAG_IMPORT = "import"
DRAG_SCAN = "scan"


@dataclass(frozen=True)
class Tab:
    category: Category
    intro: str
    link: str
    url: str


TABS = (
    Tab(
        Category(KICKSTART_TAB, "Kickstart ROMs", "ROMs/kickstart.svg"),
        "Each Amiga model needs its own Kickstart ROM. Import ROM files you own – for example "
        "from Amiga Forever, or dumped from your own Amiga. FS-UAE recognises them automatically.",
        "Read more about Kickstart ROMs",
        KICKSTART_HELP_URL,
    ),
    Tab(
        Category(MT32_TAB, "MT-32 / CM-32L", "ROMs/mt32.svg"),
        "Needed to emulate a Roland MT-32 or CM-32L sound module on the MIDI port. Each module "
        "needs both its control ROM and its PCM ROM.",
        "Read more about MT-32 emulation",
        mt32warning.HELP_URL,
    ),
)


@dataclass(frozen=True)
class RomStatus:
    """A ROM as the list shows it."""

    name: str
    detail: str
    found: bool
    # The names of the open configurations that need it.
    needed_by: tuple[str, ...] = ()
    # Where it was found (the file, or for the MT-32 ROMs their folder); "" when it is missing or
    # the list does not say (a folder's list).
    path: str = ""

    @property
    def needed(self) -> bool:
        return bool(self.needed_by)

    @property
    def needed_missing(self) -> bool:
        return self.needed and not self.found

    @property
    def folder(self) -> str:
        """The folder it was found in, or ""."""
        if not self.path:
            return ""
        return self.path if os.path.isdir(self.path) else os.path.dirname(self.path)


def _used_by(rom: ListedRom) -> str:
    return f"Used by {', '.join(rom.models)}"


def kickstart_statuses(
    configurations: Sequence[OpenConfiguration], find_rom: Callable[[tuple[int, ...]], str]
) -> list[RomStatus]:
    """The base models' ROMs, found by WinUAE ROM ID with find_rom (a path, or ""), needed by the
    configurations that use their model's own ROMs."""
    model_ids = [model.id for model in base_models()]
    needing = [
        (open.name, open.config.base_model.id)
        for open in configurations
        if needs_model_roms(open.config.base_model.id, open.config.expand())
    ]

    def status(rom: ListedRom) -> RomStatus:
        path = find_rom(rom.ids) or (find_rom(rom.combined) if rom.combined else "")
        needed_by = unique(name for name, model_id in needing if model_id in rom.models)
        return RomStatus(rom.name, _used_by(rom), bool(path), needed_by, path)

    return [status(rom) for rom in listed_roms(model_ids)]


def mt32_statuses(
    configurations: Sequence[OpenConfiguration], folder: str, defaults: MidiDefaults
) -> list[RomStatus]:
    """The MT-32 and CM-32L ROMs, found in the MT-32 ROM folder; needed by the configurations whose
    MIDI output is the built-in synthesiser they are for."""
    found = found_roms(folder)
    models = {MIDI_MT32: MT32_MODEL, MIDI_CM32L: CM32L_MODEL}
    needing = [
        (open.name, models.get(resolve_midi_output(MidiOutput().get(open.config), defaults), ""))
        for open in configurations
    ]
    return [
        RomStatus(
            rom.name,
            rom.model,
            rom.id in found,
            unique(name for name, model in needing if model == rom.model),
            folder if rom.id in found else "",
        )
        for rom in MT32_ROMS
    ]


def folder_statuses(roms: Iterable[ROM], mt32_folder: str = "") -> list[RomStatus]:
    """The listed ROMs among the ROMs found in a folder (by WinUAE ROM ID), all found, and the MT-32
    and CM-32L ROMs found in its MT-32 ROM folder (mt32_folder, for the ROMs directory)."""
    ids = {rom.id for rom in roms if rom.id >= 0}
    model_ids = [model.id for model in base_models()]
    statuses = [
        RomStatus(rom.name, _used_by(rom), True)
        for rom in listed_roms(model_ids)
        if ids.intersection(rom.ids) or ids.intersection(rom.combined)
    ]
    if mt32_folder:
        found = found_roms(mt32_folder)
        statuses += [RomStatus(r.name, r.model, True) for r in MT32_ROMS if r.id in found]
    return statuses


def rom_statuses(configurations: Sequence[OpenConfiguration]) -> list[list[RomStatus]]:
    """Each tab's ROMs, in TABS' order, as found now, needed by the configurations."""
    paths = PathService.instance()
    return [
        kickstart_statuses(configurations, hardware.find_rom),
        mt32_statuses(
            configurations,
            mt32_rom_dir(paths.roms_dir),
            MidiDefaults.from_settings(SettingsService.instance()),
        ),
    ]


def needed_missing_roms(configurations: Sequence[OpenConfiguration]) -> list[str]:
    """The names of the ROMs the configurations need that are missing, the tabs' in order."""
    return [
        status.name
        for statuses in rom_statuses(configurations)
        for status in statuses
        if status.needed_missing
    ]


def unique(names: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(names))


def needed_text(names: Sequence[str]) -> str:
    """Who needs a ROM: "needed by A", "needed by A and B", "needed by A and 2 others"."""
    if len(names) <= 2:
        return "needed by " + " and ".join(names)
    return f"needed by {names[0]} and {len(names) - 1} others"


def status_line(statuses: list[RomStatus]) -> tuple[str, bool]:
    """A kind's status line in the sidebar, and whether it calls for attention: how many needed
    ROMs are missing when one is, else how many of the ROMs are found."""
    missing = sum(s.needed_missing for s in statuses)
    if missing:
        return (f"{missing} needed missing", True)
    return (f"{sum(s.found for s in statuses)} of {len(statuses)} found", False)


def location(status: RomStatus) -> str:
    """Where a found ROM is, the home folder shortened to ~, or "" (missing, or not said)."""
    folder = status.folder if status.found else ""
    return display_path(folder) if folder else ""


SCANNING = "Scanning…"


def key_conflict_alert(names: Sequence[str], keys: Sequence[str] = ()) -> Alert:
    """The error when encrypted Amiga Forever ROMs (names) or ROM keys given by themselves (keys)
    were not imported, as the ROMs folder has another rom.key than theirs."""
    parts = []
    if names:
        one = len(names) == 1
        parts.append(
            f"Your ROMs folder already has a rom.key, and {', '.join(names)} "
            f"{'was' if one else 'were'} encrypted with another one, so "
            f"{'it' if one else 'they'} cannot be copied there. To use {'it' if one else 'them'}, "
            f"add {'its' if one else 'their'} folder to the scanned folders instead."
        )
    if keys:
        parts.append(
            f"Your ROMs folder already has another rom.key than {', '.join(keys)}, which is kept: "
            "the encrypted ROMs in it need it."
        )
    body = " ".join(parts)
    if names:
        title = "Encrypted ROM not imported" if len(names) == 1 else "Encrypted ROMs not imported"
    else:
        title = "rom.key not imported"
    return Alert("rom-key-conflict", Severity.ERROR, title, body, Scope.GENERAL)


def folder_status_line(statuses: list[RomStatus], scanning: bool = False) -> str:
    return SCANNING if scanning else f"{len(statuses)} found"


# --- Painting ---


def paint_box(
    widget: Widget,
    fill: TColour | None,
    outline: TColour,
    *,
    line: float = 1,
    dashed: bool = False,
    radius: float = BOX_RADIUS,
) -> None:
    """A box filling the widget: filled (unless fill is None), with a solid or dashed outline line
    units wide."""
    dc = widget.create_dc()
    width, height = widget.size
    if fill is not None:
        dc.set_fill_colour(fill)
        dc.fill_path(Path().rounded_rectangle(0, 0, width, height, (radius,) * 4))
    if not dashed:
        half = line / 2
        outline_path = Path().rounded_rectangle(
            half, half, width - line, height - line, (max(radius - half, 0),) * 4
        )
        dc.stroke_path(outline_path, line, colour=outline)
        return
    pixels = dc.pixel_view
    x, y, pixel_width, pixel_height = dc.rect_to_view_pixels((0, 0), widget.size)
    unit = dc.design_line_to_pixels(line)
    dash = max(round(4 * dc.scale), 1)
    step = dash + max(round(3 * dc.scale), 1)
    pixels.set_fill_colour(outline)
    for start in range(x, x + pixel_width, step):
        length = min(dash, x + pixel_width - start)
        pixels.draw_filled_rectangle((start, y), (length, unit))
        pixels.draw_filled_rectangle((start, y + pixel_height - unit), (length, unit))
    for start in range(y, y + pixel_height, step):
        length = min(dash, y + pixel_height - start)
        pixels.draw_filled_rectangle((x, start), (unit, length))
        pixels.draw_filled_rectangle((x + pixel_width - unit, start), (unit, length))


class Padded(Widget):
    """A widget whose minimum size is its layout's and its padding."""

    def calculate_min_width(self) -> float:
        _, right, _, left = self.padding
        return left + right + (self.layout.calculate_min_width() if self.layout else 0)

    def calculate_min_height(self, width: float) -> float:
        top, right, bottom, left = self.padding
        inner = self.layout.calculate_min_height(width - left - right) if self.layout else 0
        return top + bottom + inner


# --- Drop targets ---


class DropTarget(Padded):
    """A widget that tells the window about the files dragged over it and dropped on it."""

    def __init__(
        self, window: "ROMManagerWindow", kind: str, *, padding: PaddingParam, name: str
    ) -> None:
        super().__init__(padding=padding, name=name)
        self._manager = window
        self._kind = kind

    def accepts_file_drops(self) -> bool:
        return True

    def on_drag_enter(self) -> None:
        self._manager.drag_entered(self._kind)

    def on_drag_leave(self) -> None:
        self._manager.drag_left(self._kind)

    def on_file_drop(self, path: str) -> bool:
        self._manager.dropped(self._kind, path)
        return True


# --- The import strip ---


class ImportStrip(Padded):
    """The strip at the top of the window, with the box that imports what is dropped on it."""

    def __init__(self, window: "ROMManagerWindow") -> None:
        super().__init__(padding=(*STRIP_PADDING, *STRIP_PADDING), name="import-strip")
        with VerticalLayout():
            self.box = ImportBox(window).fill()

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        dc.set_fill_colour(theme.panel_background)
        dc.draw_filled_rectangle((0, 0), self.size)
        dc.set_pen_colour(theme.bottom_bar_divider)
        dc.draw_outline((0, 0), self.size, top=False, left=False, right=False)


class ImportText(Widget):
    """The import box's two lines: what to drop (in the accent while a file is dragged), and what
    happens to it."""

    def __init__(self, window: "ROMManagerWindow") -> None:
        super().__init__(name="import-text")
        self._manager = window

    def title(self) -> str:
        return IMPORT_RELEASE_TITLE if self._manager.drag == DRAG_IMPORT else IMPORT_TITLE

    def describe_text(self) -> str:
        return f"{self.title()}. {IMPORT_TEXT}"

    def calculate_min_width(self) -> float:
        return 0

    def calculate_min_height(self, width: float) -> float:
        return line_height(STRIP_TITLE_FONT) + line_height(STRIP_TEXT_FONT)

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        dragging = self._manager.drag is not None
        title_height = line_height(STRIP_TITLE_FONT)
        text_height = line_height(STRIP_TEXT_FONT)
        top = (self.height - title_height - text_height) / 2
        title_colour = theme.accent_foreground if dragging else theme.primary_text
        draw_text(
            dc,
            self.title(),
            STRIP_TITLE_FONT,
            title_colour,
            (0, top),
            (self.width, title_height),
            elide=True,
        )
        draw_text(
            dc,
            IMPORT_TEXT,
            STRIP_TEXT_FONT,
            theme.secondary_text,
            (0, top + title_height),
            (self.width, text_height),
            elide=True,
        )


class ImportBox(DropTarget):
    """Where files are dropped to import them, with the buttons that choose them: a dashed outline,
    in the accent while a file is dragged over the window, and filled with the accent's tint, its
    outline solid, while the file is over the box."""

    def __init__(self, window: "ROMManagerWindow") -> None:
        super().__init__(window, DRAG_IMPORT, padding=STRIP_BOX_PADDING, name="import")
        self.accessible_role = "group"
        self.accessible_name = IMPORT_TITLE
        with HorizontalLayout(gap=STRIP_GAP):
            SvgIcon(
                "ROMs/import.svg",
                (STRIP_ICON_SIZE, STRIP_ICON_SIZE),
                lambda theme: (
                    fsuae_theme(theme).accent_foreground
                    if window.drag is not None
                    else primary_text(theme)
                ),
            )
            self.text = ImportText(window).expand().fill()
            Button("Import files…", style=CONTROL_STYLE, name="import-files").on_activate(
                window.import_files
            )
            Button("Import folder…", style=CONTROL_STYLE, name="import-folder").on_activate(
                window.import_folder
            )

    def calculate_min_height(self, width: float) -> float:
        return max(STRIP_BOX_HEIGHT, super().calculate_min_height(width))

    def on_paint(self) -> None:
        theme = fsuae_theme(self.theme)
        drag = self._manager.drag
        if drag == DRAG_IMPORT:
            paint_box(self, theme.drop_highlight, theme.accent_foreground, line=DRAG_LINE)
        elif drag is not None:
            paint_box(
                self, theme.card_background, theme.accent_foreground, line=DRAG_LINE, dashed=True
            )
        else:
            paint_box(self, theme.card_background, theme.drop_target_outline, dashed=True)


# --- The sidebar ---


class SectionHeading(Padded):
    """A section's heading in the sidebar, in small capitals."""

    def __init__(self, text: str) -> None:
        super().__init__(padding=HEADING_PADDING)
        self.accessible_role = "heading"
        with VerticalLayout():
            Label(text, font=HEADING_FONT, text_color=secondary_text, upper=True, elide=True).fill()


class Divider(Widget):
    def calculate_min_width(self) -> float:
        return 0

    def calculate_min_height(self, width: float) -> float:
        return 1 + 2 * DIVIDER_MARGIN

    def on_paint(self) -> None:
        dc = self.create_dc()
        dc.set_fill_colour(fsuae_theme(self.theme).bottom_bar_divider)
        dc.draw_filled_rectangle(
            (SECTION_PADDING, DIVIDER_MARGIN), (self.width - 2 * SECTION_PADDING, 1)
        )


class FolderItem(SidebarItem):
    """A scanned folder: its short name and how many ROMs were found in it, its full path in the
    tooltip; Amiga Forever's folder in blue."""

    def __init__(self, sidebar: "RomSidebar", index: int, folder: RomFolder) -> None:
        super().__init__(
            sidebar,
            index,
            Category(f"folder:{folder.path}", folder.name, "Config/directories.svg"),
        )
        self.name = "folder"
        self.folder = folder
        self.tooltip = display_path(folder.path)

    def calculate_min_height(self, width: float) -> float:
        lines = line_height(ROW_NAME_FONT) + line_height(ROW_DETAIL_FONT)
        return max(FOLDER_ITEM_HEIGHT, lines + 2 * FOLDER_ITEM_PADDING)

    def icon_colour(self, theme: FSUAETheme, colour: TColour) -> TColour:
        return theme.rom_amiga_forever_icon if self.folder.amiga_forever else theme.rom_folder_icon


class AddFolderButton(BaseButton):
    """+ Add folder…: a text button in the accent, the last stop of the sidebar's focus ring."""

    def __init__(self, on_activate: Callable[[], None]) -> None:
        super().__init__(on_activate=on_activate, name="add-folder")
        self.font = ADD_FOLDER_FONT
        self.text = "+ Add folder…"
        self.focus_ring = False

    def calculate_min_width(self) -> float:
        return ADD_FOLDER_FONT.measure_text(self.text)[0] + 2 * ITEM_PADDING

    def calculate_min_height(self, width: float) -> float:
        return ADD_FOLDER_HEIGHT

    def set_focus_ring(self, focus_ring: bool) -> None:
        if focus_ring != self.focus_ring:
            self.focus_ring = focus_ring
            self.refresh()

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        width, height = self.size
        if self.is_mouse_hovering():
            dc.set_fill_colour(theme.sidebar_hover)
            dc.fill_path(Path().rounded_rectangle(0, 0, width, height, (ITEM_RADIUS,) * 4))
        if self.focus_ring:
            half = FOCUS_RING_WIDTH / 2
            ring = Path().rounded_rectangle(
                half, half, width - FOCUS_RING_WIDTH, height - FOCUS_RING_WIDTH, (ITEM_RADIUS,) * 4
            )
            dc.stroke_path(ring, FOCUS_RING_WIDTH, colour=theme.accent_foreground)
        draw_text(
            dc,
            self.text,
            ADD_FOLDER_FONT,
            theme.accent_foreground,
            (ITEM_PADDING, 0),
            (width - 2 * ITEM_PADDING, height),
            elide=True,
        )


class ScanHint(Widget):
    """The row at the bottom of Scanned folders while a file is dragged over the window: where to
    drop a folder, or, while the file is over the section, what a drop does."""

    def __init__(self, window: "ROMManagerWindow") -> None:
        super().__init__(name="scan-hint")
        self._manager = window
        self.accessible_role = "status"
        # The rendered icon, per pixel size and colour.
        self._icons: dict[tuple[int, TColour], Image] = {}

    def text(self) -> str:
        return SCAN_RELEASE_HINT if self._manager.drag == DRAG_SCAN else SCAN_HINT

    def describe_text(self) -> str:
        return self.text()

    def _text_width(self, width: float) -> float:
        return width - 2 * HINT_PADDING[1] - HINT_ICON_SIZE - HINT_GAP

    def calculate_min_width(self) -> float:
        return 0

    def calculate_min_height(self, width: float) -> float:
        lines = wrap(self.text(), HINT_FONT, self._text_width(width)) if width > 0 else [""]
        return max(HINT_HEIGHT, len(lines) * line_height(HINT_FONT) + 2 * HINT_PADDING[0])

    def _icon(self, pixels: int, colour: TColour) -> Image:
        key = (pixels, colour)
        icon = self._icons.get(key)
        if icon is None:
            path = find_image("ROMs/scan.svg")
            icon = Image.from_svg(path, (pixels, pixels)).tint(*colour)
            self._icons[key] = icon
        return icon

    def on_paint(self) -> None:
        theme = fsuae_theme(self.theme)
        paint_box(self, None, theme.accent_foreground, dashed=True)
        dc = self.create_dc()
        scale = get_scale()
        icon = self._icon(round(HINT_ICON_SIZE * scale), theme.accent_foreground)
        dc.draw_image(icon, (HINT_PADDING[1], (self.height - icon.height / scale) / 2))
        x = HINT_PADDING[1] + HINT_ICON_SIZE + HINT_GAP
        width = self._text_width(self.width)
        lines = wrap(self.text(), HINT_FONT, width)
        height = line_height(HINT_FONT)
        top = (self.height - len(lines) * height) / 2
        for index, line in enumerate(lines):
            draw_text(
                dc,
                line,
                HINT_FONT,
                theme.accent_foreground,
                (x, top + index * height),
                (width, height),
            )


class ScanSection(DropTarget):
    """Scanned folders: the heading, an item per folder, Add folder… and, while a file is dragged
    over the window, the hint, in a dashed outline in the accent (filled with its tint, the outline
    solid, while the file is over the section)."""

    def __init__(self, window: "ROMManagerWindow", sidebar: "RomSidebar") -> None:
        super().__init__(window, DRAG_SCAN, padding=SECTION_PADDING, name="scanned-folders")
        self.accessible_role = "group"
        self.accessible_name = "Scanned folders"
        with VerticalLayout(gap=SECTION_GAP):
            SectionHeading("Scanned folders").fill()
            self.folder_list = Padded(name="folders")
            self.folder_list.fill()
            with self.folder_list:
                VerticalLayout(gap=SECTION_GAP)
            self.add_folder = AddFolderButton(window.add_folder).fill()
            self.hint = ScanHint(window).fill()
            self.hint.set_hidden(True)

    def on_paint(self) -> None:
        theme = fsuae_theme(self.theme)
        drag = self._manager.drag
        if drag == DRAG_SCAN:
            paint_box(
                self,
                theme.drop_highlight,
                theme.accent_foreground,
                line=DRAG_LINE,
                radius=SECTION_RADIUS,
            )
        elif drag is not None:
            paint_box(self, None, theme.accent_foreground, dashed=True, radius=SECTION_RADIUS)


class RomSidebar(Widget):
    """The ROM types, and the scanned folders: one item selected, which shows its page; selected
    emits an item's index when the user selects it (the types first, then the folders). As the
    configuration window's sidebar (fsuae/configsidebar.py), the window passes its navigation on:
    the focus ring moves over the items and Add folder…."""

    def __init__(self, window: "ROMManagerWindow") -> None:
        super().__init__(padding=SIDEBAR_PADDING, name="sidebar")
        self._manager = window
        self.style.background_color = window_background
        self.accessible_role = "list"
        self.selected = Signal[int]()
        self.index = 0
        self.focus_index = 0
        self.focus_ring_shown = False
        self.window_focused = False
        self.folders: list[RomFolder] = []
        self.folder_items: list[FolderItem] = []
        with VerticalLayout():
            types = Padded(padding=SECTION_PADDING, name="rom-types").fill()
            with types, VerticalLayout(gap=SECTION_GAP):
                SectionHeading("ROM types").fill()
                self.type_items = [
                    SidebarItem(self, index, tab.category).fill() for index, tab in enumerate(TABS)
                ]
            Divider().fill()
            self.scan_section = ScanSection(window, self).fill()
        self._update_items()

    @property
    def items(self) -> list[SidebarItem]:
        return [*self.type_items, *self.folder_items]

    def calculate_min_width(self) -> float:
        return SIDEBAR_WIDTH

    def calculate_min_height(self, width: float) -> float:
        assert self.layout is not None
        return 2 * SIDEBAR_PADDING + self.layout.calculate_min_height(width - 2 * SIDEBAR_PADDING)

    def on_paint(self) -> None:
        super().on_paint()
        dc = self.create_dc()
        dc.set_pen_colour(fsuae_theme(self.theme).bottom_bar_divider)
        dc.draw_outline((0, 0), self.size, top=False, bottom=False, left=False)

    def set_folders(self, folders: list[RomFolder]) -> None:
        """The scanned folders, an item each after the types."""
        if folders == self.folders:
            return
        self.folders = list(folders)
        for item in self.folder_items:
            item.destroy()
        with self.scan_section.folder_list:
            self.folder_items = [
                FolderItem(self, len(TABS) + index, folder).fill()
                for index, folder in enumerate(folders)
            ]
        self.focus_index = min(self.focus_index, self._stops() - 1)
        self._update_items()
        self.layout_children()
        self.refresh()

    def set_statuses(self, statuses: list[str], attention: list[bool]) -> None:
        """The items' status lines, the types first; those that call for attention (attention) in
        the attention colour."""
        for item, status, attend in zip(self.items, statuses, attention, strict=True):
            item.set_status(status, attend)

    def set_index(self, index: int) -> None:
        """Shows the item as selected; emits nothing."""
        if index != self.index:
            self.index = index
            self._update_items()

    def select(self, index: int) -> None:
        """The user has selected the item."""
        self.focus_index = index
        self.set_index(index)
        self.selected.emit(index)

    def set_window_focused(self, focused: bool) -> None:
        self.window_focused = focused
        self._update_items()

    def has_focus_ring(self) -> bool:
        return self.focus_ring_shown and self.window_focused

    def hide_focus_ring(self) -> None:
        self.focus_ring_shown = False
        self._update_items()

    def _stops(self) -> int:
        """The focus ring's stops: the items, then Add folder…."""
        return len(self.items) + 1

    def move_focus(self, step: int) -> None:
        """Moves the focus ring up (step -1) or down (1), showing it where it is if it was hidden;
        it stops at the ends."""
        if self.focus_ring_shown:
            self.focus_index = min(max(self.focus_index + step, 0), self._stops() - 1)
        else:
            self.focus_index = self.index
            self.focus_ring_shown = True
        self._update_items()

    def focus_first_or_last(self, last: bool) -> None:
        self.focus_index = self._stops() - 1 if last else 0
        self.focus_ring_shown = True
        self._update_items()

    def accept_focus(self) -> None:
        """Selects the item with the focus ring, or activates Add folder…."""
        if self.focus_index == len(self.items):
            self._manager.add_folder()
        else:
            self.select(self.focus_index)

    def _update_items(self) -> None:
        ring = self.has_focus_ring()
        for index, item in enumerate(self.items):
            item.index = index
            item.set_state(
                selected=index == self.index,
                focus_ring=ring and index == self.focus_index,
                marked=False,
            )
        self.scan_section.add_folder.set_focus_ring(ring and self.focus_index == len(self.items))


# --- The main area ---


class AccentLink(LinkButton):
    """A link in a paragraph: the accent's colour, always underlined."""

    def __init__(self, text: str, on_activate: Callable[[], None], *, parent: Widget) -> None:
        super().__init__(text, on_activate, font=LINK_FONT, underline=True, parent=parent)

    def _colour(self) -> TColour:
        return fsuae_theme(self.theme).accent_foreground


class Intro(Widget):
    """A paragraph followed by a link on a line of its own, so that the pages' intros line up."""

    def __init__(self, text: str, link: str, on_link: Callable[[], None]) -> None:
        super().__init__(name="intro")
        self.text = text
        self.link = AccentLink(link, on_link, parent=self)
        self.link.name = "help"

    def _line_height(self) -> float:
        return INTRO_FONT.size * INTRO_LINE_HEIGHT

    def _layout(self, width: float) -> tuple[list[str], tuple[float, float]]:
        """The paragraph's lines, and the link's position."""
        lines = wrap(self.text, INTRO_FONT, width) if width > 0 else []
        return lines, (0, len(lines) * self._line_height())

    def calculate_min_width(self) -> float:
        return 0

    def calculate_min_height(self, width: float) -> float:
        _, (_, link_y) = self._layout(width)
        return link_y + self._line_height()

    def layout_children(self) -> None:
        _, position = self._layout(self.width)
        self.link.move(position)
        self.link.set_size_internal((self.link.calculate_min_width(), self._line_height()))

    def describe_text(self) -> str:
        return self.text

    def on_paint(self) -> None:
        dc = self.create_dc()
        colour = fsuae_theme(self.theme).body_text
        lines, _ = self._layout(self.width)
        height = self._line_height()
        for index, line in enumerate(lines):
            draw_text(dc, line, INTRO_FONT, colour, (0, index * height), (self.width, height))


class RomRow(Widget):
    """A ROM: its name, and under it what uses it, which open configurations need it and where it
    was found, with its status at the right: found, missing as a warning when it is needed, else
    missing (neutral)."""

    def __init__(self, status: RomStatus, *, first: bool) -> None:
        super().__init__(name="rom")
        self.status = status
        self.first = first

    def _detail(self) -> str:
        detail = self.status.detail
        if self.status.needed:
            return f"{detail} · {needed_text(self.status.needed_by)}"
        return detail

    def _location(self) -> str:
        return location(self.status)

    def _pill(self) -> str:
        return "Found" if self.status.found else "Missing"

    def describe_text(self) -> str:
        location = self._location()
        where = f", in {location}" if location else ""
        return f"{self.status.name}: {self._pill()}{where}"

    def calculate_min_width(self) -> float:
        return 0

    def calculate_min_height(self, width: float) -> float:
        return 2 * ROW_PADDING[0] + line_height(ROW_NAME_FONT) + line_height(ROW_DETAIL_FONT)

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        width, height = self.size
        if self.status.needed_missing:
            dc.set_fill_colour(theme.rom_needed_missing_row)
            dc.draw_filled_rectangle((0, 0), self.size)
        if not self.first:
            dc.set_fill_colour(theme.panel_background)
            dc.draw_filled_rectangle((0, 0), (width, 1))

        if self.status.found:
            pill_background, pill_text = theme.rom_found
        elif self.status.needed:
            pill_background, pill_text = theme.rom_missing
        else:
            pill_background, pill_text = theme.rom_optional
        pill = self._pill()
        pill_width = PILL_FONT.measure_text(pill)[0] + 2 * PILL_PADDING[1]
        pill_height = line_height(PILL_FONT) + 2 * PILL_PADDING[0]
        pill_x = width - ROW_PADDING[1] - pill_width
        pill_y = (height - pill_height) / 2
        dc.set_fill_colour(pill_background)
        radius = pill_height / 2
        dc.fill_path(
            Path().rounded_rectangle(pill_x, pill_y, pill_width, pill_height, (radius,) * 4)
        )
        draw_text(
            dc,
            pill,
            PILL_FONT,
            pill_text,
            (pill_x + PILL_PADDING[1], pill_y),
            (pill_width - 2 * PILL_PADDING[1], pill_height),
        )

        left = ROW_PADDING[1]
        text_width = max(pill_x - ROW_GAP - left, 0)
        name_height = line_height(ROW_NAME_FONT)
        detail_height = line_height(ROW_DETAIL_FONT)
        top = (height - name_height - detail_height) / 2
        draw_text(
            dc,
            self.status.name,
            ROW_NAME_FONT,
            theme.primary_text,
            (left, top),
            (text_width, name_height),
            elide=True,
        )
        detail = self._detail()
        location = self._location()
        if location:
            detail += " · in "
        detail_y = top + name_height
        draw_text(
            dc,
            detail,
            ROW_DETAIL_FONT,
            theme.secondary_text,
            (left, detail_y),
            (text_width, detail_height),
            elide=True,
        )
        if location:
            # After the detail, in the space left.
            used = ROW_DETAIL_FONT.measure_text(detail)[0]
            if used < text_width:
                draw_text(
                    dc,
                    location,
                    ROW_PATH_FONT,
                    theme.secondary_text,
                    (left + used, detail_y),
                    (text_width - used, detail_height),
                    elide=True,
                )


class RomList(ScrollArea):
    """The ROMs, in a white box in a thin outline, scrolled when they are higher than the box; a
    line in the box when there are none."""

    def __init__(self, empty_text: str = "") -> None:
        super().__init__(padding=1)
        self.name = "roms"
        self.empty_text = empty_text
        self.content: Widget | None = None
        self.rows: list[RomRow] = []
        self.statuses: list[RomStatus] = []
        # Whether layouts scroll the first needed missing ROM into view (until it is painted: the
        # first layouts can be at sizes the list does not end with).
        self._show_needed = False
        self._showing = False

    def set_statuses(self, statuses: list[RomStatus]) -> None:
        if statuses == self.statuses and self.content is not None:
            return
        self.statuses = statuses
        if self.content is not None:
            self.content.destroy()
        with self:
            self.content = Widget()
            with self.content, VerticalLayout():
                self.rows = [
                    RomRow(status, first=index == 0).fill() for index, status in enumerate(statuses)
                ]
        self.layout_children()
        self.refresh()

    def show_needed(self) -> None:
        """Scrolls the first needed missing ROM into view, as little as needed from the top, once
        the rows are laid out at the size they are painted at."""
        self._show_needed = True
        self.layout_children()

    def layout_children(self) -> None:
        super().layout_children()
        if not self._show_needed or self._showing or self.content is None or self.height <= 0:
            return
        row = next((r for r in self.rows if r.status.needed_missing), None)
        if row is None:
            return
        self._showing = True
        try:
            self.scroll_to(0)
            y = self.content.get_position()[1] + row.get_position()[1]
            self.scroll_to_show(y, row.get_size()[1])
        finally:
            self._showing = False

    def on_paint(self) -> None:
        self._show_needed = False
        dc = self.create_dc()
        theme = fsuae_theme(self.theme)
        dc.set_fill_colour(theme.card_background)
        dc.draw_filled_rectangle((0, 0), self.size)
        dc.set_pen_colour(theme.divider)
        dc.draw_outline((0, 0), self.size)
        if not self.statuses and self.empty_text:
            draw_text(
                dc,
                self.empty_text,
                EMPTY_FONT,
                theme.secondary_text,
                (ROW_PADDING[1], ROW_PADDING[0]),
                (self.width - 2 * ROW_PADDING[1], line_height(EMPTY_FONT)),
                elide=True,
            )


class RomPage(Widget):
    """A kind of ROM's page: its intro and its ROMs."""

    def __init__(self, tab: Tab) -> None:
        super().__init__(name=f"page-{tab.category.id}")
        self.tab = tab
        with VerticalLayout(gap=CONTENT_GAP):
            Intro(tab.intro, tab.link, lambda: _fsapp.open_url(tab.url)).fill()
            self.list = RomList().expand().fill()


class RemoveFolderButton(Button):
    """Remove folder, with a tooltip that says why it is disabled for the ROMs folder."""

    def __init__(self) -> None:
        super().__init__("Remove folder", style=CONTROL_STYLE, name="remove-folder")
        self.tooltip = ""


class FolderPage(Widget):
    """A scanned folder's page: its path, under it Open folder (in the file manager), Rescan and
    Remove folder (not for the ROMs folder), and the ROMs found in it."""

    def __init__(self, window: "ROMManagerWindow") -> None:
        super().__init__(name="page-folder")
        self.folder: RomFolder | None = None
        with VerticalLayout(gap=CONTENT_GAP):
            # The path on a line of its own, the actions under it.
            self.title = Label(text_color=body_text, elide=True).fill()
            actions = Widget().fill()
            with actions, HorizontalLayout(gap=CONTENT_GAP):
                self.open = Button("Open folder", style=CONTROL_STYLE, name="open-folder")
                self.open.on_activate(self._open)
                self.rescan = Button("Rescan", style=CONTROL_STYLE, name="rescan-folder")
                self.rescan.on_activate(window.rescan_shown_folder)
                Spacer().expand()
                self.remove = RemoveFolderButton()
                self.remove.on_activate(window.remove_shown_folder)
            self.list = RomList("No ROMs found in this folder").expand().fill()

    def set_folder(self, folder: RomFolder, statuses: list[RomStatus], scanning: bool) -> None:
        """The folder and its ROMs; Rescan is disabled while the folders are scanned."""
        self.folder = folder
        self.title.set_text(f"ROMs found in {display_path(folder.path)}")
        self.rescan.set_enabled(not scanning)
        self.remove.set_enabled(folder.removable)
        self.remove.tooltip = "" if folder.removable else DEFAULT_FOLDER_TOOLTIP
        self.list.set_statuses(statuses)

    def _open(self) -> None:
        if self.folder is not None:
            open_directory(self.folder.path)


class ResultLine(Widget):
    """What the last action did, and a link that shows the folder the ROMs went into; announced
    politely to assistive technology."""

    def __init__(self) -> None:
        super().__init__(name="result")
        self.accessible_role = "status"
        self.accessible_live = "polite"
        self._folder = ""
        with HorizontalLayout(gap=8):
            self.label = Label(text_color=body_text, elide=True).expand()
            self.link = LinkButton("Show folder", self._show_folder, name="show-result-folder")

    def set_result(self, text: str, folder: str = "") -> None:
        self.label.set_text(text)
        self._folder = folder
        self.link.set_hidden(not folder)
        self.set_hidden(not text)

    def text(self) -> str:
        return self.label.get_text()

    def _show_folder(self) -> None:
        if self._folder:
            open_directory(self._folder)


class WindowDropArea(DropTarget):
    """The whole window's content, around the two drop targets: a file dragged over it is over the
    window, and a drop on it does nothing (rather than going on to the workspace)."""

    def __init__(self, window: "ROMManagerWindow") -> None:
        super().__init__(window, DRAG_WINDOW, padding=None, name="content")

    def on_file_drop(self, path: str) -> bool:
        logger.info("Dropped %s on the ROM manager, not on a drop target: nothing done", path)
        return True


class MainArea(Padded):
    """The pages and the result line, faded while a file is dragged over the window: they take no
    drops."""

    def __init__(self, window: "ROMManagerWindow") -> None:
        super().__init__(padding=CONTENT_PADDING, name="main")
        self._manager = window

    def draw(self) -> None:
        super().draw()
        if self._manager.drag is None:
            return
        dc = self.create_dc()
        r, g, b, _ = fsuae_theme(self.theme).content_background
        dc.set_fill_colour((r, g, b, round(255 * (1 - FADED_OPACITY))))
        dc.draw_blended_rectangle((0, 0), self.size)


class ROMManagerWindow(WorkspaceWindow):
    """Named rom-manager for the automation channel."""

    _instance: "ROMManagerWindow | None" = None
    # Emitted when the ROM manager is opened (open), also when it was open already.
    opened: Signal[[]] = Signal()

    @classmethod
    def open(cls, tab: str = KICKSTART_TAB, *, over: Window | None = None) -> "ROMManagerWindow":
        """The ROM manager, made if there is none (centred over the window over, or in the client
        area), on the tab, its first needed missing ROM scrolled into view, shown, raised and
        focused."""
        window = cls._instance
        if window is None:
            window = cls()
            window.on_destroy(cls._forget)
            cls._instance = window
            window._place(over)
        window.show_tab(tab)
        for page in window.pages:
            page.list.show_needed()
        window.show()
        cls.opened.emit()
        return window

    @classmethod
    def find(cls) -> "ROMManagerWindow | None":
        return cls._instance

    @classmethod
    def _forget(cls) -> None:
        cls._instance = None

    def __init__(self) -> None:
        super().__init__("ROM manager", size=WINDOW_SIZE)
        self.style.background_color = content_background
        self.name = "rom-manager"
        self._roms = ServiceContainer.instance().rom
        # What a file dragged over the window is over (DRAG_*), or None.
        self.drag: str | None = None
        # The paths dropped in this UI frame, imported (or their folders added) together in the
        # next.
        self._pending: dict[str, list[str]] = {DRAG_IMPORT: [], DRAG_SCAN: []}
        # The folder whose page is shown, while one is.
        self._folder_path: str | None = None

        with VerticalLayout():
            self.drop_area = WindowDropArea(self).expand().fill()
        with self.drop_area, VerticalLayout():
            self.strip = ImportStrip(self).fill()
            body = Widget().expand().fill()
        with body, HorizontalLayout():
            self.sidebar = RomSidebar(self).fill()
            self.main = MainArea(self).expand().fill()
        with self.main, VerticalLayout(gap=CONTENT_GAP):
            self.pages = [RomPage(tab).expand().fill() for tab in TABS]
            self.folder_page = FolderPage(self).expand().fill()
            self.result = ResultLine().fill()
        self.result.set_hidden(True)
        self.on(self.sidebar.selected, self._select)
        self.on(self._roms.changed, self.mark_stale)
        self.on(self._roms.scanning_changed, self.mark_stale)
        self.on(openconfigurations.changed, self.mark_stale)
        self._refresh_folders()
        self._select(0)
        self.mark_stale()

    def _place(self, over: Window | None) -> None:
        client_width, client_height = get_client_size()
        width, height = self.get_window_size()
        if over is not None and not over.is_destroyed() and over.visible:
            x, y = over.get_window_position()
            over_width, over_height = over.get_window_size()
            left = x + (over_width - width) / 2
            top = y + (over_height - height) / 2
        else:
            left = (client_width - width) / 2
            top = (client_height - height) / 2
        left = min(max(left, 0), max(client_width - width, 0))
        top = min(max(top, 0), max(client_height - height, 0))
        self.move_window((round(left), round(top)))

    # --- Pages ---

    def show_tab(self, tab: str) -> None:
        for index, t in enumerate(TABS):
            if t.category.id == tab:
                self._select(index)
                return
        logger.warning("No ROM manager tab %r", tab)

    def show_folder(self, path: str) -> None:
        for index, folder in enumerate(self.sidebar.folders):
            if same_path(folder.path, path):
                self._select(len(TABS) + index)
                return
        logger.warning("No scanned ROM folder %r", path)

    def shown_page(self) -> RomPage | FolderPage:
        if self.sidebar.index < len(TABS):
            return self.pages[self.sidebar.index]
        return self.folder_page

    def shown_folder(self) -> RomFolder | None:
        index = self.sidebar.index - len(TABS)
        return self.sidebar.folders[index] if 0 <= index < len(self.sidebar.folders) else None

    def _select(self, index: int) -> None:
        self.sidebar.set_index(index)
        for i, page in enumerate(self.pages):
            page.set_hidden(i != index)
        folder = self.shown_folder()
        self._folder_path = folder.path if folder is not None else None
        self.folder_page.set_hidden(folder is None)
        if folder is not None:
            self._update_folder_page(folder)

    def _refresh_folders(self) -> None:
        """The sidebar's folders as the ROM service scans them; the folder shown stays shown."""
        self.sidebar.set_folders(self._roms.folders())
        if self._folder_path is None:
            return
        for index, folder in enumerate(self.sidebar.folders):
            if same_path(folder.path, self._folder_path):
                self.sidebar.set_index(len(TABS) + index)
                return
        self._select(0)

    def _folder_statuses(self, folder: RomFolder) -> list[RomStatus]:
        default = not folder.removable
        mt32_folder = mt32_rom_dir(folder.path) if default else ""
        return folder_statuses(self._roms.roms_in(folder.path), mt32_folder)

    def _update_folder_page(self, folder: RomFolder) -> None:
        self.folder_page.set_folder(folder, self._folder_statuses(folder), self._roms.scanning)

    def on_refresh(self) -> None:
        self._refresh_folders()
        statuses = rom_statuses(openconfigurations.configurations())
        lines = [status_line(s) for s in statuses]
        scanning = self._roms.scanning
        folder_lines = [
            folder_status_line(self._folder_statuses(f), scanning) for f in self.sidebar.folders
        ]
        self.sidebar.set_statuses(
            [text for text, _ in lines] + folder_lines,
            [attention for _, attention in lines] + [False] * len(folder_lines),
        )
        for page, page_statuses in zip(self.pages, statuses, strict=True):
            page.list.set_statuses(page_statuses)
        folder = self.shown_folder()
        if folder is not None:
            self._update_folder_page(folder)

    # --- Dragging and dropping ---

    def drag_entered(self, kind: str) -> None:
        self._set_drag(kind)

    def drag_left(self, kind: str) -> None:
        if self.drag == kind:
            self._set_drag(None)

    def _set_drag(self, drag: str | None) -> None:
        if drag == self.drag:
            return
        self.drag = drag
        self.sidebar.scan_section.hint.set_hidden(drag is None)
        self.sidebar.layout_children()
        for widget in (self.strip.box, self.strip.box.text, self.sidebar.scan_section, self.main):
            widget.refresh()
        self.sidebar.scan_section.hint.refresh()
        self.refresh()

    def dropped(self, kind: str, path: str) -> None:
        """A path dropped on a drop target: imported (DRAG_IMPORT) or its folder scanned
        (DRAG_SCAN) with the others dropped in the same UI frame."""
        if kind not in self._pending:
            return
        pending = self._pending[kind]
        if not pending:
            TimerService.get().call_after(0, lambda: self._take_pending(kind))
        pending.append(path)

    def _take_pending(self, kind: str) -> None:
        paths, self._pending[kind] = self._pending[kind], []
        if self.is_destroyed():
            return
        if kind == DRAG_IMPORT:
            self.import_paths(paths)
        else:
            self.add_folders(paths)

    def queue_import(self, path: str) -> None:
        """Imports the path with the others dropped in the same UI frame, as a drop on the import
        strip does."""
        self.dropped(DRAG_IMPORT, path)

    def queue_scan(self, path: str) -> None:
        """Scans the folder with the others dropped in the same UI frame, as a drop on Scanned
        folders does."""
        self.dropped(DRAG_SCAN, path)

    # --- Importing ---

    def import_paths(self, paths: list[str]) -> None:
        """Imports the ROMs in the files and folders, and says what it did."""
        result = self._roms.import_files(paths)
        self.result.set_result(result.summary(paths), result.folder())
        if result.key_conflicts or result.other_keys:
            alert = key_conflict_alert(result.key_conflicts, result.other_keys)
            ErrorReports.instance().report(alert)
        self.mark_stale()

    def import_files(self) -> None:
        FileDialog(
            self,
            on_accept=self._import_chosen,
            directory=start_folder(FileKind.ROM),
            allow_many=True,
        ).show()

    def import_folder(self) -> None:
        FileDialog(
            self,
            on_accept=self._import_chosen,
            directory=start_folder(FileKind.ROM),
            folder=True,
        ).show()

    def _import_chosen(self, dialog: FileDialog) -> None:
        paths = dialog.get_files()
        if paths:
            remember(FileKind.ROM, paths[0])
        self.import_paths(paths)

    # --- Scanned folders ---

    def add_folder(self) -> None:
        FileDialog(
            self,
            on_accept=self._add_chosen,
            directory=start_folder(FileKind.ROM),
            folder=True,
        ).show()

    def _add_chosen(self, dialog: FileDialog) -> None:
        paths = dialog.get_files()
        if paths:
            remember(FileKind.ROM, paths[0])
        self.add_folders(paths)

    def add_folders(self, paths: list[str]) -> None:
        """Scans the folders from now on (files are not taken: only folders are scanned), shows the
        last one added, and says what was done."""
        folders = [path for path in paths if os.path.isdir(path)]
        if not folders:
            names = ", ".join(os.path.basename(path) for path in paths)
            self.result.set_result(
                f"Only folders can be scanned – drop {names} on the import area to copy it"
            )
            return
        added: list[RomFolder] = []
        for path in folders:
            folder = self._roms.add_folder(path)
            if folder is not None:
                added.append(folder)
        if not added:
            return
        self._refresh_folders()
        last = added[-1]
        self.show_folder(last.path)
        self.result.set_result(f"Scanning {display_path(last.path)}…")
        self._roms.when_scanned(lambda: self._say_added(last))
        self.mark_stale()

    def _say_added(self, folder: RomFolder) -> None:
        if ROMManagerWindow._instance is not self:
            return
        count = len(self._folder_statuses(folder))
        if count == 0:
            self.result.set_result(f"No ROMs found in {display_path(folder.path)}")
        else:
            noun = "ROM" if count == 1 else "ROMs"
            self.result.set_result(
                f"Added {display_path(folder.path)} to scanned folders · {count} {noun} found"
            )

    def remove_shown_folder(self) -> None:
        """Stops scanning the folder shown (nothing is deleted), and shows Kickstart ROMs."""
        folder = self.shown_folder()
        if folder is None or not folder.removable:
            return
        self._roms.remove_folder(folder.path)
        self._folder_path = None
        self._refresh_folders()
        self._select(0)
        self.result.set_result(
            f"Removed {display_path(folder.path)} from scanned folders – no files were deleted"
        )
        self.mark_stale()

    def rescan_shown_folder(self) -> None:
        """Scans the folders again (all of them: the core's ROM list is made again), and says what
        is in the folder shown, once done."""
        folder = self.shown_folder()
        if folder is None or self._roms.scanning:
            return
        self.result.set_result(f"Scanning {display_path(folder.path)}…")
        self._roms.rescan()
        self._roms.when_scanned(lambda: self._say_rescanned(folder))
        self.mark_stale()

    def _say_rescanned(self, folder: RomFolder) -> None:
        if ROMManagerWindow._instance is not self:
            return
        count = len(self._folder_statuses(folder))
        if count == 0:
            self.result.set_result(f"Rescanned {display_path(folder.path)} · no ROMs found")
        else:
            noun = "ROM" if count == 1 else "ROMs"
            self.result.set_result(f"Rescanned {display_path(folder.path)} · {count} {noun} found")

    # --- Keyboard ---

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
            case Navigation.BACK if self.sidebar.has_focus_ring():
                self.sidebar.hide_focus_ring()
            case Navigation.BACK:
                self.close()
            case _:
                pass

    def on_key_down(self, event: KeyDown) -> None:
        if event.keycode == Keycode.SPACE and not event.repeat and self.sidebar.has_focus_ring():
            self.sidebar.accept_focus()
