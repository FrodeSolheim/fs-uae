"""The ADF Viewer's disk model: a floppy image's bytes, its geometry, its boot block, and its
volume, files and directories, blocks and problems (fsuae.adfviewer.filesystem). It is built from
bytes and never raises on their contents; only a size that is not a DD or HD image is refused."""

from dataclasses import dataclass

from .bootblock import read_boot_block
from .filesystem import BLOCK_SIZE, Entry, read_file, read_filesystem

CYLINDERS = 80
HEADS = 2


class DiskError(Exception):
    """The file is not a DD or HD ADF, or cannot be read."""


@dataclass(frozen=True)
class Geometry:
    """A floppy's layout: 80 cylinders, 2 heads, and 11 (DD) or 22 (HD) sectors of 512 bytes per
    track. Block numbers run along the sectors of a track, then the heads, then the cylinders."""

    name: str
    sectors_per_track: int

    @property
    def blocks(self) -> int:
        return CYLINDERS * HEADS * self.sectors_per_track

    @property
    def size(self) -> int:
        return self.blocks * BLOCK_SIZE

    def location(self, block: int) -> tuple[int, int, int]:
        """The block's cylinder, head and sector."""
        if not 0 <= block < self.blocks:
            raise ValueError(f"block {block} is not on the disk (0 to {self.blocks - 1})")
        track, sector = divmod(block, self.sectors_per_track)
        cylinder, head = divmod(track, HEADS)
        return cylinder, head, sector

    def block_at(self, cylinder: int, head: int, sector: int) -> int:
        """The block at the cylinder, head and sector."""
        if not (
            0 <= cylinder < CYLINDERS and 0 <= head < HEADS and 0 <= sector < self.sectors_per_track
        ):
            raise ValueError(
                f"cylinder {cylinder}, head {head}, sector {sector} is not on the disk (cylinders "
                f"0 to {CYLINDERS - 1}, heads 0 and 1, sectors 0 to {self.sectors_per_track - 1})"
            )
        return (cylinder * HEADS + head) * self.sectors_per_track + sector

    def block_of_offset(self, offset: int) -> int:
        """The block that the byte at the offset is in."""
        if not 0 <= offset < self.size:
            raise ValueError(f"offset {offset} is not on the disk (0 to {self.size - 1})")
        return offset // BLOCK_SIZE

    def offset_of_block(self, block: int) -> int:
        self.location(block)
        return block * BLOCK_SIZE


DD = Geometry("DD", 11)
HD = Geometry("HD", 22)


class Disk:
    """A floppy image, read-only."""

    def __init__(self, data: bytes) -> None:
        for geometry in (DD, HD):
            if len(data) == geometry.size:
                break
        else:
            raise DiskError(
                f"It is not a DD or HD floppy image (ADF): it has {len(data):,} bytes, where an "
                f"ADF has {DD.size:,} (DD) or {HD.size:,} (HD)."
            )
        self.data = bytes(data)
        self.geometry = geometry
        self.boot_block = read_boot_block(self.data)
        filesystem = read_filesystem(self.data, self.boot_block)
        self.blocks = filesystem.blocks
        self.problems = filesystem.problems
        self.volume = filesystem.volume

    def read_file(self, entry: Entry, limit: int | None = None) -> bytes:
        """The file's contents (at most limit bytes of them), read from its data blocks as AmigaDOS
        reads them, cut to the size in its header; on a damaged disk, the part before the first
        data block that is missing, off the disk or not a data block. Never raises."""
        ffs = bool((self.boot_block.dos_type or 0) & 1)
        return read_file(self.data, self.blocks, entry, ffs, limit)

    @classmethod
    def from_file(cls, path: str) -> "Disk":
        """The image in the file, read once (never opened for writing)."""
        try:
            with open(path, "rb") as f:
                data = f.read(HD.size + 1)
        except OSError as e:
            raise DiskError(f"It cannot be read: {e.strerror or e}.") from e
        return cls(data)
