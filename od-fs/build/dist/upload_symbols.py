#!/usr/bin/env python3
"""Uploads the debug files of a dist made with the crash reporting SDK to Sentry, so that its crash
reports get function names and lines.

Usage: upload_symbols.py <triplet>

Run after the dist entry script (dist, in this directory) has made the dist for the triplet, in the
same base directory (FSUAE_DIST_BUILD, default .build). It uploads, with sentry-cli debug-files
upload, the debug files in the symbols archive's directory (build/<triplet>/dist-symbols: the debug
file, dSYM or PDB of the executable and of the helper), and from the dist (dist/<triplet>) FS-UAE's
executable and the helper, which have the unwind information (.eh_frame, __unwind_info, .pdata) that
the debug files lack, which Sentry needs to walk a stack from a memory dump. The bundled libraries
and Python's extension modules are not uploaded. sentry-cli finds the debug files by their contents
and skips those the project already has.

The upload is for the Sentry project of the DSN the dist reports to (FSUAE_DIST_SENTRY_DSN, the
number at the end of its path), or for SENTRY_PROJECT when that is set, with the auth token in
SENTRY_AUTH_TOKEN (an organization token, which also names the organization and its region; or
another token with SENTRY_ORG). Without a token, or without a DSN (and SENTRY_PROJECT), it warns
(and in a GitHub Actions job, shows the warning on the run's summary page) and uploads nothing: a
dist without a DSN reports to no project.

sentry-cli is SENTRY_CLI when that is set, otherwise the release SENTRY_CLI_VERSION, downloaded
into <base>/tools and checked against its SHA-256. The dist workflow (.github/workflows/dist.yml)
runs this in the dist jobs of official runs; see od-fs/Docs/Development/Releasing.md for uploading
by hand. It also runs on a Mac before the env prefix's Python is set up, so it must work with the
macOS system Python (3.9).
"""

from __future__ import annotations

import hashlib
import os
import platform
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[3]

SENTRY_CLI_VERSION = "3.8.2"
# The release's file for each platform (system, machine), and its SHA-256 (from the release).
SENTRY_CLI_FILES = {
    ("Linux", "x86_64"): (
        "sentry-cli-Linux-x86_64",
        "c958865f9d4000183509ea21b1f04925d5390de6d8d87386b9e69f2b305070c3",
    ),
    ("Linux", "aarch64"): (
        "sentry-cli-Linux-aarch64",
        "b6e49fca868a36d20da2ada1832a0ce2f9ac7012c128207518b09d6b6c991f4d",
    ),
    ("Darwin", "arm64"): (
        "sentry-cli-Darwin-universal",
        "2d1b118fa46960ba5e8e0cca9a6e197366905776a0ddc5a89c7d05a3908b77db",
    ),
    ("Darwin", "x86_64"): (
        "sentry-cli-Darwin-universal",
        "2d1b118fa46960ba5e8e0cca9a6e197366905776a0ddc5a89c7d05a3908b77db",
    ),
}


class UploadError(Exception):
    pass


def programs(triplet: str) -> list[str]:
    """FS-UAE's executable (on Windows the real one, which the proxy at the top runs) and the
    helper, sentry-crash, next to it, as paths in the dist (as od-fs/build/dist/check.py has
    them)."""
    if "-linux-" in triplet:
        return ["FS-UAE", f"Libs/{triplet}/sentry-crash"]
    if triplet.endswith("-w64-mingw32"):
        return [f"Libs/{triplet}/FS-UAE.exe", f"Libs/{triplet}/sentry-crash.exe"]
    if triplet.endswith("-apple-darwin"):
        return ["FS-UAE.app/Contents/MacOS/FS-UAE", "FS-UAE.app/Contents/MacOS/sentry-crash"]
    raise UploadError(f"Not a dist's triplet: {triplet}")


def base_dir() -> Path:
    base = Path(os.environ.get("FSUAE_DIST_BUILD") or ".build")
    return base if base.is_absolute() else PROJECT_DIR / base


def warn(message: str) -> None:
    print(f"Warning: {message}", file=sys.stderr)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::warning::{message}")


def project() -> str:
    """The Sentry project to upload to: SENTRY_PROJECT, or the project ID at the end of the DSN."""
    if os.environ.get("SENTRY_PROJECT"):
        return os.environ["SENTRY_PROJECT"]
    dsn = os.environ.get("FSUAE_DIST_SENTRY_DSN", "")
    project_id = urllib.parse.urlsplit(dsn).path.rstrip("/").rpartition("/")[2]
    if not project_id.isdigit():
        raise UploadError(
            "No Sentry project: set SENTRY_PROJECT, or FSUAE_DIST_SENTRY_DSN to the dist's DSN"
        )
    return project_id


def sentry_cli(tools_dir: Path) -> Path:
    """SENTRY_CLI, or the pinned release, downloaded into tools_dir once."""
    if os.environ.get("SENTRY_CLI"):
        return Path(os.environ["SENTRY_CLI"])
    key = (platform.system(), platform.machine())
    if key not in SENTRY_CLI_FILES:
        raise UploadError(f"No sentry-cli for {key[0]} {key[1]}: set SENTRY_CLI")
    name, sha256 = SENTRY_CLI_FILES[key]
    path = tools_dir / f"sentry-cli-{SENTRY_CLI_VERSION}"
    if path.exists():
        return path
    url = f"https://github.com/getsentry/sentry-cli/releases/download/{SENTRY_CLI_VERSION}/{name}"
    print(f"Downloading {url}")
    with urllib.request.urlopen(url, timeout=300) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise UploadError(f"{url} does not have the expected SHA-256 ({sha256})")
    tools_dir.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(data)
    temp.chmod(0o755)
    temp.replace(path)
    return path


def upload(triplet: str) -> int:
    base = base_dir()
    symbols_dir = base / "build" / triplet / "dist-symbols"
    dist_dir = base / "dist" / triplet
    for path in [symbols_dir, dist_dir]:
        if not path.is_dir() or not any(path.iterdir()):
            raise UploadError(f"{path} is missing or empty (make the dist first)")
    executable, helper = (dist_dir / program for program in programs(triplet))
    if not executable.is_file():
        raise UploadError(f"{executable} is missing (make the dist first)")
    # A dist with the SDK has the helper; without it, the executable alone.
    files = [executable] + ([helper] if helper.is_file() else [])
    if not os.environ.get("SENTRY_AUTH_TOKEN"):
        warn(
            f"SENTRY_AUTH_TOKEN is not set: the debug files of the {triplet} dist are not uploaded"
        )
        return 0
    if not os.environ.get("SENTRY_PROJECT") and not os.environ.get("FSUAE_DIST_SENTRY_DSN"):
        warn(
            "FSUAE_DIST_SENTRY_DSN is empty (is the repository variable SENTRY_DSN set?): the "
            f"debug files of the {triplet} dist are not uploaded"
        )
        return 0
    args = ["debug-files", "upload", "--wait", "--project", project()]
    paths = [str(path) for path in [symbols_dir, *files]]
    command = [str(sentry_cli(base / "tools")), *args, *paths]
    return subprocess.run(command).returncode


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    try:
        return upload(sys.argv[1])
    except UploadError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
