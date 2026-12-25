from typing import Callable

import _fsapp  # type: ignore
from fsapp.api.surface._handover import capsule_of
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
        file_type: tuple[str, str] | list[tuple[str, str]] | None = None,
        directory: str | None = None,
        allow_many: bool = False,
        folder: bool = False,
    ) -> None:
        """save=True chooses where to save a file instead of a file to open, folder=True a folder.
        file_type is the type of file the dialog offers: its name and its extensions, separated by
        semicolons ("fs-uae;uae"), or a list of them to choose from, the first chosen at the start
        ("*" alone is any file). directory is the folder the dialog starts in. allow_many lets
        the user choose more than one (get_files)."""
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
        self._allow_many = allow_many
        self._folder = folder

    def _add_file(self, path: str) -> None:
        """Callback from C code when a file result is added."""
        self._files.append(path)

    def get_file(self) -> str:
        assert self._files[0] is not None
        return self._files[0]

    def get_files(self) -> list[str]:
        """The files or folders chosen."""
        return list(self._files)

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
        _fsapp.open_file_dialog(  # type: ignore
            surface,
            self,
            self._save,
            self._file_type,
            self._directory,
            self._allow_many,
            self._folder,
        )
