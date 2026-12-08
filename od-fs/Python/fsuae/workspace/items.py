"""What the workspace's icons stand for, after the Amiga's Workbench: a volume (a disk) and drawers,
which open as drawer windows showing their contents, and tools (programs), which run."""

from collections.abc import Callable, Sequence


class WorkspaceItem:
    """A volume, a drawer or a tool: its name (the icon's label), its icon (Workspace/<icon>.svg in
    the images directories), and a volume's or drawer's contents or a tool's action."""

    def __init__(
        self,
        name: str,
        icon: str,
        *,
        contents: Sequence["WorkspaceItem"] | None = None,
        action: Callable[[], None] | None = None,
    ) -> None:
        if (contents is None) == (action is None):
            raise ValueError("an item is either a drawer (with contents) or a tool (an action)")
        self.name = name
        self.icon = icon
        self.contents = list(contents) if contents is not None else None
        self.action = action
        self.parent: WorkspaceItem | None = None
        for item in self.contents or []:
            item.parent = self

    @property
    def is_drawer(self) -> bool:
        """Whether the item opens as a drawer window (a volume or a drawer)."""
        return self.contents is not None

    @property
    def path(self) -> str:
        """The Amiga path: "Workspace:" for a volume, "Workspace:Utilities/Clock" inside it."""
        if self.parent is None:
            return f"{self.name}:"
        if self.parent.parent is None:
            return f"{self.parent.path}{self.name}"
        return f"{self.parent.path}/{self.name}"


def volume(name: str, contents: Sequence[WorkspaceItem]) -> WorkspaceItem:
    return WorkspaceItem(name, "Volume", contents=contents)


def drawer(name: str, icon: str, contents: Sequence[WorkspaceItem]) -> WorkspaceItem:
    return WorkspaceItem(name, icon, contents=contents)


def tool(name: str, icon: str, action: Callable[[], None]) -> WorkspaceItem:
    return WorkspaceItem(name, icon, action=action)
