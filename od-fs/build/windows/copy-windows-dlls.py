#!/usr/bin/env python3
"""Copy the MinGW DLLs that Windows executables depend on into a directory.

Usage: copy-windows-dlls.py <mingw prefix> <dest dir> <binary>...

Dependencies are found recursively with objdump. DLLs found in <mingw prefix>/bin are copied
(when missing or changed); all others are assumed to be Windows system DLLs. Python extension
modules (lib/python3.*/lib-dynload/*.pyd) are always scanned as well, since fs-uae.exe loads them
at runtime, so their dependencies (libffi, OpenSSL, ...) are copied too. The exceptions are the
modules in IGNORED_PYTHON_MODULES and those with a name prefix in IGNORED_PYTHON_MODULE_PREFIXES,
which FS-UAE does not use (and some would pull in Tcl/Tk and ncurses): the extension modules on the
dist purge list (od-fs/build/dist/assemble.sh), which dists leave out, including CPython's test and
example extension modules.

Some DLLs load others by name (LoadLibrary) instead of importing them, which objdump cannot see:
those in LOADED_BY_NAME are copied with the DLL that loads them, as if it imported them.

Used by the Windows dist (od-fs/build/dist/assemble.sh) and the development build layout
(od-fs/build/windows/dev_layout.py, which imports it).
"""

import glob
import os
import shutil
import subprocess
import sys

IGNORED_PYTHON_MODULES = [
    "_tkinter",
    "_curses",
    "_curses_panel",
    "readline",
    "_dbm",
    "_gdbm",
    "_ctypes_test",
]
IGNORED_PYTHON_MODULE_PREFIXES = ("_test", "xx", "_xx")

# The DLLs a DLL loads by name (lower case) that FS-UAE needs: MSYS2's SDL3_image loads an image
# library when it first decodes such a file. JPEG and PNG are the formats of shader presets' lookup
# textures (FreeType imports libpng anyway); FS-UAE needs none of the others (AVIF, JPEG XL, TIFF,
# WebP).
LOADED_BY_NAME = {
    "sdl3_image.dll": ["libjpeg-8.dll", "libpng16-16.dll"],
}


def find_objdump() -> str:
    for name in ["x86_64-w64-mingw32-objdump", "llvm-objdump", "objdump"]:
        path = shutil.which(name)
        if path:
            return path
    raise SystemExit("Error: objdump not found (install binutils-mingw-w64-x86-64)")


def dependencies(objdump: str, path: str) -> list[str]:
    output = subprocess.run(
        [objdump, "-p", path], check=True, capture_output=True, text=True
    ).stdout
    result = []
    for line in output.splitlines():
        line = line.strip()
        if line.startswith("DLL Name:"):
            result.append(line.split(":", 1)[1].strip())
    return result


def copy_dlls(prefix: str, dest_dir: str, binaries: list[str]) -> None:
    """Copy the DLLs from <prefix>/bin that the binaries and Python's extension modules need."""
    bin_dir = os.path.join(prefix, "bin")
    # Windows file names are case-insensitive
    available = {name.lower(): name for name in os.listdir(bin_dir)}
    objdump = find_objdump()

    queue = list(binaries)
    for pyd in sorted(glob.glob(os.path.join(prefix, "lib", "python3.*", "lib-dynload", "*.pyd"))):
        module = os.path.basename(pyd).split(".")[0]
        if module in IGNORED_PYTHON_MODULES or module.startswith(IGNORED_PYTHON_MODULE_PREFIXES):
            continue
        queue.append(pyd)
    seen: set[str] = set()
    needed: set[str] = set()
    while queue:
        path = queue.pop()
        loaded = LOADED_BY_NAME.get(os.path.basename(path).lower(), [])
        for dll in dependencies(objdump, path) + loaded:
            key = dll.lower()
            if key in seen:
                continue
            seen.add(key)
            if key in available:
                needed.add(available[key])
                queue.append(os.path.join(bin_dir, available[key]))

    copied = 0
    for name in sorted(needed):
        src = os.path.join(bin_dir, name)
        dst = os.path.join(dest_dir, name)
        if os.path.exists(dst):
            src_stat, dst_stat = os.stat(src), os.stat(dst)
            if src_stat.st_size == dst_stat.st_size and src_stat.st_mtime <= dst_stat.st_mtime:
                continue
        shutil.copy2(src, dst)
        copied += 1
    print(f"Windows DLLs: {len(needed)} needed, {copied} copied to {dest_dir}")


def main() -> None:
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    copy_dlls(sys.argv[1], sys.argv[2], sys.argv[3:])


if __name__ == "__main__":
    main()
