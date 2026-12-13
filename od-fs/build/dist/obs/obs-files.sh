#!/bin/sh
#
# Makes the files the OBS package fs-uae-5 is built from, besides the source tarball itself, from a
# source tarball (fs-uae-<version>.tar.gz, make dist), with the packaging in it (the Debian
# packaging in od-fs/build/dist/debian and the RPM spec in od-fs/build/dist/rpm).
#
# Usage: od-fs/build/dist/obs/obs-files.sh <source tarball> <output directory>
#
# The files, small, with names without the version, which the dist workflow puts in the GitHub
# release (and the dev pre-release) next to the source tarball:
#
# - fs-uae-5.spec, from rpm/fs-uae.spec, with the package version (the version with "~" for "-", so
#   that a development version sorts before its release), the version and the tag of the release:
#   its Source0 is the URL of the tarball in that release.
# - fs-uae-5.dsc, for OBS's debtransform, without a list of files: DEBTRANSFORM-TAR names the
#   source tarball and DEBTRANSFORM-FILES-TAR the debian folder, and debtransform makes the Debian
#   source package from them when OBS builds (fs-uae-5_<package version>.orig.tar.gz and
#   .debian.tar.gz).
# - debian.tar.xz, the debian folder: od-fs/build/dist/debian, with a changelog entry for the package version,
#   dated now (dpkg-buildpackage sets SOURCE_DATE_EPOCH from it, which is the build date FS-UAE
#   shows). The name matters: OBS runs debtransform only when a source file's name starts with
#   "debian.".
#
# The OBS package fetches the three files with its source services (download_url) and the tarball
# named in the spec (download_files), when the dist workflow triggers them (see
# od-fs/Docs/Development/Distributions.md, "OBS packages"). Needs tar, gzip, xz and dpkg-dev.

set -e

if [ $# -ne 2 ]; then
    echo "Usage: $0 <source tarball> <output directory>" >&2
    exit 2
fi
TARBALL_NAME="$(basename "$1")"
TARBALL="$(cd "$(dirname "$1")" && pwd)/$TARBALL_NAME"
mkdir -p "$2"
OUTPUT_DIR="$(cd "$2" && pwd)"

WORK_DIR="$(mktemp -d)"
trap 'rm -Rf "$WORK_DIR"' EXIT
cd "$WORK_DIR"
tar xzf "$TARBALL"
# The tarball has the one folder fs-uae-<version>, with the version in .tarball-version. (The
# version only has letters, digits and ".+-", so the package version is a valid Debian upstream
# version and RPM version.)
SOURCE_DIR="$(ls)"
VERSION="$(cat "$SOURCE_DIR/.tarball-version")"
PACKAGE_VERSION="$(echo "$VERSION" | tr - '~')"
case "$VERSION" in
    *-*) RELEASE_TAG=dev ;;
    *) RELEASE_TAG="v$VERSION" ;;
esac
DIST_DIR="$SOURCE_DIR/od-fs/build/dist"

mkdir -p "$SOURCE_DIR/debian/source"
for name in compat control copyright rules source/format; do
    cp "$DIST_DIR/debian/$name" "$SOURCE_DIR/debian/$name"
done
cat > "$SOURCE_DIR/debian/changelog" << END
fs-uae-5 ($PACKAGE_VERSION-0) unstable; urgency=low

  * FS-UAE $VERSION.

 -- Frode Solheim <frode@fs-uae.net>  $(date -R)
END

# dpkg-source writes the .dsc's fields from debian/ (without running debian/rules, so no build
# dependencies are needed); the files it lists are left out, since debtransform makes them.
ln -s "$TARBALL" "fs-uae-5_$PACKAGE_VERSION.orig.tar.gz"
dpkg-source -b "$SOURCE_DIR" > /dev/null
awk '
    /^(Files|Checksums-[A-Za-z0-9]+):/ { skip = 1; next }
    skip && /^ / { next }
    { skip = 0; print }
    END {
        print "DEBTRANSFORM-TAR: " tarball
        print "DEBTRANSFORM-FILES-TAR: debian.tar.xz"
    }
' tarball="$TARBALL_NAME" "fs-uae-5_$PACKAGE_VERSION-0.dsc" > "$OUTPUT_DIR/fs-uae-5.dsc"

(cd "$SOURCE_DIR" && tar cfJ "$OUTPUT_DIR/debian.tar.xz" debian)
sed -e "s/^%define version .*/%define version $PACKAGE_VERSION/" \
    -e "s/^%define unmangled_version .*/%define unmangled_version $VERSION/" \
    -e "s/^%define release_tag .*/%define release_tag $RELEASE_TAG/" \
    "$DIST_DIR/rpm/fs-uae.spec" > "$OUTPUT_DIR/fs-uae-5.spec"
echo "Made fs-uae-5.spec, fs-uae-5.dsc and debian.tar.xz for $TARBALL_NAME ($PACKAGE_VERSION)" \
    "in $OUTPUT_DIR"
