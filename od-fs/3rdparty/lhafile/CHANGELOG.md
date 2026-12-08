# Changelog

The releases of lhafile, newest first.

## 0.4.1 (2026-12-06)

- Wheels for Linux (glibc and musl) and Windows on ARM64.

## 0.4.0 (2026-12-06)

Added:

- The attribute byte (`LhaInfo.attribute`), the OS ID (`LhaInfo.os_id`) and the Amiga protection bits (`LhaInfo.amiga_protection`, as AmigaDOS lists them, such as `----rwed`) of each member, and `amiga_protection()` for level 0 headers, which have no OS ID ([#1](https://github.com/FrodeSolheim/python-lhafile/pull/1)).
- `LhaInfo.is_dir()`, as in `zipfile` ([#12](https://github.com/FrodeSolheim/python-lhafile/issues/12)).

Changed:

- Member names separate directories with `/` on every platform, as in `zipfile` ([#14](https://github.com/FrodeSolheim/python-lhafile/issues/14)). Backslashes in names from MS-DOS, Windows and other systems, and in level 0 headers, become `/`; names from Amiga, UNIX and Mac OS keep theirs, since a backslash is a character there. On Windows, names with directories from level 2 headers used `\` before.
- Wheels for CPython 3.9 to 3.15, also free-threaded, on Linux, macOS and Windows. There are no longer wheels for CPython 3.6 to 3.8, PyPy or 32-bit Linux; pip builds lhafile from the source distribution there.

Fixed:

- Reading a directory member raises `RuntimeError("name is directory")`, not an "Unsupported compress type" error from `lzhlib`.
- The tests run under Python 3.

## 0.3.1 (2025-02-24)

- Wheels for current Python 3 versions ([#13](https://github.com/FrodeSolheim/python-lhafile/pull/13)).
- The Debian packaging no longer builds Python 2 packages.

## 0.3.0 (2021-02-23)

- Fixed: the minutes of level 0 and 1 timestamps were wrong ([#9](https://github.com/FrodeSolheim/python-lhafile/pull/9)).
- Fixed: the size of `crc16` in `lzhlib`'s member definitions.
- Wheels, built with GitHub Actions, and a build with setuptools.

## 0.2.2 (2017-12-06)

The first release on PyPI, with the changes made since Hidekazu Ohnishi's 0.1 for FS-UAE (as 0.1.0fs3, 0.1.0fs4 and 0.2.1):

- Python 3 support, without depending on `six`.
- The class is `LhaFile`; `Lhafile` remains as another name for it.
- File comments, as Amiga archivers store them, in `LhaInfo.comment`.
- Names decoded as ISO-8859-1.
- Members with invalid dates get 1970-01-01.
- Fixed a bug causing crashes in `lzhlib`.

## 0.1 (2010–2011)

Hidekazu Ohnishi's original lhafile: archives with level 0, 1 and 2 headers, and `-lh5-`, `-lh6-` and `-lh7-` compression.
