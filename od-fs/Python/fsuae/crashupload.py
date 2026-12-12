"""Sending crash reports, with no UI: reports in the crash reports folder are marked to be sent with
the user's choices (a file beside the report, so that a report marked at one start is sent at a
later one without asking), and the marked ones are posted to the DSN's envelope endpoint through
FS-UAE's HTTPS helper. The answer decides what happens to a report's files, Sent.txt lists the
reports that were sent, and Sentry's rate limits hold every marked report until the time given.

Marking needs no network; upload_marked_reports needs the bundled packages (requests), imported
only when there is something to send."""

import json
import logging
import os
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

from fsuae.crashes import Report, pending_reports
from fsuae.envelopes import EnvelopeError, read_envelope, serialize_envelope, with_attachments
from fsuae.files import write_file_atomically

# The list of sent reports in the crash reports folder: a line per report (local time, event ID),
# the last SENT_LINES kept.
SENT_FILE_NAME = "Sent.txt"
SENT_LINES = 100
SENT_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

# Sentry's envelope endpoint and its authentication.
ENVELOPE_CONTENT_TYPE = "application/x-sentry-envelope"
SENTRY_VERSION = 7
CLIENT_NAME = "fs-uae"
# A large memory dump can take a while to be read on the other side.
UPLOAD_TIMEOUT = (10.0, 60.0)

# How long a 429 without Retry-After or X-Sentry-Rate-Limits holds the reports (as Sentry's SDKs),
# and a Retry-After that cannot be read.
DEFAULT_RETRY_AFTER = 60.0
# The rate limits' categories (X-Sentry-Rate-Limits) of what a report sends: the event, and the
# log and the memory dump as attachments. A limit without categories covers every category.
REPORT_CATEGORIES = frozenset({"error", "attachment"})

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SendChoices:
    """What is sent with a report beside its envelope: the log copy and the memory dump."""

    include_log: bool
    include_memory_dump: bool


@dataclass(frozen=True)
class UploadResult:
    """What upload_marked_reports did: the reports sent (200), declined by the server (another 4xx;
    deleted), and kept for a later try; held_until is the time (seconds since the epoch) before
    which nothing is sent because of a rate limit, or None. failed: the upload failed with an
    error (logged), and every marked report was kept."""

    sent: tuple[Report, ...] = ()
    declined: tuple[Report, ...] = ()
    kept: tuple[Report, ...] = ()
    held_until: float | None = None
    failed: bool = False


@dataclass(frozen=True)
class _Mark:
    choices: SendChoices
    not_before: float


@dataclass(frozen=True)
class Dsn:
    """A DSN's envelope endpoint and its public key."""

    envelope_url: str
    public_key: str


def parse_dsn(dsn: str) -> Dsn:
    """The envelope endpoint and public key of a DSN, <scheme>://<key>@<host>[/<path>]/<project>;
    raises ValueError for what is not one."""
    parts = urlsplit(dsn)
    path, _, project = parts.path.rpartition("/")
    if parts.scheme not in ("http", "https") or not parts.username or not parts.hostname:
        raise ValueError(f"Not a DSN: {dsn!r}")
    if not project:
        raise ValueError(f"The DSN has no project: {dsn!r}")
    host = parts.netloc.rpartition("@")[2]
    return Dsn(f"{parts.scheme}://{host}{path}/api/{project}/envelope/", parts.username)


def auth_header(public_key: str, version: str) -> str:
    """Sentry's X-Sentry-Auth header for a request from this version."""
    return (
        f"Sentry sentry_version={SENTRY_VERSION}, sentry_key={public_key}, "
        f"sentry_client={CLIENT_NAME}/{version}"
    )


def mark_to_send(reports: Iterable[Report], choices: SendChoices) -> None:
    """Marks the reports to be sent with these choices (a marked report keeps the time a rate limit
    holds it until). Raises OSError when a mark cannot be written."""
    for report in reports:
        mark = _read_mark(report)
        _write_mark(report, _Mark(choices, mark.not_before if mark is not None else 0.0))


def send_choices(report: Report) -> SendChoices | None:
    """The choices the report is marked to be sent with, or None when it is not marked."""
    mark = _read_mark(report)
    return mark.choices if mark is not None else None


def delete_report(report: Report) -> None:
    """Deletes the report's envelope, event JSON, memory dump and mark; the log copy stays (under
    the crash reports folder's limits)."""
    for path in [report.envelope, report.event_json, report.memory_dump, report.send_marker]:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def upload_marked_reports(folder: str, dsn: str, now: float) -> UploadResult:
    """Sends the reports in the crash reports folder that are marked to be sent, the newest first,
    one POST each, unless a rate limit holds them at now (seconds since the epoch). 200: the
    report is deleted (but its log copy) and listed in Sent.txt; another 4xx: deleted; 429: kept;
    a 429, Retry-After or X-Sentry-Rate-Limits (with any status) holds every marked report until
    the time given; another answer or a network error: kept for a later try, and the rest not
    tried now. Makes no connection when
    nothing is marked or held."""
    marked = [(report, mark) for report in pending_reports(folder) if (mark := _read_mark(report))]
    if not marked:
        return UploadResult()
    held_until = max(mark.not_before for _, mark in marked)
    if now < held_until:
        logger.info(
            "Crash reports: %d marked to be sent, held by a rate limit for %.0f s",
            len(marked),
            held_until - now,
        )
        return UploadResult(kept=tuple(report for report, _ in marked), held_until=held_until)
    target = parse_dsn(dsn)

    # Here, not at the top: builds without the bundled packages import this module too.
    import requests

    from fsuae import https

    sent: list[Report] = []
    declined: list[Report] = []
    hold: float | None = None
    stopped = False
    with https.new_session() as session:
        for report, mark in marked:
            try:
                body = _envelope_to_send(report, mark.choices)
            except (OSError, EnvelopeError) as e:
                logger.warning("Crash report %s could not be read: %s", report.name, e)
                continue
            try:
                response = session.post(
                    target.envelope_url,
                    data=body,
                    headers={
                        "Content-Type": ENVELOPE_CONTENT_TYPE,
                        "X-Sentry-Auth": auth_header(target.public_key, https.package_version()),
                    },
                    timeout=UPLOAD_TIMEOUT,
                )
            except requests.RequestException as e:
                logger.warning("Crash report %s not sent, kept for later: %s", report.event_id, e)
                stopped = True
                break
            hold = rate_limit_until(response.status_code, response.headers, now)
            status = response.status_code
            if 200 <= status < 300:
                delete_report(report)
                _add_sent_line(folder, report, now)
                sent.append(report)
                logger.info("Crash report sent: %s", report.event_id)
            elif status != 429 and 400 <= status < 500:
                delete_report(report)
                declined.append(report)
                logger.warning("Crash report %s declined (%d), deleted", report.event_id, status)
            else:
                logger.warning("Crash report %s not sent (%d), kept", report.event_id, status)
                stopped = status != 429
            if hold is not None or stopped:
                break
    if hold is not None:
        _hold(folder, hold)
        logger.warning("Crash reports: rate limited for %.0f s", hold - now)
    done = {report.name for report in sent + declined}
    kept = tuple(report for report, _ in marked if report.name not in done)
    return UploadResult(tuple(sent), tuple(declined), kept, hold)


def _envelope_to_send(report: Report, choices: SendChoices) -> bytes:
    envelope = read_envelope(report.envelope)
    log = _read_if_there(report.log_copy) if choices.include_log else None
    memory_dump = _read_if_there(report.memory_dump) if choices.include_memory_dump else None
    return serialize_envelope(with_attachments(envelope, log=log, memory_dump=memory_dump))


def _read_if_there(path: str) -> bytes | None:
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


def rate_limit_until(status: int, headers: Mapping[str, str], now: float) -> float | None:
    """The time (seconds since the epoch) until which an answer holds the reports: the longest of
    X-Sentry-Rate-Limits' limits that cover what a report sends, else Retry-After (seconds or an
    HTTP date), with any status; for a 429 without either, DEFAULT_RETRY_AFTER. None when nothing
    holds them."""
    until: float | None = None
    for quota in headers.get("X-Sentry-Rate-Limits", "").split(","):
        fields = quota.strip().split(":")
        try:
            seconds = float(fields[0])
        except ValueError:
            continue
        categories = set(fields[1].split(";")) if len(fields) > 1 and fields[1] else set()
        if not categories or categories & REPORT_CATEGORIES:
            until = max(until or 0.0, now + seconds)
    retry_after = headers.get("Retry-After")
    if until is None and (status == 429 or retry_after is not None):
        until = now + _retry_after(retry_after or "", now)
    return until


def _retry_after(value: str, now: float) -> float:
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - now)
    except (TypeError, ValueError):
        return DEFAULT_RETRY_AFTER


def _hold(folder: str, until: float) -> None:
    for report in pending_reports(folder):
        mark = _read_mark(report)
        if mark is not None and mark.not_before < until:
            try:
                _write_mark(report, _Mark(mark.choices, until))
            except OSError as e:
                logger.warning("Could not hold the crash report %s: %s", report.name, e)


def _add_sent_line(folder: str, report: Report, now: float) -> None:
    path = os.path.join(folder, SENT_FILE_NAME)
    try:
        with open(path, encoding="UTF-8", errors="replace") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        lines = []
    lines.append(f"{time.strftime(SENT_TIME_FORMAT, time.localtime(now))} {report.event_id}")
    try:
        write_file_atomically(
            path, "".join(line + "\n" for line in lines[-SENT_LINES:]).encode("UTF-8")
        )
    except OSError as e:
        logger.warning("Could not add %s to %s: %s", report.event_id, path, e)


def _read_mark(report: Report) -> _Mark | None:
    try:
        with open(report.send_marker, encoding="UTF-8") as f:
            data: Any = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        # A mark that cannot be read still means the user chose to send, with nothing included.
        logger.warning("Could not read %s: %s", report.send_marker, e)
        data = {}
    if not isinstance(data, dict):
        data = {}
    not_before = data.get("not_before", 0.0)
    return _Mark(
        SendChoices(data.get("include_log") is True, data.get("include_memory_dump") is True),
        float(not_before) if isinstance(not_before, (int, float)) else 0.0,
    )


def _write_mark(report: Report, mark: _Mark) -> None:
    data = {
        "include_log": mark.choices.include_log,
        "include_memory_dump": mark.choices.include_memory_dump,
        "not_before": mark.not_before,
    }
    write_file_atomically(report.send_marker, (json.dumps(data, indent=2) + "\n").encode("UTF-8"))
