"""An icon on the workspace's backdrop, such as the Workspace volume: a translucent top-level in the
background band, so that it is above the emulator window and behind every other window, in the
client area's top left corner, below the ones before it, as the Workbench lays out its volumes."""

from fsapp.api.surface.v1 import Band, Keycode, KeyDown
from fsgui.borderlesswindow import BorderlessWindow
from fsgui.layout import VerticalLayout

from .drawerwindow import open_item
from .icon import ICON_SIZE, WorkspaceIcon
from .items import WorkspaceItem

# From the client area's top left corner, in design units: below the alpha pill under the title bar
# (app/alphapill.py), which is in front of the backdrop.
MARGIN = (16, 60)
ICON_GAP = 8


class BackdropIcon(BorderlessWindow):
    # A press selects the icon without raising it (in its band: above the emulator window only).
    raise_on_press = False

    def __init__(self, item: WorkspaceItem, index: int = 0) -> None:
        super().__init__(item.name, size=ICON_SIZE, band=Band.BACKGROUND)
        self.get_surface().set_translucent(True)
        VerticalLayout()
        self.icon = WorkspaceIcon(item, open_item, backdrop=True)
        self.move((MARGIN[0], MARGIN[1] + index * (ICON_SIZE[1] + ICON_GAP)))

    def on_paint(self) -> None:
        # Transparent around the icon.
        dc = self.create_window_dc()
        dc.set_fill_colour((0, 0, 0, 0))
        dc.draw_filled_rectangle((0, 0), self.get_window_size())

    def on_key_down(self, event: KeyDown) -> None:
        if event.keycode in (Keycode.RETURN, Keycode.KP_ENTER):
            self.icon.open()
        else:
            super().on_key_down(event)
