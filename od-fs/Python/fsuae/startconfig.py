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

An emulator plugin's session (fs/uae/messages.h, FSUAE_MESSAGES_START_PLUGIN) starts the same way,
with no session running, before or after the core's: the emulation thread is started with the first
start of either, and the core with the first configuration, which the emulation thread waits for
(the early stop).
"""

import logging

import _fsapp
import _fsuae_main
import fsemu
from uae.config.pathoptions import with_slashes
from uae.config.settings import (
    FULL_KEYBOARD_KEY,
    INITIAL_INPUT_GRAB_KEY,
    INTEGER_SCALING_KEY,
    full_keyboard,
    initial_input_grab,
    integer_scaling,
)
from uae.options.blacklisted import blacklisted_uae_options

from fsuae import monitorknobs, shader
from fsuae.messages import (
    FSUAE_MESSAGES_EARLY_STOP,
    FSUAE_MESSAGES_RESTART_WITH_CONFIG,
    FSUAE_MESSAGES_START_PLUGIN,
    post_fsuae_message,
)

logger = logging.getLogger(__name__)

# Whether the emulation thread has been started, and whether the core has (the early stop posted).
_thread_started = False
_core_started = False


def _start_thread() -> None:
    global _thread_started
    if not _thread_started:
        _fsuae_main.start()
        _thread_started = True


def restart_with_config_text(text: str, launch: int, base_dir: str | None) -> None:
    """Starts the emulation with this configuration (UAE options, one key=value per line) as the
    launch, or the next session after a stop (see the module's docstring); base_dir is the
    configuration's base directory (absolute), or None."""
    global _core_started
    logger.info("Starting launch %d, configuration's base directory %s", launch, base_dir)
    if base_dir is not None and "\n" in base_dir:
        # REVIEW: A directory with a line break in its name cannot be sent; the configuration's
        # relative paths are then from the working directory.
        logger.warning("The configuration's base directory %r has a line break, not sent", base_dir)
        base_dir = None
    # The launch number and the configuration's base directory on the first two lines
    # (fs/uae/messages.h).
    post_fsuae_message(FSUAE_MESSAGES_RESTART_WITH_CONFIG, f"{launch}\n{base_dir or ''}\n{text}")
    if not _core_started:
        # Ends the messages the emulation thread handles before starting the core.
        post_fsuae_message(FSUAE_MESSAGES_EARLY_STOP)
        _core_started = True
    _start_thread()


def start_emulator_plugin(
    name: str, module_path: str, roms_dir: str, file: str, launch: int
) -> bool:
    """Starts the emulator plugin's session (name, its module's path, found by the caller) with the
    file (absolute) as the launch, with no session running (see the module's docstring). roms_dir is
    the folder with the user's ROMs, for a plugin that looks there for its own. The session gets the
    shader setting's preset, as a configuration without fs.shader does (fsuae.shader), followed
    while it runs, grabs the input when it starts unless the initial_input_grab setting is 0, and is
    in full keyboard emulation when the full_keyboard setting is 1. False, with nothing started,
    when the module's path has a line break, which cannot be sent."""
    logger.info("Starting launch %d: the %s plugin with %s", launch, name, file)
    if "\n" in module_path:
        logger.warning("The %s plugin's path %r has a line break, not sent", name, module_path)
        return False
    if "\n" in roms_dir:
        logger.warning("The ROMs folder %r has a line break, not sent", roms_dir)
        roms_dir = ""
    session_shader = shader.SessionShader.instance()
    if session_shader is not None:
        session_shader.start(None, None, launch)
    fsemu.set_initial_input_grab(initial_input_grab(monitorknobs.global_setting))
    _fsapp.set_full_keyboard(full_keyboard(monitorknobs.global_setting))
    # The file is the last line, and may have line breaks.
    post_fsuae_message(
        FSUAE_MESSAGES_START_PLUGIN, f"{launch}\n{name}\n{module_path}\n{roms_dir}\n{file}"
    )
    _start_thread()
    return True


def restart_with_options(options: list[tuple[str, str]], launch: int, base_dir: str | None) -> None:
    """Starts the emulation or the next session (as restart_with_config_text) with these UAE
    options as the launch, with the configuration's base directory (absolute), or None. On Linux
    and macOS, `\\` in the paths of path options is sent as `/` (with_slashes), so that paths from
    files that are not .uae files (an .fs-uae file's [uae] section) work too; a .uae file's were
    converted when it was loaded already. Other values, such as Windows device names, are sent as
    they are. The fs.shader key (FS-UAE's own) sets the session's shader, or its absence removes it
    (fsuae.shader), the monitor knobs come from the fs.monitor_* keys and the global settings
    (fsuae.monitorknobs), and whether the session grabs the input when it starts from
    fs.initial_input_grab, else the global setting, and never with magic_mouse on
    (uae.config.settings.initial_input_grab), and whether the area fit uses whole steps from
    fs.integer_scaling, else the global setting (uae.config.settings.integer_scaling), and whether
    the session starts in full keyboard emulation from fs.full_keyboard, else the global setting
    (uae.config.settings.full_keyboard)."""
    lines: list[str] = []
    shader_value: str | None = None
    knob_options: dict[str, str] = {}
    grab_value: str | None = None
    integer_value: str | None = None
    full_keyboard_value: str | None = None
    magic_mouse: str | None = None
    for key, value in with_slashes(options):
        if key in blacklisted_uae_options:
            continue
        if key == "fs.performance_gui":
            # FS-UAE's own option, for fsemu's performance graph (not for the emulation core).
            fsemu.set_performance_gui(value.strip())
            continue
        if key == "fs.pacing":
            # FS-UAE's own option, for how fsemu keeps time without vsync.
            fsemu.set_pacing(value.strip())
            continue
        if key in monitorknobs.CONFIG_KEYS:
            # FS-UAE's own options, for the monitor scaling mode's knobs.
            knob_options[key] = value
            continue
        if key == "fs.shader":
            # FS-UAE's own option, the preset of the emulation surface's pass chain.
            shader_value = value
            continue
        if key == INITIAL_INPUT_GRAB_KEY:
            # FS-UAE's own option, whether the session grabs the input when it starts.
            grab_value = value
            continue
        if key == INTEGER_SCALING_KEY:
            # FS-UAE's own option, whether the area fit uses whole steps.
            integer_value = value
            continue
        if key == FULL_KEYBOARD_KEY:
            # FS-UAE's own option, whether the session starts in full keyboard emulation.
            full_keyboard_value = value
            continue
        if key == "magic_mouse":
            magic_mouse = value
        lines.append(f"{key}={value}\n")

    fsemu.set_initial_input_grab(
        initial_input_grab(monitorknobs.global_setting, grab_value, magic_mouse)
    )
    fsemu.set_integer_scaling(integer_scaling(monitorknobs.global_setting, integer_value))
    _fsapp.set_full_keyboard(full_keyboard(monitorknobs.global_setting, full_keyboard_value))
    knobs = monitorknobs.resolve(knob_options, monitorknobs.global_setting)
    fsemu.set_monitor_knobs(knobs.h_position, knobs.v_position, knobs.pal_size, knobs.ntsc_size)

    session_shader = shader.SessionShader.instance()
    if session_shader is not None:
        session_shader.start(shader_value, base_dir, launch)
    restart_with_config_text("".join(lines), launch, base_dir)
