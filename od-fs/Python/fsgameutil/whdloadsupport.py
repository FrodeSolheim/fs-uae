"""WHDLoad support archives: the unchanged archives the WHDLoad support files of a launch come from,
found in the resource roots or downloaded, and the support files read from them.

The support archives are a WHDLoad release archive (`C/WHDLoad`), `skick346.lha` (the Kickstart
relocation tables), `xpk_User.lha` (the XPK libraries) and `jst.lha` (`OSEmu.400`). They are kept
as their original sites publish them, in `WHDLoad/` in a resource root (see `resources.py`), and the
support files are read from them for every launch.

Getting them is two steps: `ensure_support_archives` finds or downloads the archives a launch needs
(it may use the network), and `read_support_files` reads the support files from them (it does not).
Both block. The network transfer is the caller's: a `Fetch` function, or None when offline.
"""

import hashlib
import io
import os
import re
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol

from .lzx import LzxFile
from .resources import find_resource

# The support archives' folder in a resource root.
RESOURCE_DIR = "WHDLoad"

MIRROR_URL = "https://files.fs-uae.net/Resources/WHDLoad/"
WHDLOAD_CURRENT_URL = "https://whdload.de/whdload/"
WHDLOAD_OLD_URL = "https://whdload.de/whdload/old-whdload/"

PARTIAL_SUFFIX = ".partial"
# Partial downloads older than this are left over from an earlier run, and removed.
PARTIAL_MAX_AGE = 24 * 60 * 60

_VERSION = re.compile(r"^(\d+)\.(\d+)$")
_RELEASE_ARCHIVE = re.compile(r"^WHDLoad_(\d+)\.(\d+)(?:_usr|_dev)?\.(?:lzx|lha)$", re.IGNORECASE)


@dataclass(frozen=True)
class WHDLoadVersion:
    version: str
    # The WHDLoad release archive's name on whdload.de.
    archive: str
    # SHA-1 of its `C/WHDLoad`.
    sha1: str


@dataclass(frozen=True)
class SupportFile:
    # Its path on the WHDLoad hard drive.
    drive_path: str
    # Its path in the archive, compared without case. With `anywhere`, the one member whose path
    # ends with it.
    member: str
    # None: checked by the archive's CRC only.
    sha1: str | None
    anywhere: bool = False


@dataclass(frozen=True)
class SupportArchive:
    name: str
    # The original sites' URLs, in the order they are tried (after the mirror).
    urls: tuple[str, ...]
    files: tuple[SupportFile, ...]


@dataclass(frozen=True)
class SupportTable:
    """What the support archives are and where they come from. `DEFAULT_TABLE` is the real one."""

    # The known WHDLoad versions, oldest first. The newest is the current release on whdload.de.
    versions: tuple[WHDLoadVersion, ...]
    # The support archives every launch needs besides the WHDLoad release archive.
    archives: tuple[SupportArchive, ...]
    mirror_url: str = MIRROR_URL
    whdload_current_url: str = WHDLOAD_CURRENT_URL
    whdload_old_url: str = WHDLOAD_OLD_URL
    # The versions offered to choose from (`listed_versions`): this one and the newer ones, and
    # `also_listed`.
    listed_from: str = "0.0"
    also_listed: tuple[str, ...] = ()
    # The version a launch uses when neither its configuration nor the user chooses one.
    default_version: str = ""


def _xpk_library(name: str, sha1: str) -> SupportFile:
    return SupportFile(f"Libs/compressors/{name}", f"xpk_User/Libs/compressors/{name}", sha1)


def _relocation_table(name: str, sha1: str) -> SupportFile:
    return SupportFile(f"Devs/Kickstarts/{name}", f"Kickstarts/{name}", sha1)


DEFAULT_TABLE = SupportTable(
    versions=(
        WHDLoadVersion("0.041", "WHDLoad_00.041.lha", "b3f9378e9b6ea210e9a30d43a3cfa815896040c1"),
        WHDLoadVersion("0.088", "WHDLoad_00.088.lha", "c40237f405e957e5581a2b45c71c00663e42d12b"),
        WHDLoadVersion("0.163", "WHDLoad_00.163.lzx", "d190365ef2310332d28b76c11ee8b02f2c61e456"),
        WHDLoadVersion(
            "0.288", "WHDLoad_00.288_dev.lzx", "a8cda6a7c3402a6127eb78171dd0fa92bdbda131"
        ),
        WHDLoadVersion(
            "0.322", "WHDLoad_00.322_dev.lzx", "3284fbec7c7e95940afc20e665d9481ace7bea1b"
        ),
        WHDLoadVersion(
            "0.608", "WHDLoad_00.608_dev.lzx", "3926e0de26c052b37e55466c7a58e0201a1df3fb"
        ),
        WHDLoadVersion("1.1", "WHDLoad_01.1_dev.lzx", "f90963bb20740c978475aed2ad92362d239065cc"),
        WHDLoadVersion("1.92", "WHDLoad_01.92_dev.lzx", "f03149e2abc320d2518c12c2c0a391c17ae457d6"),
        WHDLoadVersion("7.0", "WHDLoad_07.0_dev.lzx", "b9713ed4b2c2458d23d34d6034dd2ea4e72ea186"),
        WHDLoadVersion("8.0", "WHDLoad_08.0_dev.lzx", "a6e39934a91a5ca884fadcd031d8f3e64c686f03"),
        WHDLoadVersion("8.1", "WHDLoad_08.1_dev.lzx", "0ad1e85ddcdbea0845a8fd79c92af6a960d12031"),
        WHDLoadVersion("8.2", "WHDLoad_08.2_dev.lzx", "d031d66be431798c813f8920850f168bb1a8f323"),
        WHDLoadVersion("9.0", "WHDLoad_09.0_dev.lzx", "25d11acd394b29f26dc7dfb46ec2200daf65ae58"),
        WHDLoadVersion("9.1", "WHDLoad_09.1_dev.lzx", "543c18e40142c38867c10e9225be0dff64f0f4df"),
        WHDLoadVersion("9.2", "WHDLoad_09.2_dev.lzx", "87359b83d43003fe186b6013217366a4e7a6ae49"),
        WHDLoadVersion("10.0", "WHDLoad_10.0_dev.lzx", "3096b2f41dfebf490aac015bdf0e91a80045c2c0"),
        WHDLoadVersion("10.1", "WHDLoad_10.1_dev.lzx", "3fb52c0f2e933a592531ed473268df7f1a1be0d3"),
        WHDLoadVersion("10.2", "WHDLoad_10.2_dev.lzx", "d90ed3dc0ffe1d0f1597a7b518c0296763404d8a"),
        WHDLoadVersion("10.3", "WHDLoad_10.3_dev.lzx", "275d68f377deb6a21ee735a720875bc1e3b4fca8"),
        WHDLoadVersion("10.4", "WHDLoad_10.4_dev.lzx", "a0394ae8630650529bde80de6ea32a30fcf21ce3"),
        WHDLoadVersion("10.5", "WHDLoad_10.5_dev.lzx", "686dbc26adf3ae006656249bf8e63c1428442beb"),
        WHDLoadVersion("10.6", "WHDLoad_10.6_dev.lzx", "6d9d2b9e827805ffa4e7cd327249be569be5f227"),
        WHDLoadVersion("11.0", "WHDLoad_11.0_dev.lzx", "e3029df31d0c99272a92931acd50e77d42cc65c2"),
        WHDLoadVersion("11.1", "WHDLoad_11.1_dev.lzx", "a9d36e96e7a4b3c53023146b6bee94eed71e17d7"),
        WHDLoadVersion("11.2", "WHDLoad_11.2_dev.lzx", "6467a7a269c22aa3b7069ccae2464f3ce544373f"),
        WHDLoadVersion("12.0", "WHDLoad_12.0_dev.lzx", "aa5770c9782059eef6988879add1aaffff4aef7a"),
        WHDLoadVersion("13.0", "WHDLoad_13.0_dev.lzx", "4bcb393e820d68b0520da9131e0d529018e303d1"),
        WHDLoadVersion("13.1", "WHDLoad_13.1_dev.lzx", "191f5cd149355c62a158872d5de922eb00df3dc6"),
        WHDLoadVersion("14.0", "WHDLoad_14.0_dev.lzx", "db4b449dfc602c209ba980d2ced2f2e723adf67b"),
        WHDLoadVersion("14.1", "WHDLoad_14.1_dev.lzx", "dd9a782ea05cf9c343edbe69bad6df4349b46a23"),
        WHDLoadVersion("14.2", "WHDLoad_14.2_dev.lzx", "277853ab8934f4ae1bfb6ff313a0b9ab66ad54c6"),
        WHDLoadVersion("14.3", "WHDLoad_14.3_dev.lzx", "145a7db4a8a71538d5d7697327d99e9f11aa6428"),
        WHDLoadVersion("14.4", "WHDLoad_14.4_dev.lzx", "262a59b26813dff340aa53b8fedbdc459403ce0b"),
        WHDLoadVersion("14.5", "WHDLoad_14.5_dev.lzx", "09f21162c1a874718763ca4ffb23cc9f5972ba0c"),
        WHDLoadVersion("15.0", "WHDLoad_15.0_dev.lzx", "45de3f1d8790aefa61c7b1f4a21b4486bbb96e8d"),
        WHDLoadVersion("15.1", "WHDLoad_15.1_dev.lzx", "06b90f61bcaa2f1bb06c64d77d53984e393daae1"),
        WHDLoadVersion("15.2", "WHDLoad_15.2_dev.lzx", "c1c2ab7e1d4d6b81e03442a31f1e20cd5696a248"),
        WHDLoadVersion("16.0", "WHDLoad_16.0_dev.lzx", "883b9e37bc81fc081f78a3f278b732f97bdddf5c"),
        WHDLoadVersion("16.1", "WHDLoad_16.1_dev.lzx", "250506c2444d9fb89b711b4fba5d70dd554e6f0e"),
        WHDLoadVersion("16.2", "WHDLoad_16.2_dev.lzx", "a8bc2828c7da88f6236a8e82c763c71582f66cfd"),
        WHDLoadVersion("16.3", "WHDLoad_16.3_dev.lzx", "5d636899fa9332b7dfccd49df3447238b5b71e49"),
        WHDLoadVersion("16.4", "WHDLoad_16.4_dev.lzx", "1bb42fc83ee9237a6cfffdf15a3eb730504c9f65"),
        WHDLoadVersion("16.5", "WHDLoad_16.5_dev.lzx", "8974e6c828ac18ff1cc29e56a31da0775ddeb0f0"),
        WHDLoadVersion("16.6", "WHDLoad_16.6_dev.lzx", "b268bf7a05630d5b2bbf99616b32f282bac997bf"),
        WHDLoadVersion("16.7", "WHDLoad_16.7_dev.lzx", "be94bc3d70d5980fac7fd04df996120e8220c1c0"),
        WHDLoadVersion("16.8", "WHDLoad_16.8_usr.lzx", "a3286827c821386ac6e0bb519a7df807550d6a70"),
        WHDLoadVersion("16.9", "WHDLoad_16.9_usr.lzx", "b4267a21918d6375e1bbdcaee0bc8b812e366802"),
        WHDLoadVersion("17.0", "WHDLoad_17.0_usr.lzx", "0ec213a8c62beb3eb3b3509aaa44f21405929fce"),
        WHDLoadVersion("17.1", "WHDLoad_17.1_usr.lzx", "1a907ca4539806b42ad5b6f7aeebacb3720e840d"),
        WHDLoadVersion("17.2", "WHDLoad_17.2_usr.lzx", "d8f45f7808fb1ac356d88b8848660a6b96f04349"),
        WHDLoadVersion("18.0", "WHDLoad_18.0_usr.lzx", "6f778e28673e9f931f81212ab03d9617a41cee40"),
        WHDLoadVersion("18.1", "WHDLoad_18.1_usr.lzx", "fb4c64b0b5e682125e53eb2ace9bf0ccd3b8501f"),
        WHDLoadVersion("18.2", "WHDLoad_18.2_usr.lzx", "0a9e7bfa1183420543e44c08410af1c5500fa704"),
        WHDLoadVersion("18.3", "WHDLoad_18.3_usr.lzx", "b126b899d57f81a7646787776893416c20f43ec2"),
        WHDLoadVersion("18.4", "WHDLoad_18.4_usr.lzx", "58efb174f54c67c7c48a7c1bff033c6d7a9884cb"),
        WHDLoadVersion("18.5", "WHDLoad_18.5_usr.lzx", "d6b706bfbfe637bd98cd657114eea630b7d2dcc7"),
        WHDLoadVersion("18.6", "WHDLoad_18.6_usr.lzx", "6d53ab48a65e3c99cb78d96b500c7056fe4cccbc"),
        WHDLoadVersion("18.7", "WHDLoad_18.7_usr.lzx", "55937f855e3fa772cab8415c9f7da76b74bba788"),
        WHDLoadVersion("18.8", "WHDLoad_18.8_usr.lzx", "6fb7099d3f85e437bc7ef48f75d5460395b9260b"),
        WHDLoadVersion("18.9", "WHDLoad_18.9_usr.lzx", "0885579a36a774ec35f79b63520e63b75c6706ae"),
        WHDLoadVersion("19.0", "WHDLoad_19.0_usr.lzx", "bc280da862148ab6e12bab0198ca85bac2d7b09e"),
        WHDLoadVersion("19.1", "WHDLoad_19.1_usr.lzx", "d81a777fcc40c119ab4509008495125b99999b4b"),
        WHDLoadVersion("19.2", "WHDLoad_19.2_usr.lzx", "85c0a13bf855ca8c6b21fb84b85e14a0929741ed"),
        WHDLoadVersion("20.0", "WHDLoad_20.0_usr.lzx", "c3ecdaf43cc554026c8ef1c440a08c81144f810b"),
        WHDLoadVersion("20.1", "WHDLoad_20.1_usr.lzx", "72a7099df38d6decef6d7daab8f06fe8ab438d1f"),
    ),
    # The versions FS-UAE Launcher had (10.0, 13.0, and 16.0 to 18.5), and every newer one.
    listed_from="16.0",
    also_listed=("10.0", "13.0"),
    # The newest version that may be redistributed: FS-UAE bundles its support archives, and the
    # mirror has them. Change it with FS-UAE's bundle (od-fs/Resources/WHDLoad; a test checks).
    default_version="19.2",
    archives=(
        SupportArchive(
            "skick346.lha",
            ("https://aminet.net/util/boot/skick346.lha",),
            (
                _relocation_table("kick33180.A500.RTB", "1d1c557f4a0f5ea88aeb96d68b09f41990340f70"),
                _relocation_table("kick34005.A500.RTB", "209c109855f94c935439b60950d049527d2f2484"),
                _relocation_table(
                    "kick40068.A1200.RTB", "1ad1b55e7226bd5cd66def8370a69f19244da796"
                ),
                _relocation_table(
                    "kick40068.A4000.RTB", "973b42dcaf8d6cb111484b3c4d3b719b15f6792d"
                ),
            ),
        ),
        SupportArchive(
            "xpk_User.lha",
            ("https://aminet.net/util/pack/xpk_User.lha",),
            (
                SupportFile(
                    "Libs/xpkmaster.library",
                    "xpk_User/Libs/xpkmaster.library",
                    "5bd19f9503b59c5d19bfe1c6a6e3b6e7c0e9eae2",
                ),
                _xpk_library("xpkCBR0.library", "a2a76c10cb06315e51990911fa050669cc89830d"),
                _xpk_library("xpkDLTA.library", "ca64f89919c2869cb6fd75346b9a21245a6d04a8"),
                _xpk_library("xpkDUKE.library", "8102d77ae0a3d64496436ee56a9c577c84b11992"),
                _xpk_library("xpkFAST.library", "4599430f3baa302635a85b26a7b70a4116dc5f09"),
                _xpk_library("xpkFRLE.library", "d0746429187ab38e886a47820203315f734e8d89"),
                _xpk_library("xpkHFMN.library", "f4a8dbe69e386d87d9ab8cbaf7fc3881b358fdb2"),
                _xpk_library("xpkHUFF.library", "f22d099b81d2d039c4fbb3fea47cc9700b01fecf"),
                _xpk_library("xpkIMPL.library", "0e00bc18aec757d86f9831131c2236a704c175db"),
                _xpk_library("xpkMASH.library", "1093133a17cb635c21c5532ae26ded83b6d359ce"),
                _xpk_library("xpkNONE.library", "46dca6e2ff2176f7a12c52ea992a7a49ae5ef269"),
                _xpk_library("xpkNUKE.library", "168bee97805be1f85b65f615e6931c4942caf4e4"),
                _xpk_library("xpkRAKE.library", "50cd2a19bee1ebd6b54b31c5b9461d5a81a2e910"),
                _xpk_library("xpkRLEN.library", "c81cf6d99de56faa6154cc81a9876517c2a8efc0"),
                _xpk_library("xpkSHRI.library", "fc96d367e7b3409074841c7f145ab6daef0a6a4d"),
                _xpk_library("xpkSMPL.library", "d140b4e87a2ff76cf94616d97fe7b127d128d973"),
                _xpk_library("xpkSQSH.library", "2191b616abd4b2fb34c89ae243c35feea2b71104"),
            ),
        ),
        SupportArchive(
            "jst.lha",
            ("https://aminet.net/game/patch/jst.lha",),
            (
                SupportFile(
                    "C/OSEmu.400",
                    "jst_usr/bin/OSEmu.400",
                    "51a37230cb45fc20fae422b8a60afd7cc8a63ed3",
                ),
            ),
        ),
    ),
)
# The WHDLoad version FS-UAE and FS-UAE Launcher use when nothing chooses one, the same in both.
DEFAULT_VERSION = DEFAULT_TABLE.default_version


class WHDLoadSupportError(Exception):
    pass


class SupportArchiveMissing(WHDLoadSupportError):
    """A support archive is not in any resource root, and cannot be downloaded (offline)."""

    def __init__(self, name: str, folder: Path, urls: Sequence[str]) -> None:
        self.name = name
        self.folder = folder
        self.urls = list(urls)
        super().__init__(
            f"The WHDLoad support archive {name} is missing. Download it from one of "
            f"{', '.join(self.urls)} and put it in {folder}"
        )


class SupportArchiveDownloadFailed(WHDLoadSupportError):
    """No source gave a good copy of a support archive. `attempts`: (URL, what went wrong)."""

    def __init__(self, name: str, attempts: Sequence[tuple[str, str]]) -> None:
        self.name = name
        self.attempts = list(attempts)
        tried = "; ".join(f"{url}: {reason}" for url, reason in self.attempts)
        super().__init__(f"Could not download the WHDLoad support archive {name} ({tried})")


class SupportFileError(WHDLoadSupportError):
    """A support archive cannot be read, or a support file in it is missing or not the right one."""

    def __init__(self, path: Path, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"The WHDLoad support archive {path} is damaged or wrong: {reason}")


class FetchNotFound(Exception):
    """Raised by a `Fetch` when the server does not have the file (404)."""


class Fetch(Protocol):
    """Downloads `url` into `file`, calling `progress(done, total)` as it goes (`total` None when
    unknown). Raises `FetchNotFound` for a 404, and any other exception for other failures. An
    exception raised by `progress` (a cancel) ends the download and is passed on."""

    def __call__(
        self, url: str, file: BinaryIO, progress: Callable[[int, int | None], None]
    ) -> None: ...


@dataclass(frozen=True)
class DownloadProgress:
    archive: str
    url: str
    done: int
    total: int | None


def is_version(text: str) -> bool:
    """Whether the text is a WHDLoad version (`<major>.<minor>`, such as 19.2)."""
    return _VERSION.match(text) is not None


def known_versions(*, table: SupportTable = DEFAULT_TABLE) -> list[str]:
    """The WHDLoad versions in the table, oldest first."""
    return [version.version for version in table.versions]


def listed_versions(roots: Sequence[Path], *, table: SupportTable = DEFAULT_TABLE) -> list[str]:
    """The WHDLoad versions offered to choose from, oldest first: the table's listed ones (see
    `SupportTable.listed_from`) and those of the WHDLoad release archives in the resource roots.
    The table's other versions are still found and downloaded when something asks for them."""
    first = _version_key(table.listed_from)
    also = {_version_key(version) for version in table.also_listed}
    versions = {
        version
        for version in known_versions(table=table)
        if _version_key(version) >= first or _version_key(version) in also
    }
    for match in _release_archives_found(roots):
        versions.add(f"{int(match.group(1))}.{match.group(2)}")
    return sorted(versions, key=_version_key)


def release_archive_found(
    version: str, *, roots: Sequence[Path], table: SupportTable = DEFAULT_TABLE
) -> bool:
    """Whether the WHDLoad release archive of this version is in the resource roots (so that a
    launch with it need not download it)."""
    archive = _release_archive(version, roots, table)
    return find_resource(roots, f"{RESOURCE_DIR}/{archive.name}") is not None


def support_archives(
    version: str, *, roots: Sequence[Path] = (), table: SupportTable = DEFAULT_TABLE
) -> list[str]:
    """The names of the support archives a launch with this WHDLoad version needs. The WHDLoad
    release archive of a version not in the table is the one in the resource roots, or else
    `WHDLoad_<version>_usr.lzx`."""
    return [archive.name for archive in _archives(version, roots, table)]


def ensure_support_archives(
    version: str,
    *,
    roots: Sequence[Path],
    download_root: Path,
    fetch: Fetch | None,
    progress: Callable[[DownloadProgress], None] | None = None,
    table: SupportTable = DEFAULT_TABLE,
) -> list[Path]:
    """Makes sure every support archive a launch with this WHDLoad version needs is in a resource
    root, downloading the missing ones into `<download_root>/WHDLoad/` (`download_root` is the user
    resources folder, which should be one of `roots`). Returns the paths of the archives it
    downloaded.

    An archive already there is not checked or replaced. A download is checked (the whole archive
    read, and the support files' SHA-1s) before it gets its name. Each source is tried in turn (the
    mirror, then the original sites); any failure moves on to the next, but an exception raised by
    `progress` (a cancel) is passed on at once. `progress` is also called before each source is
    tried, with 0 bytes done and no total, so that a cancel is seen there too. Raises
    `SupportArchiveMissing` when `fetch` is None (offline), and `SupportArchiveDownloadFailed` when
    every source failed.
    """
    folder = download_root / RESOURCE_DIR
    downloaded: list[Path] = []
    for archive in _archives(version, roots, table):
        if find_resource(roots, f"{RESOURCE_DIR}/{archive.name}") is not None:
            continue
        urls = _urls(archive, table)
        if fetch is None:
            raise SupportArchiveMissing(archive.name, folder, urls)
        folder.mkdir(parents=True, exist_ok=True)
        remove_old_partials(folder)
        downloaded.append(_download(archive, urls, folder, fetch, progress))
    return downloaded


def read_support_files(
    version: str, *, roots: Sequence[Path], table: SupportTable = DEFAULT_TABLE
) -> dict[str, bytes]:
    """The WHDLoad support files for a launch with this WHDLoad version, by their paths on the
    WHDLoad hard drive (`C/WHDLoad`, ...), read from the support archives in the resource roots and
    checked. Raises `SupportArchiveMissing` (naming the first root's folder as the place to put it)
    and `SupportFileError`."""
    files: dict[str, bytes] = {}
    for archive in _archives(version, roots, table):
        path = find_resource(roots, f"{RESOURCE_DIR}/{archive.name}")
        if path is None:
            folder = roots[0] / RESOURCE_DIR if roots else Path(RESOURCE_DIR)
            raise SupportArchiveMissing(archive.name, folder, _urls(archive, table))
        files.update(_read_files(path, archive, whole=False))
    return files


def _version_key(version: str) -> tuple[int, int]:
    match = _VERSION.match(version)
    if not match:
        raise ValueError(f"Not a WHDLoad version: {version!r}")
    return int(match.group(1)), int(match.group(2))


def _release_archives_found(roots: Sequence[Path]) -> list[re.Match[str]]:
    found: list[re.Match[str]] = []
    for root in roots:
        try:
            names = sorted(os.listdir(root / RESOURCE_DIR))
        except OSError:
            continue
        found.extend(match for match in map(_RELEASE_ARCHIVE.match, names) if match)
    return found


def _release_archive(version: str, roots: Sequence[Path], table: SupportTable) -> SupportArchive:
    key = _version_key(version)
    known = next((v for v in table.versions if _version_key(v.version) == key), None)
    if known is not None:
        name, sha1 = known.archive, known.sha1
    else:
        found = [
            match.group(0)
            for match in _release_archives_found(roots)
            if (int(match.group(1)), int(match.group(2))) == key
        ]
        sha1 = None
        name = found[0] if found else f"WHDLoad_{key[0]:02d}.{version.split('.')[1]}_usr.lzx"
    newest = max((_version_key(v.version) for v in table.versions), default=(0, 0))
    sites = [table.whdload_current_url, table.whdload_old_url]
    if key < newest:
        sites.reverse()
    whdload = SupportFile("C/WHDLoad", "C/WHDLoad", sha1, anywhere=True)
    return SupportArchive(name, tuple(site + name for site in sites), (whdload,))


def _archives(version: str, roots: Sequence[Path], table: SupportTable) -> list[SupportArchive]:
    return [_release_archive(version, roots, table), *table.archives]


def _urls(archive: SupportArchive, table: SupportTable) -> list[str]:
    return [table.mirror_url + archive.name, *archive.urls]


class _Reporter:
    """Passes a download's progress on, and remembers an exception raised by the caller's
    callback (a cancel), however the fetch function reports it."""

    def __init__(
        self, archive: str, url: str, progress: Callable[[DownloadProgress], None] | None
    ) -> None:
        self.archive = archive
        self.url = url
        self.progress = progress
        self.cancel: BaseException | None = None

    def __call__(self, done: int, total: int | None) -> None:
        if self.progress is None:
            return
        try:
            self.progress(DownloadProgress(self.archive, self.url, done, total))
        except BaseException as e:
            self.cancel = e
            raise


def _download(
    archive: SupportArchive,
    urls: Sequence[str],
    folder: Path,
    fetch: Fetch,
    progress: Callable[[DownloadProgress], None] | None,
) -> Path:
    final = folder / archive.name
    attempts: list[tuple[str, str]] = []
    for url in urls:
        reporter = _Reporter(archive.name, url, progress)
        # Before each source, so that a cancel is seen also when the source before failed without
        # reporting progress (a connection that timed out).
        reporter(0, None)
        fd, partial_name = tempfile.mkstemp(
            prefix=f".{archive.name}.", suffix=PARTIAL_SUFFIX, dir=folder
        )
        partial = Path(partial_name)
        try:
            try:
                with os.fdopen(fd, "wb") as f:
                    fetch(url, f, reporter)
                    f.flush()
                    os.fsync(f.fileno())
            except Exception as e:
                if reporter.cancel is not None:
                    # Also when the fetch function wrapped it in an exception of its own.
                    raise reporter.cancel from None
                attempts.append((url, "not found" if isinstance(e, FetchNotFound) else _text(e)))
                continue
            try:
                _read_files(partial, archive, whole=True)
            except SupportFileError as e:
                attempts.append((url, e.reason))
                continue
            _publish(partial, final)
            return final
        finally:
            partial.unlink(missing_ok=True)
    raise SupportArchiveDownloadFailed(archive.name, attempts)


def _publish(partial: Path, final: Path) -> None:
    """Gives the checked download its name, unless a file has it already (another program's, or
    another download's that finished first), which is kept. Two downloads finishing together may
    both rename, and the second then replaces the first: harmless, since both are complete and
    checked and a rename is atomic, so a reader gets one whole archive or the other. For a version
    in the table both have the same support files; for one that is not, C/WHDLoad is checked by the
    archive's CRCs only, and the two may be different builds from different sources, either of
    which is a release archive of that version. A rename that fails while the file is there (on
    Windows, one that another program has open) leaves that file."""
    if final.exists():
        return
    try:
        os.replace(partial, final)
    except OSError:
        if not final.exists():
            raise


def remove_old_partials(folder: Path) -> None:
    """Removes the partial downloads in `folder` older than PARTIAL_MAX_AGE, left over from a
    download that did not end; younger ones may be another program's download in progress. A
    folder that cannot be read, or a file that cannot be removed, is left as it is."""
    now = time.time()
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return
    for entry in entries:
        if not (entry.name.startswith(".") and entry.name.endswith(PARTIAL_SUFFIX)):
            continue
        try:
            if now - entry.stat().st_mtime > PARTIAL_MAX_AGE:
                os.unlink(entry.path)
        except OSError:
            pass


def _text(e: BaseException) -> str:
    return str(e) or type(e).__name__


class _ArchiveReader:
    """An LZX or LHA archive, read into memory: its members by their paths (`/` separators)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        try:
            data = path.read_bytes()
        except OSError as e:
            raise SupportFileError(path, f"it cannot be read ({_text(e)})") from e
        self.names: dict[str, str] = {}
        try:
            if data[:3] == b"LZX":
                lzx = LzxFile(data)
                self._read: Callable[[str], bytes] = lzx.read
                names = lzx.namelist()
            else:
                # Imported here: LZX archives read without lzhlib, lhafile's C extension.
                from lhafile import LhaFile

                lha = LhaFile(io.BytesIO(data))
                self._read = lha.read
                names = [info.filename for info in lha.infolist()]
        except Exception as e:
            raise SupportFileError(path, f"it is not a readable archive ({_text(e)})") from e
        for name in names:
            path_name = name.replace("\\", "/")
            if not path_name.endswith("/"):
                self.names[path_name.lower()] = name

    def read(self, name: str) -> bytes:
        try:
            return self._read(name)
        except Exception as e:
            raise SupportFileError(self.path, f"{name} cannot be read ({_text(e)})") from e

    def find(self, member: str, anywhere: bool) -> str:
        wanted = member.replace("\\", "/").lower()
        if anywhere:
            found = [n for p, n in self.names.items() if p == wanted or p.endswith("/" + wanted)]
        else:
            found = [self.names[wanted]] if wanted in self.names else []
        if len(found) != 1:
            raise SupportFileError(
                self.path, f"{'no' if not found else 'more than one'} {member} in it"
            )
        return found[0]


def _read_files(path: Path, archive: SupportArchive, *, whole: bool) -> dict[str, bytes]:
    """The archive's support files, checked; with `whole`, every member is read first, so that
    every CRC is checked."""
    reader = _ArchiveReader(path)
    if whole:
        for name in reader.names.values():
            reader.read(name)
    files: dict[str, bytes] = {}
    for support_file in archive.files:
        data = reader.read(reader.find(support_file.member, support_file.anywhere))
        if support_file.sha1 is not None:
            sha1 = hashlib.sha1(data).hexdigest()
            if sha1 != support_file.sha1:
                raise SupportFileError(
                    path, f"{support_file.member} is not the expected file (SHA-1 {sha1})"
                )
        files[support_file.drive_path] = data
    return files
