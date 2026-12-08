from dataclasses import dataclass


@dataclass
class ROM:
    path: str
    sha1: str
    crc32: str
    # The WinUAE ROM ID, -1 when the emulation core does not know the ROM.
    id: int = -1
    # The scanned folder it was found in (romfolders.py).
    folder: str = ""
