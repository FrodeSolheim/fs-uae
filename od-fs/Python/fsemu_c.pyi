# fsemu_c.pyi
"""Typing stubs for the `fsemu_c` C extension (fsemu/fsemu-python.cpp)."""

def emulation_surface() -> object:
    """The emulation surface's capsule, the same one each time (fsemu.adopt_emulation_surface)."""

def fit_picture(
    area: tuple[int, int, int, int], source_size: tuple[int, int], pixel_aspect_ratio: float, /
) -> tuple[int, int, int, int]:
    """The picture rectangle fsemu's layout gives for the source size in an emulation surface at
    area, under the current picture policies (fsemu.fit_picture)."""

def set_filled_while_empty(filled: bool, /) -> None:
    """Whether the emulation surface is filled while it has no picture
    (fsemu.set_filled_while_empty)."""

def get_picture_rectangle() -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]] | None:
    """The emulation surface's rectangle and its picture rectangle (fsemu.get_picture_rectangle)."""

def post(action: int) -> None:
    """Posts an input action (fsemu-action.h)."""

def set_paused(paused: bool) -> None:
    """Pauses or resumes: posted to the main thread; the change comes back as the app event
    FSEMU_PAUSED."""

def is_paused() -> bool: ...
def set_performance_gui(value: str) -> bool:
    """Sets the performance graph's mode from a performance_gui value; False for another value."""

def set_screenshots_output_dir(path: str) -> None:
    """Sets where screenshots go ("" for the default screenshots directory)."""

def get_screenshots_dir() -> str:
    """The directory screenshots go to (FSEMU_SCREENSHOTS_DIR, the output directory set, or the
    default screenshots directory), which may not exist yet, or "" when there is none."""

def inputmode_new() -> object: ...
def inputmode_set_name(mode: object, name: str) -> None: ...
def inputmode_map(mode: object, input: int, action: int) -> None: ...
