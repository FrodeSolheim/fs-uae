"""Finding a crash at start and keeping what it left, with no UI: the crash line in the previous log
file, the crash reports the SDK left in its cache folder (moved into the crash reports folder and
cleaned there), the names of a crash's files in the crash reports folder, and that folder's
limits."""

import logging
import os
import re
import shutil
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from fsuae.envelopes import (
    Envelope,
    EnvelopeError,
    clean_envelope,
    clean_text,
    read_envelope,
    write_envelope,
    write_event_json,
)

# The crash line's message starts with this (FS_LOG_CRASH_PREFIX in od-fs/fs/log.h).
CRASH_PREFIX = "Crash: "
# How much of the log file's end is read for its last line, which a crash line fits in many times.
TAIL_SIZE = 4096

# The names of FS-UAE 5's files in the crash reports folder start with this (other products'
# files are left alone).
PRODUCT_PREFIX = "FS-UAE-5 "
# The time in a crash's name, local time.
TIME_FORMAT = "%Y-%m-%d %H.%M.%S"
LOG_COPY_SUFFIX = ".log.txt"
# A crash report's files in the crash reports folder, beside its log copy: the cleaned envelope,
# its event as readable JSON, and the memory dump.
ENVELOPE_SUFFIX = ".envelope"
EVENT_JSON_SUFFIX = ".json"
MEMORY_DUMP_SUFFIX = ".dmp"
# Beside a report marked to be sent: the choices it is sent with (fsuae/crashupload.py).
SEND_MARKER_SUFFIX = ".send"

# The SDK's database in the cache directory (FSUAE_CRASHREPORTER_DATABASE_NAME in
# od-fs/fsuae/fsuae-crashreporter.h), and the folder in it where the SDK's helper leaves a crash's
# envelope and memory dump, <event id>.envelope and <event id>.dmp.
SDK_DATABASE_NAME = "sentry-native"
SDK_CACHE_FOLDER = "cache"
# How far a report's time may be outside the crashed session (from the log's start to its last
# write) and still be that session's crash: the event's time is the wall clock's, the log's times
# are on SDL's clock.
SESSION_SLACK = 2.0
# An event ID as the SDK writes it (a UUID), which a file name can hold.
EVENT_ID_PATTERN = re.compile(r"^[0-9A-Fa-f-]{1,64}$")

# The crash reports folder's limits.
MAX_CRASHES = 10
MAX_AGE = 30 * 24 * 60 * 60

# A file of a crash in the crash reports folder: the crash's name (the product, its time and, with
# a report, the event id) and an extension.
CRASH_FILE_PATTERN = re.compile(r"^(FS-UAE-5 (\d{4}-\d{2}-\d{2} \d{2}\.\d{2}\.\d{2})(?: [^.]+)?)\.")
# A crash report's envelope in the crash reports folder: its name and its event ID.
REPORT_ENVELOPE_PATTERN = re.compile(
    r"^(FS-UAE-5 \d{4}-\d{2}-\d{2} \d{2}\.\d{2}\.\d{2} ([^.]+))\.envelope$"
)

# A log line (od-fs/fs/log.h): the time, the thread's name, the level and the message.
LOG_LINE_PATTERN = re.compile(r"^ *(\d+\.\d{6}) \S+ +([CEWIDVT]) (.*)$")
# The crash handler writes the crash line at level error.
CRASH_LEVEL = "E"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Report:
    """A pending crash report in the crash reports folder: its name (the crash's name with the
    event ID), which its files start with, and its event's ID and time (whole seconds, as in the
    name)."""

    folder: str
    name: str
    event_id: str
    time: float

    @property
    def envelope(self) -> str:
        """The cleaned envelope, as it is sent (without the log and the memory dump)."""
        return os.path.join(self.folder, self.name + ENVELOPE_SUFFIX)

    @property
    def event_json(self) -> str:
        """The cleaned event as readable JSON (Show report)."""
        return os.path.join(self.folder, self.name + EVENT_JSON_SUFFIX)

    @property
    def memory_dump(self) -> str:
        """The stack-only memory dump; the file may be missing."""
        return os.path.join(self.folder, self.name + MEMORY_DUMP_SUFFIX)

    @property
    def log_copy(self) -> str:
        """The crashed session's log copy, cleaned; the file is missing when the report was not
        found for a crash line."""
        return os.path.join(self.folder, self.name + LOG_COPY_SUFFIX)

    @property
    def send_marker(self) -> str:
        """Marks the report to be sent, with the choices it is sent with; the file is missing when
        the report is not marked (fsuae/crashupload.py)."""
        return os.path.join(self.folder, self.name + SEND_MARKER_SUFFIX)


@dataclass(frozen=True)
class Crash:
    """What the start found of a crash: the crash line's message (None for a crash report found
    without one, or for reports left from earlier starts), the crashed session's log copy in the
    crash reports folder (None without a crash line), the crash's own report (None when the SDK
    left none for it), every pending report in the crash reports folder, the newest first, and of
    those the ones the crash window asks about, the newest first (the report service fills it: in
    a reporting build with the setting Ask, those not marked to be sent)."""

    line: str | None
    log_copy: str | None
    report: Report | None = None
    reports: tuple[Report, ...] = field(default=())
    unanswered: tuple[Report, ...] = field(default=())


@dataclass(frozen=True)
class _LogLine:
    """A log line: its time (seconds since the log's start), level and message."""

    time: float
    level: str
    message: str

    def is_crash_line(self) -> bool:
        return self.level == CRASH_LEVEL and self.message.startswith(CRASH_PREFIX)


def sdk_cache_dir(cache_dir: str) -> str:
    """The folder in the cache directory where the SDK leaves crash reports."""
    return os.path.join(cache_dir, SDK_DATABASE_NAME, SDK_CACHE_FOLDER)


def find_crash(
    previous_log_file: str | None,
    folder: str,
    now: float,
    sdk_cache: str | None = None,
    home: str = "",
) -> Crash | None:
    """Looks for a crash of the session before, and keeps what it left in the crash reports folder
    (made if needed): the reports in sdk_cache are moved there and cleaned of the home directory
    (each once: what is in the folder is not cleaned again), and if the previous log file ends
    with a crash line, it is copied there, cleaned and named with the event ID when a report is
    that session's crash. Then applies the folder's limits, also when there is no crash. Returns
    the crash when there is a crash line or a new report, else None. A log copy that fails leaves
    the crash's log in the previous log file; a report that cannot be moved stays in sdk_cache."""
    last = _read_last_log_line(previous_log_file)
    line = last.message if last is not None and last.is_crash_line() else None
    new_reports = move_sdk_reports(sdk_cache, folder, home) if sdk_cache is not None else []
    if line is None and not new_reports:
        # The limits hold at every start, also for reports left pending from earlier ones.
        apply_limits(folder, now)
        return None
    report: Report | None = None
    log_copy: str | None = None
    keep: str | None = None
    if line is not None and previous_log_file is not None and last is not None:
        log_copy = previous_log_file
        try:
            end = os.stat(previous_log_file).st_mtime
            start = end - last.time
            report = _newest(
                r for r in new_reports if start - SESSION_SLACK <= r.time <= end + SESSION_SLACK
            )
            os.makedirs(folder, exist_ok=True)
            if report is None:
                log_copy = os.path.join(folder, log_copy_name(end))
                shutil.copyfile(previous_log_file, log_copy)
            else:
                log_copy = report.log_copy
                _copy_cleaned_text(previous_log_file, log_copy, home)
            keep = os.path.basename(log_copy)
        except OSError as e:
            logger.warning("Could not keep the crashed session's log in %s: %s", folder, e)
            log_copy = previous_log_file
    else:
        report = _newest(new_reports)
    if keep is None and report is not None:
        keep = os.path.basename(report.envelope)
    apply_limits(folder, now, keep=keep)
    return Crash(line, log_copy, report, tuple(pending_reports(folder)))


def move_sdk_reports(sdk_cache: str, folder: str, home: str) -> list[Report]:
    """Moves every report the SDK left in sdk_cache into the crash reports folder (made if needed),
    cleaned of the home directory, with its event as JSON and its memory dump beside it; returns
    them. A report that cannot be read or moved is left where it is."""
    try:
        names = sorted(os.listdir(sdk_cache))
    except FileNotFoundError:
        return []
    reports = []
    for name in names:
        if not name.endswith(ENVELOPE_SUFFIX):
            continue
        source = os.path.join(sdk_cache, name)
        try:
            reports.append(_move_sdk_report(source, folder, home))
        except (OSError, EnvelopeError) as e:
            logger.warning("Could not move the crash report %s: %s", source, e)
    return reports


def pending_reports(folder: str) -> list[Report]:
    """The crash reports in the crash reports folder that are neither sent nor declined (their
    envelopes), the newest first."""
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return []
    reports = []
    for name in names:
        match = REPORT_ENVELOPE_PATTERN.match(name)
        crash_match = CRASH_FILE_PATTERN.match(name)
        if match is None or crash_match is None:
            continue
        try:
            crash_time = time.mktime(time.strptime(crash_match.group(2), TIME_FORMAT))
        except ValueError:
            continue
        reports.append(Report(folder, match.group(1), match.group(2), crash_time))
    reports.sort(key=lambda r: (r.time, r.name), reverse=True)
    return reports


def report_name(crash_time: float, event_id: str) -> str:
    """The name of a crash with a report, which its files start with."""
    return f"{crash_name(crash_time)} {event_id}"


def _move_sdk_report(source: str, folder: str, home: str) -> Report:
    envelope = read_envelope(source)
    event = envelope.event()
    if event is None:
        raise EnvelopeError("The envelope has no event")
    event_id = envelope.headers.get("event_id") or event.get("event_id")
    if not isinstance(event_id, str) or not EVENT_ID_PATTERN.match(event_id):
        raise EnvelopeError(f"The envelope's event ID is not one: {event_id!r}")
    crash_time = _event_time(envelope)
    if crash_time is None:
        crash_time = os.stat(source).st_mtime
    # Whole seconds, as the time in the report's name.
    crash_time = float(int(crash_time))
    os.makedirs(folder, exist_ok=True)
    report = Report(folder, report_name(crash_time, event_id), event_id, crash_time)
    cleaned = clean_envelope(envelope, home)
    write_envelope(cleaned, report.envelope)
    write_event_json(cleaned, report.event_json)
    dump = os.path.splitext(source)[0] + MEMORY_DUMP_SUFFIX
    if os.path.exists(dump):
        shutil.move(dump, report.memory_dump)
    # The SDK's envelope goes last: a move cut short is done again, the same way, at the next start.
    os.remove(source)
    logger.info("Crash report moved to the crash reports folder: %s", report.name)
    return report


def _event_time(envelope: Envelope) -> float | None:
    """The event's time (an RFC 3339 string or seconds since the epoch), or None."""
    event = envelope.event() or {}
    value = event.get("timestamp")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def _newest(reports: Iterable[Report]) -> Report | None:
    return max(reports, key=lambda r: (r.time, r.name), default=None)


def _copy_cleaned_text(source: str, destination: str, home: str) -> None:
    with open(source, encoding="UTF-8", errors="surrogateescape", newline="") as f:
        text = f.read()
    with open(destination, "w", encoding="UTF-8", errors="surrogateescape", newline="") as f:
        f.write(clean_text(text, home))


def find_crash_line(path: str | None) -> str | None:
    """The crash line's message, if it is the last line of the log file at path (a line at level
    error whose message starts with CRASH_PREFIX), else None (also when there is no such file)."""
    last = _read_last_log_line(path)
    return last.message if last is not None and last.is_crash_line() else None


def _read_last_log_line(path: str | None) -> _LogLine | None:
    """The last line of the log file at path, if it is a log line, else None (also when there is no
    such file)."""
    if path is None:
        return None
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - TAIL_SIZE))
            tail = f.read()
    except OSError:
        return None
    lines = tail.decode("UTF-8", errors="replace").splitlines()
    if not lines:
        return None
    match = LOG_LINE_PATTERN.match(lines[-1])
    if match is None:
        return None
    return _LogLine(float(match.group(1)), match.group(2), match.group(3))


def crash_name(crash_time: float) -> str:
    """A crash's name, which its files in the crash reports folder start with: the product and the
    crash's time (the crashed session's log file's modification time), "FS-UAE-5 2026-11-30
    14.05.12". A crash with a report adds " <event id>" to it."""
    return PRODUCT_PREFIX + time.strftime(TIME_FORMAT, time.localtime(crash_time))


def log_copy_name(crash_time: float) -> str:
    """The name of the crashed session's log copy in the crash reports folder."""
    return crash_name(crash_time) + LOG_COPY_SUFFIX


def apply_limits(folder: str, now: float, keep: str | None = None) -> None:
    """Removes the oldest crashes from the crash reports folder until at most MAX_CRASHES are left,
    and those older than MAX_AGE, with all their files. Only files of FS-UAE 5's crashes are
    touched. The crash whose file is named keep (the log copy just made) is not removed, and is
    counted first."""
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return
    files: dict[str, list[str]] = {}
    times: dict[str, float] = {}
    for name in names:
        match = CRASH_FILE_PATTERN.match(name)
        if match is None:
            continue
        try:
            crash_time = time.mktime(time.strptime(match.group(2), TIME_FORMAT))
        except ValueError:
            continue
        files.setdefault(match.group(1), []).append(name)
        times[match.group(1)] = crash_time
    kept = CRASH_FILE_PATTERN.match(keep) if keep is not None else None
    kept_crash = kept.group(1) if kept is not None else None
    newest_first = sorted(
        files, key=lambda crash: (crash == kept_crash, times[crash], crash), reverse=True
    )
    for index, crash in enumerate(newest_first):
        if crash == kept_crash or (index < MAX_CRASHES and now - times[crash] <= MAX_AGE):
            continue
        for name in files[crash]:
            try:
                os.remove(os.path.join(folder, name))
            except OSError as e:
                logger.warning("Could not remove the old crash file %s: %s", name, e)
