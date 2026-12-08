# lhafile

[lhafile](https://github.com/FrodeSolheim/python-lhafile) (on PyPI: [lhafile](https://pypi.org/project/lhafile/)), a Python package that reads LHA archives with an interface like the standard library's `zipfile`, as the `lhafile` Python package in `od-fs/Python/lhafile`, with its C decompressor, `lzhlib.c`, here. FS-UAE uses it to unpack WHDLoad archives, keeping the file comments. FS-UAE compiles `lzhlib.c` into its executable and registers it as the embedded Python module `lzhlib`, so the package works only inside FS-UAE; tests under a plain Python build it with `od-fs/tests/whdload/build_lzhlib.py`. Like the other third-party code (`od-fs/Docs/Development/Modules.md`), every module may use it, and it is left out of ruff and mypy.

It is an updated version of Hidekazu Ohnishi's lhafile, which is no longer maintained: Python 3, Amiga file comments and protection bits, ISO-8859-1 file names, and names with `/` between directories on every platform. Its own README is `README.upstream.md`, and its changes in each release are in `CHANGELOG.md`.

## Version

The release and the SHA-256 of its source distribution are in `VERSION`: lhafile 0.4.1 (2026-12-06).

## The files

From the source distribution: `lhafile/__init__.py` and `lhafile/lhafile.py` (in `od-fs/Python/lhafile`), and `lzhlib.c`, `COPYING.txt`, `CHANGELOG.md` and `README.md` (as `README.upstream.md`) here. The tests (`tests/test_*.py` and the archives) are not in the source distribution: they are from the release's tag in the repository (`lhafile/tests`). Left out: `setup.py`, `setup.cfg`, `MANIFEST.in` and the package metadata.

The files are unchanged. The typing stubs, `od-fs/Python/lhafile/__init__.pyi`, are FS-UAE's own.

## Licence

BSD-3-Clause, in `COPYING.txt` (Copyright (c) 2010 Hidekazu Ohnishi).

## Local changes

None. A change, if one is needed, is to be small, marked with a `# FS-UAE:` comment, listed here and offered upstream.

## Taking in a new release

1. Read the changes since this version in the repository, and decide whether to take the release in. Releases are taken in deliberately, not each one.
2. Download the source distribution (`lhafile-X.Y.Z.tar.gz`) from [PyPI](https://pypi.org/project/lhafile/#files), and compare its SHA-256 with PyPI's.
3. Copy the files in, from the project directory, with the release unpacked in `$S`:

   ```sh
   cp "$S"/lhafile/__init__.py "$S"/lhafile/lhafile.py od-fs/Python/lhafile/
   cp "$S"/lzhlib.c "$S"/COPYING.txt "$S"/CHANGELOG.md od-fs/3rdparty/lhafile/
   cp "$S"/README.md od-fs/3rdparty/lhafile/README.upstream.md
   ```

   Then take the tests from the release's tag (`lhafile/tests`): the `test_*.py` files and the archives.
4. Carry the local changes over (each `# FS-UAE:` comment), or drop the ones the release makes unneeded, and update `VERSION`, this README, the version in `od-fs/3rdparty/README.md` and, if the API changed, the typing stubs (`__init__.pyi`). If the release adds or removes files, update the lists in `Makefile.am` (the Python files, and `lzhlib.c` in `fs_uae_SOURCES`).
5. Look over the changes (`git diff`, `git status`), and run the tests: `od-fs/tests/whdload` (they build `lzhlib` with `build_lzhlib.py` and unpack archives with the package), `od-fs/build/module_order.py` and `od-fs/build/lint`. Run lhafile's own tests too, with the `lzhlib` that `build_lzhlib.py` builds (in `.build/dev/lzhlib` by default):

   ```sh
   PYTHONPATH=.build/dev/lzhlib:od-fs/Python python3 -m unittest discover -s od-fs/3rdparty/lhafile/tests
   ```
