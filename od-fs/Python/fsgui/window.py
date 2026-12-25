import logging
import weakref
from typing import TYPE_CHECKING, Any, Self

from fsapp.api.surface import automation
from fsapp.api.surface.v1 import (
    Band,
    ClipboardText,
    Configure,
    FocusIn,
    FocusOut,
    Keycode,
    KeyDown,
    Keymod,
    KeyUp,
    Navigation,
    NavigationEvent,
    OutsideClick,
    PointerButton,
    PointerEnter,
    PointerLeave,
    PointerMotion,
    PointerShape,
    PointerWheel,
    Role,
    ScaleSupport,
    SurfaceEvent,
    TextEditing,
    TextInput,
)
from fsapp.api.surface.v1 import Surface as SurfaceHandle

from . import _stale, _uitree
from .internal.api import get_api
from .internal.surface import Surface
from .keys import has_shortcut_modifiers
from .scale import get_scale, position_from_pixels, size_to_pixels, to_pixels
from .theme import FOCUS_RING_OUTSET, BoxShadow, Theme
from .types import (
    Borders,
    PaddingParam,
    PixelPosition,
    PixelSize,
    PointerPosition,
    Position,
    Size,
    SizeParam,
    TColour,
)
from .widget import Widget

if TYPE_CHECKING:
    from .windowtitlebar import WindowTitleBar

logger = logging.getLogger(__name__)

# The keys that move focus or a choice (Tab, the arrow keys): pressed, the window shows keyboard
# focus, until a pointer press in it.
FOCUS_MOVING_KEYS = (Keycode.TAB, Keycode.LEFT, Keycode.RIGHT, Keycode.UP, Keycode.DOWN)

# FIXME: Maybe inherit container instead, and have margins as a container
# property?

# The border's thickness inside the outline (design units; 0 for the outline alone). The thickness
# is for now the host window chrome's, free to differ later. The colours and the title bar's height
# are the theme's (fsgui/theme.py).
BORDER_THICKNESS = 0


class Window(Widget):
    # The window's position is its surface's, set in the record without a repaint.
    _repaint_on_move = False
    # Whether a press on a top-level window raises it, or only focuses it (set on the class).
    raise_on_press = True

    def __init__(
        self,
        title: str = "",
        *,
        borders: Borders | None = None,
        padding: PaddingParam = None,
        size: SizeParam = None,
        role: Role = Role.TOP_LEVEL,
        parent: "Window | None" = None,
        band: Band = Band.NORMAL,
        buffer: bool = True,
        theme: Theme | None = None,
    ):
        """A window, hidden, of its role in fsapp's stacking order: a top-level (in the band) or an
        overlay, or a child or popup of the parent window. buffer=False makes a window without a
        buffer, which draws nothing itself (a window showing another surface). With a theme, the
        window and its widgets have that look (Widget.theme), else its parent window's or the
        default theme."""
        # Before the borders, which take the title bar's height from the theme.
        self._theme = theme
        self._parent_window = parent
        # FIXME: self.params (for outline, thickness, colors, etc)

        # FIXME: Handle window offset internally and modify .surface x / y coordinates
        # accordingly? Remove "origin" support from bridge/_frame? Maybe send mouse events to
        # the surface, and then to the window, and handle any coordinate translation there?

        # Could maybe rename borders to frame?  self.frame.xxx?
        # FIXME: Some logic would also be easier if all windows have a sub-widget inside to
        # contain widgets - would remove some origin-compensating code??

        # Borders outside of the "normal" drawing area. Maybe only the Window
        # class has these? Or maybe they should be moved to the Widget class?
        self._set_borders(borders)

        # For a new scale (rescale): the minimum width the window was last fitted to its content
        # with (resize_to_fit_content), to fit it again, and whether its width and height were given
        # since, which it keeps.
        self._fit_min_width: float | None = None
        self._width_given = False
        self._height_given = False

        # Dirty: something the window draws has changed since it last painted (Widget.refresh), so
        # it must be painted and committed again. A window starts dirty.
        self._dirty = True

        # Its place in fsapp's stacking order, fixed when its surface is created.
        if (parent is not None) != (role in (Role.CHILD, Role.POPUP)):
            raise ValueError("a child or popup window has a parent, and only they have one")
        self._role = role
        self._band = band
        self._visible = False
        self._title = title
        self._window_position = (0, 0)
        self._window_size = (0, 0)

        # FIXME: Move to Widget?
        # FIXME: Differentiate between Window focus and Widget focus?
        # Whether the window's surface has keyboard focus (FocusIn and FocusOut).
        self.focused = False
        # The widget in the window with focus (Widget.grab_focus), or None.
        self._focus_widget: Widget | None = None
        # Whether the window shows keyboard focus (keyboard_focus_shown).
        self._keyboard_focus_shown = False
        # The widget that asked for the clipboard's text last (request_clipboard_text).
        self._clipboard_requester: weakref.ref[Widget] | None = None

        # The position and size the window had before zoom filled the client area with it (above
        # the reserved bottom), while it does.
        self._unzoomed: tuple[Position, Size] | None = None

        # self._focus_on_show = True
        # Whether the window may take keyboard focus (its surface's focusable flag).
        self._focusable = True

        # _update_window_size needs _title_bar property
        self._title_bar: "WindowTitleBar | None" = None

        if size is None:
            size = (1, 1)

        # self._update_window_position(size)
        self._update_window_size(size)

        super().__init__(padding=padding, parent=None, size=size)

        # FIXME: Set in Widget
        # FIXME: Make sure to clear this reference on destroy...
        self._window = self
        # Weak, so that the handler does not keep the window alive.
        window_ref = weakref.ref(self)

        def handle_surface_event(event: SurfaceEvent) -> None:
            window = window_ref()
            # fsapp can deliver events queued before the window was destroyed.
            if window is not None and not window.is_destroyed():
                window._handle_surface_event(event)

        # fsgui draws at any scale (the display scale), so its surfaces support any.
        size_pixels = self.get_surface_size()
        if parent is None:
            handle = get_api().create_surface(
                size_pixels,
                handle_surface_event,
                role=role,
                band=band,
                scale_support=ScaleSupport.ANY,
                buffer=buffer,
            )
        elif role == Role.POPUP:
            handle = parent._surface.handle.create_popup(size_pixels, handle_surface_event)
        else:
            handle = parent._surface.handle.create_child(size_pixels, handle_surface_event)
        self._surface = Surface(handle)
        self._surface.set_focusable(self._focusable)
        self._surface.set_raise_on_press(self.raise_on_press)
        # The window describes its surface for the automation channel's UI tree.
        automation.set_describer(handle, self)

        self.surface = self._surface

        self._surface_pos = (self._left_border, self._top_border)

        # self._size = size
        # self.set_size(size)

        # Importing here to sidestep circular import issues
        from .windowmanager import WindowManager

        WindowManager.get().add_window(self)

        # Maybe a more explicit way to check if the titlebar should be present?

        if self._top_border == 0:
            # self._title_bar = None
            pass
        else:
            title_bar_height = self._top_border - self.outline
            self._title_bar = self.create_title_bar(self._title, (1, title_bar_height))
            # Unfocused until on_focus (or at once from show, for a focusable window).
            self._title_bar.set_active(False)
            self._reposition_and_resize_title_bar(size)

    # def update(self):
    #     self.surface.update()

    # FIXME: A separate draw_background / erase function do run before draw?

    def center_window(self) -> Self:
        from .windowmanager import get_client_size

        size = self.get_size()
        main_size = get_client_size()

        # FIXME: Calculation is done without properly considering title bars
        # (both for main window and window) and window borders, so centering
        # may be a bit off (in the vertical direction).

        x = (main_size[0] - size[0]) // 2
        y = (main_size[1] - size[1]) // 2
        self.set_position((x, y))

        return self

    def close(self) -> None:
        # FIXME: Fire away on_close events first (probably, yes)?
        self.on_close()
        # FIXME: Make it possible to veto closing?
        self.destroy()

    def create_window_dc(self) -> "DrawingContext":
        return self._create_dc((0, 0), self.get_window_size())

    def destroy(self) -> None:
        self._close_popups()
        # Dropped with the surface: what a focused widget was editing is lost.
        self._focus_widget = None

        # Not strictly necessary to run destroy explicitly. It will be done implicitly when the
        # surface is no longer referenced, but a good idea to free the surface buffers already now
        # in case the reference is held somewhere.

        if self.surface is not None:
            automation.set_describer(self.surface.handle, None)
            self.surface.destroy()

        # Recursively destroy children
        # for child in self._children:
        #     child.destroy()

        super().destroy()
        self.surface = None

        # FIXME: Not sure if we should call on_destroy early or late
        # Called by super().destroy
        # self._on_destroy()

        from .windowmanager import WindowManager

        WindowManager.get().remove_window(self)

        # FIXME: Should maybe not be needed, but could manually free surface data and
        # schedule texture deletion now...
        # self._surface.destroy()

    # def _draw_child(self, child: Widget):
    #     child.draw()

    # def get_dc_offset(self) -> Position:
    #     return (self._left_border, self._top_border)

    # Could also be called find_child_widget_at_position (don't return self)
    def find_widget_at_position(self, position: PointerPosition):
        """Coordinates are relative to the widget itself.

        Overrides Widget implementation to account for window borders.
        """
        widget = super().find_widget_at_position(
            (position[0] - self._left_border, position[1] - self._top_border)
        )
        if widget is not None:
            return widget

        x, y = position
        ww, wh = self.get_window_size()

        if 0 <= x < ww and 0 <= y < wh:
            # print(x, y)
            if y < self._top_border and self._title_bar is not None:
                # return self._title_bar
                return self._title_bar.find_widget_at_position((position[0], position[1]))

        # x, y = position
        # for widget in reversed(self._children):
        #     wx, wy = widget.get_position()
        #     ww, wh = widget.get_size()
        #     # print(x, y, wx, wy, ww, wh)
        #     if wx <= x < wx + ww and wy <= y < wy + wh:
        #         return widget.find_widget_at_position(
        #             (position[0] - wx, position[1] - wy)
        #         )
        # # No children matched, check if self is within bounds
        # ww, wh = self.get_size()
        # if 0 <= x < ww and 0 <= y < wh:
        #     return self

        # Nope, coordinates are outside even self
        return None

    def focus(self) -> None:
        """Asks for keyboard focus for the window (ignored unless it is focusable and visible). The
        window is drawn focused at once (the window manager's expect_focus), and focus_window
        follows when it is granted (FocusIn)."""
        from .windowmanager import WindowManager

        self._surface.request_focus()
        WindowManager.get().expect_focus(self)

    @property
    def focus_widget(self) -> Widget | None:
        """The widget in the window with focus, or None: it gets the keys, navigation and text
        before the window (Widget.on_key_press, on_navigate and on_text_input) while the window has
        keyboard focus, and the window's surface asks for text input while it takes text."""
        return self._focus_widget

    def set_focus_widget(self, widget: Widget | None) -> None:
        """Gives focus to the widget in the window, or with None to none: the widget that had it
        gets on_focus_lost, then the new one on_focus_gained."""
        old = self._focus_widget
        if widget is old:
            return
        self._focus_widget = widget
        # The focus ring moves with it.
        self.mark_dirty()
        self._surface.set_text_input(widget is not None and widget.takes_text_input())
        # The new widget gives its own text input area, if it has one.
        self._surface.set_text_input_area(None)
        if old is not None:
            old.on_focus_lost()
        if widget is not None:
            widget.on_focus_gained()

    def keyboard_focus_shown(self) -> bool:
        """Whether the window shows keyboard focus: the last of Tab, the arrow keys and a pointer
        press in it was a key (so that every focused widget shows its focus ring)."""
        return self._keyboard_focus_shown

    def set_keyboard_focus_shown(self, shown: bool) -> None:
        if shown != self._keyboard_focus_shown:
            self._keyboard_focus_shown = shown
            self.mark_dirty()

    def _focus_ring_widget(self) -> Widget | None:
        """The widget whose focus ring shows, or None."""
        widget = self._focus_widget
        if widget is None or not self.focused or not widget.enabled or widget.is_destroyed():
            return None
        if not (widget.focus_ring_on_any_focus() or self._keyboard_focus_shown):
            return None
        parent: Any = widget
        while isinstance(parent, Widget):
            if parent.is_hidden():
                return None
            parent = parent.parent
        return widget

    def _paint_focus_ring(self) -> None:
        """The focus ring, after the window's widgets, so that none paints over it; clipped only
        by the scroll areas the widget is in, each widened by FOCUS_RING_OUTSET."""
        from .scrollarea import ScrollArea

        widget = self._focus_ring_widget()
        if widget is None:
            return
        ring = widget.focus_ring_rect()
        if ring is None:
            return
        areas = []
        parent: Any = widget.parent
        while isinstance(parent, Widget) and parent is not self:
            if isinstance(parent, ScrollArea):
                areas.append(parent)
            parent = parent.parent
        pushed = 0
        try:
            for area in reversed(areas):
                x, y = area.get_dc_offset()
                area._create_dc(
                    (x - FOCUS_RING_OUTSET, y - FOCUS_RING_OUTSET),
                    (area.width + 2 * FOCUS_RING_OUTSET, area.height + 2 * FOCUS_RING_OUTSET),
                ).push_clip()
                pushed += 1
            position, size, radius = ring
            widget.theme.paint_focus_ring(widget.create_dc(), position, size, radius)
        finally:
            for _ in range(pushed):
                pop_clip()

    def draw(self) -> None:
        super().draw()
        self._paint_focus_ring()

    def forget_focus_widget(self, widget: Widget) -> None:
        """The widget is destroyed: if it has focus, no widget has it, and the widget hears
        nothing (what it was editing is dropped)."""
        if self._focus_widget is widget:
            self._focus_widget = None
            self._surface.set_text_input(False)
            self._surface.set_text_input_area(None)

    def focus_chain(self) -> list[Widget]:
        """The widgets that Tab moves focus between, in order: those in the window that accept
        focus and are enabled and shown, in the order of the widget tree (each widget before its
        children, the children in the order they were added)."""
        chain: list[Widget] = []

        def visit(widget: Widget) -> None:
            for child in widget._children:
                if child.is_hidden():
                    continue
                if child.enabled and child.accepts_focus():
                    chain.append(child)
                visit(child)

        visit(self)
        return chain

    def focus_next(self, backwards: bool = False) -> bool:
        """Moves focus to the next widget in the focus chain (the previous one when backwards),
        round to the first (last), or to the first (last) when none has focus, and scrolls it into
        view. Returns False when the chain is empty."""
        chain = self.focus_chain()
        if not chain:
            return False
        step = -1 if backwards else 1
        if self._focus_widget in chain:
            index = (chain.index(self._focus_widget) + step) % len(chain)
        else:
            index = len(chain) - 1 if backwards else 0
        widget = chain[index]
        self.set_focus_widget(widget)
        widget.scroll_into_view()
        widget.on_tab_focus()
        return True

    def set_text_input_area(self, area: tuple[int, int, int, int] | None, cursor: int = 0) -> None:
        """Where the focused widget's text is ((x, y, width, height) in pixels relative to the
        window's surface, as DrawingContext.surface_pixel_rect gives it) and the caret's offset in
        it, for the host's input method (its candidate window); None for nowhere."""
        self._surface.set_text_input_area(area, cursor)

    def request_clipboard_text(self, widget: Widget) -> None:
        """Asks for the clipboard's text for the widget (Widget.request_clipboard_text)."""
        self._clipboard_requester = weakref.ref(widget)
        self._surface.request_clipboard_text()

    def set_pointer_shape(self, shape: PointerShape) -> None:
        """The pointer's shape over the window's surface (the window manager sets it from the
        widget under the pointer)."""
        self._surface.set_pointer_shape(shape)

    def _handle_surface_event(self, event: SurfaceEvent) -> None:
        from .windowmanager import WindowManager

        window_manager = WindowManager.get()
        match event:
            case PointerEnter(x=x, y=y) | PointerMotion(x=x, y=y):
                window_manager.handle_pointer_motion(self, self._from_pixels(x, y))
            case PointerLeave():
                window_manager.handle_pointer_leave(self)
            case PointerButton(
                x=x, y=y, button=button, down=down, clicks=clicks, modifiers=modifiers
            ):
                if down:
                    self.set_keyboard_focus_shown(False)
                window_manager.handle_pointer_button(
                    self, self._from_pixels(x, y), button, down, clicks, modifiers
                )
            case PointerWheel(x=x, y=y, dx=dx, dy=dy):
                window_manager.handle_pointer_wheel(self, self._from_pixels(x, y), dx, dy)
            case KeyDown():
                if event.keycode in FOCUS_MOVING_KEYS and not has_shortcut_modifiers(event):
                    self.set_keyboard_focus_shown(True)
                if self._focus_widget is not None and self._focus_widget.on_key_press(event):
                    pass
                elif not self._handle_tab(event):
                    self.on_key_down(event)
            case KeyUp():
                self.on_key_up(event)
            case TextInput(text=text):
                if self._focus_widget is not None:
                    self._focus_widget.on_text_input(text)
            case TextEditing(text=text, start=start, length=length):
                if self._focus_widget is not None:
                    self._focus_widget.on_text_editing(text, start, length)
            case ClipboardText(text=text):
                requester = self._clipboard_requester() if self._clipboard_requester else None
                self._clipboard_requester = None
                if requester is not None and requester is self._focus_widget:
                    requester.on_clipboard_text(text)
            case NavigationEvent(value=value):
                logger.debug("%r: %r", self, event)
                if self._focus_widget is None or not self._focus_widget.on_navigate(event):
                    self.on_navigation(event)
                if value == Navigation.MENU:
                    window_manager.menu_navigation.emit(self)
            case OutsideClick():
                self.on_outside_click()
            # A popup that has the keys leaves the focused look on its tree's top-level window.
            case FocusIn():
                window_manager.focus_window(self.get_top_level_window())
            case FocusOut():
                window_manager.unfocus_window(self.get_top_level_window())
            case Configure(scale=surface_scale):
                window_manager.handle_surface_scale(surface_scale)
            case _:
                pass

    def _handle_tab(self, event: KeyDown) -> bool:
        """Tab and Shift+Tab (without the other modifiers) move focus along the focus chain, when
        it has a widget; returns whether the key was taken."""
        if event.keycode != Keycode.TAB or has_shortcut_modifiers(event):
            return False
        return self.focus_next(backwards=bool(event.modifiers & Keymod.SHIFT))

    def _from_pixels(self, x: float, y: float) -> PointerPosition:
        """A pointer position in pixels relative to the window's surface, in design units relative
        to the window."""
        return position_from_pixels((x, y), get_scale())

    def get_window_position(self) -> Position:
        return self._window_position

    def move_window(self, position: Position) -> Self:
        """Moves the window so that its outer edge (its title bar and borders included) is at
        position; move places its content."""
        return self.move((position[0] + self._left_border, position[1] + self._top_border))

    def get_title(self) -> str:
        return self._title

    def describe_text(self) -> str:
        return self._title

    def describe_surface(self, context: automation.DescribeContext) -> dict[str, Any]:
        """The window's surface's description for the automation channel's UI tree
        (fsapp.api.surface.automation's describer): its class and widget tree."""
        return _uitree.describe_window(self, context)

    def widget_at(self, x: float, y: float) -> str | None:
        """The path of the widget that a press at the position (pixels relative to the window's
        surface) would go to, the window's own where no widget is there, or None outside it
        (fsapp.api.surface.automation's describer, for ui.hittest)."""
        from .windowmanager import WindowManager

        # REVIEW: The window manager's plain lookup: while a press is handed over to a widget in
        # another window (_find_widget), a real press would go there instead.
        widget = WindowManager.get().find_widget_in(self, self._from_pixels(x, y))
        return None if widget is None else _uitree.widget_path(widget)

    def set_title(self, title: str) -> None:
        self._title = title
        title_bar = getattr(self, "_title_bar", None)
        if title_bar is not None:
            title_bar.set_title(title)

    def get_window_size(self) -> Size:
        return self._window_size

    def get_surface_position(self) -> PixelPosition:
        """The window's position (with its borders) in pixels, relative to the main window's client
        area: rounded on its own, so that the window keeps its size in pixels when it moves."""
        scale = get_scale()
        return (
            to_pixels(self._window_position[0], scale),
            to_pixels(self._window_position[1], scale),
        )

    def get_surface(self) -> SurfaceHandle:
        """The window's surface (version 1 of the surface API), for calls that take one."""
        return self._surface.handle

    def get_shadow(self) -> BoxShadow | None:
        """The shadow the window casts, which it asks fsapp for in every UI frame: by default the
        theme's window shadow for a top-level with a title bar in the normal band, none while it is
        zoomed, and none for other windows. The same focused or not (the title bar shows the
        focus). A window class that casts another shadow, or one where it has none, overrides
        this."""
        if (
            self._title_bar is None
            or self._role != Role.TOP_LEVEL
            or self._band != Band.NORMAL
            or self._unzoomed is not None
        ):
            return None
        return self.theme.window_shadow

    def get_surface_size(self) -> PixelSize:
        """The window's size (with its borders) in pixels: its surface's size, rounded as the
        drawing context rounds the window's far edges."""
        return size_to_pixels(self._window_size, get_scale())

    def place_surfaces(self, position: PixelPosition) -> None:
        """Places the window's surface at position (pixels in the host window), as fsgui does in
        every UI frame after the window's update. A window with child surfaces places them too."""
        self._surface.set_position(position)

    def move(self, position: Position) -> Self:
        self._update_window_position(position)
        super().move(position)
        return self

    def on_bring_to_front(self) -> None:
        pass

    def on_blur(self) -> None:
        if self._title_bar is not None:
            self._title_bar.set_active(False)

    def on_close(self) -> None:
        pass

    def on_focus(self) -> None:
        if self._title_bar is not None:
            self._title_bar.set_active(True)

    def _notify_focus_widget(self) -> None:
        """The window has gained or lost keyboard focus: its focused widget hears of it."""
        if self._focus_widget is not None:
            self._focus_widget.on_window_focus_changed()

    def on_key_down(self, event: KeyDown) -> None:
        """A key pressed while the window has keyboard focus."""

    def on_key_up(self, event: KeyUp) -> None:
        """A key released while the window has keyboard focus."""

    def on_navigation(self, event: NavigationEvent) -> None:
        """Navigation from a gamepad or a navigation key while the window has keyboard focus (after
        the key's on_key_down)."""

    def on_outside_click(self) -> None:
        """A press outside every open popup, for a popup window (which no window gets)."""

    def on_paint(self) -> None:
        self.paint_background()
        self.paint_border()

    def paint_background(self) -> None:
        # surface = self.surface.get_surface()
        fill = self.get_background_colour() or self.theme.window_background
        # fsapp.draw_filled_rectangle(surface, (0, 0), self.get_size(), fill)

        # dc = self.create_dc()
        # dc.set_fill_color(fill)
        # dc.draw_filled_rectangle((0, 0), self.get_size())

        dc = self.create_window_dc()
        dc.set_fill_colour(fill)
        # Below the title bar from edge to edge: the outline, a line, can be thinner than its unit,
        # and the background fills the pixels between it and the content.
        window_width, window_height = self.get_window_size()
        dc.draw_filled_rectangle(
            (0, self._top_border), (window_width, window_height - self._top_border)
        )
        # self.draw_border()

        # for child in self._children:
        #     # self.draw_child(child)
        #     child.draw_background()

    def create_title_bar(self, title: str, size: Size) -> "WindowTitleBar":
        """The title bar of a decorated window, fsgui's own by default. A window class with a title
        bar of its own (a subclass of WindowTitleBar) returns it here."""
        from .windowtitlebar import WindowTitleBar

        return WindowTitleBar(self, title, size)

    def outline_colour(self) -> TColour:
        """The colour of the outline around the window below its title bar."""
        return self.theme.window_outline_colour(self.focused)

    def title_bar_outline_colour(self) -> TColour:
        """The colour of the outline around the title bar: above it and at its sides."""
        return self.outline_colour()

    def paint_border(self) -> None:
        dc = self.create_window_dc()
        size = self.get_window_size()
        outline = self.outline

        # The top "border" is drawn by the title bar widget. The outline is drawn around it, and the
        # title bar's colour fills the pixels between them.
        if self._title_bar is not None:
            title_bar_colour = self._title_bar.get_background_colour()
            assert title_bar_colour is not None
            dc.set_fill_colour(title_bar_colour)
            dc.draw_filled_rectangle((0, 0), (size[0], self._top_border))
        if outline:
            left = bool(self._left_border)
            right = bool(self._right_border)
            if self._top_border:
                dc.set_pen_colour(self.title_bar_outline_colour())
                dc.draw_outline(
                    (0, 0), (size[0], self._top_border), right=right, bottom=False, left=left
                )
            dc.set_pen_colour(self.outline_colour())
            dc.draw_outline(
                (0, self._top_border),
                (size[0], size[1] - self._top_border),
                top=False,
                right=right,
                bottom=bool(self._bottom_border),
                left=left,
            )

        dc.set_fill_colour(self.theme.title_bar_colour(self.focused))
        side_height = size[1] - self._top_border - self._bottom_border
        if self._left_border:
            dc.draw_filled_rectangle(
                (outline, self._top_border), (self._left_border - outline, side_height)
            )
        if self._right_border:
            dc.draw_filled_rectangle(
                (size[0] - self._right_border, self._top_border),
                (self._right_border - outline, side_height),
            )
        if self._bottom_border:
            dc.draw_filled_rectangle(
                (outline, size[1] - self._bottom_border),
                (size[0] - 2 * outline, self._bottom_border - outline),
            )

        # if self._left_border:
        #     line_color = (0xAA, 0xAA, 0xAA, 0xFF)
        #     dc.draw_line((0, 0), (window_size[0] - 1, 0), line_color)
        #     dc.draw_line((0, 1), (0, window_size[1] - 2), line_color)
        #     dc.draw_line(
        #         (window_size[0] - 1, 1),
        #         (window_size[0] - 1, window_size[1] - 2),
        #         line_color,
        #     )
        #     dc.draw_line(
        #         (0, window_size[1] - 1),
        #         (window_size[0] - 1, window_size[1] - 1),
        #         line_color,
        #     )

    def rescale(self) -> None:
        """The scale has changed (WindowManager.rescale_windows): the window keeps its position and
        size, fitted to its content again if it was (minimum sizes from text may have changed),
        takes a surface of its new size in pixels and is painted again."""
        if self._fit_min_width is not None and self.layout is not None:
            width, height = self._calculate_fit_size(self._fit_min_width)
            if self._width_given:
                width = self.get_width()
            if self._height_given:
                height = self.get_height()
            self._set_size((width, height))
        self.mark_dirty()

    def restyle(self) -> None:
        """The theme has changed (Widget.set_theme, theme.set_default_theme): the title bar takes
        its colours again, and the window is fitted to its content again and painted, as for a new
        scale (metrics may have changed; the layout runs in every UI frame)."""
        # REVIEW: The borders (the title bar's height) are fixed when the window is made; a theme
        # with another title bar height applies to windows made after it is set.
        if self._title_bar is not None:
            self._title_bar.set_active(self.focused)
        self.rescale()

    def _theme_parent(self) -> Widget | None:
        # A child or popup window looks as its parent window does.
        return self._parent_window

    def raise_(self) -> None:
        from .windowmanager import WindowManager

        WindowManager.get().bring_window_to_front(self)

    def send_to_back(self) -> None:
        """Asks fsapp to lower the window behind the others in its band. When it has keyboard
        focus, fsapp gives the focus to the window in front, which is then drawn active."""
        from .windowmanager import WindowManager

        WindowManager.get().send_window_to_back(self)

    def raise_or_lower(self) -> None:
        """A depth gadget: asks fsapp to send the window to the back when no window in front of it
        in its band overlaps it, keeping keyboard focus (send_to_back gives it to the window in
        front), and otherwise to raise it."""
        if self.surface is not None:
            self.surface.raise_or_lower_surface()

    def is_zoomed(self) -> bool:
        """Whether zoom fills the client area with the window (zoom)."""
        return self._unzoomed is not None

    def zoom(self) -> None:
        """The title bar's maximize button, or a double click on the bar: by default, the window
        fills the client area above its reserved bottom (set_reserved_bottom) with its title bar,
        without its outline, and the next zoom gives it back the position, size and outline it had.
        A window class can zoom another way by overriding this."""
        from .windowmanager import get_client_size, get_reserved_bottom

        if self._unzoomed is not None:
            position, size = self._unzoomed
            self._unzoomed = None
            self._set_outline(1)
        else:
            self._unzoomed = (self.get_position(), self.get_size())
            self._set_outline(0)
            client_width, client_height = get_client_size()
            position = (self._left_border, self._top_border)
            size = (
                client_width - self._left_border - self._right_border,
                client_height - get_reserved_bottom() - self._top_border - self._bottom_border,
            )
        self.set_position(position)
        self.set_size(size)
        # Also where the content keeps its position or size, and only the outline changes.
        self._update_window_position(position)
        self._update_window_size(size)
        self.mark_dirty()

    def resize(self, size: Size) -> Self:
        self.set_size(size)
        return self

    def resize_to_fit_content(self, min_width: float = 0) -> None:
        """Resizes the window to its layout's minimum size, at least min_width wide. It is fitted
        again when the scale changes."""
        if self.layout is None:
            logger.warning("resize_to_fit_content called without layout")
            return

        self._fit_min_width = min_width
        self._width_given = False
        self._height_given = False
        self._set_size(self._calculate_fit_size(min_width))

    def _calculate_fit_size(self, min_width: float) -> Size:
        """The layout's minimum size, at least min_width wide."""
        assert self.layout is not None
        layout_min_width = self.layout.calculate_min_width()
        width = max(layout_min_width + self.padding[1] + self.padding[3], min_width)
        height = (
            self.layout.calculate_min_height(width - self.padding[1] - self.padding[3])
            + self.padding[0]
            + self.padding[2]
        )
        return width, height

    def set_size(self, size: Size) -> None:
        self._width_given = True
        self._height_given = True
        self._set_size(size)

    def set_width(self, width: float) -> Self:
        self._width_given = True
        self._set_size((width, self.get_height()))
        return self

    def set_height(self, height: float) -> Self:
        self._height_given = True
        self._set_size((self.get_width(), height))
        return self

    @property
    def focusable(self) -> bool:
        return self._focusable

    def set_focusable(self, focusable: bool) -> None:
        self._focusable = focusable
        self._surface.set_focusable(focusable)

    # def set_focus_on_show(self, focus_on_show) -> None:
    #     self._focus_on_show = focus_on_show

    def _set_position(self, position: Position) -> None:
        self._update_window_position(position)
        super()._set_position(position)

    def _set_size(self, size: Size) -> None:
        self._update_window_size(size)
        super()._set_size(size)

    def show(self) -> Self:
        """Ensures that the window is visible raised and focused."""
        self.set_visible(True)
        self.raise_()
        if self._focusable:
            self.focus()
        return self

    def update(self) -> None:
        # FIXME: Consider also skipping layout_children if the window is not visible; then later,
        # if the window becomes visible, make sure layout is run and dirty regions are redrawn.

        # if self.layout is not None:
        #     # Set position and size for layout first
        #     self.layout.x = 0
        #     self.layout.y = 0
        #     self.layout.width = self.get_width()
        #     self.layout.height = self.get_height()
        #     self.layout.layout_children()

        # A widget that the layout moves or resizes makes the window dirty (Widget._set_position,
        # Widget._set_size).
        # REVIEW: The layout runs in every UI frame; it could run only when something asks for it
        # (a widget added, removed or resized, its text or the window's size changed).
        self.layout_children()

        shadow = self.get_shadow()
        self._surface.set_shadow(None if shadow is None else shadow.to_shadow(get_scale()))

        surface_size = self.get_surface_size()
        if self._surface.get_size() != surface_size:
            logger.debug("Window has changed size, must update surface")
            self._surface.resize(surface_size)
            # The resized surface's buffer has lost its content.
            self._dirty = True

        # self.draw_background()
        # A hidden window is not painted, and stays dirty until it is shown. An empty one neither;
        # a window that is only a title bar (no content, as the Clock's digital clock) is painted.
        window_width, window_height = self._window_size
        if self._dirty and self.visible and window_width > 0 and window_height > 0:
            # Cleared before painting, so that a refresh while painting is not lost.
            self._dirty = False
            self.draw()
            # Nothing drawn shows before it is committed. A dirty window is painted and committed
            # whole.
            self._surface.commit()

        # im = self.surface._image
        # draw = ImageDraw.Draw(im)
        # "BGRA"
        # fill = (0, 255, 0, 255)
        # fill = (255, 0, 0, 255)
        # G B - R
        # fill = (255, 255, 255, 255)
        # draw.rectangle([(0, 0), (im.size[0] - 1, im.size[1] - 1)], fill)
        # print("draw", im.size)
        # draw.line([(200, 10), (400, 10)], fill=128, width=4)

        # surface = self.surface.get_surface()
        # size = self.size
        # fill = self.style.background_color
        # fsapp.draw_filled_rectangle(surface, (0, 0, size[0], size[1]), fill)

    def _set_borders(self, borders: Borders | None) -> None:
        # The outline is a border of one design unit, outside the title bar (0 while zoomed).
        self.outline = 1
        self._has_default_borders = borders is None
        self.thickness = BORDER_THICKNESS
        if borders is not None:
            self._top_border = borders.top
            self._right_border = borders.right
            self._bottom_border = borders.bottom
            self._left_border = borders.left
        else:
            self._top_border = self.theme.title_bar_height + self.outline
            self._right_border = self.thickness + self.outline
            self._bottom_border = self.thickness + self.outline
            self._left_border = self.thickness + self.outline

    def _set_outline(self, outline: int) -> None:
        """The outline's width (1, or 0 for none), which the default borders include. The caller
        places and sizes the window again."""
        if not self._has_default_borders:
            return
        change = outline - self.outline
        self.outline = outline
        self._top_border += change
        self._right_border += change
        self._bottom_border += change
        self._left_border += change
        self._surface_pos = (self._left_border, self._top_border)

    def _update_window_position(self, position: Position) -> None:
        window_x = position[0] - self._left_border
        window_y = position[1] - self._top_border
        self._window_position = (window_x, window_y)
        # self._surface.
        # Let fsgui._frame set the final position, after considering "origin"?
        # self._surface.set_position(self._window_position)

    def _reposition_and_resize_title_bar(self, size: Size) -> None:
        if self._title_bar is None:
            return

        title_bar_size = (
            size[0] + self._left_border + self._right_border - 2 * self.outline,
            self._top_border - self.outline,
        )
        # title_bar_size = (
        #     size[0] + self._left_border + self._right_border - 2,
        #     self._top_border - 1,
        # )
        self._title_bar.set_position(
            (-self._left_border + self.outline, -self._top_border + self.outline)
        )
        self._title_bar.set_size(title_bar_size)

    def _update_window_size(self, size: Size) -> None:
        window_width = size[0] + self._left_border + self._right_border
        window_height = size[1] + self._top_border + self._bottom_border
        self._window_size = (window_width, window_height)

        if self._title_bar is not None:
            self._reposition_and_resize_title_bar(size)

    def _close_popups(self) -> None:
        """Closes the popups below the window in its tree: they are not open while it is hidden, and
        would otherwise stay in the window manager after it is destroyed."""
        from .windowmanager import WindowManager

        for window in WindowManager.get().get_windows():
            if window._role != Role.POPUP or window.is_destroyed():
                continue
            ancestor = window._parent_window
            while ancestor is not None and ancestor is not self:
                ancestor = ancestor._parent_window
            if ancestor is self:
                window.close()

    def get_top_level_window(self) -> "Window":
        """The top-level window of the window's tree (itself unless it is a child or popup)."""
        window = self
        while window._parent_window is not None:
            window = window._parent_window
        return window

    @property
    def role(self) -> Role:
        return self._role

    @property
    def band(self) -> Band:
        """The band of a top-level window (normal for the other roles)."""
        return self._band

    @property
    def visible(self) -> bool:
        return self._visible

    # FIXME: Deprecated?
    def is_visible(self) -> bool:
        return self.visible

    def mark_dirty(self) -> None:
        """Marks the window dirty: something it draws has changed, so it is painted and committed
        (whole) in the UI frame's window update, or, while it is hidden, when it is shown again.

        Making a clean window dirty requests a UI frame: the UI thread sleeps between UI frames,
        and a window made dirty after its update in this UI frame (by a later window's update, or
        an event handler after fsgui's frame) is only painted in the next.
        """
        if self._dirty:
            return
        self._dirty = True
        get_api().request_ui_frame()

    def set_visible(self, visible: bool) -> None:
        if not visible:
            self._close_popups()
            self.set_focus_widget(None)
        self._visible = visible
        self._surface.set_visible(visible)
        if not visible:
            from .windowmanager import WindowManager

            WindowManager.get().on_window_hidden(self)
        if visible and (self._dirty or _stale.has_stale_widgets(self)):
            # A window shown after its update in this UI frame is painted in the next, and its stale
            # widgets refreshed.
            get_api().request_ui_frame()


from .drawingcontext import DrawingContext, pop_clip  # noqa: E402
