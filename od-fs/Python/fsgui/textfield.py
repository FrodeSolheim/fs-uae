import sys
from collections.abc import Callable

from fsapp.api.surface.v1 import (
    DeviceKind,
    Keycode,
    KeyDown,
    Keymod,
    Navigation,
    NavigationEvent,
    PointerShape,
    Timer,
)

from .drawingcontext import DrawingContext, pop_clip
from .internal.api import get_api
from .keys import command_modifier
from .scale import get_scale, rect_to_pixels, to_pixels
from .signal import Signal
from .types import Size, TColour
from .widget import Widget

# The caret blinks every BLINK_INTERVAL seconds, and stays on after BLINK_COUNT blinks (10 seconds)
# without typing, moving or a press.
BLINK_INTERVAL = 0.5
BLINK_COUNT = 20
# Whether the keys follow macOS: Cmd (GUI) for the clipboard, select all and undo, and Option (Alt)
# for words; Ctrl elsewhere. A module attribute, so that tests can set it.
MACOS = sys.platform == "darwin"


def _is_word_character(character: str) -> bool:
    return character.isalnum() or character == "_"


def word_start(text: str, index: int) -> int:
    """The start of the word before index (skipping what is not a word first)."""
    while index > 0 and not _is_word_character(text[index - 1]):
        index -= 1
    while index > 0 and _is_word_character(text[index - 1]):
        index -= 1
    return index


def word_end(text: str, index: int) -> int:
    """The end of the word after index (skipping what is not a word first)."""
    while index < len(text) and not _is_word_character(text[index]):
        index += 1
    while index < len(text) and _is_word_character(text[index]):
        index += 1
    return index


def word_at(text: str, index: int) -> tuple[int, int]:
    """The word at index (a double click's): the run of word characters, of spaces, or the one
    other character there (before index at the text's end)."""
    if not text:
        return 0, 0
    index = min(index, len(text) - 1)
    character = text[index]
    same: Callable[[str], bool]
    if _is_word_character(character):
        same = _is_word_character
    elif character.isspace():
        same = str.isspace
    else:
        return index, index + 1
    start, end = index, index + 1
    while start > 0 and same(text[start - 1]):
        start -= 1
    while end < len(text) and same(text[end]):
        end += 1
    return start, end


def _one_line(text: str) -> str:
    """Typed, composed or pasted text as one line: line breaks and tabs become spaces, and other
    control characters are dropped."""
    text = text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").replace("\t", " ")
    return "".join(character for character in text if character >= " " and character != "\x7f")


class TextField(Widget):
    """A text in a box. An editable field is edited while it has focus (a press on it, or Tab,
    gives it focus): what is typed is the field's own until the user presses Return, which emits
    edited with it and then submitted, or focus leaves the field, which emits edited when it
    differs from the field's value.
    Escape puts the value back and leaves the field. While the field has focus it takes every key
    but Tab, and the navigation from them; set_text changes the value, not what is being typed.
    An uncontrolled field takes the edit as its value; a controlled one shows only what the program
    sets.

    Editing: the caret moves by character with Left and Right, by word with Ctrl (Option on macOS),
    and to the ends with Home and End (Cmd+Left and Cmd+Right on macOS); Shift with any of them
    selects, as do dragging, a double click (a word) and a triple click (all), and Ctrl+A (Cmd+A on
    macOS) selects all. Typing replaces the selection. Backspace and Delete delete the selection,
    or a character, or with Ctrl (Option) a word. Ctrl+X, Ctrl+C and Ctrl+V (Cmd on macOS; also
    Shift+Delete, Ctrl+Insert and Shift+Insert elsewhere) cut, copy and paste; Ctrl+Z undoes and
    Ctrl+Shift+Z or Ctrl+Y (Cmd+Shift+Z on macOS) redoes, for the time the field has focus. The
    input method's composition shows underlined at the caret."""

    def __init__(
        self,
        text: str,
        *,
        editable: bool = False,
        controlled: bool = False,
        placeholder: str = "",
        parent: Widget | None = None,
        size: Size | None = None,
        name: str | None = None,
    ):
        super().__init__(parent=parent, size=size, name=name)
        self._text = text
        self._editable = editable
        self._controlled = controlled
        self._placeholder = placeholder
        self.edited = Signal[[str]]()
        self.submitted = Signal[[str]]()
        # While it has focus: the text being edited, else None; the caret's index in it, and the
        # selection's other end (the anchor; the caret's index when nothing is selected).
        self._edit: str | None = None
        self._caret = 0
        self._anchor = 0
        # The input method's composition, shown at the caret, and its caret.
        self._preedit = ""
        self._preedit_caret = 0
        # The states before the changes made since focus came (text, anchor, caret), to undo, and
        # those undone, to redo. Typing goes into the last state saved until something else
        # happens.
        self._undo: list[tuple[str, int, int]] = []
        self._redo: list[tuple[str, int, int]] = []
        self._typing = False
        # A drag from a press: by character, or by word after a double click (from the word that
        # was clicked, _drag_word).
        self._dragging = False
        self._drag_word: tuple[int, int] | None = None
        # How far the edited text is scrolled to the left, in pixels, so that the caret shows.
        self._scroll = 0
        # The caret's blink.
        self._caret_shown = True
        self._blinks_left = 0
        self._blink_timer: Timer | None = None
        # The prefix widths of the last text measured (pixels), and what they were measured for.
        self._prefix_key: tuple[str, object] | None = None
        self._prefix_widths: list[int] = [0]

    def calculate_min_height(self, width: float) -> float:
        return self.theme.control_height

    def calculate_min_width(self) -> float:
        if self._min_width is not None:
            return self._min_width
        return self.theme.control_height

    def get_text(self) -> str:
        """The field's value (not what is being typed: edit_text)."""
        return self._text

    def describe_text(self) -> str:
        # What it shows: the text being edited while it has focus.
        return self.edit_text

    def get_text_colour(self) -> TColour:
        return self.theme.field_text_colour(self.enabled)

    @property
    def edit_text(self) -> str:
        """What the field shows: the text being edited while it has focus, else its value."""
        return self._text if self._edit is None else self._edit

    @property
    def caret(self) -> int:
        """The caret's index in the text being edited (0 while not editing)."""
        return self._caret if self._edit is not None else 0

    @property
    def selection(self) -> tuple[int, int]:
        """The selection in the text being edited (start, end; equal when nothing is selected)."""
        if self._edit is None:
            return 0, 0
        return min(self._anchor, self._caret), max(self._anchor, self._caret)

    @property
    def selected_text(self) -> str:
        start, end = self.selection
        return self.edit_text[start:end] if self._edit is not None else ""

    @property
    def preedit(self) -> str:
        """The input method's composition, shown at the caret."""
        return self._preedit

    def set_text(self, text: str):
        if text != self._text:
            self._text = text
            if self._edit is None:
                self.refresh()

    def set_placeholder(self, placeholder: str) -> None:
        """The text shown, greyed, while the field is empty."""
        if placeholder != self._placeholder:
            self._placeholder = placeholder
            self.refresh()

    def accepts_focus(self) -> bool:
        return self._editable

    def takes_text_input(self) -> bool:
        return self._editable

    def pointer_shape(self) -> PointerShape:
        return PointerShape.TEXT if self._editable else PointerShape.DEFAULT

    def select_all(self) -> None:
        if self._edit is not None:
            self._select(0, len(self._edit))

    def focus_ring_on_any_focus(self) -> bool:
        # Focused, the field shows the ring also from a press (the window draws it).
        return True

    def on_focus_gained(self) -> None:
        self._edit = self._text
        self._caret = self._anchor = len(self._edit)
        self._undo.clear()
        self._redo.clear()
        self._typing = False
        self._preedit = ""
        self._changed()

    def on_tab_focus(self) -> None:
        self.select_all()

    def on_focus_lost(self) -> None:
        if self._edit is None:
            return
        text = self._edit
        self._edit = None
        self._preedit = ""
        self._dragging = False
        self._scroll = 0
        self._undo.clear()
        self._redo.clear()
        self._cancel_blink()
        self.refresh()
        if text != self._text:
            self._apply(text)

    def on_window_focus_changed(self) -> None:
        self._changed()

    def _apply(self, text: str) -> None:
        if not self._controlled:
            self._text = text
            self.refresh()
        self.edited.emit(text)

    # The pointer.

    def on_left_press(self) -> None:
        super().on_left_press()
        if self._edit is None or self._preedit:
            return
        index = self._index_at(self.get_mouse_position()[0])
        clicks = self.get_click_count()
        self._dragging = True
        self._drag_word = None
        self._typing = False
        if clicks >= 3:
            self.select_all()
        elif clicks == 2:
            self._drag_word = word_at(self._edit, index)
            self._select(*self._drag_word)
        elif self.get_press_modifiers() & Keymod.SHIFT:
            self._select(self._anchor, index)
        else:
            self._select(index, index)

    def on_mouse_motion(self) -> None:
        if not self._dragging or self._edit is None:
            return
        index = self._index_at(self.get_mouse_position()[0])
        if self._drag_word is None:
            self._select(self._anchor, index)
        elif index < self._drag_word[0]:
            self._select(self._drag_word[1], word_start(self._edit, index))
        else:
            self._select(self._drag_word[0], max(word_end(self._edit, index), self._drag_word[1]))

    def on_left_release(self) -> None:
        super().on_left_release()
        self._dragging = False

    # The keys and text.

    def on_key_press(self, event: KeyDown) -> bool:
        if self._edit is None:
            return False
        if event.keycode == Keycode.TAB:
            return False
        if self._preedit:
            # The input method has the keys while it composes.
            return True
        self._handle_key(event.keycode, event.modifiers)
        return True

    def _handle_key(self, keycode: int, modifiers: Keymod) -> None:
        assert self._edit is not None
        text, caret = self._edit, self._caret
        start, end = self.selection
        shift = bool(modifiers & Keymod.SHIFT)
        command = bool(modifiers & command_modifier(MACOS))
        word = bool(modifiers & (Keymod.ALT if MACOS else Keymod.CTRL))
        line = MACOS and bool(modifiers & Keymod.GUI)
        match keycode:
            case Keycode.LEFT if line:
                self._move(0, shift)
            case Keycode.RIGHT if line:
                self._move(len(text), shift)
            case Keycode.LEFT:
                if start != end and not shift:
                    self._move(start, False)
                else:
                    self._move(word_start(text, caret) if word else caret - 1, shift)
            case Keycode.RIGHT:
                if start != end and not shift:
                    self._move(end, False)
                else:
                    self._move(word_end(text, caret) if word else caret + 1, shift)
            case Keycode.HOME:
                self._move(0, shift)
            case Keycode.END:
                self._move(len(text), shift)
            case Keycode.A if command:
                self.select_all()
            case Keycode.C if command:
                self._copy()
            case Keycode.X if command:
                self._cut()
            case Keycode.V if command:
                self.request_clipboard_text()
            case Keycode.INSERT if not MACOS and modifiers & Keymod.CTRL:
                self._copy()
            case Keycode.INSERT if not MACOS and shift:
                self.request_clipboard_text()
            case Keycode.DELETE if not MACOS and shift:
                self._cut()
            case Keycode.Z if command and shift:
                self._redo_change()
            case Keycode.Z if command:
                self._undo_change()
            case Keycode.Y if command and not MACOS:
                self._redo_change()
            case Keycode.BACKSPACE:
                if start != end:
                    self._replace(start, end, "")
                elif line:
                    self._replace(0, caret, "")
                elif word:
                    self._replace(word_start(text, caret), caret, "")
                elif caret > 0:
                    self._replace(caret - 1, caret, "", typing=True)
            case Keycode.DELETE:
                if start != end:
                    self._replace(start, end, "")
                elif word:
                    self._replace(caret, word_end(text, caret), "")
                elif caret < len(text):
                    self._replace(caret, caret + 1, "", typing=True)
            case Keycode.RETURN | Keycode.KP_ENTER:
                self._apply(text)
                self.submitted.emit(text)
            case Keycode.ESCAPE:
                self._edit = self._text
                self.get_window().set_focus_widget(None)
            case _:
                pass

    def on_navigate(self, event: NavigationEvent) -> bool:
        # The navigation keys' navigation follows their KeyDown, which the field took; a gamepad's
        # and the menu input go to the window.
        return (
            self._edit is not None
            and event.device.kind == DeviceKind.KEYBOARD
            and event.value != Navigation.MENU
        )

    def on_text_input(self, text: str) -> None:
        if self._edit is None:
            return
        self._preedit = ""
        start, end = self.selection
        self._replace(start, end, _one_line(text), typing=True)

    def on_text_editing(self, text: str, start: int, length: int) -> None:
        if self._edit is None:
            return
        text = _one_line(text)
        if text and not self._preedit:
            # The composition replaces the selection.
            selection_start, selection_end = self.selection
            if selection_start != selection_end:
                self._replace(selection_start, selection_end, "")
        self._preedit = text
        self._preedit_caret = len(text) if start < 0 else min(start, len(text))
        self._changed()

    def on_clipboard_text(self, text: str) -> None:
        if self._edit is None:
            return
        start, end = self.selection
        self._replace(start, end, _one_line(text))

    def _copy(self) -> None:
        if self.selected_text:
            get_api().set_clipboard_text(self.selected_text)

    def _cut(self) -> None:
        if self.selected_text:
            self._copy()
            start, end = self.selection
            self._replace(start, end, "")

    # Changing the text, the caret and the selection.

    def _move(self, index: int, extend: bool) -> None:
        """Moves the caret to index, extending the selection from its anchor when extend."""
        self._select(self._anchor if extend else index, index)

    def _select(self, anchor: int, caret: int) -> None:
        assert self._edit is not None
        length = len(self._edit)
        self._anchor = max(0, min(anchor, length))
        self._caret = max(0, min(caret, length))
        self._typing = False
        self._changed()

    def _replace(self, start: int, end: int, text: str, *, typing: bool = False) -> None:
        """Replaces the edited text from start to end with text, leaving the caret after it; typing
        (characters typed or deleted one by one) goes into the same undo step as the typing before
        it."""
        assert self._edit is not None
        new = self._edit[:start] + text + self._edit[end:]
        if new == self._edit and start == end:
            self._select(start + len(text), start + len(text))
            return
        if not (typing and self._typing):
            self._undo.append((self._edit, self._anchor, self._caret))
        self._redo.clear()
        self._edit = new
        self._caret = self._anchor = start + len(text)
        self._typing = typing
        self._changed()

    def _undo_change(self) -> None:
        if self._undo and self._edit is not None:
            self._redo.append((self._edit, self._anchor, self._caret))
            self._edit, self._anchor, self._caret = self._undo.pop()
            self._typing = False
            self._changed()

    def _redo_change(self) -> None:
        if self._redo and self._edit is not None:
            self._undo.append((self._edit, self._anchor, self._caret))
            self._edit, self._anchor, self._caret = self._redo.pop()
            self._typing = False
            self._changed()

    def _changed(self) -> None:
        """What the field shows has changed: it is painted again, scrolled so that the caret
        shows, with the caret shown and blinking again."""
        if self._edit is not None:
            self._update_scroll()
        self._restart_blink()
        self.refresh()

    # The caret's blink: a timer that wakes the UI thread, not a poll.

    def _restart_blink(self) -> None:
        self._cancel_blink()
        self._caret_shown = True
        self._blinks_left = BLINK_COUNT
        window = self.get_window_or_none()
        if self._edit is not None and window is not None and window.focused:
            self._blink_timer = get_api().call_later(BLINK_INTERVAL, self._blink)

    def _cancel_blink(self) -> None:
        if self._blink_timer is not None:
            self._blink_timer.cancel()
            self._blink_timer = None

    def _blink(self) -> None:
        self._blink_timer = None
        window = self.get_window_or_none()
        if self._edit is None or self.is_destroyed() or window is None or not window.focused:
            return
        self._blinks_left -= 1
        self._caret_shown = not self._caret_shown or self._blinks_left <= 0
        self.refresh()
        if self._blinks_left > 0:
            self._blink_timer = get_api().call_later(BLINK_INTERVAL, self._blink)

    @property
    def caret_shown(self) -> bool:
        """Whether the caret is in the on phase of its blink."""
        return self._caret_shown

    # Measuring, in pixels at the scale, as the text is drawn.

    def _shown(self) -> tuple[str, int]:
        """The text shown while editing (with the composition at the caret) and the caret's index
        in it."""
        assert self._edit is not None
        if not self._preedit:
            return self._edit, self._caret
        text = self._edit[: self._caret] + self._preedit + self._edit[self._caret :]
        return text, self._caret + self._preedit_caret

    def _prefixes(self, text: str) -> list[int]:
        """The width in pixels of each start of text (len(text) + 1 of them)."""
        font = self.font.font
        if self._prefix_key != (text, font):
            self._prefix_key = (text, font)
            self._prefix_widths = [0] + [font.measure(text[:i])[0] for i in range(1, len(text) + 1)]
        return self._prefix_widths

    def _inside_pixels(self) -> tuple[int, int, int, int]:
        """The box's inside, where the text is (its clip), in the surface's pixels."""
        x, y = self.get_dc_offset()
        inset = self.theme.text_inset
        return rect_to_pixels(
            (x + inset, y), (max(self.width - 2 * inset, 0), self.height), get_scale()
        )

    def _index_at(self, x: float) -> int:
        """The caret index nearest to x (design units relative to the field)."""
        assert self._edit is not None
        inside_x = self._inside_pixels()[0]
        pixel_x = (self.get_dc_offset()[0] + x) * get_scale() - inside_x + self._scroll
        prefixes = self._prefixes(self._edit)
        return min(range(len(prefixes)), key=lambda index: abs(prefixes[index] - pixel_x))

    def _update_scroll(self) -> None:
        """Scrolls the edited text as little as needed for the caret to show inside the box."""
        inside = max(self._inside_pixels()[2], 1)
        text, caret = self._shown()
        prefixes = self._prefixes(text)
        caret_x = prefixes[caret]
        caret_width = max(to_pixels(1, get_scale()), 1)
        end = prefixes[-1] + caret_width
        scroll = min(self._scroll, max(end - inside, 0))
        if caret_x < scroll:
            scroll = caret_x
        elif caret_x + caret_width > scroll + inside:
            scroll = caret_x + caret_width - inside
        self._scroll = scroll

    # Painting.

    def on_erase(self):
        pass

    def on_paint(self):
        dc = self.create_dc()
        theme = self.theme
        theme.paint_box(dc, (0, 0), self.size, enabled=self.enabled)
        dc.set_text_colour(theme.field_text_colour(self.enabled))
        inset = theme.text_inset

        if self._edit is None:
            inside_size = (self.width - 2 * inset, self.height)
            if self._text:
                dc.draw_text_centred(self._text, (inset, 0), inside_size, elide=True)
            elif self._placeholder:
                dc.set_text_colour(theme.placeholder_text)
                dc.draw_text_centred(self._placeholder, (inset, 0), inside_size, elide=True)
            return

        window_focused = self.get_window().focused
        self._update_scroll()
        # The text clipped to the box's inside, scrolled so that the caret shows, drawn in pixels.
        x, y = self.get_dc_offset()
        inside = (x + inset, y), (max(self.width - 2 * inset, 0), self.height)
        inside_dc = self._create_dc(*inside)
        inside_dc.push_clip()
        try:
            self._paint_edit(self._create_dc(*inside).pixel_view, window_focused)
        finally:
            pop_clip()
        if window_focused:
            text, caret = self._shown()
            self.get_window().set_text_input_area(
                inside_dc.surface_pixel_rect(), self._prefixes(text)[caret] - self._scroll
            )

    def _paint_edit(self, view: DrawingContext, window_focused: bool) -> None:
        """Paints the edited text, its selection or composition, and the caret in the pixel view of
        the box's inside."""
        theme = self.theme
        scale = get_scale()
        width, height = view.size
        text, caret = self._shown()
        prefixes = self._prefixes(text)
        scroll = self._scroll
        # The band the caret and the selection fill.
        band_top = to_pixels(theme.text_band_inset, scale)
        band = (band_top, max(height - 2 * band_top, 1))
        line = view.design_line_to_pixels(1)
        start, end = self.selection
        if start != end and not self._preedit:
            view.set_fill_colour(
                theme.text_selection if window_focused else theme.text_selection_inactive
            )
            view.draw_filled_rectangle(
                (prefixes[start] - scroll, band[0]), (prefixes[end] - prefixes[start], band[1])
            )
        if text:
            view.set_text_colour(theme.field_text_colour(self.enabled))
            view.draw_text_centred(text, (-scroll, 0), (prefixes[-1] + line, height))
        elif self._placeholder:
            view.set_text_colour(theme.placeholder_text)
            view.draw_text_centred(self._placeholder, (0, 0), (width, height))
        if self._preedit:
            preedit_start = prefixes[self._caret]
            preedit_end = prefixes[self._caret + len(self._preedit)]
            view.set_fill_colour(theme.field_text_colour(self.enabled))
            view.draw_filled_rectangle(
                (preedit_start - scroll, band[0] + band[1] - line),
                (preedit_end - preedit_start, line),
            )
        if window_focused and self._caret_shown and (start == end or self._preedit):
            view.set_fill_colour(theme.caret)
            view.draw_filled_rectangle((prefixes[caret] - scroll, band[0]), (line, band[1]))
