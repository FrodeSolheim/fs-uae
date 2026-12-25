# Shaders

A shader changes how the Amiga's picture looks: the scanlines, the phosphor mask and the curved glass of a CRT monitor, a softer or sharper picture, or the blur of a slow screen. FS-UAE runs RetroArch's GLSL shader presets (`.glslp` files), such as the ones in libretro's shader collection. A shader changes only the look: the picture keeps its place, size and aspect in the window.

Shaders are new in FS-UAE 5. Choose one for everything you run on the Shaders page in Settings, or for one configuration with a key in its file.

## Choosing a shader in Settings

Open Settings (F12, then **Settings** in the dock) and go to the **Shaders** page. **Shader preset** lists the presets in your `Shaders` folder (`Resources/Shaders` in your data folder) and its subfolders, and those that come with FS-UAE, by their paths in the folder, such as `crt/crt-geom.glslp`; **None** is no shader. **Choose…** picks a preset anywhere else. The page lists the presets again each time you open it, so presets you copy in while FS-UAE runs show up.

The preset is used for every configuration that does not choose its own with the `fs.shader` key (below), and for the other computers and consoles FS-UAE runs in its emulator plugins (a C64 file in VICE, a ZX Spectrum file in Fuse and so on). A change applies at once, also to what is running, so you can try presets while you watch the picture.

## Choosing a shader in a configuration

Add the `fs.shader` key to a `.uae` configuration file, with the path of a `.glslp` preset:

```ini
fs.shader = crt/crt-geom.glslp
```

Keys that start with `fs.` are FS-UAE's own: other emulators that read `.uae` files, such as WinUAE, ignore them and keep them when they save the file.

The configuration starts with the shader on the picture, whatever is chosen in Settings. Without the key, it gets the shader chosen in Settings, and with **None** there, the picture is shown as it always was, at no extra cost. The key is read when the configuration starts: to change it, change the file and start the configuration again.

The preset chosen in Settings is looked for in the `Shaders` folders only (3 and 4 below), and by its path if it is absolute.

FS-UAE looks for the preset in these places, in order:

1. An absolute path is used as it is.
2. A relative path is looked for relative to the configuration file, in the same way as the other paths in it (see [Configuration files](Configuration%20files.md)), so a configuration and its preset can be kept together.
3. Then in your `Shaders` folder: `Resources/Shaders` in your data folder (see [Folders used by FS-UAE](Folders.md)). FS-UAE never creates this folder: make it yourself, or open it from the Shaders page (or the Folders page) in Settings, which creates it.
4. Then in the `Shaders` folder that comes with FS-UAE, in its resources.

FS-UAE 3's shaders (`.shader` files) do not work in FS-UAE 5. FS-UAE 5 does not look in FS-UAE 3's `Shaders` folder (`Shaders` or `Data/Shaders` in its base folder), and ignores `.shader` files in its own.

## Getting libretro's shader collection

FS-UAE does not come with any shaders. libretro's collection of GLSL shaders has hundreds of presets, free to use:

1. Download the collection from <https://github.com/libretro/glsl-shaders> (the green **Code** button, then **Download ZIP**), or clone it with Git.
2. Unpack it and copy its contents into your `Shaders` folder as they are, so that the `crt` folder ends up as `Resources/Shaders/crt`.
3. Name a preset by its path in the collection, such as `fs.shader = crt/crt-geom.glslp` or `fs.shader = crt/zfast-crt.glslp`.

The presets refer to their shader files and textures by relative paths, so keep the collection's folders as they are. RetroArch's newer slang presets (`.slangp`) do not work: use the GLSL collection.

Some presets to start with:

- `crt/crt-geom.glslp`: a curved CRT with scanlines and a phosphor mask.
- `crt/crt-lottes.glslp`, `crt/crt-pi.glslp` and `crt/zfast-crt.glslp`: flat CRT looks; `crt-pi` and `zfast-crt` are light enough for slow computers.
- `crt/crt-guest-dr-venom.glslp`: a detailed CRT look with many passes, for a fast graphics card.
- `motionblur/motionblur-simple.glslp`: the blur of a slow screen.

## How the Amiga's picture reaches the shader

CRT and scanline shaders draw one scanline per line of their input. FS-UAE gives them the Amiga's picture with one line per Amiga line, so that a normal (non-interlaced) screen of 256 lines gets 256 scanlines, as on a real monitor. Interlaced screens (such as a Workbench in high resolution) reach the shader as full frames of both fields, so that presets that detect interlacing see it. RTG screens (a graphics card such as uaegfx) are shaded too, at their own resolution. The width is always in high resolution pixels, so a low resolution pixel is two pixels wide for the shader.

The picture the shader gets is what FS-UAE shows of the Amiga's screen (the crop), not the whole screen with its overscan border. Screenshots are taken without the shader.

## Stripes and uneven scanlines

Some CRT and scanline shaders can show horizontal stripes, uneven scanlines or a wavy pattern that changes as you resize the window. Whether they do depends on the shader, on how it draws its scanlines and phosphor mask, and on the graphics driver: the same preset can look right on one computer and not on another. Things to try:

- Another window size, or fullscreen. Some shaders look best when each Amiga line gets the same whole number of screen pixels; integer scaling (Alt+S, or Cmd+S on macOS, until it says so) gives that, with a little more black border around the picture.
- Another preset, or the preset's own parameters, such as a weaker or different phosphor mask.

On macOS, scanlines and phosphor masks can also look uneven when the screen is set to a scaled resolution, because macOS resizes the whole desktop after FS-UAE has drawn it, and integer scaling cannot help with that. Some MacBooks are set this way out of the box. See [High-DPI support](High-DPI%20support.md#macOS) for how to tell and which resolution to choose.

## What works and what does not

FS-UAE supports what most of the collection's presets use:

- Any number of passes, with each pass's scale (`source`, `viewport` and `absolute`), filter, wrap mode, float and sRGB framebuffers, mipmaps and aliases.
- The original picture, the outputs of earlier passes (`Pass`, `PassPrev`), and up to seven earlier frames (`Prev` to `Prev6`).
- Lookup textures (`textures`), with their filter, wrap mode and mipmaps: PNG and JPEG images.
- Parameters (`#pragma parameter`) with the values the preset sets, the frame count (also with `frame_count_mod`) and `#reference` to other presets.
- GLSL presets written for any version: on macOS, where FS-UAE uses an OpenGL core profile, presets for GLSL 1.10 to 1.40 are adapted to GLSL 1.50 so that they work there too.

Not supported yet:

- Feedback passes (`feedback_pass`, `PassFeedback`), and the uniforms RetroArch added later to its GLSL shaders. A preset that relies on them may look wrong.
- Shaders that only some graphics drivers accept. Some presets use GLSL that is not in the version they ask for, such as arrays filled with `{ ... }` in the blur passes of `crt/phosphorlut.glslp`; lenient drivers compile them, strict ones do not. On Linux with Mesa they compile in FS-UAE's default OpenGL context, but not with `FSAPP_GL_PROFILE=core`, and on macOS, where FS-UAE uses a core context, they may not compile either. FS-UAE then shows the picture without the shader (see below).
- Path wildcards such as `$CORE$` in presets.
- Changing the shader or its parameters while the Amiga runs, and choosing a shader in FS-UAE's windows.
- The bezel area: a preset that draws a bezel or a frame around the picture draws it inside the picture's area, not around it.
- FS-UAE 3's shaders, and RetroArch's slang presets.

A shader runs on the graphics card for every new Amiga frame. A heavy preset on a slow graphics card can make the emulation stutter; try a lighter one.

## When a shader cannot be used

If the preset cannot be found, cannot be read, or one of its shaders does not compile on your graphics card, the Amiga is shown without the shader, and FS-UAE shows a warning: "The shader crt-geom.glslp could not be used", with the reason and the preset's path, for example:

- "The preset file was not found next to the configuration or in the Shaders folder."
- "Could not read the shader file crt-geom.glsl."
- "Pass 0's fragment shader does not compile."

The warning shows in the top right corner of the Amiga's picture, and in the Alerts panel (F12, then **Alerts** in the dock) while the configuration runs. The log has the details, such as the shader compiler's messages (see [Folders used by FS-UAE](Folders.md#logs) for where the log is):

```text
fsuae.shader: Shader preset: /home/user/FS-UAE/Resources/Shaders/crt/crt-geom.glslp
Pass chain compiled: 1 pass
[VIDEO] Rows per line: 2 (RTG 0, vresolution 1, interlace 0, doublescan 0)
```

or, when a shader does not compile:

```text
Pass chain: pass 1's fragment shader does not compile:
0:131(29): error: C-style initialization requires the GL_ARB_shading_language_420pack extension
Pass chain failed: pass 1's fragment shader does not compile; the picture is drawn without it
```

A pass that asks for a float or sRGB framebuffer that the graphics card does not have still runs, with 8-bit colour, and the log says so.
