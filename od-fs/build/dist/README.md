# Dist scripts

The scripts that make FS-UAE's dists (the portable Linux, Windows and macOS downloads), check them, and publish them on GitHub, and the packaging for other kinds of packages. The overview is in [Distributions.md](../../Docs/Development/Distributions.md); the versions and origins the scripts give the dists are described in [Versions.md](../../Docs/Development/Builds%20and%20versioning.md). (`README.txt` here is not about the scripts: it is the README that every dist has.)

## Usage

```sh
od-fs/build/dist/dist [<triplet> [<make argument>...]]
```

makes a complete dist for the triplet (default: the host's) in the current environment: it configures FS-UAE for the dist layout and builds it, assembles the dist, writes its archive (and the [symbols archive](#debug-symbols) next to it) and runs the dist check on them. It does not set up an environment: the make targets (`make -C od-fs dist-linux`, `dist-windows`, `dist-macos` and the others, see `od-fs/Makefile`) run it in the environment for each platform, and the dist workflow (`.github/workflows/dist.yml`) runs it on GitHub's runners.

The output goes under a base directory, `FSUAE_DIST_BUILD` (default `.build` in the project directory; a relative path is relative to the project directory):

| Directory | Holds |
| --- | --- |
| `<base>/build/<triplet>` | The build directory (configured from scratch every time) |
| `<base>/dist/<triplet>` | The dist |
| `<base>/release/<version>` | The archive: `FS-UAE_<version>_<triplet>.tar.xz`, `.zip` or `.dmg`, and the symbols archive `FS-UAE_<version>_<triplet>_symbols.tar.xz` (Linux, macOS and Windows) |

## Files

| File | Does |
| --- | --- |
| `dist` | The entry script (above). |
| `common.sh` | Settings shared by the scripts (sourced): the output directories, the build environment for the build header, and macOS signing. |
| `version.py` | Prints the version a dist is made for, from `AC_INIT` in `configure.ac` and git; with `--commit`, the commit. |
| `build.sh` | Configures (with `--enable-dist-layout` and the version and identity, for Windows `--enable-pdb`, and with `FSUAE_DIST_SENTRY=1` `--with-sentry` and `--with-sentry-dsn`) and builds FS-UAE in the build directory. |
| `assemble.sh` | Assembles the dist from the build (the program, its libraries, the crash reporting SDK's helper when the build has it, the app icon the macOS build compiles, the Python home, FS-UAE's Python code and the Python packages, the resources, `README.txt`, `Extras/Portable.ini`) and writes the archive and the symbols archive; on macOS, signs and notarizes it when it can. |
| `linux_libs.py` | Finds and copies the libraries a Linux dist bundles, by walking the dependencies of the executable and Python's extension modules; it fails on a library that is neither found nor on its list of libraries that come from the user's system. Its ELF reading is shared with the dist check (also the build ID and debug link). |
| `check.py` | The dist check: `check.py <archive or dist directory> <triplet>` checks a dist without running it (the archive name and version, the layout, the README's line endings, Python and the Python packages, the libraries or DLLs, the build header, the crash reporting SDK's helper; for macOS the minimum versions, `Info.plist` and the app icon, the signatures and entitlements, and what is on the `.dmg`, which it opens on a Mac); with `--with-sentry`, the dist must have the helper; with `--symbols`, the symbols archive too. |
| `python_packages.py` | Installs the third-party Python packages (`pyproject.toml`'s dependencies, as pinned in `uv.lock`) into the dist's `Python/Packages/` (and, from `od-fs/Makefile`, a development build's `od-fs/Python/Packages`): fetches each pure-Python wheel with curl, checks its hash and unpacks it. |
| `macho.py` | Reads Mach-O files for the dist check's macOS checks, without macOS tools. |
| `codeview.py` | Reads the PDB's GUID, age and name from a Windows executable's debug directory, and the GUID and age from the PDB, for the dist check's check of the Windows symbols archive, without Windows tools. |
| `dmg.py` | Mounts a `.dmg` read-only with `hdiutil` (on a Mac), for the dist check and the smoke test. |
| `smoke.py` | The dist smoke test: `smoke.py <archive or dist directory> <triplet>` starts a Linux or macOS dist (a macOS one from its `.dmg`) with the built-in AROS ROM and checks that it runs (see the script). Run by hand, and by the dist workflow for Linux x86_64 and the macOS dists. |
| `png_reader.py` | Reads the PNG files of FS-UAE's GL grab, for the smoke test here, the WHDLoad smoke test and the compositor test (`od-fs/tests`). |
| `upload_symbols.py` | Uploads a dist's debug files (those of its symbols archive, and its executable and helper for their unwind information) to Sentry with `sentry-cli`, for the dists made with the crash reporting SDK: `upload_symbols.py <triplet>`, after `dist`; see [Crash reporting](../../Docs/Development/Crash%20reporting.md#debug-symbols-in-sentry). |
| `release_files.py` | Gathers the files of a GitHub release (the dist archives, the symbols archives and the source tarball) from a workflow run's artifacts and writes `SHA256SUMS`; with `--dev`, those of the `dev` pre-release (no symbols archives). |
| `draft-release` | Makes the draft GitHub Release for a tag with `gh`, or replaces the files of an existing draft. |
| `dev_release.py` | Replaces the files of the rolling `dev` pre-release with `gh`. |
| `FS-UAE.txt` | The readme of every dist. |
| `macos/` | The macOS entitlements, the `.dmg` settings (`settings.py`, for dmgbuild) and `signing-keychain`, which puts the signing certificate from the workflow's secrets into a temporary keychain. |
| `debian/` | The Debian packaging of the OBS packages, in the source tarball (`obs/obs-files.sh` writes the changelog). |
| `obs/` | The OBS scripts, in the source tarball: `obs-files.sh` (the files OBS fetches besides the tarball) and `obs-origin.sh` (the packages' origin). |
| `rpm/` | The RPM spec of the OBS packages, in the source tarball (`obs/obs-files.sh` sets its versions). |
| `flatpak/` | The Flatpak manifest, stale and not built. |

## Debug symbols

`assemble.sh` keeps the debug symbols of FS-UAE's executable (and of the crash reporting SDK's helper, in a dist with it) in a symbols archive next to the dist's archive, `FS-UAE_<version>_<triplet>_symbols.tar.xz`, not in the dist. What the archive is and where it is kept is in [Distributions.md](../../Docs/Development/Distributions.md#debug-symbols), and how to look up an address with it in [Crash reporting](../../Docs/Development/Crash%20reporting.md#debug-symbols-and-looking-up-addresses). The step is shared by the platforms:

- Each platform's part of `assemble.sh` puts its symbol files in `SYMBOLS_DIR` (`<base>/build/<triplet>/dist-symbols`), at their paths relative to the dist, before it strips the executable. On Linux, that is `FS-UAE.debug` (`objcopy --only-keep-debug --compress-debug-sections`, with `$OBJCOPY`, default `<triplet>-objcopy`), and the stripped executable gets a debug link to it (`objcopy --add-gnu-debuglink`). On macOS, it is `FS-UAE.app.dSYM` (`dsymutil`, with `$DSYMUTIL`, default `dsymutil`), next to where the app is on the `.dmg`; `dsymutil` reads the debug information from the object files in the build directory, which the executable's debug map names, so it runs before `strip` removes the map. With the crash reporting SDK, the helper's go there too: `Libs/<triplet>/sentry-crash.debug` on Linux, made in the same way, and `sentry-crash.dSYM` on macOS, which the env recipe made when it built the helper (`<env prefix>/bin/sentry-crash.dSYM`). On Windows, it is `Libs/<triplet>/FS-UAE.pdb`, which `build.sh` has the build link (configure's `--enable-pdb`: CodeView line tables, `-gline-tables-only -gcodeview`, and LLD's `--pdb` for FS-UAE's executable only), and which the executable names by its file name only; with the crash reporting SDK, also the helper's `Libs/<triplet>/sentry-crash.pdb`, which `od-fs/build/windows/extra-libs.sh` made next to the helper in the MinGW prefix.
- When `SYMBOLS_DIR` is not empty, the end of `assemble.sh` archives it and writes the archive's path to `dist-symbols.txt` in the build directory. `dist` then runs the dist check with `--symbols` (`check_symbols` in `check.py`, which fails for a platform it has no check for), and removes both archives when the check fails.
- The dist workflow's job reads `dist-symbols.txt` in its "Find the archive" step and keeps the archive in its "Keep the symbols" step, an artifact named for the file. The macOS job puts `matrix.artifact-prefix` in front of the name, as for the dist's archive, so that the symbols of an x86_64 dist made under Rosetta stay out of the release. `release_files.py` takes the symbols archives of the triplets in `SYMBOLS_TRIPLETS` for a tagged release (a missing one fails the release job) and leaves them out of the `dev` pre-release. `od-fs/tests/build/test_workflows.py` checks that the job of every triplet in `SYMBOLS_TRIPLETS` keeps its symbols.
- In official runs (`FSUAE_DIST_SENTRY` is `1`), each dist job then uploads the symbols directory and the dist's executable and helper to Sentry (`upload_symbols.py`, its "Upload the symbols to Sentry" step, the only step that gets the secret `SENTRY_AUTH_TOKEN`), which `test_workflows.py` checks too.

A platform that gets symbols adds its files to `SYMBOLS_DIR` in its part of `assemble.sh`, its check to `check_symbols`, its triplets to `SYMBOLS_TRIPLETS`, and the two workflow steps to its job.

## Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `FSUAE_DIST_BUILD` | `.build` | The base directory for the output (above). |
| `FSUAE_ENV_DIR` | `.build/env` | Where the env prefixes are (Linux and macOS; see `od-fs/build/env/scripts/paths.sh`). |
| `FSUAE_DIST_ORIGIN` | `Unofficial build` | Who makes the dist, for the build header. |
| `FSUAE_DIST_ENVIRONMENT` | The operating system, and the Docker or runner image | What the dist is made in, for the build header. |
| `FSUAE_DIST_SENTRY` | `0` | `1` makes the dist with the crash reporting SDK (configure's `--with-sentry`, from the env prefix, or for Windows from the MinGW prefix) and its helper next to the executable, which the dist check then requires (`--with-sentry`). The dist workflow sets it for official builds only ([Distributions.md](../../Docs/Development/Distributions.md#crash-reporting)). |
| `FSUAE_DIST_SENTRY_DSN` | - | The DSN the crash reports are for (configure's `--with-sentry-dsn`), with `FSUAE_DIST_SENTRY=1`; without it, FS-UAE does not start the SDK, and `dist` warns. The dist workflow takes it from the repository variable `SENTRY_DSN`. |
| `FSUAE_MACOS_SIGNING` | `auto` | Whether macOS dists are signed and notarized: `auto` (when the credentials are there), `required` or `off`. |
| `NOTARYTOOL_APPLE_ID`, `NOTARYTOOL_PASSWORD`, `NOTARYTOOL_TEAM_ID` | - | The notarization credentials (with the Developer ID certificate in a keychain). |
| `FSUAE_MACOS_KEYCHAIN` | the keychain search list | The keychain with the signing certificate (set by `macos/signing-keychain`). |
| `ACTOOL` | `xcrun actool` | The `actool` the build compiles the macOS app icon with, which must be Xcode 26's or newer (see `od-fs/build/macos/app-icon.sh`). |
| `FSUAE_APP_ICON_DIR` | - | A directory with the macOS app icon already made (`Assets.car` and `FS-UAE.icns`, by `od-fs/build/macos/app-icon.sh`), which the build copies instead of running `actool`. The dist workflow makes the icon on a macOS 26 runner (the `macos-icon` job) and sets it for the macOS dists, since Xcode 26's `actool` crashes on the macOS 15 runners. |

The Docker wrappers (`od-fs/build/linux/docker-run`, `od-fs/build/windows/crossbuild/docker-run`) pass `FSUAE_DIST_BUILD`, `FSUAE_DIST_ORIGIN`, `FSUAE_DIST_ENVIRONMENT`, `FSUAE_DIST_SENTRY` and `FSUAE_DIST_SENTRY_DSN` on to the container, and the Linux one `FSUAE_ENV_DIR` too.
