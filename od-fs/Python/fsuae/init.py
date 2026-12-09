import logging

logger = logging.getLogger(__name__)


def init():
    """FS-UAE's Python start-up, run first on the UI thread.

    fs/uae/main.cpp gives this function to fsapp_pythonthread_start as the UI thread's entry point.
    """

    logger.info("FS-UAE Init (Python)")

    # raise Exception("test")

    from fsapp import fsapp_init

    fsapp_init()

    from fsapp import fsapp
    from fsgui import fsgui_init, set_resource_dirs

    fsgui_init()
    set_resource_dirs(fonts=fsapp.fonts_dirs, images=fsapp.images_dirs)

    from fsuae.gui.theme import follow_system_theme

    # FS-UAE's look, before the first window: the system's colour scheme (or FSUAE_APPEARANCE's),
    # and again when the system's changes.
    follow_system_theme()

    from app.app_init import app_init

    app_init()
