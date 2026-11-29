from typing import Callable

import _fsapp  # type: ignore
from fsapp.surfaceapi._handover import capsule_of
from fsgui.widget import Widget
from fsgui.window import Window


class FileDialog:
    def __init__(
        self,
        parent: Widget | None,
        *,
        on_accept: Callable[["FileDialog"], None],
        on_cancel: Callable[["FileDialog"], None] | None = None,
        save: bool = False,
        file_type: tuple[str, str] | None = None,
        directory: str | None = None,
    ) -> None:
        """save=True chooses where to save a file instead of a file to open. file_type is the type
        of file the dialog offers: its name and its extensions, separated by semicolons
        ("fs-uae;uae"). directory is the folder the dialog starts in."""
        # on_accept, on_cancel

        self._window: Window | None = None

        if parent is not None:
            self._window = parent.get_window()
        else:
            self._window = None

        self._files: list[str] = []
        self._on_accept = on_accept
        self._on_cancel = on_cancel
        self._save = save
        self._file_type = file_type
        self._directory = directory

    def _add_file(self, path: str) -> None:
        """Callback from C code when a file result is added."""
        self._files.append(path)

    def get_file(self) -> str:
        assert self._files[0] is not None
        return self._files[0]

    def on_accept(self) -> None:
        if self._on_accept is not None:
            self._on_accept(self)

    def on_cancel(self) -> None:
        if self._on_cancel is not None:
            self._on_cancel(self)

    def open(self):
        # FIXME: DEPRECATED
        self.show()

    def show(self) -> None:
        if self._window is not None:
            surface = capsule_of(self._window.get_surface())
        else:
            surface = None
        args: list[object] = [surface, self, self._save]
        if self._file_type is not None or self._directory is not None:
            args.append(self._file_type)
        if self._directory is not None:
            args.append(self._directory)
        _fsapp.open_file_dialog(*args)  # type: ignore
