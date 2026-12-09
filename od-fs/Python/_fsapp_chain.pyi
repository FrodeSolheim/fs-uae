# _fsapp_chain.pyi
"""Typing stubs for the `_fsapp_chain` C extension (fs/app/chain-python.cpp): fsapp's builder
of pass chain descriptions and its set call (fs/app/chain.h), for loaders of preset formats
(fsemu.shaders.chain). Any thread, one thread at a time for a description. The constants are the
values of fs/app/chain.h's enums; the functions raise ValueError for a value that is not one."""

from typing import Final

def create() -> object:
    """An empty chain description, the caller's until set_streamed_chain takes it."""

def add_pass(
    chain: object,
    vertex_source: str,
    vertex_version: int,
    fragment_source: str,
    fragment_version: int,
    /,
    *,
    scale_x: tuple[int, float, int] = ...,
    scale_y: tuple[int, float, int] = ...,
    filter: int = ...,
    wrap: int = ...,
    format: int = ...,
    mipmap: bool = False,
    frame_count_mod: int = 0,
) -> int:
    """Adds a pass after the others and returns its index. The sources have no #version line: the
    versions are apart (0 for none). A scale is (SCALE_ type, factor, size in pixels), by default
    (SCALE_VIEWPORT, 1.0, 0); the filter (FILTER_NEAREST by default) and the wrap mode (WRAP_BORDER)
    are those of the pass's input, the format (FORMAT_RGBA8) that of its framebuffer.

    Raises:
        ValueError: If the chain has been set on a surface.
    """

def add_parameter(chain: object, value: float, /) -> int:
    """Adds a parameter with its value after the others and returns its index, for bindings of
    MEANING_PARAMETER.

    Raises:
        ValueError: If the chain has been set on a surface.
    """

def add_lookup_texture(
    chain: object,
    width: int,
    height: int,
    pixels: bytes,
    /,
    *,
    filter: int = ...,
    wrap: int = ...,
    mipmap: bool = False,
) -> int:
    """Adds a lookup texture after the others and returns its index, for bindings of
    TEXTURE_LOOKUP: width x height pixels of RGBA8 (bytes R, G, B, A, straight alpha, rows from the
    top), read in place and copied by fsapp, sampled with the filter (FILTER_LINEAR by default) and
    the wrap mode (WRAP_BORDER), mipmapped or not.

    Raises:
        ValueError: If the pixels are not width * height * 4 bytes, or the chain has been set on a
            surface.
    """

def bind(
    chain: object, pass_index: int, name: str, kind: int, meaning: int, texture: int, index: int, /
) -> None:
    """Binds the name in the pass's GLSL to a meaning (MEANING_), as a KIND_; for the meanings about
    a texture, which (TEXTURE_) and its index where it needs one (the parameter's index for
    MEANING_PARAMETER).

    Raises:
        ValueError: If there is no such pass, or the chain has been set on a surface.
    """

def set_streamed_chain(surface: object, chain: object | None, /) -> None:
    """Sets the chain on the surface's streamed content (taking it: the capsule can no longer be
    used), or with None removes the surface's chain. The drawing side compiles it when it next
    begins a frame; a failure is logged and sent as the app event FSAPP_STREAMED_CHAIN_FAILED.

    Raises:
        ValueError: If the surface has no streamed content, or the chain has been set already.
    """

SCALE_SOURCE: Final[int]
SCALE_VIEWPORT: Final[int]
SCALE_ORIGINAL: Final[int]
SCALE_ABSOLUTE: Final[int]
FILTER_LINEAR: Final[int]
FILTER_NEAREST: Final[int]
WRAP_BORDER: Final[int]
WRAP_EDGE: Final[int]
WRAP_REPEAT: Final[int]
WRAP_MIRRORED_REPEAT: Final[int]
FORMAT_RGBA8: Final[int]
FORMAT_FLOAT: Final[int]
FORMAT_SRGB: Final[int]
KIND_SAMPLER: Final[int]
KIND_VEC2: Final[int]
KIND_ATTRIBUTE: Final[int]
KIND_MAT4: Final[int]
KIND_FLOAT: Final[int]
KIND_INT: Final[int]
MEANING_TEXTURE: Final[int]
MEANING_TEXTURE_SIZE: Final[int]
MEANING_INPUT_SIZE: Final[int]
MEANING_TEX_COORD: Final[int]
MEANING_OUTPUT_SIZE: Final[int]
MEANING_MVP: Final[int]
MEANING_VERTEX_COORD: Final[int]
MEANING_COLOUR: Final[int]
MEANING_FRAME_COUNT: Final[int]
MEANING_FRAME_DIRECTION: Final[int]
MEANING_PARAMETER: Final[int]
TEXTURE_SOURCE: Final[int]
TEXTURE_ORIGINAL: Final[int]
TEXTURE_PASS: Final[int]
TEXTURE_EARLIER_FRAME: Final[int]
TEXTURE_LOOKUP: Final[int]
