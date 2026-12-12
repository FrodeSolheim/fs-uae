"""Where FS-UAE downloads WHDLoad support archives from at launch (fsgameutil.whdloadsupport's
fetch function and support table), and the startup sweep of partial downloads left behind.

Test aids, read only by tests: FSUAE_TEST_DOWNLOAD_BASE_URL makes `<base URL><file name>` the only
source (the mirror is replaced by it, and the original sites are not contacted), and
FSUAE_TEST_DOWNLOAD_TIMEOUT (seconds) replaces the HTTPS helper's timeouts to connect and for each
read."""

import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import BinaryIO

from fsgameutil.whdloadsupport import (
    DEFAULT_TABLE,
    RESOURCE_DIR,
    Fetch,
    SupportTable,
    remove_old_partials,
)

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
