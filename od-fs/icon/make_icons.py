#!/usr/bin/env python3
"""Generate every FS-UAE app icon variant from the square master SVG.

    python3 make_icons.py [--master ...] [--mark ...] [--app-icon ...] [--out ...]
        [--macos-classic]
    python3 make_icons.py --update-repository [--out ...] [--macos-classic]
    python3 make_icons.py --icon-only --out <directory>

The paths default to the files in this directory, and the output to .build/icons in the
project directory. --icon-only writes only the Icon Composer document, FS-UAE.icon, which the
macOS build compiles with actool (od-fs/build/macos/app-icon.sh) into both the macOS 26 icon and
the .icns for older macOS. --macos-classic also writes the macOS icons the build no longer uses:
the .icns drawn as in Apple's macOS 11-15 template (the "macos" target), and the Icon Composer
layers (macos-26-layers). --update-repository also copies the icons kept in the repository there
(REPOSITORY_ICONS) and writes their stamp (STAMP); it needs rsvg-convert and Pillow. Only the
Python standard library is needed to write the SVGs. Optional tools, used when found:

    rsvg-convert   SVG -> PNG          (librsvg; apt install librsvg2-bin / brew install librsvg)
    Pillow         PNGs -> .ico        (pip install pillow)
    iconutil       .iconset -> .icns   (macOS, Xcode command line tools)
    icnsutil       .iconset -> .icns   (libicns; apt install icnsutils)
    icnsutil       PNGs -> .icns       (the Python package; pip install icnsutil)

All shapes and paddings live in the TARGETS table below. The macOS values are measured from
Apple's macOS Sequoia production template (Template - Icon - App.sketch, Apple Design Resources),
the Linux icon's size from GNOME's template.svg (HIG-app-icons), and the Windows icon's sizes
from Microsoft's app icon construction guidelines.
"""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

ICON_DIR = Path(__file__).resolve().parent
PROJECT_DIR = ICON_DIR.parent.parent
# The Icon Composer document; actool names the app icon (--app-icon) after it.
ICON_NAME = "FS-UAE.icon"

# The icons kept in the repository (relative to this directory), by their path in the output, which
# --update-repository copies there: the icon in FS-UAE's own windows (the About window's), its 24 px
# art (the main window's title bar) and the Windows executable's.
REPOSITORY_ICONS = {
    "hicolor/scalable/apps/fs-uae.svg": "../Resources/Icons/FS-UAE/Scalable.svg",
    "svg/fs-uae-small-24-flat.svg": "../Resources/Icons/FS-UAE/24.svg",
    "fs-uae.ico": "../windows/fs-uae.ico",
}
# The hashes of the masters, this script and the icons kept in the repository, written by
# --update-repository, so that a test can tell when the icons were not made from the masters
# (od-fs/tests/build/test_icons.py).
STAMP = ICON_DIR / "icons.sha256"
STAMP_INPUTS = ("fs-uae-square.svg", "fs-uae-mark.svg", "make_icons.py")


@dataclass(frozen=True)
class Shadow:
    """A black drop shadow, in pixels of the canvas."""

    dy: float
    sigma: float  # standard deviation of the Gaussian blur
    opacity: float


@dataclass(frozen=True)
class Grid:
    """A platform template's pixel-exact icon body (centred) and shadow for one canvas size."""

    body: int
    shadow: Shadow | None


@dataclass(frozen=True)
class Target:
    """One platform's icon shape."""

    body: float  # size of the icon body (the rounded square) as a fraction of the canvas
    radius: float  # corner radius as a fraction of the body size
    shape: str  # "continuous" (Apple's continuous corners) or "rounded" (circular arcs)
    sizes: tuple[int, ...]  # PNG sizes to render, in pixels
    small: tuple[int, ...] = (16, 24, 32)  # also these sizes, with the small full-bleed art (SMALL)
    grid: dict[int, Grid] = field(default_factory=dict)  # overrides body, by canvas size

    def png_sizes(self) -> list[int]:
        return sorted(set(self.sizes) | set(self.small))


# Apple's macOS 11-15 app icon template: the body and shadow at each size (the shadow is 30 %
# black, straight down). It keeps a margin at every size, so no small full-bleed art.
MACOS_GRID = {
    16: Grid(14, Shadow(dy=0, sigma=0.35, opacity=0.30)),
    32: Grid(28, Shadow(dy=1, sigma=1, opacity=0.30)),
    64: Grid(52, Shadow(dy=2, sigma=1, opacity=0.30)),
    128: Grid(104, Shadow(dy=2, sigma=1.5, opacity=0.30)),
    256: Grid(206, Shadow(dy=3, sigma=3, opacity=0.30)),
    512: Grid(412, Shadow(dy=5, sigma=5, opacity=0.30)),
    1024: Grid(824, Shadow(dy=10, sigma=10, opacity=0.30)),
}

# Every icon has Apple's continuous corners, with the radius of the macOS 26 app icon (a fraction of
# the body): measured from the .icns actool makes from FS-UAE.icon, whose corner fits a continuous
# one of 0.226 within 0.1 px at 256 px. Apple's macOS 11-15 template has 0.2233 (MACOS_11_RADIUS).
RADIUS = 0.226
MACOS_11_RADIUS = 0.2233

TARGETS = {
    # macOS 11-15 (.icns), only with --macos-classic, as in Apple's template.
    "macos": Target(
        body=824 / 1024,
        radius=MACOS_11_RADIUS,
        shape="continuous",
        sizes=tuple(MACOS_GRID),
        small=(),
        grid=MACOS_GRID,
    ),
    # GNOME / freedesktop (hicolor). The size of a square icon in GNOME's template (template.svg in
    # the HIG-app-icons repository): 104 px on 128 px. Its corners are 8 px there, but ours are the
    # continuous ones of every icon. GNOME adds its own drop shadow, so none here.
    "linux": Target(
        body=104 / 128, radius=RADIUS, shape="continuous", sizes=(48, 64, 128, 256, 512)
    ),
    # Windows (.ico): the sizes of the Windows 11 scale factors' table in Microsoft's app icon
    # construction guidelines that are 64 px or less (16-64 for the title bar and the context menu,
    # 24-48 for the taskbar's 100-200 %), and 128 and 256 px, which Windows scales down for the
    # rest. The guidelines give no margin, so the old FS-UAE icon's: 1/16 of the size from 32 px
    # (3 px at 40 px, in the grid to keep the edges on whole pixels), and full-bleed at 16 px.
    "windows": Target(
        body=224 / 256,
        radius=RADIUS,
        shape="continuous",
        sizes=(40, 48, 64, 128, 256),
        small=(16, 20, 24, 32),
        grid={40: Grid(34, None)},
    ),
}

# Small sizes: full-bleed art with tiny padding (pixel size: padding in pixels).
SMALL = {16: 0, 20: 1, 24: 1, 32: 2}

# The website's favicons (favicon/): the icon full-bleed at every size, since a browser tab adds its
# own space around it: favicon.ico with 16, 32 and 48 px images, each drawn at its own pixel size,
# icon.svg, and apple-touch-icon.png, the master square at 180 px, as iOS rounds the corners itself.
FAVICON_SIZES = (16, 32, 48)
FAVICON_SVG_SIZE = 32
APPLE_TOUCH_SIZE = 180

# The square logo: the master as it is (full-bleed, no padding, square corners), in logo/.
LOGO_SIZES = (64, 128, 256, 512)

# macOS .iconset file names and their pixel sizes.
ICONSET = [
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
]

# .icns element types for the Python icnsutil package, by .iconset file name.
ICNS_TYPES = [
    ("ic11", "icon_16x16@2x.png"),
    ("ic12", "icon_32x32@2x.png"),
    ("ic07", "icon_128x128.png"),
    ("ic13", "icon_128x128@2x.png"),
    ("ic08", "icon_256x256.png"),
    ("ic14", "icon_256x256@2x.png"),
    ("ic09", "icon_512x512.png"),
    ("ic10", "icon_512x512@2x.png"),
]


def rounded_rect(x: float, y: float, s: float, r: float) -> str:
    a, b, c, d = x + r, x + s - r, y + r, y + s - r
    xr, yb = x + s, y + s
    return (
        f"M{a} {y}H{b}A{r} {r} 0 0 1 {xr} {c}V{d}A{r} {r} 0 0 1 {b} {yb}"
        f"H{a}A{r} {r} 0 0 1 {x} {d}V{c}A{r} {r} 0 0 1 {a} {y}Z"
    )


# One continuous corner (as UIKit draws them, measured by PaintCode) in units of the radius: three
# cubic curves from the top edge to the right edge, as distances from the top-right corner (left,
# down). It matches the mask in Apple's macOS app icon template within about 1 px at 1024 px.
CONTINUOUS_CORNER = [
    ((1.08849323, 0.0), (0.86840689, 0.0), (0.63149399, 0.07491100)),
    ((0.37282392, 0.16905899), (0.16905899, 0.37282392), (0.07491100, 0.63149399)),
    ((0.0, 0.86840689), (0.0, 1.08849323), (0.0, 1.52866483)),
]
CONTINUOUS_EXTENT = 1.52866483


def continuous_rect(x: float, y: float, s: float, r: float) -> str:
    """A square with continuous corners, clockwise from the top-left corner's end."""
    r = min(r, s / 2 / CONTINUOUS_EXTENT)
    xr, yb = x + s, y + s
    # Each corner as its point and the directions of (left, down) from the top-right corner, turned
    # clockwise.
    corners = [
        ((xr, y), (-1, 0), (0, 1)),
        ((xr, yb), (0, -1), (-1, 0)),
        ((x, yb), (1, 0), (0, -1)),
        ((x, y), (0, 1), (1, 0)),
    ]
    d = f"M{x + CONTINUOUS_EXTENT * r:.3f} {y:.3f}"
    for (cx, cy), (ux, uy), (vx, vy) in corners:
        points = [[(CONTINUOUS_EXTENT, 0.0)], *CONTINUOUS_CORNER]
        for command, curve in zip("LCCC", points, strict=True):
            xy = [(cx + (u * ux + v * vx) * r, cy + (u * uy + v * vy) * r) for u, v in curve]
            d += command + " ".join(f"{px:.3f} {py:.3f}" for px, py in xy)
    return d + "Z"


def shape_path(shape: str, x: float, y: float, s: float, r: float) -> str:
    if shape == "continuous":
        return continuous_rect(x, y, s, r)
    if shape == "rounded":
        return rounded_rect(x, y, s, r)
    raise ValueError(f"unknown shape: {shape}")


def master_inner(master_svg: str) -> str:
    """The master's content (defs and drawing) without the outer <svg> element."""
    body = re.sub(r"<\?xml[^>]*>|<!--.*?-->", "", master_svg, flags=re.S).strip()
    m = re.match(r"<svg[^>]*>(.*)</svg>\s*$", body, flags=re.S)
    if not m:
        raise SystemExit("master SVG: could not find the <svg> element")
    return m.group(1)


def background_colour(master_svg: str) -> str:
    """The fill of the master's element with id="background"."""
    m = re.search(r'<[^>]*\bid="background"[^>]*>', master_svg)
    fill = re.search(r'\bfill="([^"]+)"', m.group(0)) if m else None
    if not fill:
        raise SystemExit('master SVG: no element with id="background" and a fill')
    return fill.group(1)


def wrap(
    master_svg: str,
    canvas: int,
    s: float,
    radius: float,
    shape: str,
    shadow: Shadow | None,
    prefix: str,
) -> str:
    """Place the 1024 px master on a `canvas` px SVG: scaled to `s` px, centred, clipped to the
    shape, with an optional shadow underneath."""
    off = (canvas - s) / 2
    path = shape_path(shape, off, off, s, radius * s)
    # Keep ids unique when several icons are inlined in one document.
    inner = re.sub(r'id="([^"]+)"', rf'id="{prefix}-\1"', master_inner(master_svg))
    inner = re.sub(r"url\(#([^)]+)\)", rf"url(#{prefix}-\1)", inner)
    defs = f'<clipPath id="{prefix}-clip"><path d="{path}"/></clipPath>'
    shadow_el = ""
    if shadow:
        defs += (
            f'<filter id="{prefix}-shadow" x="-20%" y="-20%" width="140%" height="150%">'
            f'<feGaussianBlur stdDeviation="{shadow.sigma:.2f}"/></filter>'
        )
        shadow_el = (
            f'<path d="{path}" transform="translate(0 {shadow.dy:.2f})" fill="#000" '
            f'opacity="{shadow.opacity:.2f}" filter="url(#{prefix}-shadow)"/>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{canvas}" height="{canvas}" '
        f'viewBox="0 0 {canvas} {canvas}"><defs>{defs}</defs>{shadow_el}'
        f'<g clip-path="url(#{prefix}-clip)">'
        f'<g transform="translate({off:.3f} {off:.3f}) scale({s / 1024:.6f})">{inner}</g></g>'
        "</svg>\n"
    )


def target_svg(master_svg: str, t: Target, canvas: int, prefix: str) -> str:
    grid = t.grid.get(canvas)
    s = grid.body if grid else t.body * canvas
    return wrap(master_svg, canvas, s, t.radius, t.shape, grid.shadow if grid else None, prefix)


def flat_svg(
    mark_svg: str, background: str, canvas: int, s: float, radius: float, shape: str
) -> str:
    """The icon on a `canvas` px SVG, its body `s` px and centred, without a clip path, which some
    SVG renderers do not support (FS-UAE's, plutosvg): the body filled with the background colour,
    and the mark over it. The mark lies inside the body, so it needs no clipping. No shadow."""
    off = (canvas - s) / 2
    path = shape_path(shape, off, off, s, radius * s)
    inner = re.sub(r'id="([^"]+)"', r'id="fs-uae-\1"', master_inner(mark_svg))
    inner = re.sub(r"url\(#([^)]+)\)", r"url(#fs-uae-\1)", inner)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{canvas}" height="{canvas}" '
        f'viewBox="0 0 {canvas} {canvas}"><path d="{path}" fill="{background}"/>'
        f'<g transform="translate({off:.3f} {off:.3f}) scale({s / 1024:.6f})">{inner}</g>'
        "</svg>\n"
    )


def render_png(svg_path: Path, png_path: Path, size: int) -> None:
    png_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["rsvg-convert", "-w", str(size), "-h", str(size), str(svg_path), "-o", str(png_path)]
    subprocess.run(cmd, check=True)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(src, dst)


def write_app_icon(template: Path, background: str, mark: Path, bundle: Path) -> None:
    """The macOS 26 Icon Composer document: the template's icon.json, with a solid fill set to the
    master's background colour (in the template's colour space), and the mark as foreground.svg."""
    doc = json.loads(template.read_text(encoding="utf-8"))
    solid = doc.get("fill", {}).get("solid")
    if solid:
        m = re.fullmatch(r"#([0-9a-fA-F]{6})", background)
        if not m:
            raise SystemExit(f"master SVG: background {background!r} is not #rrggbb")
        space = solid.split(":", 1)[0]
        rgb = ",".join(f"{int(m.group(1)[i : i + 2], 16) / 255:.5f}" for i in (0, 2, 4))
        doc["fill"]["solid"] = f"{space}:{rgb},1.00000"
    images = {
        layer["image-name"]
        for group in doc.get("groups", [])
        for layer in group.get("layers", [])
        if "image-name" in layer
    }
    if images - {"foreground.svg"}:
        raise SystemExit(f"{template}: unknown images {sorted(images - {'foreground.svg'})}")
    if bundle.exists():
        shutil.rmtree(bundle)
    # Icon Composer writes " : " between keys and values; keep its format to make diffs small.
    write(bundle / "icon.json", json.dumps(doc, indent=2, separators=(",", " : ")))
    copy(mark, bundle / "Assets" / "foreground.svg")


def file_hash(path: Path) -> str:
    data = path.read_bytes()
    if path.suffix != ".ico":
        # The same hash in a checkout with CRLF line endings.
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def stamp_text() -> str:
    """The stamp for the files as they are now, in sha256sum's format."""
    names = [*STAMP_INPUTS, *REPOSITORY_ICONS.values()]
    return "".join(f"{file_hash(ICON_DIR / name)}  {name}\n" for name in names)


def update_repository(out: Path) -> None:
    for generated, kept in REPOSITORY_ICONS.items():
        copy(out / generated, ICON_DIR / kept)
    STAMP.write_text(stamp_text(), encoding="utf-8")
    print("updated:", ", ".join(REPOSITORY_ICONS.values()), "and", STAMP.name)


def write_ico(png_dir: Path, ico: Path, sizes: list[int]) -> None:
    try:
        from PIL import Image
    except ImportError:
        print("note: Pillow not installed, skipping", ico.name)
        return
    images = [Image.open(png_dir / f"{px}.png").convert("RGBA") for px in sizes]
    # Pillow uses the appended images at their own sizes instead of scaling the largest one.
    images[-1].save(ico, sizes=[(px, px) for px in sizes], append_images=images[:-1])


def write_icns(iconset: Path, icns: Path) -> None:
    """Build the .icns with the first tool that is found and works."""
    if shutil.which("iconutil"):
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(icns)], check=True)
        return
    if shutil.which("icnsutil"):
        # libicns's icnsutil, which takes iconutil's arguments. It warns about files that are not
        # in an .iconset (icon_64x64.png), so its output is shown only when it fails. The Python
        # package's command of the same name takes other arguments, fails here, and the package
        # is tried below.
        cmd = ["icnsutil", "-c", "icns", "-o", str(icns), str(iconset)]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0 and icns.exists():
            return
        print(result.stdout + result.stderr, end="")
        print("note: icnsutil failed")
    try:
        import icnsutil
    except ImportError:
        print(f"note: no iconutil or icnsutil, left {iconset} for building .icns on a Mac")
        return
    image = icnsutil.IcnsFile()
    for key, name in ICNS_TYPES:
        image.add_media(key, file=str(iconset / name))
    image.write(str(icns))


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate every FS-UAE app icon variant.")
    ap.add_argument("--master", type=Path, default=ICON_DIR / "fs-uae-square.svg")
    ap.add_argument("--mark", type=Path, default=ICON_DIR / "fs-uae-mark.svg")
    ap.add_argument("--app-icon", type=Path, default=ICON_DIR / "icon.json")
    ap.add_argument("--out", type=Path, default=PROJECT_DIR / ".build" / "icons")
    ap.add_argument("--icon-only", action="store_true", help=f"write only {ICON_NAME}")
    ap.add_argument(
        "--macos-classic",
        action="store_true",
        help="also write the template-style .icns and macos-26-layers (not used by the build)",
    )
    ap.add_argument(
        "--update-repository",
        action="store_true",
        help="also copy the icons kept in the repository there, and write their stamp",
    )
    args = ap.parse_args()
    master_path: Path = args.master
    mark_path: Path = args.mark
    template_path: Path = args.app_icon
    out: Path = args.out

    if args.update_repository:
        if args.icon_only:
            ap.error("--update-repository makes every icon, not only the Icon Composer document")
        if {master_path.resolve(), mark_path.resolve()} != {
            ICON_DIR / name for name in STAMP_INPUTS[:2]
        }:
            ap.error("--update-repository takes the masters in this directory")
        if not shutil.which("rsvg-convert"):
            raise SystemExit("--update-repository needs rsvg-convert")
        try:
            import PIL  # noqa: F401
        except ImportError:
            raise SystemExit("--update-repository needs Pillow") from None

    master = master_path.read_text(encoding="utf-8")
    if args.icon_only:
        write_app_icon(template_path, background_colour(master), mark_path, out / ICON_NAME)
        return
    classic: bool = args.macos_classic
    targets = {name: t for name, t in TARGETS.items() if classic or name != "macos"}

    # 1) One SVG per target, drawn on a 1024 px canvas, and one per size in the target's grid.
    svgs: dict[str, Path] = {}
    grid_svgs: dict[tuple[str, int], Path] = {}
    for name, t in targets.items():
        svgs[name] = out / "svg" / f"fs-uae-{name}.svg"
        write(svgs[name], target_svg(master, t, 1024, prefix=name))
        for px in t.grid.keys() - {1024}:
            grid_svgs[name, px] = out / "svg" / f"fs-uae-{name}-{px}.svg"
            write(grid_svgs[name, px], target_svg(master, t, px, prefix=f"{name}{px}"))
    # The small full-bleed sizes, drawn at their real pixel size so that the padding is exact.
    small: dict[int, Path] = {}
    for px, pad in SMALL.items():
        small[px] = out / "svg" / f"fs-uae-small-{px}.svg"
        s = px - 2 * pad
        write(small[px], wrap(master, px, s, RADIUS, "continuous", None, prefix=f"s{px}"))

    # The website's full-bleed favicons, also drawn at their real pixel size.
    favicons: dict[int, Path] = {}
    for px in sorted({*FAVICON_SIZES, FAVICON_SVG_SIZE}):
        favicons[px] = out / "svg" / f"fs-uae-favicon-{px}.svg"
        write(favicons[px], wrap(master, px, px, RADIUS, "continuous", None, prefix=f"f{px}"))
    copy(favicons[FAVICON_SVG_SIZE], out / "favicon" / "icon.svg")

    # The Linux hicolor tree's scalable icon, on GNOME's 128 px canvas and without a clip path, so
    # that FS-UAE can show it too (--update-repository copies it to od-fs/Resources/Icons), and
    # the 24 px small art without a clip path for FS-UAE's title bar.
    mark = mark_path.read_text(encoding="utf-8")
    background = background_colour(master)
    linux = TARGETS["linux"]
    scalable = flat_svg(mark, background, 128, linux.body * 128, linux.radius, linux.shape)
    write(out / "hicolor" / "scalable" / "apps" / "fs-uae.svg", scalable)
    flat_24 = flat_svg(mark, background, 24, 24 - 2 * SMALL[24], RADIUS, "continuous")
    write(out / "svg" / "fs-uae-small-24-flat.svg", flat_24)

    # 2) macOS (Icon Composer): the document, and with --macos-classic the background and
    # foreground layers as they are.
    if classic:
        layers = out / "macos-26-layers"
        write(
            layers / "background.svg",
            '<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024">'
            f'<rect width="1024" height="1024" fill="{background_colour(master)}"/></svg>\n',
        )
        copy(mark_path, layers / "foreground.svg")
        copy(master_path, layers / "square.svg")
    write_app_icon(template_path, background_colour(master), mark_path, out / ICON_NAME)

    if not shutil.which("rsvg-convert"):
        print("note: rsvg-convert not found, wrote the SVGs only")
        return

    # 3) PNGs per target, with the small full-bleed art for the target's small sizes.
    for name, t in targets.items():
        for px in t.png_sizes():
            if px in t.small:
                svg = small[px]
            else:
                svg = grid_svgs.get((name, px), svgs[name])
            render_png(svg, out / "png" / name / f"{px}.png", px)

    # 4) The Linux hicolor tree.
    for px in TARGETS["linux"].png_sizes():
        copy(out / "png" / "linux" / f"{px}.png", out / "hicolor" / f"{px}x{px}/apps/fs-uae.png")

    # 5) Windows .ico.
    write_ico(out / "png" / "windows", out / "fs-uae.ico", TARGETS["windows"].png_sizes())

    # 6) The website's favicon.ico and apple-touch-icon.png.
    for px in FAVICON_SIZES:
        render_png(favicons[px], out / "png" / "favicon" / f"{px}.png", px)
    write_ico(out / "png" / "favicon", out / "favicon" / "favicon.ico", list(FAVICON_SIZES))
    render_png(master_path, out / "favicon" / "apple-touch-icon.png", APPLE_TOUCH_SIZE)

    # 7) With --macos-classic, the macOS 11-15 template-style .icns, from an .iconset.
    if classic:
        iconset = out / "fs-uae.iconset"
        for name, px in ICONSET:
            copy(out / "png" / "macos" / f"{px}.png", iconset / name)
        write_icns(iconset, out / "fs-uae.icns")

    # 8) The square logo.
    copy(master_path, out / "logo" / "fs-uae-square.svg")
    for px in LOGO_SIZES:
        render_png(master_path, out / "logo" / f"fs-uae-square-{px}.png", px)

    if args.update_repository:
        update_repository(out)
    print("done:", out)


if __name__ == "__main__":
    main()
