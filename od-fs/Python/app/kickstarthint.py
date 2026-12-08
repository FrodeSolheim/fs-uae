"""The Kickstart hint: while the configuration in the configuration window that had the focus last
is missing a base model ROM (app/launch.py's missing_rom, which AROS replaces at Start), a pill
above the dock's ROMs tile says so and points at it; and while a ROM that an open configuration
needs is missing (the ROM manager's warnings: rommanagerwindow.needed_missing_roms, Kickstart and
MT-32 ROMs, for every open configuration), the tile is in the warning state (app/dock.py).

The pill (the hint pill, fsuae/gui/hintpill.py): "<ROM> missing" in bold and " – import it in
ROMs", with a tail pointing down at the tile. A click on it (not on the close button) opens the ROM
manager as the tile does. It hides when the ROM is found, when it is dismissed with its close
button, when the ROM manager is opened, and when a configuration is started with AROS in place of
the ROM (the warning alert takes over); a dismissal (any of the last three) holds for that ROM for
the rest of the run, and a different missing ROM (another model chosen) shows it again. It is
shown only while the workspace is, not while it is to hide when the start zoom ends (it would be in
front of the zoom).

The tile: in the warning state (on the notice colours, with the warning sign in its top right
corner), with what is missing in its tooltip and accessible name (the ROM, or how many ROMs), for as
long as it is missing, also after the pill is dismissed.

The pill is a top-level of its own in the panel band, in front of the configuration windows, which
it can overlap a little. It cannot take the keyboard focus (a window does not take it from the
window in front by a press, and fsgui moves it between windows by nothing else): its close button
is a stop in the dock's focus ring instead, after the ROMs tile, while the dock has the focus
(Mod+D)."""

from collections.abc import Callable

from fsgui.signal import Signal
from fsuae import openconfigurations
from fsuae.configwindow import ConfigurationWindow
from fsuae.gui.hintpill import HintPill, PillText
from fsuae.roms.rommanagerwindow import ROMManagerWindow, needed_missing_roms

from app.dock import PADDING as DOCK_PADDING
from app.dock import TILE_SIZE, Dock, DockTile
from app.launch import started_with_aros

TEXT = " – import it in ROMs"


def title(missing: str) -> str:
    return f"{missing} missing"


class HintState:
    """What the hint shows: the missing ROM of the configuration window that had the focus last
    ("" for none), the ROMs that open configurations need that are missing, and the ROMs whose pill
    was dismissed in this run."""

    def __init__(self) -> None:
        self.missing = ""
        self.needed_missing: list[str] = []
        self._dismissed: set[str] = set()

    @property
    def pill_shown(self) -> bool:
        return bool(self.missing) and self.missing not in self._dismissed

    @property
    def warning(self) -> str:
        """What the ROMs tile's warning state says is missing ("" for none)."""
        if len(self.needed_missing) > 1:
            return f"{len(self.needed_missing)} ROMs missing"
        return title(self.needed_missing[0]) if self.needed_missing else ""

    def dismiss(self, rom: str | None = None) -> None:
        """Hides the pill for the ROM (by default the missing ROM), for the rest of the run."""
        rom = self.missing if rom is None else rom
        if rom:
            self._dismissed.add(rom)


class KickstartPill(HintPill):
    """The hint pill naming the missing ROM, with a click on its text opening the ROM manager."""

    text_button: PillText

    def __init__(self, open_rom_manager: Callable[[], None], dismiss: Callable[[], None]) -> None:
        super().__init__("Kickstart hint", "kickstart-hint", dismiss, on_activate=open_rom_manager)
        self.missing = ""
        # For screen readers, a polite live region (fsgui has no accessibility yet).
        self.accessible_role = "status"
        self.accessible_name = ""

    def describe_text(self) -> str:
        return self.accessible_name

    def set_missing(self, missing: str) -> None:
        if missing != self.missing:
            self.missing = missing
            self.accessible_name = title(missing) + TEXT
            self.set_text(title(missing), TEXT)


class KickstartHint:
    """Follows the configuration window that had the focus last and shows its missing ROM in the
    pill and the ROMs tile's warning state (see the module's docstring)."""

    def __init__(
        self,
        dock: Dock,
        tile: DockTile,
        workspace_shown: Callable[[], bool],
        workspace_shown_changed: Signal[[]],
        open_rom_manager: Callable[[], None],
    ) -> None:
        self.state = HintState()
        self._dock = dock
        self._tile = tile
        self._workspace_shown = workspace_shown
        self.pill = KickstartPill(open_rom_manager, self.dismiss)
        # Connected through the pill, so that they end with it.
        self.pill.on(ConfigurationWindow.last_focused_changed, self.update)
        self.pill.on(openconfigurations.changed, self.update)
        self.pill.on(ROMManagerWindow.opened, self.dismiss)
        self.pill.on(started_with_aros, self._started_with_aros)
        self.pill.on(workspace_shown_changed, self._follow)
        self.pill.on(dock.tiles_placed, self._place)
        self.update()

    def update(self) -> None:
        """Takes the missing ROM of the configuration window that had the focus last, and the
        missing ROMs the open configurations need."""
        window = ConfigurationWindow.last_focused()
        self.state.missing = window.missing_rom if window is not None else ""
        self.state.needed_missing = needed_missing_roms(openconfigurations.configurations())
        self._follow()

    def dismiss(self) -> None:
        self.state.dismiss()
        self._follow()

    def _started_with_aros(self, missing: str) -> None:
        self.state.dismiss(missing)
        self._follow()

    def _follow(self) -> None:
        self._tile.set_warning(self.state.warning)
        shown = self.state.pill_shown and self._workspace_shown()
        if shown:
            self.pill.set_missing(self.state.missing)
            self._place()
        if shown != self.pill.visible:
            self.pill.set_visible(shown)
            if shown:
                self.pill.raise_()
        self._dock.attach_stop(self._tile, self.pill.dismiss_button if shown else None)

    def _place(self) -> None:
        if not self.pill.missing:
            return
        dock_x, dock_y = self._dock.get_position()
        tile_x, _ = self._tile.get_position()
        self.pill.place(dock_x + tile_x + TILE_SIZE / 2, dock_y + DOCK_PADDING)
