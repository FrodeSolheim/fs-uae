"""fsapp, FS-UAE's application layer in Python.

Importing the package needs neither FS-UAE's native modules nor its environment, so that its public
part, fsapp.api.surface.v1, imports in plain Python: fsapp_init imports the modules that need them,
and FSApp reads the environment when it is asked.
"""

import logging
import os

logger = logging.getLogger(__name__)


def fsapp_init():
    from fsapp.log import print_test_traceback_maybe, raise_test_exceptions_maybe
    from fsapp.main import init_fsapp_main

    print("fsapp.fsapp_init")
    print_test_traceback_maybe()
    raise_test_exceptions_maybe()

    init_fsapp_main()


class FSApp:
    # FIXME: Replace with PathsService
    # For the paths commented out below: exe_dir = os.path.dirname(sys.executable)

    @property
    def fonts_dirs(self) -> list[str]:
        return list(
            [os.path.join(self.resources_dir, "Fonts")]
            # filter(
            #     os.path.isdir,
            #     [
            #         os.path.join(exe_dir, "od-fs", "fonts"),
            #         os.path.join(exe_dir, "Fonts"),
            #         os.path.join(exe_dir, "..", "..", "Fonts"),  # Windows
            #         os.path.join(exe_dir, "..", "Resources", "Fonts"),  # macOS
            #     ],
            # )
        )

    @property
    def images_dirs(self) -> list[str]:
        return list(
            [os.path.join(self.resources_dir, "Images")]
            # filter(
            #     os.path.isdir,
            #     [
            #         os.path.join(exe_dir, "od-fs", "images"),
            #         os.path.join(exe_dir, "Images"),
            #         os.path.join(exe_dir, "..", "..", "Images"),  # Windows
            #         os.path.join(exe_dir, "..", "Resources", "Images"),  # macOS
            #     ],
            # )
        )

    @property
    def base_dir(self) -> str:
        # FIXME
        return "."

    @property
    def default_data_dir(self) -> str:
        return os.environ["FSAPP_DEFAULT_DATA_DIR"]

    @property
    def resources_dir(self) -> str:
        return os.environ["FSAPP_RESOURCES_DIR"]


fsapp = FSApp()
