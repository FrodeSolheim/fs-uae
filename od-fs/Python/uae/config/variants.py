"""A model's variants, the choices of Kickstart and memory a model comes in. For now each model has
one, its base model (uae/config/basemodels.py), described by its Kickstart and memory; variants of
their own (FS-UAE 3's A1200/020 and the like) are still to come."""

import re
from dataclasses import dataclass

from uae.config.basemodels import BaseModel
from uae.config.roms import MODEL_ROMS


@dataclass(frozen=True)
class Variant:
    model_id: str
    description: str


def model_variants(model: BaseModel) -> list[Variant]:
    """The model's variants, its default first."""
    return [Variant(model.id, describe(model))]


def describe(model: BaseModel) -> str:
    """The model's Kickstart and memory, as in "Kickstart 1.3 · 512 KB + 512 KB slow"."""
    parts = []
    match = re.search(r"Kickstart \d+\.\d+", MODEL_ROMS[model.id].name)
    if match:
        parts.append(match.group())
    parts.append(" + ".join(memory_descriptions(model.values)))
    return " · ".join(parts)


def memory_descriptions(values: dict[str, str]) -> list[str]:
    """The chip memory, then slow and fast memory where there is some, in the core's options' units:
    chip in 512 KB, slow in 256 KB and fast in MB."""

    def size(key: str, kb_per_unit: int) -> int:
        try:
            return int(values.get(key) or 0) * kb_per_unit
        except ValueError:
            return 0

    chip = size("chipmem_size", 512)
    slow = size("bogomem_size", 256)
    fast = sum(size(key, 1024) for key in ("fastmem_size", "a3000mem_size", "mbresmem_size"))
    fast += size("z3mem_size", 1024)
    descriptions = [kilobytes(chip)]
    if slow:
        descriptions.append(f"{kilobytes(slow)} slow")
    if fast:
        descriptions.append(f"{kilobytes(fast)} fast")
    return descriptions


def kilobytes(size: int) -> str:
    if size >= 1024 and size % 1024 == 0:
        return f"{size // 1024} MB"
    return f"{size} KB"
