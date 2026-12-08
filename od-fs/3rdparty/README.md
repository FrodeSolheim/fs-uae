# Third-party libraries

Libraries from other projects that FS-UAE builds from source, each in its own directory with its
license. Code shared with upstream WinUAE (in the root directory, `od-win32/` and so on) is not
listed here, nor are libraries that come from the system or the build environment.

When adding or updating a library here:

- Name the directory after the upstream project (or the name distributions package it under).
- Keep the library's own license file (and README) in its directory.
- Change the library's files as little as possible, and list local changes in the table, so that the
  next update knows what to carry over.
- Update the table below.

| Directory | Project | Version | License | Used for | Local changes |
| --- | --- | --- | --- | --- | --- |
| `amitools/` | [amitools](https://github.com/cnvogelg/amitools) | 0.10.0 | GPL-2.0-or-later | The `amitools` Python package in `od-fs/Python/amitools`: Amiga filesystems (OFS, FFS, PFS3), disk images, icons, hunk files and state files, for the ADF Viewer | A subset, taken in by `update.py`: what is left out and why is in its `README.md`. The files are unchanged. |
| `cjson/` | [cJSON](https://github.com/DaveGamble/cJSON) | 1.7.19 | MIT | JSON requests and replies of the automation channel (`od-fs/fsapp/fsapp-automation.cpp`, `fsapp-automation-protocol.cpp` and `fsapp-automation-ui.cpp`) | Only `LICENSE`, `README.md`, `cJSON.c` (in `source/`) and `cJSON.h` (in `include/cjson/`, where cJSON's install puts it, for `#include <cjson/cJSON.h>` with `-I od-fs/3rdparty/cjson/include`) are kept; `cJSON_Utils`, the tests, fuzzing and build files are left out. The files themselves are unchanged: `libcjson.a` is built with `-I od-fs/3rdparty/cjson/include/cjson`, for `cJSON.c`'s `#include "cJSON.h"`, and with `CJSON_HIDE_SYMBOLS` (also for the code that uses it), so that it exports nothing on Windows. |
| `gamemode/` | [GameMode](https://github.com/FeralInteractive/gamemode) (client header only) | Unknown | BSD-3-Clause | Requesting GameMode on Linux (`od-fs/fsemu/fsemu-gamemode.cpp`) | Unknown |
| `inih/` | [inih](https://github.com/benhoyt/inih) | Unknown | BSD-3-Clause | INI files (`od-fs/fsemu/fsemu-inifile.cpp`) | Unknown |
| `lhafile/` | [lhafile](https://github.com/FrodeSolheim/python-lhafile), an updated version of Hidekazu Ohnishi's lhafile | 0.4.1 | BSD-3-Clause | The `lhafile` Python package in `od-fs/Python/lhafile` and its C part, `lzhlib.c`, compiled into the executable: unpacking WHDLoad archives | None; the files and how to take in a release are in its `README.md`. |
| `libslirp/` | [libslirp](https://gitlab.freedesktop.org/slirp/libslirp) | 4.6.1 | BSD-3-Clause and others (see `COPYRIGHT`) | User-mode networking (`slirp_uae.cpp`); `--with-libslirp=system` uses the system library instead | `include/libslirp.h` makes `<libslirp.h>` available with `-I od-fs/3rdparty/libslirp/include`, as `pkg-config slirp` does. `src/misc.c` always uses libslirp's own replacement for `g_spawn_async_with_fds` (GLib 2.58), which only exec forwarding uses, and FS-UAE does not. `src/libslirp-version.h` is pre-generated. `Makefile` (from libslirp 4.2) and `build-aux/meson-dist` are leftovers and not used. |
| `lzma-sdk/` | [LZMA SDK](https://www.7-zip.org/sdk.html) | 16.04 | Public domain | 7z and XZ archives, CHD (`zfile*.cpp`, `mame/src/lib/util/chdcodec.cpp`) | The SDK's `C` directory is in `7z/`, for the `"7z/…"` includes in code shared with WinUAE (`-I od-fs/3rdparty/lzma-sdk`). Other changes unknown. |
| `mt32emu/` | [Munt](https://github.com/munt/munt) (libmt32emu) | 2.7.2 | LGPL-2.1-or-later | Roland MT-32 emulation | `include/mt32emu.h` makes `<mt32emu.h>` available with `-I od-fs/3rdparty/mt32emu/include`, as Munt's install does. `include/mt32emu/config.h` is pre-generated (Munt's build generates it from `src/config.h.in`), and `src/mt32emu.h` and `src/globals.h` include it from there. Other changes unknown. |
| `plutosvg/` | [plutosvg](https://github.com/sammycage/plutosvg) | 0.0.8 | MIT | SVG images (`od-fs/fsapp/fsapp-image.cpp`), drawn with `plutovg/` (the version plutosvg's release pins) | Only `LICENSE`, `README.md`, `plutosvg.c` (in `source/`) and `plutosvg.h` (in `include/`, the header alone, as plutosvg's install has it in `include/plutosvg/`) are kept; `plutosvg-ft.h` (FreeType's SVG hooks), the build files, examples and the plutovg submodule are left out. Built as `libplutosvg.a` with `PLUTOSVG_BUILD_STATIC`, without `PLUTOSVG_HAS_FREETYPE`. |
| `plutovg/` | [plutovg](https://github.com/sammycage/plutovg) | 1.3.3 | MIT; the rasteriser and stroker (`source/plutovg-ft-*`) are derived from FreeType under the FreeType License (`source/FTL.TXT`) | Antialiased paths in surfaces' buffers (`od-fs/fsapp/fsapp-path.cpp`): circles, lines and strokes at float positions and widths; and plutosvg's drawing | Only `include/`, `source/`, `LICENSE` and `README.md` are kept (not the CMake and Meson files, examples or `smiley.png`). Built as `libplutovg.a` with `PLUTOVG_BUILD_STATIC`; without `HAVE_THREADS_H`, so its font cache has no mutex (FS-UAE draws no text with plutovg). |

## Built by the build environment

Libraries that are not in this directory, but are built from source by the build environment and
linked into FS-UAE statically, with what they compile in. Builds that use them include their code.

| Library | Version | License | Used for | Compiled in |
| --- | --- | --- | --- | --- |
| [sentry-native](https://github.com/getsentry/sentry-native) (env recipe `od-fs/build/env/packages/sentry-native`; for Windows `od-fs/build/windows/extra-libs.sh`) | 0.17.7 | MIT | Crash reports, only in builds configured with `--with-sentry` (`od-fs/fsuae/fsuae-crashreporter.cpp`); its helper `sentry-crash` is next to the executable | libunwind (Linux only, MIT), jsmn (MIT), mpack (MIT), stb_sprintf (MIT or public domain) |

## Python packages

Third-party Python packages that the dists bundle in `Python/Packages/`, pure Python, unchanged.
They are not in this directory: they are the dependencies in `pyproject.toml`, pinned in `uv.lock`,
and `od-fs/build/dist/python_packages.py` installs them from their wheels, with their licences in
their `.dist-info` folders. When adding or updating one, pin it in `pyproject.toml` (`uv add`, then
`==` the version), update the table below and the list of bundled packages in
`od-fs/build/dist/check.py` and `od-fs/build/module_order.py`. A package without a pure-Python wheel
(`py3-none-any`) cannot be added this way.

| Package | Project | Version | License | Used for |
| --- | --- | --- | --- | --- |
| `requests` | [Requests](https://github.com/psf/requests) | 2.34.2 | Apache-2.0 | The HTTPS client (`od-fs/Python/fsapp/https.py`) |
| `urllib3` | [urllib3](https://github.com/urllib3/urllib3) | 2.8.0 | MIT | Requests' HTTP connections; the helper's retries |
| `idna` | [idna](https://github.com/kjd/idna) | 3.20 | BSD-3-Clause | Requests' internationalized domain names |
| `charset_normalizer` | [charset_normalizer](https://github.com/jawah/charset_normalizer) | 3.5.3 | MIT | Requests' guess of a text answer's encoding (its pure-Python wheel) |
| `certifi` | [certifi](https://github.com/certifi/python-certifi) | 2026.11.20 | MPL-2.0 | CA certificates where the system has no CA file (and Requests' default) |
| `truststore` | [truststore](https://github.com/sethmlarson/truststore) | 0.10.5 | MIT | Verifying servers with the operating system's certificates |

## Builtin and system libraries

FS-UAE builds the copies here by default, so that official builds are reproducible. Where
distribution packages need it, a library gets a configure option `--with-<library>=builtin|system`
(default `builtin`) to use the system library instead: so far only libslirp (`--with-libslirp`),
which the Debian and RPM packaging in `od-fs/build/dist/obs` use.

## Include paths

Each library is visible only through its own `-I`, or through an explicit path from the including
file. The `-I` points to a directory with the library's public headers only, never to its source
directory, so that including one library does not make the others (or the library's internal
headers) visible. Where the source tree does not have such a directory, a small FS-UAE wrapper
header provides it (listed as a local change), in the layout the library's own install uses, so that
the same `#include` works with the builtin copy and with an installed library.
