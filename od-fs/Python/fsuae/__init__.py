import os

version = os.environ.get("FSAPP_PACKAGE_VERSION", "0.0.0")
# Who made the build (FSUAE_BUILD_ORIGIN in configure.ac, set by main in fs/uae/main.cpp).
origin = os.environ.get("FSAPP_PACKAGE_ORIGIN", "Unofficial build")
# The development stage the title bar shows after the name, such as "alpha", or "" for none
# (FSUAE_PRERELEASE in configure.ac, set by main in fs/uae/main.cpp).
prerelease = os.environ.get("FSAPP_PACKAGE_PRERELEASE", "")

# The last year of FS-UAE's copyright, as the About window shows it: updated by hand (release
# versions have no date in them), together with the copyright in od-fs/build/macos/Info.plist.in.
copyright_year = 2026

copyright = f"""\
Copyright 2011–{copyright_year} Frode Solheim and others. Licensed under GPLv2."""

about_full = """\
This program is free software; you can redistribute it and/or \
modify it under the terms of the GNU General Public License \
as published by the Free Software Foundation; either version 2 \
of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, \
but WITHOUT ANY WARRANTY; without even the implied warranty of \
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the \
GNU General Public License for more details.

FS-UAE is based on WinUAE \u00a9 1999-2026 Toni Wilen, Mathias Ortmann, \
Brian King and contributors, and E-UAE \u00a9 2003-2007 Richard Drummond. \
WinUAE and E-UAE are based on the original UAE \u00a9 1995-2002 Bernd Schmidt \
and contributors."""
