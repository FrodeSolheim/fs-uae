"""Starting the emulation with a configuration, or restarting it with another one.

FS-UAE starts without emulation; the emulation thread is started with the first configuration. It
handles the messages posted before it starts (the configuration among them) before it starts the
emulation core, so the core starts directly with that configuration.

Each configuration started is a launch, numbered by fsuae.launches. The number goes with the
configuration to the core, which stamps the configuration reports with the launch whose
configuration the session runs with. So does the configuration's base directory: the core resolves
the session's relative paths against it (with none, against the working directory, which FS-UAE
never changes).
"""

import logging

import _fsuae_main
import fsemu
from uae.options.blacklisted import blacklisted_uae_options

from fsuae.messages import (
    FSUAE_MESSAGES_EARLY_STOP,
    FSUAE_MESSAGES_RESTART_WITH_CONFIG,
    post_fsuae_message,
)

logger = logging.getLogger(__name__)

_started = False


def is_emulation_started() -> bool:
    return _started


def restart_with_config_text(text: str, launch: int, base_dir: str | None) -> None:
    """Starts the emulation with this configuration (UAE options, one key=value per line) as the
    launch, or restarts it with it when it runs; base_dir is the configuration's base directory
    (absolute), or None."""
    global _started
    logger.info("Starting launch %d, base directory %s", launch, base_dir)
    if base_dir is not None and "\n" in base_dir:
        # REVIEW: A directory with a line break in its name cannot be sent; the configuration's
        # relative paths are then from the working directory.
        logger.warning("The base directory %r has a line break, not sent", base_dir)
        base_dir = None
    # The launch number and the base directory on the first two lines (fsuae-messages.h).
    post_fsuae_message(FSUAE_MESSAGES_RESTART_WITH_CONFIG, f"{launch}\n{base_dir or ''}\n{text}")
    if not _started:
        # Ends the messages the emulation thread handles before starting the core.
        post_fsuae_message(FSUAE_MESSAGES_EARLY_STOP)
        _fsuae_main.start()
        _started = True


def restart_with_options(options: list[tuple[str, str]], launch: int, base_dir: str | None) -> None:
    """Starts or restarts the session with these UAE options as the launch, with the configuration's
    base directory (absolute), or None."""
    lines: list[str] = []
    for key, value in options:
        if key in blacklisted_uae_options:
            continue
        if key == "performance_gui":
            # FS-UAE's own option, for fsemu's performance graph (not for the emulation core).
            fsemu.set_performance_gui(value.strip())
            continue
        lines.append(f"{key}={value.replace(chr(92), '/')}\n")

    restart_with_config_text("".join(lines), launch, base_dir)
