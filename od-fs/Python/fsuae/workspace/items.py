"""What the workspace's icons stand for, after the Amiga's Workbench: a volume (a disk) and drawers,
which open as drawer windows showing their contents, and tools (programs), which run. A volume or
drawer is FS-UAE's own (its contents given) or a folder on the computer (its contents read from
the folder when its window opens, fsuae/workspace/folders.py)."""

from collections.abc import Callable, Sequence


class WorkspaceItem:
    """A volume, a drawer or a tool: its name (the icon's label), its icon (Workspace/<icon>.svg in
    the images directories), and a volume's or drawer's contents, the folder it shows, or a tool's
    action. A tool that
    asks for more before it acts (MultiView asks for a file) has asks_first, so that a menu item
    for it ends in "…". A volume may have a device name (SYS, RAM), as an Amiga volume has a device
    or assign besides its label: its path is written with it (SYS:Utilities), so that a path does
    not change when the volume's name does (Workspace5.0 becoming Workspace5.1)."""

    def __init__(
        self,
        name: str,
        icon: str,
        *,
        contents: Sequence["WorkspaceItem"] | None = None,
        action: Callable[[], None] | None = None,
        asks_first: bool = False,
        device: str = "",
        folder: str | None = None,
        make_folder: bool = False,
    ) -> None:
        if [contents, action, folder].count(None) != 2:
            raise ValueError(
                "an item is a drawer (with contents or a folder) or a tool (an action)"
            )
        self.name = name
        self.icon = icon
        self.contents = list(contents) if contents is not None else None
        self.action = action
        self.asks_first = asks_first
        self.device = device
        self.folder = folder
        # Whether the folder is made when its drawer opens, if it is missing (Ram Disk, Shared).
        self.make_folder = make_folder
        self.parent: WorkspaceItem | None = None
        for item in self.contents or []:
            item.parent = self

    @property
    def is_drawer(self) -> bool:
        """Whether the item opens as a drawer window (a volume or a drawer)."""
        return self.contents is not None or self.folder is not None

    def read_contents(self) -> list["WorkspaceItem"]:
        """A drawer's contents: its own, or its folder's as they are now (read again each time),
        each with this drawer as its parent."""
        if self.folder is None:
            return list(self.contents or [])
        from .folders import list_folder

        items = list_folder(self.folder)
        for item in items:
            item.parent = self
        return items

    @property
    def path(self) -> str:
        """The Amiga path, with the volume's device name where it has one: "SYS:" for the
        Workspace volume, "SYS:Utilities/Clock" inside it."""
        if self.parent is None:
            return f"{self.device or self.name}:"
        if self.parent.parent is None:
            return f"{self.parent.path}{self.name}"
        return f"{self.parent.path}/{self.name}"


def volume(
    name: str, contents: Sequence[WorkspaceItem], *, device: str = "", icon: str = "Volume"
) -> WorkspaceItem:
    return WorkspaceItem(name, icon, contents=contents, device=device)


def drawer(name: str, icon: str, contents: Sequence[WorkspaceItem]) -> WorkspaceItem:
    return WorkspaceItem(name, icon, contents=contents)


def tool(
    name: str, icon: str, action: Callable[[], None], *, asks_first: bool = False
) -> WorkspaceItem:
    return WorkspaceItem(name, icon, action=action, asks_first=asks_first)
