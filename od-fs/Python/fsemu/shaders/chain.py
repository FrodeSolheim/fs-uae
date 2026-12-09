"""Feeding a chain description to fsapp's builder (_fsapp_chain, fs/app/chain.h), and setting
the chain on a surface's streamed content, such as the emulation surface's. The functions take the
builder as an argument (_fsapp_chain by default, or a stand-in with its functions and constants)."""

from typing import Any

from fsemu.shaders.description import (
    Binding,
    ChainDescription,
    Filter,
    Format,
    LookupTexture,
    Meaning,
    Pass,
    Scale,
    ScaleType,
    Wrap,
)

# The description's texture meanings, by the texture and fsapp's meaning about it (the names of
# _fsapp_chain's TEXTURE_ and MEANING_ constants).
_TEXTURE_MEANINGS = {
    Meaning.SOURCE_TEXTURE: ("SOURCE", "TEXTURE"),
    Meaning.SOURCE_TEXTURE_SIZE: ("SOURCE", "TEXTURE_SIZE"),
    Meaning.SOURCE_INPUT_SIZE: ("SOURCE", "INPUT_SIZE"),
    Meaning.SOURCE_TEX_COORD: ("SOURCE", "TEX_COORD"),
    Meaning.ORIGINAL_TEXTURE: ("ORIGINAL", "TEXTURE"),
    Meaning.ORIGINAL_TEXTURE_SIZE: ("ORIGINAL", "TEXTURE_SIZE"),
    Meaning.ORIGINAL_INPUT_SIZE: ("ORIGINAL", "INPUT_SIZE"),
    Meaning.ORIGINAL_TEX_COORD: ("ORIGINAL", "TEX_COORD"),
    Meaning.PASS_TEXTURE: ("PASS", "TEXTURE"),
    Meaning.PASS_TEXTURE_SIZE: ("PASS", "TEXTURE_SIZE"),
    Meaning.PASS_INPUT_SIZE: ("PASS", "INPUT_SIZE"),
    Meaning.PASS_TEX_COORD: ("PASS", "TEX_COORD"),
    Meaning.EARLIER_FRAME_TEXTURE: ("EARLIER_FRAME", "TEXTURE"),
    Meaning.EARLIER_FRAME_TEXTURE_SIZE: ("EARLIER_FRAME", "TEXTURE_SIZE"),
    Meaning.EARLIER_FRAME_INPUT_SIZE: ("EARLIER_FRAME", "INPUT_SIZE"),
    Meaning.EARLIER_FRAME_TEX_COORD: ("EARLIER_FRAME", "TEX_COORD"),
    Meaning.LOOKUP_TEXTURE: ("LOOKUP", "TEXTURE"),
    Meaning.LOOKUP_TEX_COORD: ("LOOKUP", "TEX_COORD"),
}

# The other meanings, by the name of fsapp's meaning.
_MEANINGS = {
    Meaning.OUTPUT_SIZE: "OUTPUT_SIZE",
    Meaning.MVP_MATRIX: "MVP",
    Meaning.VERTEX_COORD: "VERTEX_COORD",
    Meaning.COLOUR: "COLOUR",
    Meaning.FRAME_COUNT: "FRAME_COUNT",
    Meaning.FRAME_DIRECTION: "FRAME_DIRECTION",
    Meaning.PARAMETER: "PARAMETER",
}

_SCALE_TYPES = {
    ScaleType.SOURCE: "SOURCE",
    ScaleType.VIEWPORT: "VIEWPORT",
    ScaleType.ORIGINAL: "ORIGINAL",
    ScaleType.ABSOLUTE: "ABSOLUTE",
}

_FILTERS = {Filter.LINEAR: "LINEAR", Filter.NEAREST: "NEAREST"}

_WRAPS = {
    Wrap.CLAMP_TO_BORDER: "BORDER",
    Wrap.CLAMP_TO_EDGE: "EDGE",
    Wrap.REPEAT: "REPEAT",
    Wrap.MIRRORED_REPEAT: "MIRRORED_REPEAT",
}

_FORMATS = {Format.RGBA8: "RGBA8", Format.FLOAT: "FLOAT", Format.SRGB: "SRGB"}


def _default_builder() -> Any:
    # Imported here, so that the module can be used (and tested) without FS-UAE's C extensions.
    import _fsapp_chain

    return _fsapp_chain


def build_chain(description: ChainDescription, builder: Any = None) -> Any:
    """A chain description of fsapp's (a capsule of _fsapp_chain's, unless another builder is
    given) with the description's parameter values, lookup textures, passes and bindings. It is
    the caller's until it is set on a surface (set_chain)."""
    if builder is None:
        builder = _default_builder()
    chain = builder.create()
    # In order: a parameter or lookup texture binding's index is the parameter's or the texture's
    # in the description.
    for parameter in description.parameters:
        builder.add_parameter(chain, parameter.value)
    for texture in description.lookup_textures:
        _add_lookup_texture(builder, chain, texture)
    for pass_ in description.passes:
        index = _add_pass(builder, chain, pass_)
        for binding in pass_.bindings:
            _bind(builder, chain, index, binding)
    return chain


def set_chain(surface: object, description: ChainDescription | None, builder: Any = None) -> None:
    """Sets a chain built from the description on the surface's streamed content (a capsule of
    _fsapp_surface's, such as fsemu_c.emulation_surface()), or with None removes its chain. Any
    thread; fsapp compiles it when it next draws, and a failure comes back as the app event
    FSAPP_STREAMED_CHAIN_FAILED."""
    if builder is None:
        builder = _default_builder()
    chain = build_chain(description, builder) if description is not None else None
    builder.set_streamed_chain(surface, chain)


def set_emulation_surface_chain(description: ChainDescription | None) -> None:
    """Sets a chain built from the description on the emulation surface, or with None removes its
    chain (set_chain)."""
    # Imported here, so that the module can be used (and tested) without FS-UAE's C extensions.
    import fsemu_c

    set_chain(fsemu_c.emulation_surface(), description)


def _scale(builder: Any, scale: Scale) -> tuple[Any, float, int]:
    return (getattr(builder, f"SCALE_{_SCALE_TYPES[scale.type]}"), scale.factor, scale.size)


def _add_pass(builder: Any, chain: Any, pass_: Pass) -> int:
    index: int = builder.add_pass(
        chain,
        pass_.vertex.source,
        pass_.vertex.version or 0,
        pass_.fragment.source,
        pass_.fragment.version or 0,
        scale_x=_scale(builder, pass_.scale_x),
        scale_y=_scale(builder, pass_.scale_y),
        filter=getattr(builder, f"FILTER_{_FILTERS[pass_.filter]}"),
        wrap=getattr(builder, f"WRAP_{_WRAPS[pass_.wrap]}"),
        format=getattr(builder, f"FORMAT_{_FORMATS[pass_.format]}"),
        mipmap=pass_.mipmap,
        frame_count_mod=pass_.frame_count_mod,
    )
    return index


def _add_lookup_texture(builder: Any, chain: Any, texture: LookupTexture) -> None:
    builder.add_lookup_texture(
        chain,
        texture.width,
        texture.height,
        texture.pixels,
        filter=getattr(builder, f"FILTER_{_FILTERS[texture.filter]}"),
        wrap=getattr(builder, f"WRAP_{_WRAPS[texture.wrap]}"),
        mipmap=texture.mipmap,
    )


def _bind(builder: Any, chain: Any, pass_index: int, binding: Binding) -> None:
    if binding.meaning in _TEXTURE_MEANINGS:
        texture, meaning = _TEXTURE_MEANINGS[binding.meaning]
    else:
        # Not about a texture: fsapp ignores the texture.
        texture, meaning = "SOURCE", _MEANINGS[binding.meaning]
    builder.bind(
        chain,
        pass_index,
        binding.name,
        getattr(builder, f"KIND_{binding.kind.name}"),
        getattr(builder, f"MEANING_{meaning}"),
        getattr(builder, f"TEXTURE_{texture}"),
        binding.index,
    )
