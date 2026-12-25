import fsemu
from app import startzoomplan
from app.startzoomplan import Area
from fsapp.api.surface._handover import set_band
from fsapp.api.surface.v1 import Band, Role
from fsgui.scale import get_scale
from fsgui.signal import Signal
from fsgui.surfacewindow import SurfaceWindow
from fsgui.types import PixelPosition, PixelRect

from fsuae.gui.workspacewindow import WorkspaceDecorationWindow

TITLE = "Amiga"

# Black, behind the picture (maintainer, 2026-12-20; until then #1C1C1C, a dark grey).
BACKDROP_COLOUR = (0x00, 0x00, 0x00)


class EmulatorWindow(SurfaceWindow):
    """The emulator window: a top-level in the background band showing the emulation surface
    (created and drawn by fsemu) as its child and key target, so that focusing the window gives the
    Amiga the keys. The emulation surface always fills the window, which fills the host window, and
    draws only its picture: the backdrop, a child at the back covering the same rectangle, shows in
    the bars during a session, and is hidden without one.

    During the start zoom, a decoration window, its child between the backdrop and the emulation
    surface, is drawn scaled around a client rectangle, and the sidebars, in the bars around the
    target and in front of the decorations, fade in over the front end; after the zoom's motion the
    decorations fade out under them, and then the backdrop replaces them. During the zoom the window
    is in the panel band, above the front end (until F12), and the emulation surface is drawn
    through a drawn rectangle that maps the target (where fsemu fits its picture) onto the client
    rectangle, clipped to it."""

    # A press leaves it behind the icons on the workspace's backdrop, in the background band too.
    raise_on_press = False

    def __init__(self) -> None:
        super().__init__("Amiga display", fsemu.adopt_emulation_surface, band=Band.BACKGROUND)
        # Where fsgui last placed the window, in pixels in the host window.
        self._placed: PixelPosition = (0, 0)
        # The client rectangle while the decorations are shown.
        self._client: Area | None = None
        self._decorations: WorkspaceDecorationWindow | None = None
        self._last_fill_rect: PixelRect | None = None
        # The backdrop: one opaque pixel, drawn scaled over the emulation surface's rectangle, and
        # faded with its opacity.
        self._backdrop = self.surface.handle.create_child((1, 1))
        self._backdrop.canvas().fill_rectangle(0, 0, 1, 1, (*BACKDROP_COLOUR, 255))
        self._backdrop.commit()
        self._backdrop_opacity: float | None = None
        # The sidebars: during the start zoom, the bars around the target (left, right, top,
        # bottom), each one opaque pixel drawn scaled, in front of the decorations so that these
        # zoom in under them, and faded with their opacity.
        self._sidebars = [self.surface.handle.create_child((1, 1)) for _ in range(4)]
        for sidebar in self._sidebars:
            sidebar.canvas().fill_rectangle(0, 0, 1, 1, (*BACKDROP_COLOUR, 255))
            sidebar.commit()
        self._sidebars_opacity: float | None = None
        self._content.raise_()
        # Emitted in fsgui's UI frame when fill_rect has changed (the host window was resized).
        self.fill_rect_changed = Signal[[]]()

    def fill_rect(self) -> PixelRect:
        """The emulation surface's rectangle, filling the window, in pixels in the host window."""
        return (*self._placed, *self.get_surface_size())

    def client_rect(self) -> Area | None:
        """The client rectangle the decorations are around, or None without them."""
        return self._client

    def decorations(self) -> WorkspaceDecorationWindow | None:
        return self._decorations

    def begin_start_zoom(self) -> WorkspaceDecorationWindow:
        """The decorations for a start zoom, hidden until show_start_zoom (after a restore)."""
        self.restore()
        self._decorations = WorkspaceDecorationWindow(TITLE, role=Role.CHILD, parent=self)
        self._decorations.set_focusable(False)
        return self._decorations

    def show_start_zoom(self, client: Area) -> None:
        """Shows the decorations around the client rectangle (pixels in the host window), drawn at
        that size, with the window above the front end until it is lowered."""
        decorations = self._decorations
        assert decorations is not None
        self._size_decorations(decorations, client)
        # Above the front end's windows, behind the host window chrome (the chrome band).
        set_band(self.surface.handle, Band.PANEL)
        # Black in the client area until the first frame (on_first_frame).
        fsemu.set_filled_while_empty(True)
        decorations.show()
        # Backdrop (never raised), decorations (raised as shown), sidebars, emulation surface, from
        # back to front.
        for sidebar in self._sidebars:
            sidebar.raise_()
        self._content.raise_()

    def place_start_zoom(self, client: Area, target: PixelRect | None) -> None:
        """Draws the decorations around the client rectangle, in this UI frame, and during the zoom
        (with fsemu's target for the emulation surface) the emulation surface's target onto it,
        clipped to it; after the zoom (target None), the emulation surface as without one."""
        self._client = client
        decorations = self._decorations
        if decorations is not None:
            decorations.set_drawn_rectangle(
                startzoomplan.drawn_rectangle(
                    client, decorations.buffer_size(), decorations.client_rect_in_buffer()
                )
            )
        if target is None:
            self._draw_content_as_placed()
            return
        self._content.set_drawn_rectangle(
            startzoomplan.emulation_surface_drawn_rectangle(client, self.fill_rect(), target)
        )
        self._content.set_clip_rectangle(client)

    def on_first_frame(self) -> None:
        """The emulation surface has its first frame: the black before it ends."""
        fsemu.set_filled_while_empty(False)

    def lower(self) -> None:
        """Back in the background band, where it is, so that the front end's windows and F12's
        stack above it as without a zoom."""
        set_band(self.surface.handle, Band.BACKGROUND)

    def set_decorations_opacity(self, opacity: float) -> None:
        if self._decorations is not None:
            self._decorations.set_opacity(opacity)

    def destroy_decorations(self) -> None:
        if self._decorations is not None:
            self._decorations.destroy()
            self._decorations = None

    def restore(self) -> None:
        """Borderless again, the emulation surface drawn as without a zoom, the backdrop hidden (as
        with no session)."""
        self.destroy_decorations()
        self.lower()
        self._client = None
        fsemu.set_filled_while_empty(False)
        self._draw_content_as_placed()
        self.hide_backdrop()
        self.hide_sidebars()

    def show_backdrop(self, opacity: float) -> None:
        """Shows the backdrop at an opacity from 0 to 1 (opaque at 1)."""
        backdrop = self._backdrop
        if opacity != self._backdrop_opacity:
            backdrop.set_opacity(opacity)
            self._backdrop_opacity = opacity
        if not backdrop.visible:
            backdrop.show()

    def hide_backdrop(self) -> None:
        if self._backdrop.visible:
            self._backdrop.hide()

    def show_sidebars(self, target: PixelRect, opacity: float) -> None:
        """Shows the sidebars in the bars around the target (pixels in the host window), the part
        of the emulation surface's rectangle outside it, at an opacity from 0 to 1."""
        for sidebar, bar in zip(
            self._sidebars, startzoomplan.bars(self.fill_rect(), target), strict=True
        ):
            x, y, w, h = bar
            if w <= 0 or h <= 0:
                if sidebar.visible:
                    sidebar.hide()
                continue
            sidebar.set_position(x, y)
            sidebar.set_drawn_rectangle((float(x), float(y), float(w), float(h)))
            if opacity != self._sidebars_opacity:
                sidebar.set_opacity(opacity)
            if not sidebar.visible:
                sidebar.show()
        self._sidebars_opacity = opacity

    def hide_sidebars(self) -> None:
        for sidebar in self._sidebars:
            if sidebar.visible:
                sidebar.hide()
        # Set again when shown.
        self._sidebars_opacity = None

    def place_surfaces(self, position: PixelPosition) -> None:
        self._placed = position
        super().place_surfaces(position)
        fill_rect = self.fill_rect()
        if fill_rect != self._last_fill_rect:
            first = self._last_fill_rect is None
            self._last_fill_rect = fill_rect
            x, y, w, h = fill_rect
            self._backdrop.set_position(x, y)
            self._backdrop.set_drawn_rectangle((float(x), float(y), float(w), float(h)))
            if not first:
                self.fill_rect_changed.emit()

    def _draw_content_as_placed(self) -> None:
        self._content.set_drawn_rectangle(None)
        self._content.set_clip_rectangle(None)

    def _size_decorations(self, decorations: WorkspaceDecorationWindow, client: Area) -> None:
        """Gives the decorations the client rectangle's size and position, in design units."""
        scale = get_scale()
        x, y, w, h = client
        surface_x, surface_y = self.get_surface_position()
        origin_x = self._placed[0] - surface_x
        origin_y = self._placed[1] - surface_y
        decorations.set_size((w / scale, h / scale))
        decorations.set_position(((x - origin_x) / scale, (y - origin_y) / scale))
