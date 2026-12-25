import fsemu_c


class InputPortMode:
    def __init__(self, name: str) -> None:
        self.name = name

        # self._port = port
        self._mode = fsemu_c.inputmode_new()

        fsemu_c.inputmode_set_name(self._mode, name)
        # _fsemu_inputport.add_mode(self._port._port, self._mode)

    def map(self, trigger: int, action: int) -> None:
        fsemu_c.inputmode_map(self._mode, trigger, action)

    def clear(self) -> None:
        """Maps every trigger to nothing."""
        fsemu_c.inputmode_clear(self._mode)
