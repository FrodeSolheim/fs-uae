"""The configuration window's Summary page: the drives as cards (DF0 and DF1, or CD0 on the CD
models), each taking a file dropped on it, and the joystick ports as cards (Port 1, then Port 0, as
on the Amiga): what is connected on the Amiga's side, and the host device it receives input from.
The cards are rows (configrows.py), laid out as cards: they edit the configuration as the rows do,
also while it is live.

fsgui has no tooltips, accessibility, focus or pointer cursors yet: the widgets keep their tooltips
and accessible names for when it has."""

import logging
import os
from collections.abc import Callable

from fsemu.inputdevice import InputDevice
from fsemu.inputdeviceservice import InputDeviceService
from fsemu.inputportservice import InputPortService
from fsgui.button import Button
from fsgui.choice import Choice
from fsgui.font import Font
from fsgui.iconbutton import IconButton
from fsgui.image import Image
from fsgui.item import Item, same_items
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.path import Path
from fsgui.scale import get_scale
from fsgui.segmentedchoice import NO_INDEX, SegmentedChoice
from fsgui.theme import FlatStyle, ThemeColour, resolve_colour
from fsgui.types import Size, TColour
from fsgui.widget import Widget
from uae.config.configuration import Configuration, Edit, RevertSetting, SettingKey, StoreKey
from uae.config.settings import (
    CDDrive,
    JoystickPort,
    PortDevice,
    PortMode,
)

from fsuae.configrows import EJECT_ICON, FloppyRow, RowWindow, SettingRow, WideLabel
from fsuae.configsidebar import find_image
from fsuae.gui.settingsbox import BOX_RADIUS as SETTINGS_BOX_RADIUS
from fsuae.gui.theme import (
    accent_foreground,
    flat_outline,
    fsuae_theme,
    primary_text,
    secondary_text,
    tertiary_text,
)
from fsuae.input.autodevices import auto_devices
from fsuae.rp9.paths import media_name, split_package_path
from fsuae.startfolders import FileKind, remember, start_folder

logger = logging.getLogger(__name__)


GAP = 12
CARD_PADDING = 12
# As the boxes on the Settings window's Appearance page.
CARD_RADIUS = SETTINGS_BOX_RADIUS
# A dashed outline's dashes and the gaps between them (the outline that says a file can be dropped).
# REVIEW: The design gives no dash length; these are close to a browser's 1 px dashed border.
DASH = 4
DASH_GAP = 3

CONTROL_STYLE = FlatStyle(disabled_opacity=0.5, gradient=True)
SEGMENT_STYLE = FlatStyle(disabled_opacity=0.5, separator=flat_outline, gradient=True)

REGULAR_FONT = Font("UI", 13)
EMPHASIS_FONT = Font("UI", 13, Font.SEMI_BOLD)
PORT_FONT = Font("UI", 13, Font.BOLD)
PORT_DESCRIPTION_FONT = Font("UI", 12)
DRIVE_NAME_FONT = Font("JetBrainsMono/JetBrainsMono", 13, Font.BOLD)

DRIVE_ICON = "Summary/floppy.svg"
DRIVE_ICON_SIZE = 28
DRIVE_NAME_WIDTH = 44
INSERT_PADDING = 12

PORT_LABEL_WIDTH = 112
PORT_LABEL_GAP = 4
# What is connected to the port, before its name.
PORT_ICON_SIZE = 28
SEGMENT_WIDTH = 40
ARROW_ICON = "Summary/arrow-left.svg"
ARROW_SIZE = (22, 12)
DEVICE_MIN_WIDTH = 120

FLOPPY_FILE_TYPE = ("Floppy images", "adf;adz;dms;ipf;scp;fdi;hfe;zip")
CD_FILE_TYPE = ("CD images", "iso;cue;chd;ccd;nrg;mds")


class SvgIcon(Widget):
    """An SVG image at size (design units), rendered at the scale's pixels, tinted when a colour is
    given (else in its own colours)."""

    def __init__(self, name: str, size: Size, colour: ThemeColour | None = None) -> None:
        super().__init__()
        self._path = find_image(name)
        self._icon_size = size
        self._colour = colour
        self.accessible_name = ""
        # The rendered icon, per image, pixel size and tint.
        self._images: dict[tuple[str, tuple[int, int], TColour | None], Image] = {}

    def set_image(self, name: str) -> None:
        """Shows another SVG image, at the same size."""
        path = find_image(name)
        if path != self._path:
            self._path = path
            self.refresh()

    def calculate_min_width(self) -> float:
        return self._icon_size[0]

    def calculate_min_height(self, width: float) -> float:
        return self._icon_size[1]

    def on_paint(self) -> None:
        scale = get_scale()
        pixels = (round(self._icon_size[0] * scale), round(self._icon_size[1] * scale))
        colour = None if self._colour is None else resolve_colour(self._colour, self.theme)
        key = (self._path, pixels, colour)
        image = self._images.get(key)
        if image is None:
            image = Image.from_svg(self._path, pixels)
            if colour is not None:
                image = image.tint(*colour)
            self._images[key] = image
        dc = self.create_dc()
        dc.draw_image(
            image, ((self.width - pixels[0] / scale) / 2, (self.height - pixels[1] / scale) / 2)
        )


def paint_card(widget: Widget, fill: TColour, outline: TColour, dashed: bool) -> None:
    """A card's box filling the widget: solid, or with a dashed outline (where a file can be
    dropped)."""
    dc = widget.create_dc()
    if not dashed and fill == fsuae_theme(widget.theme).card_background:
        widget.theme.paint_flat_box(
            dc, widget.size, FlatStyle(outline=outline, background=fill), enabled=widget.enabled
        )
        return
    width, height = widget.size
    dc.set_fill_colour(fill)
    dc.fill_path(Path().rounded_rectangle(0, 0, width, height, (CARD_RADIUS,) * 4))
    pixels = dc.pixel_view
    x, y, pixel_width, pixel_height = dc.rect_to_view_pixels((0, 0), widget.size)
    unit = dc.design_line_to_pixels(1)
    dash = max(round(DASH * dc.scale), 1)
    step = dash + max(round(DASH_GAP * dc.scale), 1)
    dc.set_fill_colour(outline)
    for start in range(x, x + pixel_width, step):
        length = min(dash, x + pixel_width - start)
        pixels.draw_filled_rectangle((start, y), (length, unit))
        pixels.draw_filled_rectangle((start, y + pixel_height - unit), (length, unit))
    for start in range(y, y + pixel_height, step):
        length = min(dash, y + pixel_height - start)
        pixels.draw_filled_rectangle((x, start), (unit, length))
        pixels.draw_filled_rectangle((x + pixel_width - unit, start), (unit, length))


class Card(SettingRow):
    """A row laid out as a card: its widgets (create_card) in a line inside the card's padding,
    with no label, status label or Default button of a row's own."""

    expanding = True
    shows_status_and_default = False

    def create_layout(self, label: str) -> None:
        self.padding = (CARD_PADDING,) * 4
        with HorizontalLayout(gap=GAP):
            self.create_card(label)
            self.status_label = Label("").set_hidden(True)
            self.revert_button = Button("Default").set_hidden(True)

    def create_card(self, label: str) -> None:
        pass

    def calculate_min_height(self, width: float) -> float:
        assert self.layout is not None
        return 2 * CARD_PADDING + self.layout.calculate_min_height(width - 2 * CARD_PADDING)

    def calculate_min_width(self) -> float:
        assert self.layout is not None
        return 2 * CARD_PADDING + self.layout.calculate_min_width()


class DriveCard(Card):
    """A drive: its icon and name, the image's file name (or what to do when empty), Insert… and
    Eject. A file dragged over the card can be dropped on it, which inserts it. Empty, its outline
    is dashed (a file can be dropped here); filled, solid; while a file is dragged over it, dashed
    in the accent colour, and it says what a drop does."""

    kind: FileKind
    empty_text = ""
    file_type: tuple[str, str] = ("", "")

    def create_card(self, label: str) -> None:
        self.drive_name = label
        self._drag_over = False
        self._path = ""
        self._status = ""
        SvgIcon(DRIVE_ICON, (DRIVE_ICON_SIZE, DRIVE_ICON_SIZE))
        drive_label = WideLabel(label, DRIVE_NAME_WIDTH)
        drive_label.font = DRIVE_NAME_FONT
        drive_label.set_text_color(primary_text)
        self.file_label = Label("", elide=True).expand()
        # The file name's tooltip: the image's full path.
        self.file_tooltip = ""
        self.insert_button = Button(
            "Insert…", style=CONTROL_STYLE, font=EMPHASIS_FONT, padding=INSERT_PADDING
        ).on_activate(self._insert_clicked)
        self.eject_button = IconButton(
            EJECT_ICON, tooltip="Eject", accessible_name=f"Eject {label}", style=CONTROL_STYLE
        ).on_activate(self.eject)

    def row_controls(self) -> list[Widget]:
        return [self.insert_button, self.eject_button]

    def image_path(self) -> str:
        """The drive's image ("" when empty)."""
        raise NotImplementedError

    def insert(self, path: str) -> None:
        raise NotImplementedError

    def eject(self) -> None:
        raise NotImplementedError

    def picker(self) -> Callable[[str], None]:
        """What a file picker opened now does with the path it answers."""
        raise NotImplementedError

    def _insert_clicked(self) -> None:
        self.window.choose_file(
            self.picker(),
            kind=self.kind,
            file_type=self.file_type,
            directory=start_folder(self.kind, near=self._image_folder()),
        )

    def _image_folder(self) -> str | None:
        """The folder of the drive's image (of its package, for a package path), or None."""
        if not self._path:
            return None
        path = self._path
        base = self.window.base_directory()
        split = split_package_path(path, base)
        if split is not None:
            path = split.package
        elif not os.path.isabs(path) and base is not None:
            path = os.path.join(base, path)
        return os.path.dirname(path) or None

    def accepts_file_drops(self) -> bool:
        return self.insert_button.enabled

    def on_drag_enter(self) -> None:
        self._drag_over = True
        self._show()

    def on_drag_leave(self) -> None:
        self._drag_over = False
        self._show()

    def on_file_drop(self, path: str) -> bool:
        logger.info("%s: %s dropped", self.drive_name, path)
        remember(self.kind, path)
        self.insert(path)
        return True

    def refresh_controls(self) -> None:
        self._path = self.image_path()
        self.eject_button.set_enabled(bool(self._path))
        self._show()

    def show_status(self, status: str) -> None:
        self._status = status
        self._show()

    def _show(self) -> None:
        label = self.file_label
        colour: ThemeColour
        if self._drag_over:
            text = f"Release to insert into {self.drive_name}"
            font, colour = EMPHASIS_FONT, accent_foreground
        elif self._path:
            text = media_name(self._path, self.window.base_directory())
            font, colour = EMPHASIS_FONT, primary_text
        elif self._status:
            # While live: "Ejecting", or why the drive takes no image.
            text, font, colour = self._status, REGULAR_FONT, secondary_text
        else:
            text, font, colour = self.empty_text, REGULAR_FONT, secondary_text
        label.set_text(text)
        label.set_font(font)
        label.set_text_color(colour)
        self.file_tooltip = self._path
        self.refresh()

    def on_paint(self) -> None:
        theme = fsuae_theme(self.theme)
        if self._drag_over:
            paint_card(self, theme.drop_highlight, theme.accent_foreground, dashed=True)
        elif self._path:
            paint_card(self, theme.card_background, theme.divider, dashed=False)
        else:
            paint_card(self, theme.card_background, theme.drop_target_outline, dashed=True)


class FloppyCard(DriveCard, FloppyRow):
    """A floppy drive's card (DF0, DF1)."""

    kind = FileKind.FLOPPY
    empty_text = "No disk – drop an ADF file"
    file_type = FLOPPY_FILE_TYPE

    def __init__(self, config: Configuration, window: RowWindow, drive: int) -> None:
        # By name: fsgui gives every widget class an __init__ of its own (the parent stack's
        # wrapper), so the MRO's next would be DriveCard's, which skips FloppyRow's.
        FloppyRow.__init__(self, config, window, drive)

    def image_path(self) -> str:
        return self.drive.get(self.config)

    def insert(self, path: str) -> None:
        FloppyRow.insert(self, path)

    def eject(self) -> None:
        self._eject()

    def picker(self) -> Callable[[str], None]:
        return FloppyRow.picker(self)

    def _insert_clicked(self) -> None:
        # The swap list's disks first, when it has any.
        FloppyRow.offer_insert(self, self.insert_button, lambda: DriveCard._insert_clicked(self))


class CDCard(DriveCard):
    """A CD-ROM drive's card (CD0, on the CD models). The session cannot change discs yet, so the
    card is greyed out while the configuration runs."""

    kind = FileKind.CD
    empty_text = "No disc – drop a CD image"
    file_type = CD_FILE_TYPE

    def __init__(self, config: Configuration, window: RowWindow, drive: int) -> None:
        self.cd = CDDrive(drive)
        super().__init__(config, self.cd, window, f"CD{drive}:")

    def image_path(self) -> str:
        return self.cd.get(self.config)

    def insert(self, path: str) -> None:
        self.apply_edit(self.cd.edit(self.config, path))

    def eject(self) -> None:
        self.apply_edit(self.cd.edit(self.config, ""))

    def picker(self) -> Callable[[str], None]:
        live = self.config.live

        def answer(path: str) -> None:
            if self.config.live is not live:
                self.window.show_message(
                    f"{os.path.basename(path)} was not inserted: the configuration was started "
                    "while the file was being chosen."
                )
                return
            self.insert(path)

        return answer


class PortSettings:
    """A port's mode and device, explicit and reverted together in the port's row."""

    def __init__(self, port: int) -> None:
        self.mode = JoystickPort(port)
        self.device = PortDevice(port)
        self.keys = self.mode.keys.union(self.device.keys)

    def is_explicit(self, config: Configuration) -> bool:
        return self.mode.is_explicit(config) or self.device.is_explicit(config)

    def revert_edit(self, config: Configuration) -> Edit:
        # Only what is explicit, so that a live configuration takes the device's revert.
        return Edit.combine(
            *(s.revert_edit(config) for s in (self.mode, self.device) if s.is_explicit(config))
        )


# The keyboard as a joystick: the keys FS-UAE maps (app/map_ports.py).
KEYBOARD_TEXT = "Keyboard (cursor keys + Right Ctrl)"


class PortDeviceChoice(Choice):
    """The host device a port receives input from: Auto (showing the device it stands for), the
    mice, the keyboard, the connected gamepads and joysticks by name, and Nothing. A device the
    configuration names that is not connected is shown as such. Controlled: the card sets the value
    and Auto's device, and the items follow the connected devices. While the port has nothing
    connected, it shows Nothing."""

    AUTO = ""

    def __init__(self, port: int, *, style: FlatStyle | None = None) -> None:
        self._devices = InputDeviceService.instance()
        super().__init__([], font=EMPHASIS_FONT, controlled=True, style=style)
        self.port = port
        self.on(self._devices.device_added, lambda _device: self.mark_stale())
        self.on(self._devices.device_removed, lambda _device: self.mark_stale())
        self._value = self.AUTO
        self._connected = True
        self._auto_name = ""
        self.mark_stale()

    def set_value(self, value: str, *, connected: bool = True, auto_name: str = "") -> None:
        """Shows the device (Nothing while the port has nothing connected), and the name of the
        device Auto stands for ("": none), at once (the card sets them in its own refresh)."""
        if (value, connected, auto_name) != (self._value, self._connected, self._auto_name):
            self._value = value
            self._connected = connected
            self._auto_name = auto_name
            self.on_refresh()

    def on_refresh(self) -> None:
        devices = self._devices.devices
        items = [Item(f"Auto ({self._auto_name or 'Nothing'})", data=self.AUTO)]
        items += [Item(d.name, data=d.name) for d in devices if d.type == InputDevice.TYPE_MOUSE]
        items += [
            Item(KEYBOARD_TEXT if d.name == "Keyboard" else d.name, data=d.name)
            for d in devices
            if d.type == InputDevice.TYPE_KEYBOARD
        ]
        items += [
            Item(d.name, data=d.name)
            for d in devices
            if d.type not in (InputDevice.TYPE_MOUSE, InputDevice.TYPE_KEYBOARD)
        ]
        names = [device.name for device in devices]
        if self._value not in (self.AUTO, PortDevice.NO_DEVICE) and self._value not in names:
            items.append(Item(f"{self._value} (not connected)", data=self._value))
        items.append(Item("Nothing", data=PortDevice.NO_DEVICE))
        if not same_items(items, self.items):
            self.set_items(items)
        shown = self._value if self._connected else PortDevice.NO_DEVICE
        index = self.find_index_by_data(shown)
        if index is not None:
            self.set_index(index)


# What can be connected to a port on the Amiga's side, as the segments show them.
PORT_MODE_SEGMENTS: tuple[tuple[PortMode, str, str], ...] = (
    ("joystick", "Amiga joystick", "Summary/joystick.svg"),
    ("mouse", "Amiga mouse", "Summary/mouse.svg"),
    ("cd32 gamepad", "CD32 gamepad", "Summary/cd32.svg"),
)
# The picture of what is connected, before the port's name.
PORT_DEVICE_ICONS: dict[PortMode, str] = {
    "joystick": "Summary/device-joystick.svg",
    "mouse": "Summary/device-mouse.svg",
    "cd32 gamepad": "Summary/device-cd32.svg",
    "nothing": "Summary/device-nothing.svg",
}
DISCONNECT_HINT = " (click again to disconnect)"
PORT_DESCRIPTIONS = {0: "Mouse port", 1: "Joystick port"}


class PortRow(Card):
    """A joystick port's card: its name and what it is, what is connected to it (a segment per
    kind, clicked again to disconnect it), and the host device it receives input from."""

    def __init__(self, config: Configuration, window: RowWindow, port: int) -> None:
        self.port = PortSettings(port)
        self.port_number = port
        # Auto's device depends on the other port too.
        self.display_keys = JoystickPort(1 - port).keys
        super().__init__(config, self.port, window, f"Port {port}")
        devices = InputDeviceService.instance()
        self.on(devices.device_added, lambda _device: self.mark_stale())
        self.on(devices.device_removed, lambda _device: self.mark_stale())
        # The device the device assignment has chosen for Auto in the running session.
        self._input_port = None
        for input_port in InputPortService.instance().ports:
            if input_port.name == f"Joystick port {port}":
                self._input_port = input_port
                self.on(input_port.auto_device, lambda _device: self.mark_stale())

    def create_card(self, label: str) -> None:
        self.device_icon = SvgIcon(PORT_DEVICE_ICONS["nothing"], (PORT_ICON_SIZE, PORT_ICON_SIZE))
        with VerticalLayout(gap=PORT_LABEL_GAP):
            name = WideLabel(label, PORT_LABEL_WIDTH)
            name.font = PORT_FONT
            name.set_text_color(primary_text)
            self.description = Label(
                PORT_DESCRIPTIONS[self.port_number],
                font=PORT_DESCRIPTION_FONT,
                text_color=secondary_text,
            )
        items = [Item(text, data=mode, icon=icon) for mode, text, icon in PORT_MODE_SEGMENTS]
        self.choice = SegmentedChoice(items, controlled=True, style=SEGMENT_STYLE)
        self.choice.set_min_width(len(items) * SEGMENT_WIDTH + len(items) - 1)
        self.on(self.choice.selected, self._mode_selected)
        arrow = SvgIcon(ARROW_ICON, ARROW_SIZE, tertiary_text)
        arrow.accessible_name = "receives input from"
        # Expanding from a fixed minimum width, so that it keeps its width as devices come and go.
        self.device_choice = PortDeviceChoice(self.port_number, style=CONTROL_STYLE)
        self.device_choice.set_min_width(DEVICE_MIN_WIDTH).expand()
        self.on(self.device_choice.selected, self._device_selected)

    def row_controls(self) -> list[Widget]:
        return [self.choice, self.device_choice]

    def probe_edit(self) -> Edit:
        # The device: the mode has no live operation, and is greyed out on its own.
        return Edit.of(RevertSetting(self.port.device.key))

    def live_keys(self) -> list[StoreKey]:
        # The port's own: its device's keys also have the other port's, which a moved device edits.
        return [SettingKey(self.port.device.key), SettingKey(self.port.mode.key)]

    def mode_text(self) -> str:
        """What the segments show: the connected kind's name, or Nothing."""
        index = self.choice.index
        return PORT_MODE_SEGMENTS[index][1] if index != NO_INDEX else "Nothing"

    def _mode_selected(self, index: int) -> None:
        mode = PORT_MODE_SEGMENTS[index][0]
        if mode == self.port.mode.get(self.config):
            mode = "nothing"
        self.apply_edit(self.port.mode.edit(self.config, mode))

    def _device_selected(self, index: int) -> None:
        device: str = self.device_choice.item_data(index)
        self.apply_edit(self.port.device.edit(self.config, device))

    def refresh_controls(self) -> None:
        mode = self.port.mode.get(self.config)
        modes = [segment[0] for segment in PORT_MODE_SEGMENTS]
        index = modes.index(mode) if mode in modes else NO_INDEX
        self.choice.set_index(index)
        for i, item in enumerate(self.choice.items):
            item.text = PORT_MODE_SEGMENTS[i][1] + (DISCONNECT_HINT if i == index else "")
        if self.config.check(Edit.of(RevertSetting(self.port.mode.key))) is not None:
            self.choice.set_enabled(False)
        connected = mode != "nothing"
        self.device_icon.set_image(PORT_DEVICE_ICONS.get(mode, PORT_DEVICE_ICONS["nothing"]))
        self.description.set_text(
            PORT_DESCRIPTIONS[self.port_number] if connected else "Not connected"
        )
        self.device_choice.set_value(
            self.port.device.get(self.config), connected=connected, auto_name=self._auto_name()
        )
        if not connected:
            self.device_choice.set_enabled(False)

    def _auto_name(self) -> str:
        """The name of the device Auto stands for ("": none): while the configuration runs, the
        one the device assignment has chosen; else the one it would choose for the configuration's
        ports (the session does not switch the ports' modes yet, so a running configuration's
        modes need not be the session's)."""
        if self.config.live is not None:
            device = self._input_port.auto_device.value if self._input_port is not None else None
        else:
            modes = {port: JoystickPort(port).get(self.config) for port in (0, 1)}
            chosen = {port: PortDevice(port).get(self.config) for port in (0, 1)}
            devices = InputDeviceService.instance().devices
            device = auto_devices(devices, modes, chosen)[self.port_number]
        return device.name if device is not None else ""

    def on_paint(self) -> None:
        theme = fsuae_theme(self.theme)
        paint_card(self, theme.card_background, theme.divider, dashed=False)
