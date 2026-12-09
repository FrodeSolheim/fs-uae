"""A pass chain's description as plain data: what fsapp builds a chain from, made by a
loader (fsemu.shaders.glslp for RetroArch's .glslp presets) and handed to fsapp's builder.

Nothing here knows a file format: names in the passes' GLSL are bound to meanings, which are what
fsapp knows a uniform or attribute to be.
"""

from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path


class ScaleType(Enum):
    """What a pass's size is relative to, on one axis."""

    # The pass's input (its source).
    SOURCE = auto()
    # The chain's output, the picture rectangle.
    VIEWPORT = auto()
    # The original (the copy pass's output).
    ORIGINAL = auto()
    # A size in pixels.
    ABSOLUTE = auto()


@dataclass(frozen=True)
class Scale:
    """A pass's scale rule on one axis: a factor of what the type names, or, for ABSOLUTE, a size in
    pixels."""

    type: ScaleType
    factor: float = 1.0
    size: int = 0


class Filter(Enum):
    NEAREST = auto()
    LINEAR = auto()


class Wrap(Enum):
    # Clamp to the border, which is transparent black.
    CLAMP_TO_BORDER = auto()
    CLAMP_TO_EDGE = auto()
    REPEAT = auto()
    MIRRORED_REPEAT = auto()


class Format(Enum):
    """A pass's framebuffer format."""

    RGBA8 = auto()
    FLOAT = auto()
    SRGB = auto()


class BindingKind(Enum):
    """The GLSL type of a bound name."""

    SAMPLER = auto()
    VEC2 = auto()
    ATTRIBUTE = auto()
    MAT4 = auto()
    FLOAT = auto()
    INT = auto()


class Meaning(Enum):
    """What fsapp knows a bound name to be. The texture meanings come in fours: the texture, its
    texture size, its input size (the picture in it; the same, as every texture is exactly its
    picture's size) and its texture coordinate attribute. A binding's index says which pass output
    (absolute, 0 is the original), earlier frame (0 is the current original, 1 the one before),
    lookup texture or parameter (indices into the chain's lists) it is."""

    # The pass's source, its input.
    SOURCE_TEXTURE = auto()
    SOURCE_TEXTURE_SIZE = auto()
    SOURCE_INPUT_SIZE = auto()
    SOURCE_TEX_COORD = auto()
    # The original.
    ORIGINAL_TEXTURE = auto()
    ORIGINAL_TEXTURE_SIZE = auto()
    ORIGINAL_INPUT_SIZE = auto()
    ORIGINAL_TEX_COORD = auto()
    # The output of the pass at the index.
    PASS_TEXTURE = auto()
    PASS_TEXTURE_SIZE = auto()
    PASS_INPUT_SIZE = auto()
    PASS_TEX_COORD = auto()
    # The earlier frame at the index.
    EARLIER_FRAME_TEXTURE = auto()
    EARLIER_FRAME_TEXTURE_SIZE = auto()
    EARLIER_FRAME_INPUT_SIZE = auto()
    EARLIER_FRAME_TEX_COORD = auto()
    # The lookup texture at the index.
    LOOKUP_TEXTURE = auto()
    # The lookup textures' texture coordinate attribute.
    LOOKUP_TEX_COORD = auto()
    # The pass's own output size.
    OUTPUT_SIZE = auto()
    MVP_MATRIX = auto()
    VERTEX_COORD = auto()
    COLOUR = auto()
    FRAME_COUNT = auto()
    FRAME_DIRECTION = auto()
    # The value of the parameter at the index.
    PARAMETER = auto()


@dataclass(frozen=True)
class Binding:
    """A name in a pass's GLSL bound to a meaning (with an index where the meaning needs one)."""

    name: str
    kind: BindingKind
    meaning: Meaning
    index: int = 0


@dataclass(frozen=True)
class Stage:
    """A vertex or fragment stage's source without a #version line, and the version it had (None
    when it had none, GLSL 1.10). fsapp writes the #version line its context needs."""

    source: str
    version: int | None


@dataclass
class Pass:
    vertex: Stage
    fragment: Stage
    scale_x: Scale
    scale_y: Scale
    # The filter and wrap mode of the texture the pass samples (its input).
    filter: Filter = Filter.NEAREST
    wrap: Wrap = Wrap.CLAMP_TO_BORDER
    format: Format = Format.RGBA8
    # Whether the pass's input is mipmapped.
    mipmap: bool = False
    # The frame count is taken modulo this (0 for none).
    frame_count_mod: int = 0
    bindings: list[Binding] = field(default_factory=list)
    # Where the pass came from, for messages (None for a pass of the loader's own).
    path: Path | None = None
    alias: str = ""


@dataclass
class LookupTexture:
    """A texture of the chain's own, as RGBA8 pixels (straight alpha, rows from the top)."""

    name: str
    path: Path
    width: int
    height: int
    pixels: bytes
    filter: Filter = Filter.LINEAR
    wrap: Wrap = Wrap.CLAMP_TO_BORDER
    mipmap: bool = False


@dataclass
class Parameter:
    """A parameter of the passes, as #pragma parameter declares it, and its value."""

    name: str
    description: str
    default: float
    minimum: float
    maximum: float
    step: float
    value: float


@dataclass
class ChainDescription:
    passes: list[Pass]
    lookup_textures: list[LookupTexture] = field(default_factory=list)
    parameters: list[Parameter] = field(default_factory=list)
