"""The Clock's Set alarm window (SetAlarmWindow), as the original's Set Alarm window: Hours and
Minutes sliders, the alarm time they make below them, and Cancel and Use. Use sets the alarm time
and turns the alarm on, as the original's does."""

from typing import TYPE_CHECKING

from fsgui.button import Button
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.spacer import Spacer

from fsuae.gui.slider import Slider
from fsuae.gui.workspacewindow import WorkspaceWindow

from .model import format_time

if TYPE_CHECKING:
    from .clockwindow import Clock

# The sliders' labels' width, so that the sliders line up.
LABEL_WIDTH = 72


class SetAlarmWindow(WorkspaceWindow):
    """Sets the Clock's alarm time: the sliders start at the alarm time the Clock has."""

    has_zoom_gadget = False
    has_back_gadget = False

    def __init__(self, clock: "Clock") -> None:
        super().__init__("Set alarm")
        self.clock = clock
        hours, minutes = clock.settings.alarm_time
        self.padding = (20, 20, 20, 20)
        VerticalLayout(gap=12)
        with HorizontalLayout(gap=12):
            Label("Hours").set_min_width(LABEL_WIDTH)
            self.hours = Slider(0, 23, 1, 3, hours, name="Hours")
            self.hours.expand()
        with HorizontalLayout(gap=12):
            Label("Minutes").set_min_width(LABEL_WIDTH)
            self.minutes = Slider(0, 59, 1, 10, minutes, name="Minutes")
            self.minutes.expand()
        with HorizontalLayout():
            Spacer(expand=True)
            self.time_label = Label(format_time(hours, minutes))
            Spacer(expand=True)
        with HorizontalLayout(gap=8):
            Spacer(expand=True)
            Button("Cancel").on_activate(self.close)
            self.use_button = Button("Use").on_activate(self.use)
        self.hours.changed.connect(lambda _: self._show_time())
        self.minutes.changed.connect(lambda _: self._show_time())
        self.resize_to_fit_content(320)
        self.centre_in_workspace()

    def _show_time(self) -> None:
        self.time_label.set_text(format_time(self.hours.value, self.minutes.value))

    def use(self) -> None:
        self.clock.set_alarm(self.hours.value, self.minutes.value)
        self.close()
