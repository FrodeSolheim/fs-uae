"""The crash window: shown at the start after FS-UAE crashed (a crash line, or a new crash report),
over the other windows, with the crash line and Copy (it to the clipboard), Show log (the crashed
session's log copy, in the system's default program) and Close (also Escape); a crash report found
without a crash line has neither the line nor Show log. It is made of parts: the crash part, in a
reporting build the report part, and the buttons.

The report part (fsuae/services/reportservice.py decides when the window opens): with the setting
Ask, it asks about the pending reports not answered yet (Crash.unanswered), the newest shown and
how many earlier ones wait: Send (marks them to be sent with the ticked choices, remembered, and
sends them), Always send (as Send, and the setting becomes Always), Don't send (deletes them but
their log copies), Show report (the newest report's JSON, in the system's default program) and
About crash reports. Closed without an answer, the reports wait and the next start asks again.
With Always, the start sends them without asking, and the part says what was sent, with the IDs.
With Never, and in other builds, there is no report part."""

import logging
import time
from pathlib import Path

import _fsapp
from fsapp.surfaceapi import surface_api
from fsapp.surfaceapi.v1 import Keycode, KeyDown
from fsgui.button import Button
from fsgui.checkbox import CheckBox
from fsgui.label import Label
from fsgui.layout import HorizontalLayout, VerticalLayout
from fsgui.spacer import Spacer
from fsgui.widget import Widget

from fsuae.crashes import Crash, Report
from fsuae.crashreportsettings import (
    CRASH_REPORTS_DOCUMENTATION_URL,
    INCLUDE_LOG_NOTE,
    INCLUDE_LOG_TEXT,
    INCLUDE_MEMORY_DUMP_NOTE,
    INCLUDE_MEMORY_DUMP_TEXT,
    CrashReports,
    get_include_log,
    get_include_memory_dump,
    set_crash_reports,
    set_include_log,
    set_include_memory_dump,
)
from fsuae.crashupload import SendChoices, UploadResult
from fsuae.gui.theme import secondary_text
from fsuae.gui.workspacewindow import WorkspaceWindow
from fsuae.services.reportservice import ReportService
from fsuae.services.settingsservice import SettingsService

logger = logging.getLogger(__name__)

TITLE = "FS-UAE crashed"
MIN_WIDTH = 560
# The time of a crash from an earlier run, in the crash part.
EARLIER_TIME_FORMAT = "%Y-%m-%d %H:%M"


class CrashWindow(WorkspaceWindow):
    has_zoom_gadget = False
    has_back_gadget = False

    @classmethod
    def open(cls, crash: Crash) -> "CrashWindow":
        """Opens the crash window for the crash, shown and focused."""
        logger.info("Crash window: %s", crash.line if crash.line is not None else "no crash line")
        try:
            service: ReportService | None = ReportService.instance()
        except AttributeError:
            service = None
        return cls(crash, service, SettingsService.instance()).show()

    def __init__(
        self,
        crash: Crash,
        service: ReportService | None = None,
        settings: SettingsService | None = None,
    ) -> None:
        """service: the report service, in a reporting build (None: no report part); settings:
        where the include choices and the setting are read and remembered."""
        super().__init__(TITLE)
        self.crash = crash
        self.service = service
        self.settings = settings
        reporting = service is not None and service.reporting
        setting = service.setting if service is not None else CrashReports.NEVER
        # The reports the window asks about (the service fills them only with Ask).
        self.asked: tuple[Report, ...] = crash.unanswered
        # The names of the reports being sent whose result the window waits for (uploaded).
        self.sending: set[str] = set()
        if reporting and setting == CrashReports.ALWAYS:
            self.sending = {report.name for report in crash.reports}
        self.question: Widget | None = None
        self.include_log: CheckBox | None = None
        self.include_memory_dump: CheckBox | None = None
        self.send_button: Button | None = None
        self.always_send_button: Button | None = None
        self.dont_send_button: Button | None = None
        self.show_report_button: Button | None = None
        self.about_button: Button | None = None
        self.status: Label | None = None
        self.padding = (24, 24, 24, 24)
        VerticalLayout(gap=16)
        self.add_crash_part()
        if self.asked or self.sending:
            self.add_report_part()
        self.add_buttons()
        if service is not None and (self.asked or self.sending):
            self.on(service.uploaded, self._uploaded)
        self.resize_to_fit_content(MIN_WIDTH)
        self.center_window()
        if self.asked:
            logger.info("Crash window asks about %d pending crash reports", len(self.asked))

    def add_crash_part(self) -> None:
        """That FS-UAE crashed, and the crash line, with Copy (fsgui has no selectable text)."""
        with VerticalLayout(gap=8):
            Label(self._crash_sentence(), wrap=True)
            if self.crash.line is not None:
                with HorizontalLayout(gap=8):
                    Label(self.crash.line, wrap=True, text_color=secondary_text).expand()
                    Button("Copy").on_activate(self.copy_crash_line)

    def _crash_sentence(self) -> str:
        if self.crash.line is not None or self.crash.report is not None:
            return "FS-UAE crashed the last time it ran."
        # Only reports from earlier starts, not answered.
        reports = self.asked or self.crash.reports
        if not reports:
            return "FS-UAE crashed in an earlier run."
        when = time.strftime(EARLIER_TIME_FORMAT, time.localtime(reports[0].time))
        return f"FS-UAE crashed in an earlier run ({when})."

    def add_report_part(self) -> None:
        """With Ask, the question; then (and with Always at once) what was done with the reports."""
        with VerticalLayout(gap=8):
            if self.asked:
                self.question = Widget().fill()
                with self.question:
                    self._add_question()
            self.status = Label("", wrap=True).fill()
            if self.sending:
                self.status.set_text(_sending_text(len(self.sending)))
            else:
                self.status.set_hidden(True)

    def _add_question(self) -> None:
        settings = self.settings
        VerticalLayout(gap=8)
        Label(
            "A crash report helps the developer find and fix the cause. It holds the stacks of "
            "FS-UAE's threads and what it ran on, but nothing that identifies you. Show report "
            "shows it as it would be sent.",
            wrap=True,
        ).fill()
        count = self._count_text()
        if count:
            Label(count, wrap=True, text_color=secondary_text).fill()
        Spacer(height=4)
        self.include_log = CheckBox(INCLUDE_LOG_TEXT)
        self.include_log.set_checked(settings is not None and get_include_log(settings))
        Label(INCLUDE_LOG_NOTE, wrap=True, text_color=secondary_text).fill()
        Spacer(height=4)
        self.include_memory_dump = CheckBox(INCLUDE_MEMORY_DUMP_TEXT)
        self.include_memory_dump.set_checked(
            settings is not None and get_include_memory_dump(settings)
        )
        Label(INCLUDE_MEMORY_DUMP_NOTE, wrap=True, text_color=secondary_text).fill()
        Spacer(height=4)
        with HorizontalLayout(gap=8):
            self.show_report_button = Button("Show report").on_activate(self.show_report)
            self.about_button = Button("About crash reports").on_activate(
                lambda: _fsapp.open_url(CRASH_REPORTS_DOCUMENTATION_URL)
            )
            Spacer(expand=True)
            self.dont_send_button = Button("Don't send").on_activate(self.dont_send)
            self.always_send_button = Button("Always send").on_activate(self.always_send)
            self.send_button = Button("Send").on_activate(self.send)

    def _count_text(self) -> str:
        """How many reports the answer covers, when that is more than the crash's own."""
        count = len(self.asked)
        own = self.crash.report is not None and self.crash.report in self.asked
        earlier = count - 1 if own else count
        if earlier == 0:
            return ""
        if own:
            if earlier == 1:
                return "A crash report from an earlier run waits too; the answer covers both."
            return f"{earlier} crash reports from earlier runs wait too; the answer covers all."
        if earlier == 1:
            return "The crash report of an earlier run waits."
        return f"{earlier} crash reports from earlier runs wait; the answer covers all of them."

    def add_buttons(self) -> None:
        with HorizontalLayout(gap=8):
            Spacer(expand=True)
            if self.crash.log_copy is not None:
                Button("Show log").on_activate(self.show_log)
            Button("Close").on_activate(self.close)

    def choices(self) -> SendChoices:
        """The include choices as ticked."""
        return SendChoices(
            include_log=self.include_log is not None and self.include_log.checked,
            include_memory_dump=(
                self.include_memory_dump is not None and self.include_memory_dump.checked
            ),
        )

    def send(self) -> None:
        """Remembers the ticked choices, and marks the reports to be sent and sends them."""
        if not self.asked or self.service is None:
            return
        choices = self.choices()
        if self.settings is not None:
            set_include_log(self.settings, choices.include_log)
            set_include_memory_dump(self.settings, choices.include_memory_dump)
        logger.info(
            "Crash window answer: send %d crash reports (log %s, memory dump %s)",
            len(self.asked),
            "included" if choices.include_log else "left out",
            "included" if choices.include_memory_dump else "left out",
        )
        reports = self.asked
        self.sending = {report.name for report in reports}
        self._answered(_sending_text(len(reports)))
        self.service.send(reports, choices)

    def always_send(self) -> None:
        """As Send, and the setting becomes Always."""
        if not self.asked:
            return
        if self.settings is not None:
            set_crash_reports(self.settings, CrashReports.ALWAYS)
            logger.info("Crash window answer: always send")
        self.send()

    def dont_send(self) -> None:
        """Deletes the reports asked about (their log copies stay)."""
        if not self.asked or self.service is None:
            return
        reports = self.asked
        logger.info("Crash window answer: don't send %d crash reports", len(reports))
        self.service.delete(reports)
        if len(reports) == 1:
            self._answered("The crash report was deleted.")
        else:
            self._answered(f"The {len(reports)} crash reports were deleted.")

    def _answered(self, status: str) -> None:
        """Replaces the question with the status."""
        self.asked = ()
        if self.question is not None:
            self.question.set_hidden(True)
        if self.status is not None:
            self.status.set_text(status)
            self.status.set_hidden(False)
        self.resize_to_fit_content(MIN_WIDTH)

    def _uploaded(self, result: UploadResult) -> None:
        """Says what was done with the reports the window is sending; other reports' results (of
        those marked at an earlier start) are left out."""
        if self.status is None or not self.sending:
            return
        if result.failed:
            # Every report being sent is kept, also one the failed upload could not list.
            text = _failed_text(len(self.sending))
        else:
            sent = [r for r in result.sent if r.name in self.sending]
            declined = [r for r in result.declined if r.name in self.sending]
            kept = [r for r in result.kept if r.name in self.sending]
            if not (sent or declined or kept):
                return
            text = _result_text(sent, declined, kept)
        self.sending.clear()
        self.status.set_text(text)
        self.status.set_hidden(False)
        self.resize_to_fit_content(MIN_WIDTH)

    def show_report(self) -> None:
        """Opens the newest report asked about, as JSON, with the system's default program."""
        if not self.asked:
            return
        _fsapp.open_url(Path(self.asked[0].event_json).as_uri())

    def copy_crash_line(self) -> None:
        if self.crash.line is None:
            return
        surface_api(1).set_clipboard_text(self.crash.line)
        logger.info("Crash line copied to the clipboard")

    def show_log(self) -> None:
        """Opens the crashed session's log copy with the system's default program."""
        if self.crash.log_copy is None:
            return
        _fsapp.open_url(Path(self.crash.log_copy).as_uri())

    def on_close(self) -> None:
        if self.asked:
            logger.info(
                "Crash window closed without an answer: %d crash reports wait", len(self.asked)
            )
        else:
            logger.info("Crash window closed")

    def on_key_down(self, event: KeyDown) -> None:
        if event.keycode == Keycode.ESCAPE and not event.repeat:
            self.close()


def _sending_text(count: int) -> str:
    if count == 1:
        return "Sending the crash report..."
    return f"Sending {count} crash reports..."


def _failed_text(count: int) -> str:
    if count == 1:
        return (
            "The crash report could not be sent (the log says why). It is kept, and sent at a "
            "later start."
        )
    return (
        f"The {count} crash reports could not be sent (the log says why). They are kept, and "
        "sent at a later start."
    )


def _result_text(sent: list[Report], declined: list[Report], kept: list[Report]) -> str:
    """What was done with the reports sent: the IDs of those sent (the newest first), and what
    happened to the others."""
    sentences = []
    if len(sent) == 1:
        sentences.append(f"The crash report was sent. Its ID is {sent[0].event_id}.")
    elif sent:
        ids = ", ".join(report.event_id for report in sent)
        sentences.append(f"{len(sent)} crash reports were sent. Their IDs are {ids}.")
    if sent:
        sentences.append("Sent.txt in the crash reports folder lists the reports sent.")
    if len(declined) == 1:
        sentences.append("The server did not take a crash report, and it was deleted.")
    elif declined:
        sentences.append(
            f"The server did not take {len(declined)} crash reports, and they were deleted."
        )
    if len(kept) == 1:
        sentences.append("The crash report could not be sent now; it is sent at a later start.")
    elif kept:
        sentences.append(
            f"{len(kept)} crash reports could not be sent now; they are sent at a later start."
        )
    return " ".join(sentences)
