#!/bin/sh
#
# Makes the macOS app icon from the icon masters in od-fs/icon: the Icon Composer document
# FS-UAE.icon (od-fs/icon/make_icons.py --icon-only), compiled with actool into Assets.car
# (the icon macOS 26 and later show, CFBundleIconName in Info.plist) and FS-UAE.icns (a flattened
# copy for older macOS, CFBundleIconFile). The build (Makefile.am) runs it on macOS and puts both in
# od-fs/build/macos in the build directory, where the thin app (macos-thin-app.sh) and the dists
# (dist/assemble.sh) copy them from.
#
# actool compiles .icon documents from Xcode 26 on; Xcode's command line tools alone have no actool.
# ACTOOL is the command (default: xcrun actool), for example
# ACTOOL="env DEVELOPER_DIR=/Applications/Xcode_26.1.app/Contents/Developer xcrun actool" to use
# Xcode 26 for the icon while the build uses another Xcode. PYTHON is the Python to run
# make_icons.py with (default: python3), and MACOSX_DEPLOYMENT_TARGET the minimum macOS version
# (default: 10.13, as in od-fs/configure).
#
# FSUAE_APP_ICON_DIR names a directory with Assets.car and FS-UAE.icns already made by this script
# from the same masters, which are copied instead, without actool. The dist workflow makes them on
# a macOS 26 runner, since Xcode 26's actool crashes on the macOS 15 runners the dists are made on.
#
# Usage: app-icon.sh <source directory> <output directory>

# actool writes both Assets.car and FS-UAE.icns with these arguments (checked on a Mac). macOS 10.13
# and later take the icon from Assets.car (CFBundleIconName), which has every size from 16 to 1024
# px. The .icns is for tools that do not read Assets.car, such as dmgbuild's volume icon, and has
# only 16, 32, 128 and 256 px, actool's default (--standalone-icon-behavior all would give it every
# size, at the cost of a bigger app).
# REVIEW: Check that Assets.car has the icon named FS-UAE (xcrun assetutil --info), and how
# FS-UAE.icns looks on macOS 10.13-15.

set -e

if [ $# -ne 2 ]; then
    echo "Usage: $0 <source directory> <output directory>" >&2
    exit 2
fi

SRC_DIR="$1"
OUT_DIR="$2"
NAME=FS-UAE

if [ -n "$FSUAE_APP_ICON_DIR" ]; then
    for file in Assets.car "$NAME.icns"; do
        if [ ! -f "$FSUAE_APP_ICON_DIR/$file" ]; then
            echo "Error: no $file in FSUAE_APP_ICON_DIR ($FSUAE_APP_ICON_DIR)" >&2
            exit 1
        fi
    done
    echo "Copying the app icon from $FSUAE_APP_ICON_DIR"
    mkdir -p "$OUT_DIR"
    cp "$FSUAE_APP_ICON_DIR/$NAME.icns" "$OUT_DIR/$NAME.icns"
    # Last, since the build checks Assets.car's time to see if the icon is up to date.
    cp "$FSUAE_APP_ICON_DIR/Assets.car" "$OUT_DIR/Assets.car"
    exit 0
fi

ACTOOL="${ACTOOL:-xcrun actool}"
ICON_DIR="$SRC_DIR/od-fs/icon"

# The major version, from the "short-bundle-version: 26.1" line.
# shellcheck disable=SC2086 # Unquoted $ACTOOL, a command with arguments.
version="$($ACTOOL --version --output-format human-readable-text 2> /dev/null |
    sed -n 's/^ *short-bundle-version: *\([0-9]*\).*/\1/p')" || version=""
if [ -z "$version" ] || [ "$version" -lt 26 ]; then
    echo "Error: the macOS app icon needs actool from Xcode 26 or later (found:" \
        "${version:+actool $version}${version:-no actool} with $ACTOOL). Install Xcode 26," \
        "select it with xcode-select, or set ACTOOL (see od-fs/build/macos/app-icon.sh)" >&2
    exit 1
fi

WORK_DIR="$OUT_DIR/app-icon.tmp"
rm -rf "$WORK_DIR"
mkdir -p "$WORK_DIR/compiled"
"${PYTHON:-python3}" "$ICON_DIR/make_icons.py" --icon-only \
    --master "$ICON_DIR/fs-uae-square.svg" --mark "$ICON_DIR/fs-uae-mark.svg" \
    --app-icon "$ICON_DIR/icon.json" --out "$WORK_DIR"

# shellcheck disable=SC2086 # Unquoted $ACTOOL, a command with arguments.
$ACTOOL "$WORK_DIR/$NAME.icon" --compile "$WORK_DIR/compiled" \
    --output-format human-readable-text --notices --warnings --errors \
    --output-partial-info-plist "$WORK_DIR/partial-info.plist" \
    --app-icon "$NAME" --include-all-app-icons \
    --enable-on-demand-resources NO --development-region en \
    --target-device mac --platform macosx \
    --minimum-deployment-target "${MACOSX_DEPLOYMENT_TARGET:-10.13}" < /dev/null

for file in Assets.car "$NAME.icns"; do
    if [ ! -f "$WORK_DIR/compiled/$file" ]; then
        echo "Error: actool did not write $file (in $WORK_DIR/compiled)" >&2
        exit 1
    fi
done
mv "$WORK_DIR/compiled/$NAME.icns" "$OUT_DIR/$NAME.icns"
# Last, since the build checks Assets.car's time to see if the icon is up to date.
mv "$WORK_DIR/compiled/Assets.car" "$OUT_DIR/Assets.car"
rm -rf "$WORK_DIR"
