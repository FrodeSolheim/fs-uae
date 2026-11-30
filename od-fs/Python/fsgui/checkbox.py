from typing import Self, TypeVar

from .font import Font
from .reactive import Property, Var
from .signal import Signal
from .types import Size
from .widget import Widget

T = TypeVar("T")


class CheckBox(Widget):
    def __init__(
        self,
        text: str,
        *,
        font: Font | None = None,
        parent: Widget | None = None,
        size: Size | None = None,
        wrap: bool = False,
        controlled: bool = False,
        name: str | None = None,
    ) -> None:
        super().__init__(font=font, parent=parent, size=size, name=name)
        self.text = text
        # A controlled (or bound) box shows only what the program sets; an uncontrolled one toggles
        # itself before emitting.
        self._controlled = controlled
        # Every click of the user's; not the program's changes.
        self.toggled = Signal[[]]()
        self.wrap = wrap

        # self._value = False
        # FIXME
        # self.enabled = False

        # Maybe make these listenable / readonly "properties", and make the enabled functionality
        # implicit when there is at least one listener?
        self.enable_hover_state()
        self.enable_pressed_state()

        self.checked_state = Property[bool](False)
        # Set or bound, the checked state is drawn.
        self.on(self.checked_state, self._refresh_on_change)

        # FIXME: self bind
        # self.checked.change.connect(self.on_change)

        # Not important to use self.on in this case

        # FIXME: Consider removing this, and let subclasses decide for themselves if they want/need
        # this or not
        # self.on(self.checked_state.change, self.on_change)

        # self.checked_on_last_paint = False

    @property
    def checked(self) -> bool:
        return self.checked_state.value

    def describe_text(self) -> str:
        return self.text

    def describe_value(self) -> bool:
        return self.checked

    def bind_checked(self, state: Var[bool]) -> Self:
        self.checked_state.bind(state)
        return self

    def set_checked(self, value: bool = True) -> Self:
        """Shows the state; emits nothing. An error while the box is bound."""
        self.checked_state.set(value)
        return self

    # @property
    # def checked_state(self) -> Property[bool]:
    #     return self._checked

    # def __del__(self):
    #     print("__del__", self)

    def destroy(self) -> None:
        self.checked_state.unbind()
        super().destroy()

    # def on_change(self, value: bool) -> None:
    #     print("on_change")

    def on_left_click(self) -> None:
        if not self.enabled:
            return
        if not self._controlled and not self.checked_state.is_bound:
            self.set_checked(not self.checked)
        self.toggled.emit()

    def calculate_min_height(self, width: float) -> float:
        return self.theme.control_height

    def calculate_min_width(self) -> float:
        tw, _ = self.font.measure_text(self.text)
        theme = self.theme
        return theme.check_size + theme.check_gap + tw

    def on_paint(self) -> None:
        dc = self.create_dc()
        theme = self.theme
        check_size = theme.check_size
        y = (self.height - check_size) // 2
        # FIXME: Pressed state
        theme.paint_check_box(
            dc, (0, y), (check_size, check_size), checked=self.checked, enabled=self.enabled
        )
        # The text centred on the box (the same pixels), not on the widget.
        text_x = check_size + theme.check_gap
        dc.draw_text_centred(self.text, (text_x, y), (self.width - text_x, check_size))

    def set_text(self, text: str) -> None:
        self.text = text
        self.refresh()
