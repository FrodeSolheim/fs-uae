"""Base models: each Amiga model's UAE options, which a configuration's explicit options are applied
on top of.

The options come from the tables generated from the emulation core (uae/configurations/, WinUAE's
quickstart configuration 0 of each model). They are not frozen yet (FS-UAE 5 is alpha): from
.fs-uae format version 5 on, a model's defaults are to stay the same when WinUAE's change.
"""

from dataclasses import dataclass
from functools import cache

from uae.configurations import (
    a500,
    a500p,
    a600,
    a1000,
    a1200,
    a3000,
    a4000,
    a4000t,
    cd32,
    cdtv,
)
from uae.options.blacklisted import blacklisted_uae_options

Option = tuple[str, str]


@dataclass(frozen=True)
class BaseModel:
    # As in .fs-uae files (amiga_model).
    id: str
    name: str
    options: tuple[Option, ...]

    @property
    def values(self) -> dict[str, str]:
        return _values(self)


@cache
def _values(model: BaseModel) -> dict[str, str]:
    return dict(model.options)


def is_table_option(key: str) -> bool:
    """Whether a key belongs in a base model's options: not a header line (config_*), not a host
    line (fs.*, win32.* and the like) and not an option FS-UAE leaves out when loading a .uae file
    (display and host options, uae/options/blacklisted.py)."""
    return not key.startswith("config_") and "." not in key and key not in blacklisted_uae_options


def parse_uae_text(text: str) -> list[Option]:
    """The options of .uae text, in order; comments and lines without "=" are skipped."""
    options: list[Option] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(";") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        options.append((key.strip().lower(), value.strip()))
    return options


def _table(text: str) -> tuple[Option, ...]:
    options: list[Option] = []
    for key, value in parse_uae_text(text):
        if not is_table_option(key):
            continue
        # The core's placeholder names (df0.adf and so on) mean no disk.
        if key in ("floppy0", "floppy1", "floppy2", "floppy3"):
            value = ""
        options.append((key, value))
    return tuple(options)


_MODELS = (
    ("A500", "Amiga 500", a500.builtin_config_a500),
    ("A500+", "Amiga 500+", a500p.builtin_config_a500p),
    ("A600", "Amiga 600", a600.builtin_config_a600),
    ("A1000", "Amiga 1000", a1000.builtin_config_a1000),
    ("A1200", "Amiga 1200", a1200.builtin_config_a1200),
    ("A3000", "Amiga 3000", a3000.builtin_config_a3000),
    ("A4000", "Amiga 4000", a4000.builtin_config_a4000),
    ("A4000T", "Amiga 4000T", a4000t.builtin_config_a4000t),
    ("CD32", "Amiga CD32", cd32.builtin_config_cd32),
    ("CDTV", "Commodore CDTV", cdtv.builtin_config_cdtv),
)

DEFAULT_MODEL_ID = "A500"


@cache
def base_models() -> tuple[BaseModel, ...]:
    return tuple(BaseModel(id, name, _table(text)) for id, name, text in _MODELS)


def get_base_model(model_id: str) -> BaseModel:
    """The base model with this id, matched without regard to case; KeyError if there is none."""
    for model in base_models():
        if model.id.lower() == model_id.lower():
            return model
    raise KeyError(model_id)
