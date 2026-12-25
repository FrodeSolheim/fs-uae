import logging
import weakref
from collections.abc import Callable
from typing import TYPE_CHECKING

from fsapp.api.surface.v1 import Keymod, MouseButton, PointerShape

from .scale import get_scale, position_from_pixels, set_scale
from .signal import Signal
from .types import PointerPosition, Position, Size
from .widget import Widget
from .window import Window

if TYPE_CHECKING:
    from .menustrip import MenuTracking

logger = logging.getLogger(__name__)

# The client area in the host window, in design units: the windows are placed relative to its
# origin, and centred in its size.
_client_origin: Position = (0, 0)
_client_size: Size = (0, 0)
_reserved_bottom: float = 0


def set_client_origin(origin: Position) -> None:
    """Sets where the client area starts in the host window, in design units (the top's chrome,
    such as a title bar, is outside it): fsgui places its windows relative to it."""
    global _client_origin
    _client_origin = origin


def get_client_origin() -> Position:
    return _client_origin


# REVIEW: The top sets the client area's size as well as its origin, for centred windows and a
# choice's menu.
def set_client_size(size: Size) -> None:
    """Sets the client area's size, in design units: centred windows are centred in it, and a
    choice's menu opens upwards where it would not fit below. Emits the window manager's
    client_size_changed when it has changed."""
    global _client_size
    if size != _client_size:
        _client_size = size
        WindowManager.get().client_size_changed.emit()


def get_client_size() -> Size:
    return _client_size


def set_reserved_bottom(height: float) -> None:
    """Sets how much of the client area's bottom the top keeps for itself (such as a dock), in
    design units: a zoomed window fills the client area above it. Emits the window manager's
    client_size_changed when it has changed, as the room left above it has."""
    global _reserved_bottom
    if height != _reserved_bottom:
        _reserved_bottom = height
        WindowManager.get().client_size_changed.emit()


def get_reserved_bottom() -> float:
    return _reserved_bottom


class WindowManager:
    """The toolkit's side of fsgui's windows: the widget pressed and the widget hovered (across
    windows, since a press can be handed to a widget in another window), the focused window's look,
    and the pointer's position in the main window's client area. fsapp stacks the windows, hit
    tests between them and raises and focuses on a press; each window gets its own pointer events
    (Window._handle_surface_event) and hands them here with the position in design units relative to
    the window."""

    _instance: "WindowManager | None" = None

    @classmethod
    def get(cls) -> "WindowManager":
        if cls._instance is None:
            cls._instance = WindowManager()
        return cls._instance

    def __init__(self) -> None:
        # In the order they were created.
        self._windows: list[Window] = []
        self._mouse_entered: Widget | None = None
        # FIXME: Holding a reference here might not be ideal
        self._left_pressed_widget: Widget | None = None
        self._right_pressed_widget: Widget | None = None
        # The widget a file is dragged over (handle_drag).
        self._drag_target: Widget | None = None
        # The click count and the modifiers of the last press (_count_clicks, modifiers).
        self._click_count = 0
        # Per button, the widget of its last press (or None, when it was on no widget) and how many
        # of SDL's clicks came before the first press on it (_count_clicks).
        self._click_widgets: dict[int, tuple[weakref.ref[Widget] | None, int]] = {}
        self._press_modifiers = Keymod.NONE
        self.mouse_pos: PointerPosition = (-1.0, -1.0)
        # The window with the focused look: the one fsapp has focused (FocusIn), or the one that
        # has asked for focus (Window.focus) since, which fsapp is to focus.
        self.focused_window: Window | None = None
        # The window fsapp has focused, from FocusIn and FocusOut, which can be behind
        # focused_window by a UI frame.
        self._granted_window: Window | None = None
        # Emitted with the new mouse position (as get_mouse_position) when the mouse has moved.
        self.mouse_moved = Signal[[PointerPosition]]()
        # Emitted with the window that has got keyboard focus (focus_window).
        self.window_focused = Signal[[Window]]()
        # Emitted with the window that has got navigation's menu input (Navigation.MENU), after the
        # window's on_navigation: the top decides where it takes the focus.
        self.menu_navigation = Signal[[Window]]()
        # Emitted when the client area's size has changed (set_client_size).
        self.client_size_changed = Signal[[]]()
        # Emitted when the default theme has changed (theme.set_default_theme), after the windows
        # were restyled, for what is drawn outside fsgui's windows.
        self.default_theme_changed = Signal[[]]()
        # Called with the window and the pointer's position in the client area on a right press:
        # the menus it returns (menustrip.py) get the pointer until the right button's release,
        # instead of the widgets. None, or returning None, leaves the press to the widget.
        self.menu_opener: Callable[[Window, Position], "MenuTracking | None"] | None = None
        self._menu_tracking: "MenuTracking | None" = None
        self._menu_window: Window | None = None

    def add_window(self, window: Window) -> None:
        self._windows.append(window)

    def bring_window_to_front(self, window: Window) -> None:
        """Asks fsapp to raise the window in front of the others in its band (or of the
        overlays)."""
        if window.surface is not None:
            window.surface.raise_surface()
        window.on_bring_to_front()

    def send_window_to_back(self, window: Window) -> None:
        """Asks fsapp to lower the window behind the others in its band. fsapp moves keyboard
        focus from it to the window in front (FocusOut and FocusIn), if it has it."""
        if window.surface is not None:
            window.surface.lower_surface()

    def expect_focus(self, window: Window) -> None:
        """The window has asked for keyboard focus (Window.focus): its tree's top-level gets the
        focused look at once, so that it is drawn focused from the UI frame that shows it, not one
        frame later when FocusIn comes. fsapp grants the request when it applies the UI frame's
        record, if the top-level is visible and focusable then."""
        top = window.get_top_level_window()
        if top.visible and top.focusable:
            self._show_focused(top)

    def focus_window(self, window: Window) -> None:
        """The window has got keyboard focus (FocusIn): fsapp decides it, on the window's request
        (Window.focus) or on a press. The focus changes how a window draws its border and title
        bar."""
        self._granted_window = window
        self._show_focused(window)

    def on_window_hidden(self, window: Window) -> None:
        """A window expected to get focus but hidden before fsapp granted it (in the same UI frame)
        will not get it: the focused look goes back to the window fsapp has focused."""
        if self.focused_window is not window or self._granted_window is window:
            return
        self._show_unfocused(window)
        granted = self._granted_window
        if granted is not None and granted.visible:
            self._show_focused(granted)

    def _show_focused(self, window: Window) -> None:
        if self.focused_window is window:
            return
        if self.focused_window:
            self._show_unfocused(self.focused_window)

        self.focused_window = window
        self.focused_window.focused = True
        self.focused_window.on_focus()
        self.focused_window._notify_focus_widget()
        self.focused_window.refresh()
        self.window_focused.emit(window)

    def unfocus_window(self, window: Window) -> None:
        """The window has lost keyboard focus (FocusOut)."""
        if self._granted_window is window:
            self._granted_window = None
        self._show_unfocused(window)

    def _show_unfocused(self, window: Window) -> None:
        if self.focused_window is window:
            self.focused_window = None
        if window.focused:
            window.focused = False
            window.on_blur()
            window._notify_focus_widget()
            window.refresh()

    def get_click_count(self) -> int:
        """The click count of the last press: 1 for a single click, 2 for a double click (two
        presses on the same widget), and so on."""
        return self._click_count

    def _count_clicks(self, button: int, widget: Widget | None, clicks: int) -> int:
        """The click count of a press of button on widget, from SDL's count (clicks), which counts
        quick presses anywhere: counted from the first of them on the widget, so that a press on
        another widget than the button's last press is a first click."""
        ref, before = self._click_widgets.get(button, (None, clicks))
        if (ref() if ref is not None else None) is not widget or clicks <= before:
            before = clicks - 1
        self._click_widgets[button] = (weakref.ref(widget) if widget is not None else None, before)
        return clicks - before

    def get_press_modifiers(self) -> Keymod:
        """The modifier keys held at the last press."""
        return self._press_modifiers

    def get_mouse_position(self) -> PointerPosition:
        """The mouse pointer's position relative to the main window's client area (design units),
        from the host window's pointer motion."""
        return self.mouse_pos

    def get_windows(self) -> list[Window]:
        return self._windows.copy()

    def handle_host_pointer_motion(self, pixel_pos: PointerPosition) -> None:
        """The pointer has moved to pixel_pos, in pixels relative to the main window's client area
        (the host window's pointer motion, wherever the pointer is)."""
        self.mouse_pos = position_from_pixels(pixel_pos, get_scale())
        self.mouse_moved.emit(self.get_mouse_position())

    def _find_widget(self, window: Window, position: PointerPosition) -> Widget | None:
        """The widget at position (design units relative to window) in the window, the window
        itself where it has none, or None outside it. While a press is handed to a widget in
        another window (transfer_mouse_tracking), that window is searched instead, at the main
        window's pointer position."""
        pressed = self._left_pressed_widget
        if pressed is not None and pressed.get_window() is not window:
            window = pressed.get_window()
            window_position = window.get_window_position()
            position = (
                self.mouse_pos[0] - window_position[0],
                self.mouse_pos[1] - window_position[1],
            )
        return self.find_widget_in(window, position)

    def find_widget_in(self, window: Window, position: PointerPosition) -> Widget | None:
        """The widget at position (design units relative to window) in the window, the window
        itself where it has none, or None outside it: the lookup of a press, without
        _find_widget's handing over to another window (the automation channel's ui.hittest)."""
        widget = window.find_widget_at_position(position)
        if widget is not None:
            return widget
        width, height = window.get_window_size()
        if 0 <= position[0] < width and 0 <= position[1] < height:
            return window
        return None

    def handle_pointer_motion(self, window: Window, position: PointerPosition) -> None:
        """The pointer has entered window or moved in it (or, during a drag that started in it,
        anywhere) to position, in design units relative to the window."""
        if self._menu_tracking is not None:
            # The menus have the pointer: no widget is hovered meanwhile.
            if window is self._menu_window:
                self._menu_tracking.motion(self._in_client_area(window, position))
            return
        # The pressed widget gets motion wherever the pointer is, until the release.
        if self._left_pressed_widget:
            self._left_pressed_widget.on_mouse_motion()
        self._update_hover(window, position)

    def handle_pointer_leave(self, window: Window) -> None:
        """The pointer has left window: its hovered widget is no longer hovered."""
        widget = self._mouse_entered
        if widget is not None and widget.get_window() is window:
            self._mouse_entered = None
            widget.on_mouse_leave()
        # Until the pointer comes back, where the window's next pointer shape follows it.
        if self._left_pressed_widget is None:
            window.set_pointer_shape(PointerShape.DEFAULT)

    def handle_pointer_button(
        self,
        window: Window,
        position: PointerPosition,
        button: int,
        down: bool,
        clicks: int,
        modifiers: Keymod = Keymod.NONE,
    ) -> None:
        """A button pressed or released at position, in design units relative to window, with the
        modifier keys held: the left button presses, clicks and releases a widget, the right one
        has hooks of its own."""
        if down:
            self._press_modifiers = modifiers
        if self._handle_menu_button(window, position, button, down):
            return
        if button == MouseButton.LEFT:
            if down:
                widget = self._find_widget(window, position)
                self._click_count = self._count_clicks(button, widget, clicks)
                takes_focus = widget is not None and widget.enabled and widget.accepts_focus()
                window.set_focus_widget(widget if takes_focus else None)
                if widget is not None:
                    self._left_pressed_widget = widget
                    widget.on_left_press()
            elif self._left_pressed_widget is not None:
                widget = self._left_pressed_widget
                if widget == self._find_widget(window, position):
                    widget.on_left_click()
                self._left_pressed_widget = None
                widget.on_left_release()
                # The pointer may now be over another widget (unless the release closed the window).
                if not window.is_destroyed():
                    self._update_hover(window, position)
        elif button == MouseButton.RIGHT:
            if down:
                self._right_pressed_widget = self._find_widget(window, position)
                self._click_count = self._count_clicks(button, self._right_pressed_widget, clicks)
                if self._right_pressed_widget is not None:
                    self._right_pressed_widget.on_right_press()
            elif self._right_pressed_widget is not None:
                widget = self._right_pressed_widget
                self._right_pressed_widget = None
                widget.on_right_release()

    def _handle_menu_button(
        self, window: Window, position: PointerPosition, button: int, down: bool
    ) -> bool:
        """Opens the menus on a right press (menu_opener), and gives them the right button's
        release. Returns whether the menus took the event: while they are shown, every button's."""
        if self._menu_tracking is not None and button == MouseButton.RIGHT and down:
            # The release was missed (such as while the host window lost focus): opened anew.
            self.cancel_menus()
        if self._menu_tracking is None:
            if button != MouseButton.RIGHT or not down or self.menu_opener is None:
                return False
            # REVIEW: A press of the right button while the left is held on a widget opens the
            # menus too; the left button's release then goes to the widget.
            tracking = self.menu_opener(window, self._in_client_area(window, position))
            if tracking is None:
                return False
            self._menu_tracking = tracking
            self._menu_window = window
            self._leave_hovered()
            return True
        if button == MouseButton.RIGHT and not down:
            tracking = self._menu_tracking
            self._menu_tracking = None
            self._menu_window = None
            tracking.release(self._in_client_area(window, position))
        return True

    def cancel_menus(self) -> None:
        """Closes the menus shown while the right button is held, choosing nothing."""
        tracking = self._menu_tracking
        self._menu_tracking = None
        self._menu_window = None
        if tracking is not None:
            tracking.cancel()

    def is_menu_shown(self) -> bool:
        return self._menu_tracking is not None

    def _leave_hovered(self) -> None:
        entered = self._mouse_entered
        self._mouse_entered = None
        if entered is not None and not entered.is_destroyed():
            entered.on_mouse_leave()

    @staticmethod
    def _in_client_area(window: Window, position: PointerPosition) -> Position:
        """A position relative to window, in the client area."""
        x, y = window.get_window_position()
        return (x + position[0], y + position[1])

    def handle_pointer_wheel(
        self, window: Window, position: PointerPosition, dx: float, dy: float
    ) -> None:
        """The wheel turned with the pointer at position, in design units relative to window."""
        widget: Widget | None = self._find_widget(window, position)
        while widget is not None and not widget.on_wheel(dx, dy):
            parent = widget.parent
            widget = parent if isinstance(parent, Widget) else None

    def _find_drop_target(self, window: Window | None, position: PointerPosition) -> Widget | None:
        """The widget at position (design units relative to window) that accepts file drops, or the
        nearest of its parents that does."""
        widget = window.find_widget_at_position(position) if window is not None else None
        while widget is not None and not widget.accepts_file_drops():
            parent = widget.parent
            widget = parent if isinstance(parent, Widget) else None
        return widget

    def handle_drag(self, window: Window | None, position: PointerPosition) -> None:
        """A file is dragged to position (design units relative to window; None: over no window of
        fsgui's): the widget under it that accepts drops gets on_drag_enter, the one it left
        on_drag_leave."""
        self._set_drag_target(self._find_drop_target(window, position))

    def has_drag_target(self) -> bool:
        """Whether a widget that accepts drops is under the file being dragged."""
        return self._drag_target is not None

    def handle_drag_end(self) -> None:
        """The drag has ended (dropped, or left the host window)."""
        self._set_drag_target(None)

    def handle_file_drop(self, window: Window | None, position: PointerPosition, path: str) -> bool:
        """A file is dropped at position (as handle_drag): returns whether a widget took it."""
        target = self._find_drop_target(window, position)
        self.handle_drag_end()
        return target is not None and target.on_file_drop(path)

    def _set_drag_target(self, target: Widget | None) -> None:
        if target is self._drag_target:
            return
        old = self._drag_target
        self._drag_target = target
        if old is not None and not old.is_destroyed():
            old.on_drag_leave()
        if target is not None:
            target.on_drag_enter()

    def _update_hover(self, window: Window, position: PointerPosition) -> None:
        widget = self._find_widget(window, position)
        # While a widget is pressed, only it can be hovered.
        if self._left_pressed_widget is not None and widget != self._left_pressed_widget:
            widget = None

        if widget is not None:
            if widget != self._mouse_entered:
                if self._mouse_entered is not None:
                    self._mouse_entered.on_mouse_leave()
                self._mouse_entered = widget
                widget.on_mouse_enter()
            if widget._mouse_motion_events:
                widget.on_mouse_motion()
        elif self._mouse_entered is not None:
            entered = self._mouse_entered
            self._mouse_entered = None
            entered.on_mouse_leave()
        self._update_pointer_shape(window)

    def _update_pointer_shape(self, window: Window) -> None:
        """The window's surface takes the pointer shape of the widget pressed, else of the widget
        hovered, if it is enabled (the default otherwise)."""
        widget = self._left_pressed_widget
        if widget is None:
            widget = self._mouse_entered
        shape = PointerShape.DEFAULT
        if widget is not None and widget.enabled and not widget.is_destroyed():
            shape = widget.pointer_shape()
        # The window whose surface has pointer focus, also when a press is handed to a widget in
        # another window.
        window.set_pointer_shape(shape)

    def on_widget_destroyed(self, widget: Widget) -> None:
        if widget is self._menu_window:
            # The right button's release goes to the window's surface, which is gone.
            self.cancel_menus()
        if self._left_pressed_widget == widget:
            self._left_pressed_widget = None
        if self._right_pressed_widget == widget:
            self._right_pressed_widget = None

        # FIXME: For later - maybe the destroyed widget has exposed a
        # widget beneath, which should get mouse entered state?
        if self._mouse_entered == widget:
            self._mouse_entered = None

        if widget == self.focused_window:
            # fsapp moves keyboard focus to another surface, and that window gets FocusIn.
            self.focused_window = None
        if widget == self._granted_window:
            self._granted_window = None

    # REVIEW: Every window's surface gets a configure with the scale; the first that brings a new
    # scale rescales every window, and the others find it unchanged.
    def handle_surface_scale(self, scale: float) -> None:
        """A window's surface was configured at scale, its surface scale (the display scale): fsgui
        draws at it, and a new scale rescales the windows."""
        if set_scale(scale):
            logger.info("Scale %g (surface scale %g)", get_scale(), scale)
            self.rescale_windows()

    def rescale_windows(self) -> None:
        """The scale has changed: every window takes its new size in pixels and is painted
        again."""
        for window in self._windows:
            window.rescale()

    def restyle_windows(self) -> None:
        """The default theme has changed: every window takes its colours and metrics again."""
        for window in self._windows:
            window.restyle()
        self.default_theme_changed.emit()

    def remove_window(self, window: Window) -> None:
        self._windows.remove(window)

    def transfer_mouse_tracking(self, from_widget: Widget, to_widget: Widget) -> None:
        """Hands the press of from_widget to to_widget, which may be in another window: it gets
        the motion and the release (fsapp's pointer focus stays on the window the press started
        in, which hands them on here)."""
        if self._left_pressed_widget != from_widget:
            logger.warning("transfer_mouse_tracking on incorrect widget?")
            return

        self._left_pressed_widget = to_widget
