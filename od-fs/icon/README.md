# FS-UAE icon generator

One square master, every platform icon generated from it.

```
fs-uae-square.svg   1024×1024, plum background + rainbow F at 60 % height (edit this)
fs-uae-mark.svg     the F alone, same size and position (Icon Composer foreground)
icon.json           Icon Composer settings for FS-UAE.icon (glass, shadow, appearances)
make_icons.py       generator (Python 3, standard library only for the SVGs)
Makefile            `make icons` / `make icons-macos-classic` / `make clean-icons`
```

## Run

```
make icons                # writes .build/icons/ in the project directory (OUT=<dir> for another)
make icons-macos-classic  # also the macOS icons the build no longer uses (--macos-classic)
```

Both need `rsvg-convert` and Pillow, and update the icons kept in the repository (`make_icons.py --update-repository`): they copy `Scalable.svg`, `24.svg` and `fs-uae.ico` there (see Output) and write `icons.sha256`, the hashes of the masters, `make_icons.py` and those icons. Commit the three files after changing a master or `make_icons.py`: a test (`od-fs/tests/build/test_icons.py`) fails while the stamp does not match them.

The macOS build uses only the Icon Composer document: it runs `make_icons.py --icon-only` and compiles `FS-UAE.icon` with Xcode 26's `actool` into `Assets.car` and `FS-UAE.icns` in the build directory (`od-fs/build/macos/app-icon.sh`, run by `Makefile.am`), which the thin app and the dists copy. The Windows executable has `fs-uae.ico` from the repository (`od-fs/windows/fs-uae.ico`), and FS-UAE's own windows `Scalable.svg` and `24.svg`. The rest of the output is for looking at.

The other macOS outputs (`fs-uae.icns`, `fs-uae.iconset/`, `macos-26-layers/`, and the `macos` target with `MACOS_GRID` that draws them) are only written with `--macos-classic` (`make icons-macos-classic`), and may go away: `actool` writes `FS-UAE.icns` from `FS-UAE.icon` too, so the build no longer needs them. What is left to confirm is that the icon looks right on macOS 10.13–15, which take it from `Assets.car` too (the flattened copies `actool` puts there, 16 to 1024 px). They stay for now as the fallback: if it does not, or older macOS should get the template-style icon instead of the flattened macOS 26 one, the build can take `FS-UAE.icns` from here (which needs `rsvg-convert` on the Mac).

Optional tools, used when available:

| Tool | Used for | Install |
|---|---|---|
| `rsvg-convert` | SVG → PNG | `apt install librsvg2-bin` / `brew install librsvg` |
| Pillow | `.ico` | `pip install pillow` |
| `iconutil` | `.icns` (macOS) | Xcode command line tools |
| `icnsutil` (libicns) | `.icns` (any OS) | `apt install icnsutils` |
| icnsutil (Python) | `.icns` (any OS) | `pip install icnsutil` |

Without `rsvg-convert` only the SVGs are written.

## Output

| Path | For |
|---|---|
| `od-fs/Resources/Icons/FS-UAE/Scalable.svg` | The icon in FS-UAE's own windows (the About window), which FS-UAE renders at the display scale: `make icons` copies `hicolor/scalable/apps/fs-uae.svg` there. It is kept in the repository, so that development builds and dists have it; commit it after changing the master. |
| `od-fs/Resources/Icons/FS-UAE/24.svg` | The 24 px small art (below) for the main window's title bar, which FS-UAE renders at 24 px times the display scale: `make icons` copies `svg/fs-uae-small-24-flat.svg` there, the art drawn as a filled shape instead of clipped, since FS-UAE's SVG renderer (plutosvg) does not support clip paths. Kept in the repository as `Scalable.svg` is. |
| `FS-UAE.icon/` | macOS: the Icon Composer document, `icon.json` with the master's background colour as its solid fill, and the mark as `Assets/foreground.svg`. The macOS build compiles it with `actool`. |
| `macos-26-layers/` | With `--macos-classic`. macOS 26+: `background.svg` + `foreground.svg` (+ `square.svg`) for Icon Composer. macOS rounds and lights it. |
| `fs-uae.icns`, `fs-uae.iconset/` | With `--macos-classic`. macOS 11–15 style: Apple's template, continuous corners, body 824/1024 with a soft shadow. Not used by the build, whose `.icns` `actool` makes from `FS-UAE.icon`. |
| `hicolor/…/apps/fs-uae.{png,svg}` | GNOME / KDE / freedesktop, no shadow (the desktop adds one) |
| `fs-uae.ico` | Windows: 16, 20, 24, 32, 40, 48, 64, 128 and 256 px. `make icons` copies it to `od-fs/windows/fs-uae.ico`, kept in the repository, which the Windows build puts in the executable (`od-fs/windows/fs-uae.rc.in`). |
| `svg/`, `png/<target>/` | every variant as SVG and PNG |
| `favicon/` | The website's favicons (fs-uae.net copies them to its root): `favicon.ico` with 16, 32 and 48 px images and `icon.svg`, full-bleed at every size (a browser tab adds its own space around the icon), and `apple-touch-icon.png`, the master square at 180 px, as iOS rounds the corners itself. |
| `logo/fs-uae-square.svg`, `logo/fs-uae-square-{64,128,256,512}.png` | The square logo: the master as it is, full-bleed (no padding, square corners) |

On Linux and Windows, 16, 24 and 32 px (and 20 px on Windows) use the small full-bleed art: padding 0 / 1 / 2 px (1 px at 20 px). From 32 px up, Windows has a margin of 1/16 of the size (2 / 3 / 3 / 4 / 8 / 16 px at 32 / 40 / 48 / 64 / 128 / 256 px; 40 px in the target's grid, so that the edges are on whole pixels). macOS keeps a margin at every size, with the body and shadow snapped to whole pixels as in Apple's template (a 14 px body at 16 px).

## Tuning

Every icon has Apple's continuous corners, with the radius of the macOS 26 app icon (`RADIUS`, 0.226 of the body, measured from the `.icns` that `actool` makes from `FS-UAE.icon`: its corner fits a continuous one of that radius within 0.1 px at 256 px). Only the `--macos-classic` icon keeps the radius of Apple's macOS 11–15 template, 0.2233 (`MACOS_11_RADIUS`). The sizes and paddings are in the `TARGETS` table at the top of `make_icons.py` (body size, corner radius and shape, sizes), and macOS's body and shadow at each size in `MACOS_GRID`.

The macOS values are measured from Apple's macOS Sequoia production template (`Template - Icon - App.sketch` from Apple Design Resources): the body size at each size, the corner (UIKit's continuous corner with a radius of 0.2233 of the body, within about 1 px at 1024 px) and the shadow (30 % black, 10 px down with a 10 px Gaussian blur at 1024 px). The Linux icon's size is measured from GNOME's `template.svg` in the HIG-app-icons repository: a square icon is 104 px on the 128 px canvas. GNOME's corners are 8 px (circular arcs) there; ours are rounder, the same as on the other platforms.

The Windows sizes are those of the Windows 11 scale factors' table in Microsoft's app icon construction guidelines up to 64 px (the title bar and context menu at 100–400 %, the taskbar at 100–200 %), and 128 and 256 px, from which Windows scales down for the rest. The guidelines give no margin for a plated icon such as this one (an icon on a coloured shape), so it has the old FS-UAE icon's: full-bleed at 16 px and 1/16 of the size from 32 px up. Windows adds no plate or shadow, unlike GNOME, so the margin is smaller than the Linux icon's.

To change the macOS 26 icon's look, open `.build/icons/FS-UAE.icon` in Icon Composer, adjust it, save, and copy its `icon.json` over the one here. The generator replaces a solid fill's colour with the master's background colour (keeping the colour space), so change the colour in the master; other fills (gradients) are kept as they are. The template may refer to no image but `foreground.svg`.
