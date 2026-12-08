"""A floppy's boot block: its first two blocks (1,024 bytes), which the Amiga reads to boot. It
starts with "DOS" and the DOS type (or "KICK" on a Kickstart disk), then the checksum, the root
block pointer and the boot code."""

import hashlib
import struct
from dataclasses import dataclass
from enum import Enum

BOOT_BLOCK_SIZE = 1024
# Where the boot code starts, after the start, the checksum and the root block pointer.
CODE_OFFSET = 12


class BootKind(Enum):
    DOS = "DOS"
    KICK = "KICK"
    NOT_DOS = "not DOS"


class BootCode(Enum):
    """What the boot code is: none (zeros), the standard code that AmigaDOS's install writes (that
    of Kickstart 1.x or of 2.x and 3.x), or other code."""

    NONE = "none"
    STANDARD_1X = "standard, Kickstart 1.x"
    STANDARD_2X = "standard, Kickstart 2.x and 3.x"
    OTHER = "other"


# The standard boot code's length (its dos.library or expansion.library name and the NUL included)
# and its SHA-256, from Amiga Forever's Workbench disks (checked by od-fs/tests/adfviewer).
STANDARD_CODE = [
    (BootCode.STANDARD_1X, 38, "f7faa0d298520a16a545d2fab9d746085cebc716614e3656d13e49810edf1b8e"),
    (BootCode.STANDARD_2X, 82, "b8d44f39f362ca4e69a566662de5b9812ca162f72fbe3ce237e28dbee8798556"),
]

FILESYSTEMS = [
    "OFS",
    "FFS",
    "OFS, international",
    "FFS, international",
    "OFS, directory cache",
    "FFS, directory cache",
    "OFS, long filenames",
    "FFS, long filenames",
]


@dataclass(frozen=True)
class BootBlock:
    kind: BootKind
    # The fourth byte of a DOS boot block (DOS\0 to DOS\7), None for KICK and not DOS.
    dos_type: int | None
    # As stored (on a DOS disk, normally the middle block: 880 on DD, 1760 on HD).
    root_block: int
    stored_checksum: int
    computed_checksum: int
    code: BootCode
    # Standard code followed by other bytes than zeros.
    data_after_code: bool

    @property
    def filesystem(self) -> str | None:
        """The filesystem the DOS type names (OFS or FFS, with its flags)."""
        if self.dos_type is None:
            return None
        return FILESYSTEMS[self.dos_type] if self.dos_type < len(FILESYSTEMS) else "unknown"

    @property
    def checksum_valid(self) -> bool:
        return self.stored_checksum == self.computed_checksum

    @property
    def bootable(self) -> bool:
        """Whether the Amiga boots the disk: a DOS boot block with a valid checksum."""
        return self.kind == BootKind.DOS and self.checksum_valid


def boot_block_checksum(block: bytes) -> int:
    """The checksum of the boot block's 256 longwords (its own taken as 0), each carry out of the
    32-bit sum added back in, inverted."""
    total = 0
    for i, word in enumerate(struct.unpack(">256I", block[:BOOT_BLOCK_SIZE])):
        if i == 1:
            continue
        total += word
        if total > 0xFFFFFFFF:
            total = (total & 0xFFFFFFFF) + 1
    return ~total & 0xFFFFFFFF


def read_boot_block(data: bytes) -> BootBlock:
    """The boot block at the start of data (an image of at least 1,024 bytes)."""
    block = data[:BOOT_BLOCK_SIZE]
    start, stored_checksum, root_block = struct.unpack(">4sII", block[:CODE_OFFSET])
    if start[:3] == b"DOS":
        kind, dos_type = BootKind.DOS, start[3]
    elif start == b"KICK":
        kind, dos_type = BootKind.KICK, None
    else:
        kind, dos_type = BootKind.NOT_DOS, None
    code, data_after_code = _recognise_code(block[CODE_OFFSET:])
    return BootBlock(
        kind=kind,
        dos_type=dos_type,
        root_block=root_block,
        stored_checksum=stored_checksum,
        computed_checksum=boot_block_checksum(block),
        code=code,
        data_after_code=data_after_code,
    )


def _recognise_code(code: bytes) -> tuple[BootCode, bool]:
    if not any(code):
        return BootCode.NONE, False
    for kind, length, digest in STANDARD_CODE:
        if hashlib.sha256(code[:length]).hexdigest() == digest:
            return kind, any(code[length:])
    return BootCode.OTHER, False
