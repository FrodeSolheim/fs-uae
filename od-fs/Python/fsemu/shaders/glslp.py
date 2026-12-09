"""The loader of RetroArch's GLSL shader presets (.glslp): parses a preset, its passes' .glsl files
and their #pragma parameter lines into a chain description, as RetroArch's preset parser
(gfx/video_shader_parse.c) and GL 2 driver's GLSL backend (gfx/drivers_shader/shader_glsl.c) read
them.
"""

import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from os import PathLike
from pathlib import Path

from .description import (
    Binding,
    BindingKind,
    ChainDescription,
    Filter,
    Format,
    LookupTexture,
    Meaning,
    Parameter,
    Pass,
    Scale,
    ScaleType,
    Stage,
    Wrap,
)
from .images import RGBA8Image, decode_rgba8

logger = logging.getLogger(__name__)

# Decodes the image file at a path, raising an exception if it cannot.
ImageDecoder = Callable[[Path], RGBA8Image]


class ShaderPresetError(Exception):
    """A preset that cannot be loaded. The message is short, for an alert; the details are
    logged."""


@dataclass(frozen=True)
class _Value:
    text: str
    # The directory of the file the value is from, which relative paths in it are relative to.
    directory: Path


def _join(directory: Path, path: str) -> Path:
    """The path relative to the directory (an absolute path as it is), normalised."""
    return Path(os.path.normpath(directory / path))


class _Preset:
    """A preset's keys and values."""

    def __init__(self, values: dict[str, _Value]) -> None:
        self._values = values

    def keys(self) -> list[str]:
        return list(self._values)

    def text(self, key: str) -> str | None:
        value = self._values.get(key)
        return None if value is None else value.text

    def path(self, key: str) -> Path | None:
        value = self._values.get(key)
        if value is None or not value.text:
            return None
        return _join(value.directory, value.text)

    def boolean(self, key: str) -> bool | None:
        """The key's value as RetroArch reads a boolean (1, true, 0 or false); None when the key is
        not there or has another value."""
        text = self.text(key)
        if text in ("1", "true"):
            return True
        if text in ("0", "false"):
            return False
        if text is not None:
            logger.warning("Shader preset: %s = %s is not a boolean, ignored", key, text)
        return None

    def number(self, text: str | None) -> float | None:
        """A value as a number; None when there is none or it is not one."""
        if text is None:
            return None
        try:
            return float(text)
        except ValueError:
            logger.warning("Shader preset: %s is not a number, ignored", text)
            return None


def _parse_value(text: str) -> str:
    """A value: a string literal up to its closing quote, or else the text up to the first
    whitespace."""
    text = text.lstrip()
    if text.startswith('"'):
        end = text.find('"', 1)
        return text[1:] if end < 0 else text[1:end]
    return text.split(None, 1)[0] if text.strip() else ""


def _strip_comment(line: str) -> str:
    """The line without a comment after its content (a # that is not inside a string literal)."""
    comment = line.find("#")
    if comment < 0:
        return line
    quote = line.find('"')
    if 0 <= quote < comment:
        end = line.find('"', quote + 1)
        if end < 0 or end > comment:
            return line
    return line[:comment]


# How deep #reference lines are followed, as in RetroArch (SHADER_MAX_REFERENCE_DEPTH).
_MAX_REFERENCE_DEPTH = 16
_REFERENCE = re.compile(r"#reference\s(.*)")


def _read_values(path: Path, depth: int = 0) -> dict[str, _Value]:
    """The preset's values: those of the presets its #reference lines name (relative to it, in
    order), overridden by its own."""
    if depth > _MAX_REFERENCE_DEPTH:
        logger.error("Shader preset %s: references deeper than %d", path, _MAX_REFERENCE_DEPTH)
        raise ShaderPresetError("The preset's references go too deep (a loop?)")
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        logger.error("Could not read the shader preset %s: %s", path, e)
        raise ShaderPresetError(f"Could not read {path.name}") from None
    values: dict[str, _Value] = {}
    own: dict[str, _Value] = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#"):
            match = _REFERENCE.match(line)
            if match and (reference := _parse_value(match.group(1))):
                values.update(_read_values(_join(path.parent, reference), depth + 1))
            continue
        key, equals, rest = _strip_comment(line).partition("=")
        key = key.strip()
        if not equals or not key or any(c.isspace() for c in key):
            continue
        # The first of a key's values counts, as in RetroArch.
        own.setdefault(key, _Value(_parse_value(rest), path.parent))
    values.update(own)
    return values


def _read_shader(path: Path, index: int) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        logger.error("Could not read the shader file of pass %d, %s: %s", index, path, e)
        raise ShaderPresetError(f"Could not read the shader file {path.name}") from None


_VERSION = re.compile(r"\s*#\s*version\s+(\d+)")
_PRAGMA_PARAMETER = re.compile(r"\s*#\s*pragma\s+parameter\b")
_PARAMETER = re.compile(r'\s*#\s*pragma\s+parameter\s+(\S+)\s+"([^"]*)"(.*)')


@dataclass
class _Shader:
    """A .glsl file's source without its #version and #pragma parameter lines (each left as an
    empty line, so that the others keep their numbers), its version and its parameters."""

    source: str
    version: int | None
    parameters: list[Parameter] = field(default_factory=list)


def _parse_parameter(line: str) -> Parameter | None:
    """The parameter a #pragma parameter line declares (ID "Description" initial minimum maximum
    [step], as RetroArch's video_shader_resolve_parameters reads it), or None if it cannot be
    parsed."""
    match = _PARAMETER.match(line)
    if match is None:
        return None
    name, description, numbers = match.groups()
    values = []
    for word in numbers.split()[:4]:
        try:
            values.append(float(word))
        except ValueError:
            break
    if len(values) < 3:
        return None
    default, minimum, maximum = values[:3]
    step = values[3] if len(values) > 3 else 0.1 * (maximum - minimum)
    return Parameter(name, description, default, minimum, maximum, step, default)


def _parse_shader(text: str, path: Path) -> _Shader:
    shader = _Shader("", None)
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if shader.version is None and (match := _VERSION.match(line)):
            shader.version = int(match.group(1))
            lines[i] = "\n"
        elif _PRAGMA_PARAMETER.match(line):
            parameter = _parse_parameter(line)
            if parameter is None:
                logger.warning("%s: cannot parse %s, ignored", path, line.strip())
            else:
                shader.parameters.append(parameter)
            lines[i] = "\n"
    shader.source = "".join(lines)
    return shader


# The stretch pass the loader adds after a last pass with a scale of its own: it draws its source at
# the chain's output's size.
_STRETCH_SHADER = _Shader(
    """\
#if defined(VERTEX)
attribute vec4 VertexCoord;
attribute vec4 TexCoord;
uniform mat4 MVPMatrix;
varying vec2 tex_coord;
void main()
{
    gl_Position = MVPMatrix * VertexCoord;
    tex_coord = TexCoord.xy;
}
#elif defined(FRAGMENT)
uniform sampler2D Texture;
varying vec2 tex_coord;
void main()
{
    gl_FragColor = texture2D(Texture, tex_coord);
}
#endif
""",
    None,
)

_SCALE_TYPES = {
    "source": ScaleType.SOURCE,
    "viewport": ScaleType.VIEWPORT,
    "absolute": ScaleType.ABSOLUTE,
    "original": ScaleType.ORIGINAL,
}

# The keys of a pass, without its index.
_PASS_KEYS = (
    "shader",
    "filter_linear",
    "wrap_mode",
    "scale_type",
    "scale_type_x",
    "scale_type_y",
    "scale",
    "scale_x",
    "scale_y",
    "float_framebuffer",
    "srgb_framebuffer",
    "mipmap_input",
    "alias",
    "frame_count_mod",
)
# The keys of a lookup texture, after its name.
_TEXTURE_KEYS = ("", "_linear", "_mipmap", "_wrap_mode")

_WRAP_MODES = {
    "clamp_to_border": Wrap.CLAMP_TO_BORDER,
    "clamp_to_edge": Wrap.CLAMP_TO_EDGE,
    "repeat": Wrap.REPEAT,
    "mirrored_repeat": Wrap.MIRRORED_REPEAT,
}

# The names RetroArch looks each name up with: none, and the old "ruby" prefix.
_PREFIXES = ("", "ruby")

# A texture's names (after its base name) and their kinds, in the order of each texture meaning's
# four meanings in Meaning.
_TEXTURE_NAMES = (
    ("Texture", BindingKind.SAMPLER),
    ("TextureSize", BindingKind.VEC2),
    ("InputSize", BindingKind.VEC2),
    ("TexCoord", BindingKind.ATTRIBUTE),
)
_SOURCE = (
    Meaning.SOURCE_TEXTURE,
    Meaning.SOURCE_TEXTURE_SIZE,
    Meaning.SOURCE_INPUT_SIZE,
    Meaning.SOURCE_TEX_COORD,
)
_ORIGINAL = (
    Meaning.ORIGINAL_TEXTURE,
    Meaning.ORIGINAL_TEXTURE_SIZE,
    Meaning.ORIGINAL_INPUT_SIZE,
    Meaning.ORIGINAL_TEX_COORD,
)
_PASS = (
    Meaning.PASS_TEXTURE,
    Meaning.PASS_TEXTURE_SIZE,
    Meaning.PASS_INPUT_SIZE,
    Meaning.PASS_TEX_COORD,
)
_EARLIER_FRAME = (
    Meaning.EARLIER_FRAME_TEXTURE,
    Meaning.EARLIER_FRAME_TEXTURE_SIZE,
    Meaning.EARLIER_FRAME_INPUT_SIZE,
    Meaning.EARLIER_FRAME_TEX_COORD,
)
_OTHER_NAMES = (
    ("OutputSize", BindingKind.VEC2, Meaning.OUTPUT_SIZE),
    ("MVPMatrix", BindingKind.MAT4, Meaning.MVP_MATRIX),
    ("VertexCoord", BindingKind.ATTRIBUTE, Meaning.VERTEX_COORD),
    ("Color", BindingKind.ATTRIBUTE, Meaning.COLOUR),
    ("LUTTexCoord", BindingKind.ATTRIBUTE, Meaning.LOOKUP_TEX_COORD),
    ("FrameCount", BindingKind.INT, Meaning.FRAME_COUNT),
    ("FrameDirection", BindingKind.INT, Meaning.FRAME_DIRECTION),
)
# Prev to Prev6: Prev is the frame before the current one.
_EARLIER_FRAMES = 7


def _texture_bindings(base: str, meanings: tuple[Meaning, ...], index: int = 0) -> list[Binding]:
    return [
        Binding(prefix + base + suffix, kind, meaning, index)
        for prefix in _PREFIXES
        for (suffix, kind), meaning in zip(_TEXTURE_NAMES, meanings, strict=True)
    ]


def _bindings(
    number: int, aliases: list[str], textures: list[LookupTexture], parameters: list[Parameter]
) -> list[Binding]:
    """The bindings of RetroArch's names for the pass with the number (1 for the first), as
    shader_glsl.c's gl_glsl_find_uniforms looks them up. aliases are the passes' aliases ("" for
    none)."""
    bindings = _texture_bindings("", _SOURCE)
    bindings += [
        Binding(prefix + name, kind, meaning)
        for prefix in _PREFIXES
        for name, kind, meaning in _OTHER_NAMES
    ]
    bindings += _texture_bindings("Orig", _ORIGINAL)
    if number > 1:
        bindings += _texture_bindings(f"PassPrev{number}", _PASS, 0)
    for earlier in range(1, number):
        bindings += _texture_bindings(f"Pass{earlier}", _PASS, earlier)
        bindings += _texture_bindings(f"PassPrev{number - earlier}", _PASS, earlier)
        if alias := aliases[earlier - 1]:
            bindings += _texture_bindings(alias, _PASS, earlier)
    bindings += _texture_bindings("Prev", _EARLIER_FRAME, 1)
    for frame in range(1, _EARLIER_FRAMES):
        bindings += _texture_bindings(f"Prev{frame}", _EARLIER_FRAME, frame + 1)
    # Lookup textures and parameters by their names alone, as gl_glsl_find_uniforms and
    # gl_glsl_find_params look them up.
    bindings += [
        Binding(texture.name, BindingKind.SAMPLER, Meaning.LOOKUP_TEXTURE, index)
        for index, texture in enumerate(textures)
    ]
    bindings += [
        Binding(parameter.name, BindingKind.FLOAT, Meaning.PARAMETER, index)
        for index, parameter in enumerate(parameters)
    ]
    return bindings


class _Loader:
    def __init__(self, path: Path, decode_image: ImageDecoder) -> None:
        self._path = path
        self._preset = _Preset(_read_values(path))
        self._decode_image = decode_image

    def _fail(self, message: str, details: str) -> ShaderPresetError:
        logger.error("Shader preset %s: %s", self._path, details)
        return ShaderPresetError(message)

    def _scale_type(self, text: str) -> ScaleType:
        scale_type = _SCALE_TYPES.get(text)
        if scale_type is None:
            raise self._fail(f"Invalid scale type {text}", f"invalid scale type {text!r}")
        return scale_type

    def _scale_axis(self, scale_type: ScaleType, index: int, axis: str) -> Scale:
        text = self._preset.text(f"scale{index}")
        if text is None:
            text = self._preset.text(f"scale_{axis}{index}")
        value = self._preset.number(text)
        if scale_type == ScaleType.ABSOLUTE:
            return Scale(scale_type, size=0 if value is None else round(value))
        return Scale(scale_type, 1.0 if value is None else value)

    def _scale(self, index: int) -> tuple[Scale, Scale] | None:
        """The pass's scale rule per axis, or None when it has none (no scale type)."""
        both = self._preset.text(f"scale_type{index}")
        type_x = both or self._preset.text(f"scale_type_x{index}")
        type_y = both or self._preset.text(f"scale_type_y{index}")
        if not type_x and not type_y:
            return None
        return (
            self._scale_axis(self._scale_type(type_x) if type_x else ScaleType.SOURCE, index, "x"),
            self._scale_axis(self._scale_type(type_y) if type_y else ScaleType.SOURCE, index, "y"),
        )

    def _filter(self, index: int) -> Filter:
        linear = self._preset.boolean(f"filter_linear{index}")
        # REVIEW: Without the key, RetroArch uses its video_smooth setting, off by default.
        return Filter.LINEAR if linear else Filter.NEAREST

    def _wrap(self, key: str) -> Wrap:
        text = self._preset.text(key)
        if not text:
            return Wrap.CLAMP_TO_BORDER
        wrap = _WRAP_MODES.get(text)
        if wrap is None:
            logger.warning("Shader preset: invalid wrap mode %s = %s, ignored", key, text)
            return Wrap.CLAMP_TO_BORDER
        return wrap

    def _format(self, index: int) -> Format:
        if self._preset.boolean(f"float_framebuffer{index}"):
            return Format.FLOAT
        if self._preset.boolean(f"srgb_framebuffer{index}"):
            return Format.SRGB
        return Format.RGBA8

    def _frame_count_mod(self, index: int) -> int:
        key = f"frame_count_mod{index}"
        text = self._preset.text(key)
        if not text:
            return 0
        try:
            return max(0, int(text, 0))
        except ValueError:
            logger.warning("Shader preset: %s = %s is not a number, ignored", key, text)
            return 0

    def _count(self) -> int:
        text = self._preset.text("shaders")
        if text is None:
            raise self._fail("The preset has no passes", "no shaders key")
        try:
            count = int(text)
        except ValueError:
            raise self._fail(f"Invalid number of passes: {text}", f"shaders = {text}") from None
        if count < 1:
            raise self._fail("The preset has no passes", f"shaders = {text}")
        return count

    def _log_ignored_keys(self, count: int) -> None:
        known = {"shaders", "textures", "parameters"}
        # The keys of every pass and of the stretch pass after them.
        for index in range(count + 1):
            known.update(f"{key}{index}" for key in _PASS_KEYS)
        known.update(
            texture.name + suffix for texture in self._textures for suffix in _TEXTURE_KEYS
        )
        known.update(parameter.name for parameter in self._parameters)
        ignored = sorted(set(self._preset.keys()) - known)
        if ignored:
            logger.info(
                "Shader preset %s: keys not supported, ignored: %s", self._path, ", ".join(ignored)
            )

    def load(self) -> ChainDescription:
        count = self._count()
        self._aliases = [self._preset.text(f"alias{index}") or "" for index in range(count)]
        shaders = []
        for index in range(count):
            path = self._preset.path(f"shader{index}")
            if path is None:
                raise self._fail(
                    f"The preset has no file for shader{index}", f"no shader{index} key"
                )
            shaders.append((_parse_shader(_read_shader(path, index), path), path))
        self._parameters = self._resolve_parameters([shader for shader, _ in shaders])
        self._textures = self._lookup_textures()
        self._log_ignored_keys(count)
        passes = []
        last_scale = None
        for index, (shader, path) in enumerate(shaders):
            scale = self._scale(index)
            if index == count - 1:
                last_scale = scale
            if scale is None:
                default = Scale(ScaleType.VIEWPORT if index == count - 1 else ScaleType.SOURCE)
                scale = (default, default)
            passes.append(self._pass(shader, scale, index, path))
        if last_scale is not None:
            viewport = Scale(ScaleType.VIEWPORT)
            passes.append(self._pass(_STRETCH_SHADER, (viewport, viewport), count))
        return ChainDescription(passes, self._textures, self._parameters)

    def _lookup_textures(self) -> list[LookupTexture]:
        textures = []
        for name in (self._preset.text("textures") or "").split(";"):
            if not name:
                continue
            path = self._preset.path(name)
            if path is None:
                raise self._fail(f"No file for the texture {name}", f"no path for texture {name}")
            try:
                image = self._decode_image(path)
            except Exception as e:
                raise self._fail(
                    f"Could not load the texture {path.name}", f"texture {name}, {path}: {e}"
                ) from None
            linear = self._preset.boolean(f"{name}_linear")
            textures.append(
                LookupTexture(
                    name,
                    path,
                    image.width,
                    image.height,
                    image.pixels,
                    Filter.NEAREST if linear is False else Filter.LINEAR,
                    self._wrap(f"{name}_wrap_mode"),
                    self._preset.boolean(f"{name}_mipmap") is True,
                )
            )
        return textures

    def _resolve_parameters(self, shaders: list[_Shader]) -> list[Parameter]:
        """The passes' parameters (the first declaration of each name), with the preset's values
        (any key with a parameter's name, as RetroArch reads them) clamped to their ranges."""
        parameters: dict[str, Parameter] = {}
        for shader in shaders:
            for parameter in shader.parameters:
                parameters.setdefault(parameter.name, parameter)
        for parameter in parameters.values():
            value = self._preset.number(self._preset.text(parameter.name))
            if value is None:
                value = parameter.default
            parameter.value = min(max(value, parameter.minimum), parameter.maximum)
        return list(parameters.values())

    def _stage(self, define: str, shader: _Shader) -> Stage:
        """A stage of the shader, with RetroArch's defines in front (gl_glsl_compile_program)."""
        defines = [define, "PARAMETER_UNIFORM"]
        defines += [f"{alias}_ALIAS" for alias in self._aliases if alias]
        header = "".join(f"#define {name}\n" for name in defines)
        return Stage(header + shader.source, shader.version)

    def _pass(
        self, shader: _Shader, scale: tuple[Scale, Scale], index: int, path: Path | None = None
    ) -> Pass:
        return Pass(
            vertex=self._stage("VERTEX", shader),
            fragment=self._stage("FRAGMENT", shader),
            scale_x=scale[0],
            scale_y=scale[1],
            filter=self._filter(index),
            wrap=self._wrap(f"wrap_mode{index}"),
            format=self._format(index),
            mipmap=self._preset.boolean(f"mipmap_input{index}") is True,
            frame_count_mod=self._frame_count_mod(index),
            bindings=_bindings(index + 1, self._aliases, self._textures, self._parameters),
            path=path,
            alias=self._aliases[index] if index < len(self._aliases) else "",
        )


def load_preset(
    path: str | PathLike[str], decode_image: ImageDecoder = decode_rgba8
) -> ChainDescription:
    """The chain description of the .glslp preset at the path, its lookup textures decoded with
    decode_image (with _fsapp_image unless another is given).

    Raises:
        ShaderPresetError: If the preset cannot be loaded.
    """
    return _Loader(Path(path), decode_image).load()
