# amitools

A subset of [amitools](https://github.com/cnvogelg/amitools) (on PyPI: [amitools](https://pypi.org/project/amitools/)), Christian Vogelgsang's Python tools for the Amiga, as the `amitools` Python package in `od-fs/Python/amitools`. FS-UAE uses it for Amiga filesystems on disk images (the ADF Viewer), and its icon, hunk file and state file readers are there for later tools. Like the other third-party code (`od-fs/Docs/Development/Modules.md`), every module may use it, and it is left out of ruff and mypy.

## Version

The release and the SHA-256 of its source distribution are in `VERSION`, which `update.py` writes: amitools 0.10.0 (2026-11-28).

## The subset

The Python code of these parts of amitools' `amitools` package, unchanged:

- `fs`, whole (with `blkdev`, `block`, `validate`, `fsck`, `rdb` and `pfs3`), but `fs/block/bootcode`: OFS, FFS, directory cache and long filename disks, PFS3, RDB, the block devices and images, the validator and fsck.
- `util`: `__init__`, `slotarray`, `ByteSize`, `BlkDevTools`, `Win32Disk`, `HexDump` and `KeyValue`, which `fs` needs.
- `icon`: Workbench icons (`.info` files).
- `state`: WinUAE state files.
- `binfmt`: `__init__`, `BinImage`, `Relocate` and `hunk` without `HunkShow` and `HunkDisassembler`: reading and relocating Amiga hunk files.

Left out, and why:

- `vamos` (the virtual AmigaOS runtime) and the C extension it needs, `machine68k`: an emulator FS-UAE does not need, and a compiled dependency.
- `tools` (the command line tools, such as `xdftool`), `scan`, the other `util` and `binfmt` modules, `binfmt`'s disassembler (`HunkShow`, `HunkDisassembler`, which need vamos): not used.
- `fs/block/bootcode`: Commodore's standard boot code (`boot1x.bin`, `boot2x3x.bin`), which amitools writes when it installs a boot block. It is Commodore's code, not amitools', and the subset works without it (only installing a boot block needs it).
- `rom` and `data` (the NDK's `.fd` files and the ROM split data), and `fd`: of unclear licence, and only vamos and the tools use them.
- Everything that is not Python code (`.DS_Store` files, data files), and amitools' tests, documentation and packaging.

Optional imports: `icon` imports pypng (`png`) in a `try`, and needs it only to import or export PNG images; `util/BlkDevTools.py` imports `win32file` only for physical disks on Windows. Neither is bundled.

## Licence

amitools has no licence file and no notices in its files: its `pyproject.toml` gives the licence as `GPL-2.0-or-later`, and its README says:

> `amitools` is written by Christian Vogelgsang <chris@vogelgsang.org>, with contributions from many others, and is licensed under the GNU General Public License version 2 or later.

`COPYING` here is the GNU General Public License version 2.

## Local changes

None. A change, if one is ever needed, is to be small, marked with a `# FS-UAE:` comment, listed here and offered upstream.

## Taking in a new release

1. Read the release's `CHANGELOG.md`, its filesystem, binfmt and icon sections in particular, and decide whether to take it in. Releases are taken in deliberately, not each one.
2. Download the source distribution (`amitools-X.Y.Z.tar.gz`) from [PyPI](https://pypi.org/project/amitools/#files), and compare its SHA-256 with PyPI's.
3. Run amitools' own tests for the subset on the release, unpacked in a directory of its own, in a throwaway virtual environment with `pytest`, `greenlet` and `machine68k` (amitools' `test/conftest.py` needs vamos):

   ```sh
   python3 -m venv venv && venv/bin/pip install pytest greenlet machine68k
   cd amitools-X.Y.Z/test
   PYTHONPATH=.. ../../venv/bin/python -m pytest unit/fs_*.py unit/fsck_test.py unit/icon_file.py unit/asf_*.py unit/binfmt_hunk_reader.py
   ```

4. Take it in, from the project directory: `python3 -I od-fs/3rdparty/amitools/update.py amitools-X.Y.Z.tar.gz`. The script replaces `od-fs/Python/amitools` with the subset (update its `PACKAGES`, `FILES` and `LEFT_OUT` first if the subset changes), writes `VERSION`, the version in `od-fs/3rdparty/README.md`, and the list of files in `Makefile.am`.
5. Look over the changes (`git diff`, `git status`), update this README, and run the tests: `od-fs/tests/adfviewer` (they import the subset with the left-out parts unavailable, and read disks with it), `od-fs/build/module_order.py` and `od-fs/build/lint`.
