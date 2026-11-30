# shellcheck shell=sh
# Building libmpeg2 (CD32 FMV) and PortMidi (serial MIDI), which have been removed from MSYS2, and
# sentry-native (crash reports, configure's --with-sentry), which MSYS2 does not have, from source
# (same sources and versions as od-fs/build/env/packages). Sourced by
# od-fs/build/windows/crossbuild/quasi-msys2.sh (the cross-build) and od-fs/build/prepare (native
# MSYS2), which both run install_extra_libs, so that they get the same versions and options (POSIX
# sh).

LIBMPEG2_URL=https://fs-uae.net/files/libmpeg2-0.5.1.tar.gz
LIBMPEG2_SHA256=dee22e893cb5fc2b2b6ebd60b88478ab8556cb3b93f9a0d7ce8f3b61851871d4
PORTMIDI_URL=https://github.com/PortMidi/portmidi/archive/refs/tags/v2.0.8.tar.gz
PORTMIDI_SHA256=f21201d4cc233638d7bb6ee29ee6dece54f6c9c1aeb7989bc978001caaf2f666
SENTRY_NATIVE_VERSION=0.17.7
SENTRY_NATIVE_URL=https://github.com/getsentry/sentry-native/archive/refs/tags/$SENTRY_NATIVE_VERSION.tar.gz
SENTRY_NATIVE_SHA256=226057ae3293b1b02ab3872c323324a056a98df0cee395680ee87344d0ee52c2
SENTRY_NATIVE_DEBUG_FLAGS="-gline-tables-only -gcodeview"
SENTRY_NATIVE_PDB_LDFLAGS="-Wl,--pdb=sentry-crash.pdb -Wl,-Xlink=-pdbaltpath:%_PDB%"

# Download URL ($1) to file ($2) and verify its SHA-256 checksum ($3).
download() {
    if command -v curl >/dev/null 2>&1; then
        curl -fL --retry 3 -o "$2" "$1"
    else
        wget -O "$2" "$1"
    fi
    echo "$3  $2" | sha256sum -c -
}

# Run a command in a new temporary directory, which is removed afterwards. The command runs in a
# subshell with set -e, so a failing step in one of the build functions below stops it (do not call
# this as an if/&&/|| condition, which disables set -e).
in_temp_dir() {
    temp_dir=$(mktemp -d)
    (
        trap 'rm -Rf "$temp_dir"' EXIT
        set -e
        cd "$temp_dir"
        "$@"
    )
}

# The linker flags for libmpeg2: no link time in the DLLs, so that they are the same in every build
# with the same compiler. FS-UAE 3 and FS-UAE 5 both bundle libmpeg2-0.dll and libmpeg2convert-0.dll
# in Libs/x86_64-w64-mingw32, and FS-UAE Suite installs them in one folder, which needs the files
# to be identical (as the MSYS2 DLLs are). GNU ld and LLD both know the option.
LIBMPEG2_LDFLAGS="-Wl,--no-insert-timestamp"

# Build and install libmpeg2. $1 is the configure prefix; extra arguments are passed to configure.
# Installs into $DESTDIR (if set) + prefix.
# The 2008 autotools files do not know newer platforms (or newer libtool), so regenerate them.
build_libmpeg2() {
    prefix="$1"
    shift
    download "$LIBMPEG2_URL" libmpeg2-0.5.1.tar.gz "$LIBMPEG2_SHA256"
    tar xf libmpeg2-0.5.1.tar.gz
    cd libmpeg2-0.5.1
    autoreconf -fi
    # Using -std=gnu89 to avoid some inline problems causing linker errors
    ./configure --prefix="$prefix" "$@" CFLAGS="-std=gnu89 -O2" \
        LDFLAGS="${LDFLAGS:+$LDFLAGS }$LIBMPEG2_LDFLAGS"
    make -C libmpeg2
    make -C libmpeg2 install
    make -C include install
}

# Build and install PortMidi. Arguments are passed to cmake. Installs into $DESTDIR (if set) +
# install prefix.
build_portmidi() {
    download "$PORTMIDI_URL" portmidi-2.0.8.tar.gz "$PORTMIDI_SHA256"
    tar xf portmidi-2.0.8.tar.gz
    cd portmidi-2.0.8
    CFLAGS="-Wno-incompatible-pointer-types" cmake -S . -B build "$@" -DCMAKE_BUILD_TYPE=Release
    cmake --build build
    cmake --install build
}

# Build and install sentry-native, as the env recipe does (od-fs/build/env/packages/sentry-native):
# static, the native backend, no transport of its own, optimized. $1 is the install prefix; further
# arguments are passed to cmake. Installs include/sentry.h, lib/libsentry.a, bin/sentry-crash.exe
# (the helper) and bin/sentry-wer.dll (which the dists leave out) into $DESTDIR (if set) + prefix.
# As FS-UAE's dist builds (configure's --enable-pdb), it has CodeView line tables instead of DWARF
# debug information, so that FS-UAE.pdb also covers the SDK's code, and the helper gets a PDB of its
# own, bin/sentry-crash.pdb, which the helper names by its file name only (Clang and LLD).
build_sentry_native() {
    sentry_native_prefix="$1"
    shift
    download "$SENTRY_NATIVE_URL" "sentry-native-$SENTRY_NATIVE_VERSION.tar.gz" \
        "$SENTRY_NATIVE_SHA256"
    tar xf "sentry-native-$SENTRY_NATIVE_VERSION.tar.gz"
    cd "sentry-native-$SENTRY_NATIVE_VERSION"
    cmake -S . -B build "$@" -DCMAKE_INSTALL_PREFIX="$sentry_native_prefix" \
        -DCMAKE_BUILD_TYPE=RelWithDebInfo \
        -DCMAKE_C_FLAGS_RELWITHDEBINFO="-O2 -DNDEBUG $SENTRY_NATIVE_DEBUG_FLAGS" \
        -DCMAKE_CXX_FLAGS_RELWITHDEBINFO="-O2 -DNDEBUG $SENTRY_NATIVE_DEBUG_FLAGS" \
        -DCMAKE_EXE_LINKER_FLAGS="$SENTRY_NATIVE_PDB_LDFLAGS" \
        -DSENTRY_BUILD_SHARED_LIBS=OFF -DSENTRY_BACKEND=native -DSENTRY_TRANSPORT=none \
        -DSENTRY_BUILD_TESTS=OFF -DSENTRY_BUILD_EXAMPLES=OFF
    cmake --build build
    cmake --install build
    cp build/sentry-crash.pdb "$DESTDIR$sentry_native_prefix/bin/sentry-crash.pdb"
}

# The versions of libmpeg2, PortMidi and sentry-native (and libmpeg2's linker flags), as written to
# the stamp file that install_extra_libs writes when it has installed them.
extra_libs_versions() {
    echo "libmpeg2 $LIBMPEG2_URL $LIBMPEG2_SHA256 $LIBMPEG2_LDFLAGS"
    echo "portmidi $PORTMIDI_URL $PORTMIDI_SHA256"
    echo "sentry-native $SENTRY_NATIVE_URL $SENTRY_NATIVE_SHA256 $SENTRY_NATIVE_DEBUG_FLAGS" \
        "$SENTRY_NATIVE_PDB_LDFLAGS"
}

# Succeeds when install_extra_libs has installed these versions of the libraries into DESTDIR $1
# and prefix $2 (see install_extra_libs).
extra_libs_installed() {
    [ "$(cat "$1$2/lib/fs-uae-extra-libs.txt" 2> /dev/null)" = "$(extra_libs_versions)" ]
}

# Builds and installs libmpeg2, PortMidi and sentry-native for Windows, unless these versions are
# installed already (extra_libs_installed). Builds them all again when they are not, so that copies
# built otherwise (by an earlier prepare, with GCC) are replaced. The compiler comes from the
# environment (CC, CXX, LDFLAGS and so on), the cross-build's or native MSYS2's.
#
#   $1  The host triplet (x86_64-w64-mingw32)
#   $2  DESTDIR to install into, or empty. The cross-build builds with prefix /mingw64, like the
#       MSYS2 packages, and installs into its quasi-msys2 root.
#   $3  The prefix (/mingw64)
#   Further arguments are passed to cmake (for PortMidi and sentry-native), such as the
#   cross-build's toolchain file.
install_extra_libs() {
    extra_libs_host="$1"
    extra_libs_destdir="$2"
    extra_libs_prefix="$3"
    shift 3
    if extra_libs_installed "$extra_libs_destdir" "$extra_libs_prefix"; then
        return 0
    fi
    echo
    echo "Building libmpeg2..."
    (
        export DESTDIR="$extra_libs_destdir"
        in_temp_dir build_libmpeg2 "$extra_libs_prefix" --host="$extra_libs_host"
    )
    echo
    echo "Building PortMidi..."
    (
        export DESTDIR="$extra_libs_destdir"
        in_temp_dir build_portmidi -G Ninja "$@" -DCMAKE_INSTALL_PREFIX="$extra_libs_prefix"
    )
    echo
    echo "Building sentry-native..."
    (
        export DESTDIR="$extra_libs_destdir"
        in_temp_dir build_sentry_native "$extra_libs_prefix" -G Ninja "$@"
    )
    extra_libs_versions > "$extra_libs_destdir$extra_libs_prefix/lib/fs-uae-extra-libs.txt"
}
