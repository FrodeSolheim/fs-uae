import logging
import traceback
from typing import TYPE_CHECKING, Any, Callable, Optional, ParamSpec, Self, TypeVar, overload

from . import _stale
from .drawingcontext import DrawingContext
from .font import Font
from .internal.surface import Surface
from .parentstack import ParentStack
from .reactive import Connections, Property, Var
from .signal import Signal
from .style import Style
from .theme import Theme, get_default_theme, resolve_colour
from .types import (
    Padding,
    PaddingParam,
    PointerPosition,
    Position,
    Size,
    SizeParam,
    TColour,
)
from .widgetorlayout import WidgetOrLayout

if TYPE_CHECKING:
    from fsapp.api.surface.v1 import KeyDown, Keymod, NavigationEvent, PointerShape

    from .window import Window

logger = logging.getLogger(__name__)


# FIXME: Layoutable ? ILayoyt?

# FIXME: WidgetWithChildren?

T = TypeVar("T")
P = ParamSpec("P")


class Widget(WidgetOrLayout):
    # Whether moving the widget makes its window dirty. A window's own position is its surface's,
    # which changes without a repaint.
    _repaint_on_move = True
    # The widget's own theme (set_theme), or None for its parent's (Widget.theme).
    _theme: Theme | None = None

    def __init__(
        self,
        *,
        font: Font | None = None,
        padding: PaddingParam = None,
        parent: Optional["Widget"] = None,
        size: SizeParam = None,
        name: str | None = None,
    ):
        """A widget in parent (else in the parent being built, ParentStack). name is an optional
        stable name for tests: the automation channel's widget paths use it (fsgui/_uitree.py)."""
        from .layout import Layout
        from .window import Window

        self.style = Style()
        # The widget's name, or None (see __init__).
        self.name = name

        if font is not None:
            self.font = font
        else:
            self.font = Font("UI")

        self.enabled_state = Property(True)
        # self.enabled = True
        # self.pressed = False

        # self.parent = parent
        self._children: list[Widget] = []
        self._destroyed = False

        self.layout: Layout | None = None

        if padding is None:
            padding = (0, 0, 0, 0)
        self.padding = padding

        self._pressed_state_enabled = False
        self._is_mouse_pressed = False
        self._refresh_on_pressed_state = False

        self._hover_state_enabled = False
        self._mouse_motion_events = False
        self._is_mouse_hovering = False
        self._refresh_on_hover_state = False

        # assume Window here?
        self._surface: Surface
        self._window: Window

        add_to_layout: Layout | None = None

        if parent is None:
            if isinstance(self, Window):
                pass
            else:
                # parent = ParentStack.parent_widget()
                found = ParentStack.parent()
                logger.debug("PARENT %r", found)
                if isinstance(found, Layout):
                    add_to_layout = found
                    while isinstance(found, Layout):
                        found = found.parent
                        logger.debug("PARENT <- %r", found)
                parent = found

        if add_to_layout is None:
            if parent is not None:
                add_to_layout = parent.layout

        # self.parent = parent
        super().__init__(parent=parent)

        # The layout the widget is in, which may be nested in its parent's layout.
        self._in_layout = add_to_layout
        if add_to_layout:
            add_to_layout.add(self)

        if parent is not None:
            self._surface = parent._surface
            self._window = parent._window
            parent._children.append(self)
        else:
            # assume Window here?

            # For now, not setting these attributes at all... (?) Because of
            # they are None we might have to type them as Optional, and all
            # code then needs to check for None-ness.
            pass
            # self._surface = None
            # self._window = None

            # assume Window here?
            # self._window = cast(Window, self)
            # self._surface = Surface(size)

        self._surface_pos = (0, 0)

        self.x = 0
        self.y = 0

        if size:
            self.width = size[0]
            self.height = size[1]
        else:
            self.width = 1
            self.height = 1

        self._min_width: float | None = None
        self._min_height: float | None = None

        # self._old_size = self._size

        self._connections = Connections()

        self._handlers: dict[str, list[Callable]] = {
            "on_destroy": [],
        }

        # A widget added to a window, and its enabled state changing, change what the window draws.
        self.refresh()
        self.on(self.enabled_state, self._on_enabled_changed)

    @property
    def padding(self) -> tuple[float, float, float, float]:
        """The padding (top, right, bottom, left)."""
        return self._padding

    @padding.setter
    def padding(self, padding: Padding) -> None:
        if isinstance(padding, (int, float)):
            padding = (padding, padding, padding, padding)
        self._padding = padding

    @property
    def enabled(self) -> bool:
        return self.enabled_state.value

    # FIXME: Maybe remove
    @enabled.setter
    def enabled(self, v: bool) -> None:
        self.enabled_state.set(v)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled_state.set(enabled)

    def bind_enabled(self, enabled: Var[bool]) -> Self:
        self.enabled_state.bind(enabled)
        return self

    @overload
    def on(
        self, source: Var[T], listener: Callable[[T], None], /, *, immediate: bool = False
    ) -> Self: ...

    @overload
    def on(self, source: Signal[P], listener: Callable[P, None], /) -> Self: ...

    def on(self, source: Any, listener: Any, /, *, immediate: bool = False) -> Self:
        """The one way for a widget to subscribe: listens to a signal, or to a Var's changes
        (immediate also calls the listener with its value at once), until it is destroyed."""
        self._connections.on(source, listener, immediate=immediate)
        return self

    def __del__(self):
        logger.debug("__del__ %r", self)

    def _call_handlers(self, event_name: str) -> None:
        for handler in self._handlers.get(event_name, []):
            try:
                handler()
            except Exception:
                # FIXME: Log to log file
                traceback.print_exc()

    def calculate_min_height(self, width: float) -> float:
        # FIXME: Not accounting for padding...!
        if self.layout is not None:
            return self.layout.calculate_min_height(width)
        # raise NotImplementedError()
        return 1

    def calculate_min_width(self) -> float:
        if self.layout is not None:
            return self.layout.calculate_min_width()
        # raise NotImplementedError()
        return 1

    def create_dc(self) -> "DrawingContext":
        return self._create_dc(self.get_dc_offset(), self.get_size())

    def _create_dc(self, origin: Position, size: Size) -> "DrawingContext":
        dc = DrawingContext(self._surface, origin, self.font, size)
        theme = self.theme
        dc.set_text_colour(theme.text if self.enabled else theme.disabled_text)
        return dc

    @property
    def theme(self) -> Theme:
        """The widget's look: its own theme, else its parent's, else its window's (a child or popup
        window's parent window's), else the default theme."""
        if self._theme is not None:
            return self._theme
        parent = self._theme_parent()
        return parent.theme if parent is not None else get_default_theme()

    def _theme_parent(self) -> "Widget | None":
        """Where the widget's theme comes from when it has none of its own: the nearest widget
        above it (past its layouts)."""
        parent = self.parent
        while parent is not None and not isinstance(parent, Widget):
            parent = parent.parent
        return parent

    def set_theme(self, theme: Theme | None) -> None:
        """Gives the widget and what is inside it a theme of their own (None: its parent's
        again). Its window is laid out and painted again, as for a new scale."""
        if theme is self._theme:
            return
        self._theme = theme
        window = self.get_window_or_none()
        if window is not None:
            window.restyle()

    def destroy(self) -> None:
        # The window no longer draws this widget (nothing, if the window itself is destroyed).
        self.refresh()
        _stale.discard(self)
        self.enabled_state.unbind()

        from .windowmanager import WindowManager

        window = self.get_window_or_none()
        if window is not None:
            window.forget_focus_widget(self)

        # Call all on_destroy event listeners
        try:
            self._on_destroy()
        except Exception:
            # FIXME: Log!
            import traceback

            traceback.print_exc()

        # Clear all handlers to break up possible reference cycles
        self._handlers.clear()

        self._connections.close()

        # A copy, since each child removes itself from the list.
        for child in list(self._children):
            logger.debug("Calling child.destroy %r", child)
            child.destroy()
        self._children.clear()

        if self.layout is not None:
            self.layout.destroy()

        # The parent's next layout and paint leave the widget out.
        if isinstance(self.parent, Widget) and self in self.parent._children:
            self.parent._children.remove(self)
        if self._in_layout is not None:
            self._in_layout.remove(self)
            self._in_layout = None

        self.parent = None
        # Removed, as on a widget created without a parent (get_window_or_none).
        vars(self).pop("_window", None)
        vars(self).pop("_surface", None)
        self._destroyed = True

        WindowManager.get().on_widget_destroyed(self)

        # FIXME: Widget focus / mouse state code might still reference Widget
        # (Move that to WindowManager?)

    def set_hidden(self, hidden: bool) -> Self:
        """A hidden widget takes no space in its layout, is not drawn and gets no pointer events,
        nor do its children."""
        if hidden != self._hidden:
            self._hidden = hidden
            self.refresh()
            if hidden and self._contains_focus():
                self.get_window().set_focus_widget(None)
        return self

    def _contains_focus(self) -> bool:
        """Whether the widget, or one inside it, has focus in its window."""
        window = self.get_window_or_none()
        widget = window.focus_widget if window is not None else None
        while widget is not None:
            if widget is self:
                return True
            parent = widget.parent
            widget = parent if isinstance(parent, Widget) else None
        return False

    # Focus: one widget in a window may have focus (Window.focus_widget), which a press on it gives
    # it, if it accepts focus, and a press elsewhere in the window takes away; Tab and Shift+Tab
    # move it between the widgets that accept it (Window.focus_next). Hiding or disabling it, or
    # hiding a widget it is in, takes focus away too.

    def accepts_focus(self) -> bool:
        """Whether a press or Tab gives the widget focus (not by default)."""
        return False

    # The focus ring: drawn by the window around the widget with focus, after everything else
    # (Window._paint_focus_ring), while its window has the keyboard focus: always for a widget
    # whose focus_ring_on_any_focus is true (a text field, a choice), else only while the window
    # shows keyboard focus (focus moved by Tab or the arrow keys, until a pointer press).

    def focus_ring_rect(self) -> "tuple[Position, Size, float] | None":
        """The box the focus ring goes around, in the widget's units (its position and size), and
        its corners' radius; None for no ring. By default the widget's own box, with the controls'
        corners."""
        from .theme import CONTROL_RADIUS

        return (0, 0), self.size, CONTROL_RADIUS

    def focus_ring_on_any_focus(self) -> bool:
        """Whether the ring shows whenever the widget has focus, also from a press (not by
        default: only from the keyboard)."""
        return False

    def on_tab_focus(self) -> None:
        """The widget got focus from Tab or Shift+Tab (after on_focus_gained)."""

    def on_window_focus_changed(self) -> None:
        """The widget has focus, and its window has gained or lost keyboard focus (Window.focused):
        a focused widget looks focused only while its window is."""
        self.refresh()

    def scroll_into_view(self) -> None:
        """Scrolls the scroll areas the widget is in so that it shows (as far as it fits)."""
        from .scrollarea import ScrollArea

        widget: Widget = self
        y, height = 0.0, self.height
        while isinstance(widget.parent, Widget):
            y += widget.y
            parent = widget.parent
            if isinstance(parent, ScrollArea):
                parent.scroll_to_show(y, height)
                # The area itself is shown from here up.
                y, height = 0.0, parent.height
            widget = parent

    def pointer_shape(self) -> "PointerShape":
        """The pointer's shape over the widget while it is enabled (the default by default): its
        window's surface takes the shape of the widget under the pointer, or of the widget pressed
        during a drag."""
        from fsapp.api.surface.v1 import PointerShape

        return PointerShape.DEFAULT

    def takes_text_input(self) -> bool:
        """Whether the widget takes text while it has focus (not by default)."""
        return False

    def grab_focus(self) -> None:
        """Gives the widget focus in its window."""
        self.get_window().set_focus_widget(self)

    def has_focus(self) -> bool:
        """Whether the widget has focus in its window (which may itself not have keyboard
        focus)."""
        window = self.get_window_or_none()
        return window is not None and window.focus_widget is self

    def on_focus_gained(self) -> None:
        pass

    def on_focus_lost(self) -> None:
        pass

    def on_key_press(self, event: "KeyDown") -> bool:
        """A key pressed while the widget has focus: True when it took the key, which the window
        then does not get."""
        return False

    def on_navigate(self, event: "NavigationEvent") -> bool:
        """Navigation while the widget has focus: True when it took it, which the window then
        does not get."""
        return False

    def on_text_input(self, text: str) -> None:
        """Text typed while the widget has focus and takes text."""

    def on_text_editing(self, text: str, start: int, length: int) -> None:
        """The input method's composition while the widget has focus and takes text: the text being
        composed (empty when it has ended), to show at the caret until on_text_input commits it,
        and the selection in it (start and length, -1 for none)."""

    def request_clipboard_text(self) -> None:
        """Asks for the clipboard's text, which the widget gets in on_clipboard_text in a later UI
        frame, if it still has focus then."""
        self.get_window().request_clipboard_text(self)

    def on_clipboard_text(self, text: str) -> None:
        """The clipboard's text, which the widget asked for (request_clipboard_text)."""

    def is_hidden(self) -> bool:
        return self._hidden

    def disable(self) -> Self:
        self.set_enabled(False)
        return self

    def draw(self) -> None:
        self.on_paint()
        # FIXME: Should draw be responsible for drawing children or not?
        self.draw_children()

    def draw_children(self):
        # print(self._children)
        for child in self._children:
            if child._hidden:
                continue
            # Update child surface position (recursively)
            child_pos = child.get_position()
            # print(child.get_position())
            child._surface_pos = (
                self._surface_pos[0] + child_pos[0],
                self._surface_pos[1] + child_pos[1],
            )

            child.draw()

    # def draw_background(self):
    #     # Delayed import due to circular imports between DrawingContext and Widget
    #     # from fsgui.drawingcontext import DrawingContext

    #     dc = DrawingContext(self)
    #     dc.set_fill_color(self.style.background_color)
    #     dc.draw_filled_rectangle((0, 0), self.get_size())

    # FIXME: Or self.enable(enable=True)
    # FIFMX
    # @deprecated
    def enable(self) -> None:
        self.set_enabled(True)

    def enable_hover_state(self) -> None:
        self._hover_state_enabled = True
        self._refresh_on_hover_state = True

    def enable_mouse_motion_events(self) -> None:
        self._mouse_motion_events = True

    def enable_pressed_state(self) -> None:
        # FIXME: Maybe just enable_mouse_states (refresh_on_pressed, refresh_on_hover, ..)
        self._pressed_state_enabled = True
        self._refresh_on_pressed_state = True

    # Could also be called find_child_widget_at_position (don't return self)
    def find_widget_at_position(self, position: PointerPosition):
        """Coordinates are relative to the widget itself."""

        x, y = position
        for widget in reversed(self._children):
            if widget._hidden:
                continue
            wx, wy = widget.get_position()
            ww, wh = widget.get_size()
            # print(x, y, wx, wy, ww, wh)
            if wx <= x < wx + ww and wy <= y < wy + wh:
                return widget.find_widget_at_position((position[0] - wx, position[1] - wy))
        # No children matched, check if self is within bounds
        ww, wh = self.get_size()
        if 0 <= x < ww and 0 <= y < wh:
            # print(x, ww, y, wh)
            # print("returning self", self)
            return self
        # Nope, coordinates are outside even self
        return None

    def get_dc_offset(self) -> Position:
        return self._surface_pos

    def get_height(self) -> float:
        return self._size[1]

    def get_absolute_position(self) -> Position:
        x = self.x
        y = self.y
        parent = self.parent
        while parent:
            x += parent.x
            y += parent.y
            parent = parent.parent
        return (x, y)

    def get_click_count(self) -> int:
        """The click count of the press being handled (in on_left_press or on_right_press): 1 for a
        single click, 2 for a double click and so on, counting only quick presses on this widget (a
        press after one on another widget is a first click)."""
        from .windowmanager import WindowManager

        return WindowManager.get().get_click_count()

    def get_press_modifiers(self) -> "Keymod":
        """The modifier keys held at the press being handled (in on_left_press or
        on_right_press)."""
        from .windowmanager import WindowManager

        return WindowManager.get().get_press_modifiers()

    def get_mouse_position(self) -> PointerPosition:
        """The mouse pointer's position relative to the widget."""
        from .windowmanager import WindowManager

        mouse_pos = WindowManager.get().get_mouse_position()
        window_pos = self.get_window().get_window_position()
        widget_pos = self._surface_pos
        return (
            mouse_pos[0] - window_pos[0] - widget_pos[0],
            mouse_pos[1] - window_pos[1] - widget_pos[1],
        )

    def get_position(self) -> Position:
        return self._position

    def get_size(self) -> Size:
        return self._size

    def get_width(self) -> float:
        return self._size[0]

    def get_window(self) -> "Window":
        return self._window

    def get_window_or_none(self) -> "Window | None":
        """The widget's window, or None before the widget is added to one and after it is
        destroyed."""
        # _window is not set on a widget created without a parent.
        return getattr(self, "_window", None)

    def is_destroyed(self) -> bool:
        return self._destroyed

    def is_mouse_hovering(self) -> bool:
        return self._is_mouse_hovering

    def is_mouse_pressed(self) -> bool:
        return self._is_mouse_pressed

    def layout_children(self):
        if self.layout is not None:
            top, right, bottom, left = self.padding
            self.layout.x = left
            self.layout.y = top
            self.layout.width = self.get_width() - left - right
            self.layout.height = self.get_height() - top - bottom
            self.layout.layout_children()

    def on_destroy(self, on_destroy: Callable[[], None]) -> Self:
        self._handlers["on_destroy"].append(on_destroy)
        return self

    def _on_destroy(self) -> None:
        self._call_handlers("on_destroy")

    # def on_left_down(self):
    #     print("left_down")
    #     # FIXME: Grab mouse support

    #     if self._pressed_state_enabled:
    #         self._is_mouse_pressed = True
    #         if self._refresh_on_pressed_state:
    #             self.refresh()

    # def move(self, position: Position) -> Self:
    #     self.set_position(position)
    #     return self

    def on_left_click(self):
        pass

    def on_left_press(self):
        if self._pressed_state_enabled:
            self._is_mouse_pressed = True
            if self._refresh_on_pressed_state:
                self.refresh()

    def on_left_release(self):
        # FIXME: grab input?

        if self._pressed_state_enabled:
            self._is_mouse_pressed = False
            if self._refresh_on_pressed_state:
                self.refresh()

    def on_mouse_enter(self) -> None:
        if self._hover_state_enabled:
            self._is_mouse_hovering = True
            if self._refresh_on_hover_state:
                self.refresh()

    def on_mouse_leave(self) -> None:
        if self._hover_state_enabled:
            self._is_mouse_hovering = False
            if self._refresh_on_hover_state:
                self.refresh()

    def on_mouse_motion(self):
        pass

    def on_right_press(self) -> None:
        """The right button pressed on the widget."""

    def on_right_release(self) -> None:
        """The right button released, after it was pressed on the widget."""

    def on_wheel(self, dx: float, dy: float) -> bool:
        """The wheel turned over the widget, by dx, dy (fractions of a notch; positive is away from
        the user, or to the right). Returns whether the widget used it; if not, its parent gets
        it."""
        return False

    def accepts_file_drops(self) -> bool:
        """Whether a file dragged over the widget can be dropped on it (on_file_drop). A widget that
        does not passes the drag on to its parent."""
        return False

    def on_drag_enter(self) -> None:
        """A file is dragged over the widget, which accepts file drops."""

    def on_drag_leave(self) -> None:
        """The file dragged over the widget has left it, or the drag has ended (also with a drop on
        the widget, before on_file_drop)."""

    def on_file_drop(self, path: str) -> bool:
        """A file is dropped on the widget, which accepts file drops; returns whether it took it."""
        return False

    def on_move(self):
        pass

    def get_background_colour(self) -> TColour | None:
        """The widget's own background (Style.background_color, a role resolved with its theme),
        or None."""
        colour = self.style.background_color
        return None if colour is None else resolve_colour(colour, self.theme)

    def get_text_colour(self) -> TColour:
        """The widget's text colour, as it paints its text (the theme's text, or disabled text)."""
        theme = self.theme
        return theme.text if self.enabled else theme.disabled_text

    def describe_text(self) -> str:
        """The text the widget shows (a label's or button's text, a text field's contents), for
        descriptions such as the automation channel's UI tree (fsgui/_uitree.py); empty for
        none."""
        return ""

    def describe_value(self) -> bool | int | float | None:
        """The widget's value where its class has one (a check box's checked state, a slider's
        value, a choice's index), for descriptions as describe_text; None for none."""
        return None

    def on_paint(self):
        background = self.get_background_colour()
        if background is None:
            return
        dc = self.create_dc()
        dc.set_fill_colour(background)
        dc.draw_filled_rectangle((0, 0), self.get_size())

    def on_resize(self):
        pass

    # FIXME: Not sure about this. Added here mostly so painter can just check
    # for pressed state without caring about the widget type.
    @property
    def pressed(self) -> bool:
        return False

    def refresh(self) -> None:
        """Marks the widget's window dirty: call it when something the widget draws has changed.

        A dirty window is painted and committed (whole) in the UI frame's window update, or, while
        it is hidden, when it is shown again.
        """
        window = self.get_window_or_none()
        if window is not None:
            window.mark_dirty()

    def mark_stale(self) -> None:
        """Marks the widget stale: what it shows must be read again, in on_refresh, which runs once
        in the next UI frame, before the windows are laid out and painted, or, while its window is
        hidden, when it is shown."""
        if not self._destroyed:
            _stale.mark(self)

    def on_refresh(self) -> None:
        """Reads what the widget shows, after mark_stale."""

    def _refresh_on_change(self, _value: object) -> None:
        self.refresh()

    def _on_enabled_changed(self, enabled: bool) -> None:
        self.refresh()
        # A disabled widget keeps no focus (applying what it was editing).
        if not enabled and self.has_focus():
            self.get_window().set_focus_widget(None)

    def set_min_width(self, min_width: float | None) -> Self:
        """The minimum width (for the widgets that use it)."""
        self._min_width = min_width
        # FIXME: Schedule parent re-layout?
        return self

    def _set_position(self, position: Position):
        if position == self._position:
            return
        super()._set_position(position)
        if self._repaint_on_move:
            self.refresh()
        self.on_move()

    # def set_size(self, size: Size):
    #     # FIXME: Register fixed size?
    #     self.set_size_internal(size)

    def _set_size(self, size: Size):
        if size == self.size:
            return
        super()._set_size(size)
        self.refresh()
        # Do we want to call on_resize instantly, or queue up size changes
        # somehow and do a resize pass? Not sure... -but maybe.
        self.on_resize()

    def set_width(self, width: float) -> Self:
        self.set_size((width, self.get_height()))
        return self

    def set_height(self, height: float) -> Self:
        self.set_size((self.get_width(), height))
        return self

    def set_x(self, x: float) -> Self:
        self.set_position((x, self.y))
        return self

    def set_y(self, y: float) -> Self:
        self.set_position((self.x, y))
        return self

    def transfer_mouse_tracking(self, widget: "Widget") -> None:
        from .windowmanager import WindowManager

        WindowManager.get().transfer_mouse_tracking(self, widget)
