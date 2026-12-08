"""The kinds of files that FS-UAE plays when they are dropped on its window (app/dropfiles.py) or
chosen in the dock's Open (fsuae/configwindow.py), each in a configuration window, and that the
drop panel (app/droppanel.py) lists; and configuration files, which open the same ways."""

import os
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Playable:
    """A kind of file that opens in a configuration window, for playing: its name for the user, and
    its file name extensions (lower case, with the dot)."""

    name: str
    extensions: tuple[str, ...]

    def matches(self, path: str) -> bool:
        return path.lower().endswith(self.extensions)


WHDLOAD = Playable("WHDLoad games", (".lha",))
# The floppy images that need no other files (an .ipf needs the CAPSImg plugin).
FLOPPY = Playable("floppy disk images", (".adf", ".adz", ".dms", ".ipf"))
RP9 = Playable("Amiga Forever packages", (".rp9",))
# The kinds that are played, in the order the drop panel names them.
PLAYABLE = (WHDLOAD, FLOPPY, RP9)
# Configuration files, which a drop and Open also open in a configuration window, but which are not
# played: the drop panel does not list them.
CONFIGURATION_FILE = Playable("configurations", (".fs-uae", ".uae"))


def playable_names() -> str:
    """The playable kinds with their extensions, in a sentence: "WHDLoad games (.lha), floppy disk
    images (.adf, ...) and Amiga Forever packages (.rp9)"."""
    names = [f"{kind.name} ({', '.join(kind.extensions)})" for kind in PLAYABLE]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def disk_order(path: str) -> list[str | int]:
    """The sort key that puts floppy images in the order of their names, numbers by value ("Disk 2"
    before "Disk 10"), case ignored."""
    parts = re.split(r"(\d+)", os.path.basename(path).lower())
    return [int(part) if i % 2 else part for i, part in enumerate(parts)]
