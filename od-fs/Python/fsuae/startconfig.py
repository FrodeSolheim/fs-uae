"""Starting the emulation with a configuration, or a session with another one after a stop.

FS-UAE starts without emulation; the emulation thread is started with the first configuration. It
handles the messages posted before it starts (the configuration among them) before it starts the
emulation core, so the core starts directly with that configuration. Later configurations start a
session only when there is none: after the running session has been stopped
(fsuae.messages.stop_session) and has sent its stopped event; the core ignores (logs) one that
comes while a session runs or is stopping.

Each configuration started is a launch, numbered by fsuae.launches. The number goes with the
configuration to the core, which stamps the configuration reports with the launch whose
configuration the session runs with. So does the configuration's base directory: the core resolves
the session's relative paths against it (with none, against the working directory, which FS-UAE
never changes).
"""

import logging

import _fsuae_main
import fsemu
from uae.config.pathoptions import with_slashes
from uae.options.blacklisted import blacklisted_uae_options

from fsuae import shader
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
    launch, or the next session after a stop (see the module's docstring); base_dir is the
    configuration's base directory (absolute), or None."""
    global _started
    logger.info("Starting launch %d, base directory %s", launch, base_dir)
    if base_dir is not None and "\n" in base_dir:
        # REVIEW: A directory with a line break in its name cannot be sent; the configuration's
        # relative paths are then from the working directory.
        logger.warning("The base directory %r has a line break, not sent", base_dir)
        base_dir = None
    # The launch number and the base directory on the first two lines (fs/uae/messages.h).
    post_fsuae_message(FSUAE_MESSAGES_RESTART_WITH_CONFIG, f"{launch}\n{base_dir or ''}\n{text}")
    if not _started:
        # Ends the messages the emulation thread handles before starting the core.
        post_fsuae_message(FSUAE_MESSAGES_EARLY_STOP)
        _fsuae_main.start()
        _started = True


def restart_with_options(options: list[tuple[str, str]], launch: int, base_dir: str | None) -> None:
    """Starts the emulation or the next session (as restart_with_config_text) with these UAE
    options as the launch, with the configuration's base directory (absolute), or None. On Linux
    and macOS, `\\` in the paths of path options is sent as `/` (with_slashes), so that paths from
    files that are not .uae files (an .fs-uae file's [uae] section) work too; a .uae file's were
    converted when it was loaded already. Other values, such as Windows device names, are sent as
    they are. The fs.shader key (FS-UAE's own) sets the session's shader, or its absence removes it
    (fsuae.shader)."""
    lines: list[str] = []
    shader_value: str | None = None
    for key, value in with_slashes(options):
        if key in blacklisted_uae_options:
            continue
        if key == "fs.performance_gui":
            # FS-UAE's own option, for fsemu's performance graph (not for the emulation core).
            fsemu.set_performance_gui(value.strip())
            continue
        if key == "fs.shader":
            # FS-UAE's own option, the preset of the emulation surface's pass chain.
            shader_value = value
            continue
        lines.append(f"{key}={value}\n")

    session_shader = shader.SessionShader.instance()
    if session_shader is not None:
        session_shader.start(shader_value, base_dir, launch)
    restart_with_config_text("".join(lines), launch, base_dir)
