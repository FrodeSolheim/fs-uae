"""Where FS-UAE downloads WHDLoad support archives from at launch (fsgameutil.whdloadsupport's
fetch function and support table), the startup sweep of partial downloads left behind, and the
downloads of WHDLoad versions the Settings window starts (`VersionsDownload`).

Test aids, read only by tests: FSUAE_TEST_DOWNLOAD_BASE_URL makes `<base URL><file name>` the only
source (the mirror is replaced by it, and the original sites are not contacted), and
FSUAE_TEST_DOWNLOAD_TIMEOUT (seconds) replaces the HTTPS helper's timeouts to connect and for each
read."""

import logging
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import BinaryIO

from fsgameutil.resources import find_resource
from fsgameutil.whdloadsupport import (
    DEFAULT_TABLE,
    PARTIAL_SUFFIX,
    RESOURCE_DIR,
    DownloadProgress,
    Fetch,
    SupportTable,
    WHDLoadSupportError,
    ensure_support_archives,
    is_version,
    remove_old_partials,
    support_archives,
)

from fsuae import launches

logger = logging.getLogger(__name__)

TEST_DOWNLOAD_BASE_URL_VARIABLE = "FSUAE_TEST_DOWNLOAD_BASE_URL"
TEST_DOWNLOAD_TIMEOUT_VARIABLE = "FSUAE_TEST_DOWNLOAD_TIMEOUT"


class NotTheTestSource(Exception):
    """A URL that FSUAE_TEST_DOWNLOAD_BASE_URL leaves out, not tried."""


def support_downloads(
    environ: Mapping[str, str] = os.environ,
) -> tuple[Fetch | None, SupportTable]:
    """The fetch function (None: nothing is downloaded) and the support table for a launch's
    WHDLoad support archives: the HTTPS helper's download and the real sources, or only
    FSUAE_TEST_DOWNLOAD_BASE_URL's."""
    fetch = _downloading(_test_timeout(environ))
    base_url = environ.get(TEST_DOWNLOAD_BASE_URL_VARIABLE, "")
    if not base_url:
        return fetch, DEFAULT_TABLE
    logger.warning("Downloads only from %s (%s)", base_url, TEST_DOWNLOAD_BASE_URL_VARIABLE)
    return _only_from(base_url, fetch), replace(DEFAULT_TABLE, mirror_url=base_url)


def _test_timeout(environ: Mapping[str, str]) -> float | None:
    value = environ.get(TEST_DOWNLOAD_TIMEOUT_VARIABLE, "")
    if not value:
        return None
    try:
        timeout = float(value)
    except ValueError:
        logger.warning("%s=%r is not a number, ignored", TEST_DOWNLOAD_TIMEOUT_VARIABLE, value)
        return None
    logger.warning("Download timeout %g s (%s)", timeout, TEST_DOWNLOAD_TIMEOUT_VARIABLE)
    return timeout


def _only_from(base_url: str, download: Fetch) -> Fetch:
    def fetch(url: str, file: BinaryIO, progress: Callable[[int, int | None], None]) -> None:
        if not url.startswith(base_url):
            raise NotTheTestSource(f"not tried ({TEST_DOWNLOAD_BASE_URL_VARIABLE})")
        download(url, file, progress)

    return fetch


def _downloading(timeout: float | None) -> Fetch:
    """The HTTPS helper's download, with timeout in place of its own when given."""

    def fetch(url: str, file: BinaryIO, progress: Callable[[int, int | None], None]) -> None:
        # Imported when used: the launch is planned (and tested) without requests.
        from fsuae.https import download, new_session

        if timeout is None:
            download(url, file, progress)
            return
        with new_session(timeout) as session:
            download(url, file, progress, session=session)

    return fetch


def remove_old_partial_downloads(user_resources_dir: str) -> None:
    """Removes partial downloads of support archives older than a day (fsgameutil's
    PARTIAL_MAX_AGE) from the user resources folder, left behind by a download that did not end
    (FS-UAE quit before its worker ended, or crashed); younger ones may be another FS-UAE's
    download in progress."""
    remove_old_partials(Path(user_resources_dir) / RESOURCE_DIR)


# How long the exit waits for the downloads still running to see their cancel, in all.
EXIT_TIMEOUT = 2.0


class DownloadCancelled(Exception):
    """Raised in a download's progress report once it has been cancelled."""


@dataclass(frozen=True)
class VersionsProgress:
    # The version being downloaded, counted from 0, of count.
    index: int
    count: int
    version: str
    # The support archive being downloaded (or copied), and how much of it (None: not known).
    archive: str
    fraction: float | None
    copying: bool = False


def versions_not_kept(
    versions: Sequence[str], *, user_resources: Path, roots: Sequence[Path]
) -> list[str]:
    """The versions (of those that are versions) with a support archive that is not in the user
    resources folder: their release archive, or one every launch needs."""
    return [
        version
        for version in versions
        if is_version(version)
        and any(
            find_resource([user_resources], f"{RESOURCE_DIR}/{name}") is None
            for name in support_archives(version, roots=roots)
        )
    ]


class VersionsDownload:
    """Gets the WHDLoad support archives of the versions that are not in the user resources folder
    (`download_root`) into its `WHDLoad/` folder, one version after another, on a worker thread
    (`launches.workers()`), for the Settings window's Download now and Download all versions now:
    those in another resource root (bundled with FS-UAE) are copied, the others downloaded. It
    reports on the UI thread: `on_progress` as it goes, then `on_finished` once, with the versions
    that failed (each with the error's text; a version that fails is skipped) and whether it was
    cancelled. `cancel()` stops it at its next progress report; at exit,
    `cancel_downloads_at_exit` cancels the downloads still running and waits for them."""

    def __init__(
        self,
        versions: Sequence[str],
        *,
        roots: Sequence[Path],
        download_root: Path,
        on_progress: Callable[[VersionsProgress], None],
        on_finished: Callable[[list[tuple[str, str]], bool], None],
        environ: Mapping[str, str] = os.environ,
    ) -> None:
        self.versions = list(versions)
        self.roots = list(roots)
        self.download_root = download_root
        self.on_progress = on_progress
        self.on_finished = on_finished
        self._fetch, self._table = support_downloads(environ)
        self._cancelled = threading.Event()
        self._worker: launches.WorkerThread | None = None

    def start(self) -> None:
        _running.add(self)
        self._worker = launches.workers().start("whdload-download", self._work)

    def cancel(self) -> None:
        self._cancelled.set()

    def running(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    def _work(self) -> None:
        failed: list[tuple[str, str]] = []
        try:
            for index, version in enumerate(self.versions):
                try:
                    self._copy_bundled(index, version)
                    for path in ensure_support_archives(
                        version,
                        roots=[self.download_root],
                        download_root=self.download_root,
                        fetch=self._fetch,
                        progress=self._reporter(index, version),
                        table=self._table,
                    ):
                        logger.info("Downloaded %s", path)
                except (WHDLoadSupportError, OSError) as e:
                    logger.warning("WHDLoad %s not downloaded: %s", version, e)
                    failed.append((version, str(e)))
        except DownloadCancelled:
            logger.info("Download of WHDLoad versions cancelled")
        finally:
            _running.discard(self)
        cancelled = self._cancelled.is_set()
        launches.workers().call_from_thread(lambda: self.on_finished(failed, cancelled))

    def _copy_bundled(self, index: int, version: str) -> None:
        """Copies the version's support archives that are in another resource root, and not in the
        user resources folder, there: as a partial file, renamed when it is whole."""
        folder = self.download_root / RESOURCE_DIR
        for name in support_archives(version, roots=self.roots, table=self._table):
            relative = f"{RESOURCE_DIR}/{name}"
            if find_resource([self.download_root], relative) is not None:
                continue
            source = find_resource(self.roots, relative)
            if source is None:
                continue
            self._report(VersionsProgress(index, len(self.versions), version, name, None, True))
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                dir=folder, prefix=f".{name}.", suffix=PARTIAL_SUFFIX, delete=False
            ) as partial:
                try:
                    with source.open("rb") as file:
                        shutil.copyfileobj(file, partial)
                    partial.close()
                    os.replace(partial.name, folder / name)
                except BaseException:
                    Path(partial.name).unlink(missing_ok=True)
                    raise
            logger.info("Copied %s to %s", source, folder)

    def _report(self, update: VersionsProgress) -> None:
        if self._cancelled.is_set():
            raise DownloadCancelled()
        launches.workers().call_from_thread(lambda: self.on_progress(update))

    def _reporter(self, index: int, version: str) -> Callable[[DownloadProgress], None]:
        """The progress function of the version's download, which raises DownloadCancelled once it
        has been cancelled."""

        def report(progress: DownloadProgress) -> None:
            fraction = progress.done / progress.total if progress.total else None
            self._report(
                VersionsProgress(index, len(self.versions), version, progress.archive, fraction)
            )

        return report


_running: set[VersionsDownload] = set()


def cancel_downloads_at_exit() -> None:
    """Cancels the downloads still running and waits for them, up to EXIT_TIMEOUT seconds in all,
    so that they remove their partial files."""
    downloads = list(_running)
    for download in downloads:
        download.cancel()
    deadline = time.monotonic() + EXIT_TIMEOUT
    for download in downloads:
        if download._worker is not None:
            download._worker.join(max(deadline - time.monotonic(), 0.0))
