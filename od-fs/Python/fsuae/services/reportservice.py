"""The report service: at start, on a worker thread, looks for a crash of the session before and
keeps what it left in the crash reports folder (fsuae.crashes.find_crash: the crash line's log copy,
and the crash reports the SDK left in its cache folder, moved there and cleaned of the home
directory; the folder's limits are applied at every start), then hands the crash to the UI thread.
In a reporting build it then sends the reports marked to be sent (fsuae.crashupload), with the
setting Always every pending report, sends again when the crash window marks reports (send), and
deletes the reports the crash window declines (delete)."""

import logging
import os
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Self

from fsapp.timerservice import TimerService
from fsgui.signal import Signal

from fsuae.crashes import Crash, Report, find_crash, pending_reports, sdk_cache_dir
from fsuae.crashreportsettings import (
    CrashReports,
    get_crash_reports,
    get_include_log,
    get_include_memory_dump,
)
from fsuae.crashupload import (
    SendChoices,
    UploadResult,
    delete_report,
    mark_to_send,
    send_choices,
    upload_marked_reports,
)
from fsuae.services.pathservice import PathService
from fsuae.services.settingsservice import SettingsService

logger = logging.getLogger(__name__)


class ReportService:
    _instance: Self

    @classmethod
    def instance(cls) -> Self:
        return cls._instance

    @classmethod
    def _set_instance(cls, instance: Self) -> None:
        assert not hasattr(cls, "_instance")
        cls._instance = instance

    def set_instance(self) -> Self:
        self._set_instance(self)
        return self

    def __init__(
        self,
        path: PathService,
        timers: TimerService,
        settings: SettingsService | None = None,
        dsn: str = "",
        clock: Callable[[], float] = time.time,
    ) -> None:
        """dsn: where reports are sent (fsuae.crashreporter.get_dsn()), "" in a build that does
        not report crashes: then nothing is sent and no connection is made. clock: the time now,
        in seconds since the epoch (for the crash reports folder's limits and rate limits)."""
        self._path = path
        self._clock = clock
        self._timers = timers
        self._settings = settings
        self._dsn = dsn
        # The setting as start read it, which the crash window follows.
        self.setting = CrashReports.ASK
        # One upload at a time: the one at start and those of send.
        self._upload_lock = threading.Lock()
        # Emitted on the UI thread after each upload that tried to send something, with what it
        # did (the reports sent, with their event IDs, and those kept or declined), also when it
        # failed with an error.
        self.uploaded = Signal[[UploadResult]]()

    @property
    def reporting(self) -> bool:
        """Whether this is a reporting build (it has a DSN)."""
        return bool(self._dsn)

    def start(self, on_crash: Callable[[Crash], None]) -> None:
        """Starts the check on a worker thread; on_crash is called on the UI thread with the crash,
        if there is one (a crash line or a new report). Then, in a reporting build, the reports
        marked to be sent are sent, and with the setting Always first every pending report is
        marked with the remembered choices. Called on the UI thread."""
        setting = CrashReports.ASK
        choices = SendChoices(include_log=False, include_memory_dump=False)
        if self._settings is not None:
            setting = get_crash_reports(self._settings)
            choices = SendChoices(
                get_include_log(self._settings), get_include_memory_dump(self._settings)
            )
        self.setting = setting
        threading.Thread(
            target=self._run, args=(on_crash, setting, choices), name="crash-reports", daemon=True
        ).start()

    def send(self, reports: Sequence[Report], choices: SendChoices) -> None:
        """Marks the reports to be sent with these choices, and sends every marked report, on a
        worker thread (a report that cannot be sent now stays marked, and is sent at a later start
        without asking). The result is emitted with uploaded. Called on the UI thread."""
        threading.Thread(
            target=self._send, args=(list(reports), choices), name="crash-upload", daemon=True
        ).start()

    def delete(self, reports: Sequence[Report]) -> None:
        """Deletes the reports (Don't send: their envelopes, event JSON, memory dumps and marks; the
        log copies stay), on a worker thread. Called on the UI thread."""
        threading.Thread(
            target=self._delete, args=(list(reports),), name="crash-delete", daemon=True
        ).start()

    def _run(
        self, on_crash: Callable[[Crash], None], setting: CrashReports, choices: SendChoices
    ) -> None:
        try:
            crash = find_crash(
                self._path.previous_log_file,
                self._path.crash_reports_dir,
                self._clock(),
                sdk_cache=sdk_cache_dir(self._path.cache_dir),
                home=os.path.expanduser("~"),
            )
        except Exception:
            logger.exception("Could not look for a crash of the session before")
            crash = None
        if setting == CrashReports.ASK and self._dsn:
            crash = self._with_unanswered(crash)
        if crash is None:
            logger.info("Crash check: no crash")
        else:
            logger.info(
                "Crash check: %s, report %s, %d pending reports, %d unanswered",
                "crash line" if crash.line is not None else "no crash line",
                crash.report.event_id if crash.report is not None else "none",
                len(crash.reports),
                len(crash.unanswered),
            )
            if self._opens_window(crash, setting):
                self._timers.call_from_thread(lambda: on_crash(crash))
        if not self._dsn:
            return
        if setting == CrashReports.NEVER:
            # Reports marked before the setting became Never are kept, and sent if it changes back.
            logger.info("Crash reports: none sent, crash_reports is never")
            return
        try:
            if setting == CrashReports.ALWAYS:
                folder = self._path.crash_reports_dir
                unmarked = [r for r in pending_reports(folder) if send_choices(r) is None]
                mark_to_send(unmarked, choices)
        except Exception:
            logger.exception("Could not mark the crash reports to be sent")
        self._upload()

    def _opens_window(self, crash: Crash, setting: CrashReports) -> bool:
        """Whether the crash window opens for the crash: for a crash line in every build; in a
        reporting build also for reports: with Ask for those not answered (crash.unanswered,
        filled only then), with Always for a new one (to say that it was sent), with Never not."""
        if crash.line is not None or crash.unanswered:
            return True
        return bool(self._dsn) and setting == CrashReports.ALWAYS

    def _with_unanswered(self, crash: Crash | None) -> Crash | None:
        """The crash with the pending reports the crash window asks about: those not marked to be
        sent. Without a crash of the session before, a crash for the reports left unanswered at
        earlier starts, if there are any, so that the window asks again."""
        try:
            if crash is not None:
                reports = crash.reports
            else:
                reports = tuple(pending_reports(self._path.crash_reports_dir))
            unanswered = tuple(r for r in reports if send_choices(r) is None)
        except Exception:
            logger.exception("Could not look for the crash reports not answered")
            return crash
        if crash is None:
            return Crash(None, None, reports=reports, unanswered=unanswered) if unanswered else None
        return replace(crash, unanswered=unanswered)

    def _marked_reports(self) -> tuple[Report, ...]:
        try:
            reports = pending_reports(self._path.crash_reports_dir)
            return tuple(report for report in reports if send_choices(report) is not None)
        except Exception:
            logger.exception("Could not look for the crash reports marked to be sent")
            return ()

    def _send(self, reports: list[Report], choices: SendChoices) -> None:
        try:
            mark_to_send(reports, choices)
        except Exception:
            logger.exception("Could not mark the crash reports to be sent")
        if self._dsn:
            self._upload()

    def _delete(self, reports: list[Report]) -> None:
        for report in reports:
            try:
                delete_report(report)
            except OSError as e:
                logger.warning("Could not delete the crash report %s: %s", report.name, e)
        logger.info("Crash reports deleted: %d", len(reports))

    def _upload(self) -> None:
        with self._upload_lock:
            try:
                result = upload_marked_reports(
                    self._path.crash_reports_dir, self._dsn, self._clock()
                )
            except Exception:
                # For example a development build with a DSN but without the bundled packages.
                logger.exception("Could not send the crash reports, kept for a later start")
                result = UploadResult(kept=self._marked_reports(), failed=True)
        if result != UploadResult():
            self._timers.call_from_thread(lambda: self.uploaded.emit(result))
