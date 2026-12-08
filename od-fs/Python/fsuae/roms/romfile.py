"""Reading Kickstart ROM files, also Amiga Forever's encrypted ones.

Amiga Forever encrypts its ROMs: such a file starts with ENCRYPTED_ROM_HEADER, and the ROM follows
with each byte XORed with a byte of the key, the key repeated, which is the file rom.key in the
same directory. The emulation core decrypts them when it loads them (rommgr.cpp, which looks for
rom.key next to the ROM, among other places), so a ROM's path can be handed to it as it is; what
reads a ROM's contents (its checksums for the ROM scan, a copy for WHDLoad) uses read_rom.
"""

import os
import zlib

ENCRYPTED_ROM_HEADER = b"AMIROMTYPE1"
KEY_FILE_NAME = "rom.key"
# The CRC32s of Amiga Forever's keys (the ROMTYPE_KEY entries of the core's ROM table, rommgr.cpp),
# which the core would take for ROMs.
KEY_CRC32S = frozenset({0x869AE1B1, 0xB01C4B56, 0x8C4DD05C})


class ROMKeyMissingError(Exception):
    """An encrypted ROM without the rom.key next to it."""

    def __init__(self, path: str) -> None:
        super().__init__(f"{path} is encrypted, and there is no {KEY_FILE_NAME} next to it")
        self.path = path


def is_key(name: str, data: bytes) -> bool:
    """Whether the file is an Amiga Forever ROM key: named rom.key, or one of its keys renamed."""
    return name.lower() == KEY_FILE_NAME or zlib.crc32(data) in KEY_CRC32S


def is_encrypted(data: bytes) -> bool:
    """Whether the data is an encrypted Amiga Forever ROM file."""
    return data.startswith(ENCRYPTED_ROM_HEADER)


def decrypt(data: bytes, key: bytes) -> bytes:
    """The ROM in an encrypted ROM file's data (is_encrypted), decrypted with the key."""
    body = data[len(ENCRYPTED_ROM_HEADER) :]
    if not key:
        raise ValueError("the ROM key is empty")
    stream = (key * (len(body) // len(key) + 1))[: len(body)]
    plain = int.from_bytes(body, "big") ^ int.from_bytes(stream, "big")
    return plain.to_bytes(len(body), "big")


def read_rom(path: str) -> bytes:
    """The ROM in the file: its contents, decrypted when it is an encrypted Amiga Forever ROM.
    Raises ROMKeyMissingError when the rom.key it needs is missing, and OSError when a file cannot
    be read."""
    with open(path, "rb") as f:
        data = f.read()
    if not is_encrypted(data):
        return data
    key_path = os.path.join(os.path.dirname(path), KEY_FILE_NAME)
    try:
        with open(key_path, "rb") as f:
            key = f.read()
    except FileNotFoundError:
        raise ROMKeyMissingError(path) from None
    return decrypt(data, key)
