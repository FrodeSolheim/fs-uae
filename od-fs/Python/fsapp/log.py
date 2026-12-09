"""Python's output in the log: the logging module's records, sys.stdout and sys.stderr, and the
exceptions that nothing caught.

Everything goes through _fsapp.log(priority, text), which logs the text with SDL's logging, so that
Python's lines take the same way into the log as the C side's (fs/log.h), with their thread's name
and in order with them. The log splits a text with newlines into one log line per line.

install() is called by fsapp (fsapp_main_install_python_log) right after Python is initialised,
before any other of the program's Python code is imported. sys.__stdout__ and sys.__stderr__ stay
the real streams.
"""

import io
import logging
import os
import sys
import threading
import traceback
import types

import _fsapp

# The format of a logging record's text: its logger's name before the message. The log line shows
# the time, the thread and the level.
LOG_RECORD_FORMAT = "%(name)s: %(message)s"


def priority_for_level(level: int) -> int:
    """SDL's log priority for a logging level: a level between two of logging's named levels has
    the lower one's priority."""
    if level >= logging.CRITICAL:
        return _fsapp.LOG_PRIORITY_CRITICAL
    if level >= logging.ERROR:
        return _fsapp.LOG_PRIORITY_ERROR
    if level >= logging.WARNING:
        return _fsapp.LOG_PRIORITY_WARN
    if level >= logging.INFO:
        return _fsapp.LOG_PRIORITY_INFO
    return _fsapp.LOG_PRIORITY_DEBUG


class LogHandler(logging.Handler):
    """Hands each logging record to the log, with its level as SDL's priority. A record of
    several lines (a traceback with exc_info) is several log lines."""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(logging.Formatter(LOG_RECORD_FORMAT))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            _fsapp.log(priority_for_level(record.levelno), self.format(record))
        except Exception:
            self.handleError(record)


class LogStream(io.TextIOBase):
    """A text stream that hands each complete line written to it to the log, at the priority
    given. A partial line is kept until its newline, or until the stream is flushed."""

    encoding = "utf-8"
    errors = "backslashreplace"

    def __init__(self, priority: int, name: str) -> None:
        super().__init__()
        self._priority = priority
        self._name = name
        self._partial = ""
        # Reentrant, so that a write from a signal handler on the same thread cannot deadlock.
        self._lock = threading.RLock()

    @property
    def name(self) -> str:
        return self._name

    def writable(self) -> bool:
        return True

    def isatty(self) -> bool:
        return False

    def write(self, text: str) -> int:
        if not isinstance(text, str):
            raise TypeError(f"write() argument must be str, not {type(text).__name__}")
        with self._lock:
            lines, newline, self._partial = (self._partial + text).rpartition("\n")
            if newline:
                _fsapp.log(self._priority, lines)
        return len(text)

    def flush(self) -> None:
        with self._lock:
            if self._partial:
                partial, self._partial = self._partial, ""
                _fsapp.log(self._priority, partial)


def log_exception(
    header: str,
    exc_type: type[BaseException],
    exc_value: BaseException | None,
    exc_traceback: types.TracebackType | None,
) -> None:
    """Logs an exception that nothing caught at priority error: the header line (if any) and the
    traceback, in one call, so that its lines stay together."""
    text = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback)).rstrip("\n")
    _fsapp.log(_fsapp.LOG_PRIORITY_ERROR, f"{header}\n{text}" if header else text)


def excepthook(
    exc_type: type[BaseException],
    exc_value: BaseException,
    exc_traceback: types.TracebackType | None,
) -> None:
    log_exception("", exc_type, exc_value, exc_traceback)


def threading_excepthook(args: threading.ExceptHookArgs) -> None:
    # Silent about SystemExit, as threading's own hook.
    if args.exc_type is SystemExit:
        return
    name = args.thread.name if args.thread is not None else threading.get_ident()
    header = f"Exception in thread {name}:"
    log_exception(header, args.exc_type, args.exc_value, args.exc_traceback)


def unraisablehook(unraisable: "sys.UnraisableHookArgs") -> None:
    # The header line as Python's own hook writes it.
    header = unraisable.err_msg or "Exception ignored in"
    if unraisable.object is not None:
        try:
            header += f": {unraisable.object!r}"
        except Exception:
            header += ": <object repr() failed>"
    else:
        header += ":"
    log_exception(header, unraisable.exc_type, unraisable.exc_value, unraisable.exc_traceback)


def install() -> None:
    """Sends Python's output to the log: sys.stdout at priority info, sys.stderr at priority warn,
    the logging module's records through the root logger's handler (at level info), and the
    exceptions that nothing caught (sys.excepthook, threading.excepthook, sys.unraisablehook) at
    priority error. An exception that ends the UI thread does not reach these hooks: fsapp's C side
    logs it and shows the error (fs/app/pythonthread.cpp)."""
    sys.stdout = LogStream(_fsapp.LOG_PRIORITY_INFO, "<stdout>")
    sys.stderr = LogStream(_fsapp.LOG_PRIORITY_WARN, "<stderr>")
    root = logging.getLogger()
    root.addHandler(LogHandler())
    root.setLevel(logging.INFO)
    # faulthandler stays off: on Windows its vectored exception handler would report every fault
    # that the JIT handles itself, in normal runs.
    sys.excepthook = excepthook
    threading.excepthook = threading_excepthook
    sys.unraisablehook = unraisablehook


def print_test_traceback_maybe() -> None:
    """A test hook: with FSAPP_TEST_PYTHON_TRACEBACK=1, prints a traceback to sys.stderr, as
    an unhandled exception's would be (the log test checks that it is in the log)."""
    if os.environ.get("FSAPP_TEST_PYTHON_TRACEBACK") != "1":
        return
    try:
        raise RuntimeError("A test traceback (FSAPP_TEST_PYTHON_TRACEBACK)")
    except RuntimeError:
        traceback.print_exc()


class _RaisesInDel:
    def __del__(self) -> None:
        raise RuntimeError("A test unraisable exception (FSAPP_TEST_PYTHON_EXCEPTIONS)")


def _raise_in_thread() -> None:
    raise RuntimeError("A test exception in a thread (FSAPP_TEST_PYTHON_EXCEPTIONS)")


def raise_test_exceptions_maybe() -> None:
    """A test hook: with FSAPP_TEST_PYTHON_EXCEPTIONS=1, gives an exception to sys.excepthook (as
    PyErr_Print does), ends a thread with one and raises an unraisable one in __del__ (the log test
    checks that each is in the log once)."""
    if os.environ.get("FSAPP_TEST_PYTHON_EXCEPTIONS") != "1":
        return
    try:
        raise RuntimeError("A test uncaught exception (FSAPP_TEST_PYTHON_EXCEPTIONS)")
    except RuntimeError:
        sys.excepthook(*sys.exc_info())
    thread = threading.Thread(target=_raise_in_thread, name="fsapp-test-exception")
    thread.start()
    thread.join()
    _RaisesInDel()
