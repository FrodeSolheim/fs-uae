# High-DPI support

High-DPI screens have more pixels in the same space than ordinary screens: Retina screens on Macs, and many laptop screens and 4K monitors on Windows and Linux. To keep text readable, the system enlarges everything by a display scale (125 %, 150 %, 200 % and so on; on a Mac you choose a "looks like" resolution instead).

FS-UAE supports high-DPI screens:

- **Sharp picture and text:** FS-UAE draws at the screen's full resolution, not at a lower one that the system then enlarges.
- **The user interface follows the display scale:** the title bar, the UI's windows, their text and buttons, and the notifications are enlarged by the system's scale, so they are as large as in other programs. Fractional scales such as 125 % and 150 % work too, with lines and borders kept thin and sharp. When the window is moved to a monitor with another scale, or the scale is changed, the user interface adjusts.
- **The mouse in the Amiga** is not affected: with the mouse grabbed, the Amiga gets the mouse's own motion ([Mouse input](Mouse%20input.md)).

At 100 % FS-UAE looks and behaves as on any ordinary screen.

## Pixel-perfect pictures

With **integer scaling** (Alt+S, or Cmd+S on macOS), each Amiga pixel becomes a whole number of screen pixels, so all Amiga pixels are the same size and their edges are sharp. On Windows and Linux this holds at any display scale, fractional scales included, because FS-UAE gets the screen's real pixels to draw on.

On macOS it depends on the resolution chosen for the screen; see [macOS](#macOS) below. The same goes for effects that rely on lining up with the screen's pixels, such as scanlines and CRT shaders (shaders are not supported in FS-UAE 5 yet).

## macOS

macOS does not scale programs by any factor, as Windows and Linux do: programs always draw at exactly 1x (one pixel per point, on ordinary screens) or 2x (two by two pixels per point, on Retina screens). In System Settings › Displays you choose how large things look, as a "looks like" resolution, and macOS draws the desktop at twice that size on a Retina screen:

- **When twice the "looks like" resolution is the screen's own resolution**, each pixel FS-UAE draws is one pixel on the screen. Integer scaling is exact, and so are scanlines.
- **With any other "looks like" resolution** (a "scaled" resolution: larger text, or more space), macOS draws the desktop at twice the chosen size and then resizes all of it to fit the screen. FS-UAE's picture is resized along with everything else after FS-UAE has drawn it, so integer scaling is no longer exact on the screen: some Amiga pixels end up a screen pixel wider or taller than others, and edges are a little soft. Scanlines and CRT shaders can look uneven or show moiré patterns. FS-UAE cannot avoid this, since the resizing is done by macOS.

For example:

| Screen | Exact (2x) | Scaled |
| --- | --- | --- |
| 14" MacBook Pro, 3024x1964 | looks like 1512x982 | looks like 1800x1169 |
| 13" MacBook Air (M1), 2560x1600 | looks like 1280x800 | looks like 1440x900 |
| 4K monitor, 3840x2160 | looks like 1920x1080 | looks like 2560x1440 |

Some Macs, many MacBook Air models among them, are set to a scaled resolution out of the box. For pixel-perfect pictures, choose the "looks like" resolution that is exactly half the screen's own resolution. The screen's own resolution is shown in System Information (Apple menu › About This Mac › More Info › System Report › Graphics/Displays), and the "looks like" resolution of each choice in System Settings › Displays. This makes everything on the desktop a little larger or smaller, not only FS-UAE.

An ordinary (non-Retina) monitor at its own resolution is drawn at 1x, and is exact too.

## Windows

FS-UAE follows the scale set for each monitor in Settings › System › Display ("Scale"). Moving the window to a monitor with another scale adjusts the user interface to that monitor's scale.

## Linux

- **Wayland** (GNOME, KDE Plasma and others): FS-UAE follows the scale of the monitor the window is on, fractional scales too.
- **X11:** there is one scale for the whole desktop, from the desktop's own scaling setting or the `Xft.dpi` setting (96 is 100 %, 144 is 150 %, 192 is 200 %). Moving the window to another monitor does not change it. The `SDL_VIDEO_X11_SCALING_FACTOR` environment variable (for example `1.5`) sets the scale for FS-UAE alone.
- **Without a desktop** (KMSDRM), the scale is 100 %.
