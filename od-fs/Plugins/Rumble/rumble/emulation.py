from fsuae.api.emulation.v1 import Frame, FrameHandler
from fsuae.api.plugin import EmulationPlugin

from .effects import Rumbler
from .turrican2 import Turrican2, Turrican2Intro

# The controller in Amiga port 1, the joystick port.
PORT = 1


def setup(plugin: EmulationPlugin) -> None:
    emu = plugin.emulation_api(1)
    rumbler = Rumbler(port=PORT, rumble=emu.input.rumble)
    # Games with special support, each doing nothing unless its game runs.
    games: list[FrameHandler] = [
        Turrican2Intro(memory=emu.memory, rumbler=rumbler).on_frame_end,
        Turrican2(memory=emu.memory, rumbler=rumbler).on_frame_end,
    ]

    def on_frame_end(frame: Frame) -> None:
        for game in games:
            game(frame)
        rumbler.update(frame)

    emu.on_frame_end(on_frame_end)
