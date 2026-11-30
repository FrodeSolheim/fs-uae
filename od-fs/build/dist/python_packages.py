#!/usr/bin/env python3
"""Installs the Python packages the dists bundle into a directory, as pinned in uv.lock.

Usage: python_packages.py --cache DIR <uv.lock> <directory>

The packages are the project's dependencies in pyproject.toml (not its development dependencies)
and theirs, at the versions uv.lock pins. Each must be pure Python: its py3-none-any wheel is
fetched with curl (into the cache directory, where a wheel with the right hash is used again),
checked against uv.lock's SHA-256, and unpacked into the directory, which is emptied first. The
packages' .dist-info directories, with their licences, are kept. Byte-compiling is the caller's
(assemble.sh).

Only the Python standard library is used (3.11 or later, for tomllib).
"""

import argparse
import hashlib
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path
from typing import Any

PURE_WHEEL_TAGS = ("-py3-none-any.whl", "-py2.py3-none-any.whl")


class PackageError(Exception):
    pass


def bundled_packages(lock: dict[str, Any]) -> list[dict[str, Any]]:
    """The packages in uv.lock that the project depends on at run time, directly or not."""
    packages = {package["name"]: package for package in lock["package"]}
    roots = [p for p in lock["package"] if "virtual" in p.get("source", {})]
    if len(roots) != 1:
        raise PackageError("uv.lock has no single project (a package with a virtual source)")
    wanted: list[str] = []
    pending = [dependency["name"] for dependency in roots[0].get("dependencies", [])]
    while pending:
        name = pending.pop(0)
        if name in wanted:
            continue
        if name not in packages:
            raise PackageError(f"{name}: not in uv.lock")
        wanted.append(name)
        pending += [dependency["name"] for dependency in packages[name].get("dependencies", [])]
    return [packages[name] for name in sorted(wanted)]


def pure_wheel(package: dict[str, Any]) -> tuple[str, str]:
    """The URL and SHA-256 of the package's pure-Python wheel."""
    for wheel in package.get("wheels", []):
        if wheel["url"].endswith(PURE_WHEEL_TAGS):
            algorithm, _, digest = wheel["hash"].partition(":")
            if algorithm != "sha256":
                raise PackageError(f"{wheel['url']}: not a SHA-256 hash in uv.lock")
            return wheel["url"], digest
    raise PackageError(f"{package['name']}: no pure-Python wheel (py3-none-any) in uv.lock")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(url: str, digest: str, cache_dir: Path) -> Path:
    """The wheel at url in the cache directory, fetched unless it is there with the right hash."""
    path = cache_dir / url.rsplit("/", 1)[-1]
    if path.is_file() and sha256(path) == digest:
        return path
    cache_dir.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    subprocess.run(["curl", "-fsSL", "--retry", "3", "-o", str(partial), url], check=True)
    if sha256(partial) != digest:
        partial.unlink()
        raise PackageError(f"{path.name}: the hash is not the one in uv.lock")
    partial.replace(path)
    return path


def install(lock_path: Path, dest: Path, cache_dir: Path) -> None:
    with lock_path.open("rb") as f:
        lock = tomllib.load(f)
    wheels = []
    for package in bundled_packages(lock):
        url, digest = pure_wheel(package)
        wheel = fetch(url, digest, cache_dir)
        with zipfile.ZipFile(wheel) as zf:
            tops = {name.split("/")[0] for name in zf.namelist()}
        data_dirs = sorted(top for top in tops if top.endswith(".data"))
        if data_dirs:
            raise PackageError(f"{wheel.name}: has {', '.join(data_dirs)}, which is not unpacked")
        wheels.append((package, wheel))
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for package, wheel in wheels:
        with zipfile.ZipFile(wheel) as zf:
            zf.extractall(dest)
        print(f"{package['name']} {package['version']}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--cache", type=Path, required=True, help="directory for the fetched wheels"
    )
    parser.add_argument("lock", type=Path, help="uv.lock")
    parser.add_argument("dest", type=Path, help="the directory to install the packages into")
    args = parser.parse_args()
    try:
        install(args.lock, args.dest, args.cache)
    except (PackageError, subprocess.CalledProcessError) as e:
        print(f"python_packages.py: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
