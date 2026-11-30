"""Whether this build reports crashes: a reporting build is configured with the crash reporter
(--with-sentry) and a DSN, which only official builds are (od-fs/fsuae/fsuae-crashreporter.h).
Other builds send no crash reports and make no network connections."""

import _fsuae_main


def get_dsn() -> str:
    """The DSN crash reports are sent to, or "" in a build that does not report crashes."""
    return _fsuae_main.CRASH_REPORTS_DSN


def is_reporting_build() -> bool:
    return bool(get_dsn())
