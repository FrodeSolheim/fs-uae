# Crash reporting

How crash handling and reporting work, how to build and test them, and how the official builds are set up. What users see after a crash, their choices and the privacy information are in [Crash reporting](../Crash%20reporting.md). In this page:

- A **reporting build** is one configured with `--with-sentry` and a DSN (`--with-sentry-dsn`), which only the official builds are ([below](#official-builds)). Every other build has no crash reporting code, or does not start it.
- **The SDK** is [sentry-native](https://github.com/getsentry/sentry-native), with its `native` backend: a signal handler or exception filter in FS-UAE's process, and a helper executable, `sentry-crash` (`sentry-crash.exe` on Windows), which reads the crashed process's threads.
- An **envelope** is Sentry's file format for an event and its attachments: a JSON header line, and for each item a JSON header line with its length, then its content.
- A **pending report** is a crash report in the crash reports folder that is neither sent nor declined.

Everything but the crash line, the previous log file and the debug symbols is in `od-fs/fsuae` and in the Python package `fsuae`: the SDK's start in `fsuae-crashreporter.cpp` (every call to the SDK, so that changing the SDK or its backend touches that file only), and in Python `crashes.py` (finding a crash, the crash reports folder), `envelopes.py` (reading, cleaning and writing envelopes), `crashupload.py` (marking and sending), `services/reportservice.py` (the report service), `crashwindow.py`, `crashreportsettings.py`, `crashreporter.py` (whether the build reports) and the Crash reports page in `settingswindow.py`. The modules about files (`crashes.py`, `envelopes.py`, `crashupload.py`) have no UI.

## The crash line

The log's crash handlers (`fs/log.cpp`, see [Log](Log.md#the-last-lines-before-a-crash)) write the lines still queued when FS-UAE crashes, and then one more line, the crash line, as the last line of the log file and of stdout. It is a line of the crashing thread at level error, and its message starts with `Crash: ` (`FS_LOG_CRASH_PREFIX` in `fs/log.h`), which tells a crash from a normal end:

```
     12.345678 emu    E Crash: SIGSEGV (SEGV_MAPERR) at 0x0, instruction FS-UAE+0x53c7d4
     12.345678 emu    E Crash: SIGILL (ILL_ILLOPN), instruction FS-UAE+0x1a2b3c
     12.345678 emu    E Crash: SIGABRT (sent)
     12.345678 emu    E Crash: EXCEPTION_ACCESS_VIOLATION (write) at 0x0, instruction FS-UAE+0x41537
```

On Linux and macOS, from the handler of the crash signals (SIGSEGV, SIGBUS, SIGILL, SIGFPE and SIGABRT):

- The signal and its code's name (`si_code`; the code in hex when it has no name here).
- `at` the faulting address (`si_addr`), for SIGSEGV and SIGBUS.
- `instruction`: the instruction that crashed, from the handler's context (`rip` on x86-64, `pc` on ARM64), as `FS-UAE+0x<offset>` when it is in FS-UAE's executable, the raw address when it is in a library or generated code. Where the executable is in memory is recorded when the log is set up: on Linux, the main program's loadable segments, with the offset from its load address, which is the address in the executable's file; on macOS, the main image's `__TEXT` segment, with the offset from its Mach-O header.
- A signal that was sent (`abort()`, `raise`, `kill`) has neither address nor instruction: `(sent)`.

On Windows, from the unhandled exception filter:

- The exception code's name (`EXCEPTION_ACCESS_VIOLATION`, `EXCEPTION_ILLEGAL_INSTRUCTION`, `EXCEPTION_INT_DIVIDE_BY_ZERO`, `EXCEPTION_STACK_OVERFLOW`, …), or `exception` and the code in hex.
- For an access violation (and an in-page error): `(read)`, `(write)` or `(execute)`, and `at` the address accessed.
- `instruction`: the exception's address, as `FS-UAE+0x<offset>` when it is in FS-UAE's executable (the offset from the main module's base, its image's relative virtual address; the image is recorded when the log is set up, from the module's base and `SizeOfImage`), the raw address otherwise.
- `abort()` does not raise an exception: the C runtime calls the log's SIGABRT handler (installed with the C runtime's `signal()`), which writes `Crash: SIGABRT (sent)` as on Linux and macOS, and the program then ends with exit code 3 as before.

The handler puts the line together by hand (no `printf`, no allocation, no lock) and writes it with `write` (`WriteFile` on Windows) alone; its time is taken from the performance counter, since SDL's clock may have been shut down by `SDL_Quit` (as SDL's assertion handler does before it aborts). The thread's name comes from a table of the names of the threads that have logged, by thread id, not from the thread's own thread-local name, whose first use in a thread can allocate; a thread that never logged is named by its id. Faults that the JIT handles never reach the handler, so they make no crash line.

Once the handler has begun, nothing else is written to the log file or stdout: the log writer finishes the batch it is writing (the handler waits for it a while) and writes no more, and neither do threads writing directly, so the crash line stays last also while the crash goes on (the SDK's handler after the log's may take a while) and other threads go on logging.

## The previous log file

At each start, before the log file is opened for writing, the log file of the session before is renamed to the previous log file, replacing the one before: `FS-UAE-5.previous.log.txt` next to `FS-UAE-5.log.txt`. For a log file given with `FS_LOG_FILE`, `.previous` goes before the file name's extension (`.log.txt` counts as one: `run.txt` keeps `run.previous.txt`, `run.log.txt` keeps `run.previous.log.txt`), or at the end of a name without one. The log says so (`Previous log file: <path>`, after `Log file: <path>`); if the rename fails, it logs a warning and the log file is overwritten. The single-instance lock is taken before the log file is opened, so that a second FS-UAE that stops with "already running" does not rename the running one's log file.

`FS_GetPreviousLogFilePath()` (`fs/log.h`) gives its path, or NULL when this start kept none (also when an older one is still on disk), and Python has it from `_fsuae_main.get_directories()` (`previous_log_file`) as `PathService.previous_log_file`. No previous log file means no crash.

## At the next start

When the UI starts, the report service (`ReportService`) looks for a crash of the session before on a worker thread, `crash-reports`, with `find_crash` in `crashes.py`, in every build:

1. **The crash line:** the previous log file's last line (read from its last 4 KiB) is a crash line when it is at level error and its message starts with `Crash: `. A missing or empty previous log file is no crash.
2. **The SDK's reports:** every `<event id>.envelope` the SDK's helper left in its cache folder (`<cache dir>/sentry-native/cache`) is moved into the crash reports folder (`PathService.crash_reports_dir`, `<logs dir>/Crash reports`, the one place the folder is named) as `FS-UAE-5 <YYYY-MM-DD HH.MM.SS> <event id>.envelope`, named for the event's time in local time (the file's modification time when the event has none), with the home directory replaced by `~` ([cleaning](#cleaning-a-report)), and the event as JSON indented by 2 beside it (`.json`, for *Show report*). The memory dump, `<event id>.dmp`, is moved as `... <event id>.dmp`, unchanged. The SDK's envelope is removed last, so that a move cut short is done again, the same way, at the next start. An envelope that cannot be read, has no event or an event ID that is not one is left in the SDK's cache with a warning. Builds without the SDK have no such folder.
3. **The log copy:** with a crash line, the previous log file is copied into the crash reports folder (made then). A new report whose time is within the crashed session (from the log's start, its modification time minus its last line's time, to its modification time, 2 s either way) is that crash's: the copy is then named for it, `... <event id>.log.txt`, and cleaned like the report; otherwise it is `FS-UAE-5 <YYYY-MM-DD HH.MM.SS>.log.txt`, the previous log file's modification time in local time, and a copy of it byte for byte. A copy that fails logs a warning, and *Show log* then opens the previous log file itself.
4. **The limits:** the folder is kept to 10 crashes and 30 days ([below](#the-crash-reports-folder)), at every start, also without a crash.

Reports are cleaned once, when they are moved: nothing already in the crash reports folder is read or rewritten. The service logs `Crash check: no crash`, or `Crash check: crash line|no crash line, report <event id>|none, <n> pending reports, <n> unanswered`, and hands the crash to the UI thread (`TimerService.call_from_thread`), which opens the crash window in a UI frame, over the windows the start opened. The start after that keeps that session's log as the previous log file, which has no crash line, so the window opens once per crash.

The crash window (`CrashWindow`) opens:

- for a crash line, in every build and with every setting;
- in a reporting build with *Ask*, for the pending reports that are not answered (not [marked to be sent](#sending-reports)), also those left from earlier starts, so that a window closed without an answer asks again at the next start (it then says `FS-UAE crashed in an earlier run (<date> <time>).`);
- in a reporting build with *Always*, for a new report, to say that it was sent.

With *Never*, and in builds that do not report, a report without a crash line opens nothing, and the window has no report part. The window logs `Crash window: <crash line>` (or `no crash line`) when it opens; `Crash window asks about <n> pending crash reports`; `Crash window answer: send <n> crash reports (log included|left out, memory dump ...)`, `always send` or `don't send <n> crash reports`; `Crash line copied to the clipboard`; and `Crash window closed without an answer: <n> crash reports wait` or `Crash window closed`. *Send* stores the include choices (`crashreportsettings.py`) and calls `ReportService.send`, which marks the reports and sends them on a worker thread, `crash-upload`; *Always send* also sets `crash_reports = always`; *Don't send* calls `ReportService.delete`, which deletes them on a worker thread, `crash-delete` (`Crash reports deleted: <n>`). The window follows the service's `uploaded` signal for its own reports and shows their IDs, the reports the server declined, or that they are kept for a later start.

## Cleaning a report

`clean_envelope` in `envelopes.py` replaces the home directory (`os.path.expanduser("~")`) with `~` in the envelope's header and every item's headers, in the JSON of every item that is not an attachment (the event: module paths, frames, contexts, keys too), and in attachments that are text or JSON; other attachments, such as a memory dump, are left as they are, since Python cannot clean memory. The envelope is then written again with the items' new lengths, to a temporary file renamed over the old one. The log copy is cleaned with the same rule (`clean_text`), read and written with `surrogateescape`, so that a log that is not valid UTF-8 keeps its other bytes.

The rule: the home directory where it is a whole path or the start of one (followed by a separator, the end, or anything but a letter, digit or `_`; `.` or `-` only when no name character follows) and not preceded by a letter, digit or `_`, so that `/home/ab` is replaced in `/home/ab/x` but not in `/home/ab.old/x` or `/mnt/home/ab/x`. A Windows home matches with either slash and in any case. A home that is a root (`/`, `C:\`) replaces nothing. Only the one spelling of the home directory is replaced: a symlinked home seen by another path is not.

## The crash reports folder

A crash's files are named `FS-UAE-5 <YYYY-MM-DD HH.MM.SS>` with, for a crash with a report, ` <event id>` after it, and the endings of [the files in the crash reports folder](../Crash%20reporting.md#the-files-in-the-crash-reports-folder) (`Crash` and `Report` in `crashes.py`). The name ends at the first dot after the time, so all of a crash's files count as one crash. `apply_limits` keeps at most 10 crashes (`MAX_CRASHES`), none older than 30 days (`MAX_AGE`), and removes the oldest first, all files of a crash together; the crash the start just found is kept and counted first. Only files whose names start with `FS-UAE-5 ` are touched, so that the folder can be shared with other products later, and `Sent.txt` is never removed. A report is pending while its `.envelope` is there; `pending_reports` lists them, the newest first.

## The SDK

The SDK is linked statically into reporting builds, with its `native` backend and no transport of its own (`SENTRY_TRANSPORT=none`). `fsuae_crashreporter_init` starts it in `fsuae_init`, right after the log file is opened and the directories are made: before Python and long before the emulation thread and the JIT. It is not started:

- in a build without the SDK (`Crash reporter: not in this build`) or without a DSN (`Crash reporter: not started: this build has no DSN`);
- when the global setting `crash_reports` is `never` (in any case) in `Settings.ini`, which C reads for this (`fsuae_settings_read` in `fsuae-settings.cpp`, which reads a key of the `[settings]` section as Python's `configparser` does): `Crash reporter: not started: crash_reports is never in <settings file>`;
- when the helper is not next to the real executable (`fsuae_path_get_helper_path`: `Contents/MacOS` in a macOS app bundle, `Libs/<triplet>` in the Linux dist layout, next to the executable otherwise).

Started, it logs `Crash reporter: sentry-native <version> started (DSN host <host>, database <path>)`, with these options:

- The database in the cache directory, `<cache dir>/sentry-native`: the SDK's run folders and its cache folder. Deleting the cache directory between a crash and the next start loses that crash's report, and nothing else.
- The helper's path; the crash reporting mode `NATIVE_WITH_MINIDUMP`, so that the helper walks every thread's stack from outside the crashed process, and the minidump mode `STACK_ONLY`: a memory dump of the threads' registers and stack memory only.
- **Consent required and never given:** a hold, so that the SDK sends nothing, and with `cache_keep` `ALWAYS` keeps every envelope in its cache folder for Python. Whether to send is the user's decision, in `Settings.ini`. No hooks run in the crash path (`on_crash`, `before_send`): the report is completed and cleaned in Python at the next start.
- No session tracking (a session at every start would be usage statistics, not crash reports), client-side symbolication on (`dladdr` on POSIX, DbgHelp on Windows: exported names, so that frames in any library get a name), no screenshot.
- The release `fs-uae@<version>`, and the environment `dev` for a development version (`-dev.` in it) and `release` otherwise.
- The user `{"id": "anonymous"}`, set right after `sentry_init()`: without a user ID, the SDK puts a persistent per-installation ID in every event.
- The tag `origin` (the build's origin) at start, and, when an emulation session starts (`fsuae_crashreporter_on_session_started`, from the glue's `target_run`, not in the crash path), the tags `model`, `cpu`, `chipset` and `jit` (`on` or `off`). A crash before the first session has only `origin`.

The SDK is never closed or started again while FS-UAE runs: that would put back the signal handlers from before it and drop the JIT's.

At a crash, the helper writes `<event id>.envelope` (one item, the event: the exception with the crashing thread's stack and registers, every thread with its frames, the loaded modules with their paths and debug IDs, the OS context, the tags, the release) and `<event id>.dmp` into the cache folder, and sends nothing. On Linux, the memory dump is a few MB for the 40 to 50 threads of an emulation session. The SDK also writes to stderr at a crash, not to stdout or the log. On Linux, the helper inherits FS-UAE's file descriptors and checks every 5 s whether FS-UAE is still running, so files FS-UAE must not leave open to it are opened with `O_CLOEXEC` (the single-instance lock).

In a Linux dist with the SDK, the bundled libraries and Python's extension modules keep their symbol tables ([Distributions](Distributions.md#crash-reporting)): the helper of sentry-native 0.17.7 crashed in libunwind, writing no report, when a crashed thread's stack went through `libSDL3` stripped of its symbol table after `patchelf` had given it a new segment for its rpath; with the symbol table it wrote the report.

## The order of the crash handlers

Every crash handler in FS-UAE passes the faults it does not handle on to the handler that was there before it, as the JITs' handlers do for the faults of their direct memory access (`jit/x86/exception_handler.cpp`, `jit/arm/compemu_support_arm.cpp`), which happen in normal runs. A handler that another part of FS-UAE installs for these signals must do the same. They are installed in this order: the log's (`FS_InitLog`, first thing in `main`), the SDK's in a reporting build (right after the log file is opened), and the JIT's when the emulation starts.

- **Linux and macOS:** a crash goes from the JIT's handler (which keeps its own faults) to the SDK's, which waits for its helper to write the report and then calls the log's, which writes the crash line and lets the process end by the same signal.
- **Windows:** the JIT's vectored exception handler runs first and continues its own faults. The SDK's unhandled exception filter does not call the filter before it, and its SIGABRT handler replaces the log's, so the crash reporter installs the log's filter and SIGABRT handler again right after starting the SDK (`FS_ReinstallCrashHandlers()` in `fs/log.h`, which does nothing on Linux and macOS). A crash then goes from the log's filter, which writes the crash line, to the SDK's, which waits for its helper to write the report. `abort()` goes from the log's SIGABRT handler, which writes `Crash: SIGABRT (sent)`, to the SDK's, which also has its helper write a report (an exception `0x40000015`, `STATUS_FATAL_APP_EXIT`, with the stack from the SDK's handler down through `abort()`) and then ends the program with exit code 3. The log's handlers return at once when the handler before them calls them again.

Python's `faulthandler` stays off: on Windows its vectored exception handler would report every fault the JIT handles itself, and on Linux and macOS it would come before the SDK's handler.

## Sending reports

In a reporting build, unless the setting is *Never*, the report service sends the reports marked to be sent after the check at start, on the same worker thread; with *Always* it first marks every pending report that is not marked, with the remembered include choices. A report is marked by a file beside it, `... <event id>.send`, JSON with `include_log`, `include_memory_dump` and `not_before` (the time a rate limit holds it until), so that a report marked at one start is sent at a later one without asking, and the folder's limits count it with its crash. A `.send` that cannot be read still counts as marked, with nothing included. With *Never*, marked reports are kept and not sent (they are sent if the setting changes back).

`upload_marked_reports` in `crashupload.py` sends the marked reports, the newest first, one `POST` each, through the HTTPS helper (below), to the DSN's envelope endpoint, `<scheme>://<host>/api/<project>/envelope/`, with `Content-Type: application/x-sentry-envelope` and `X-Sentry-Auth: Sentry sentry_version=7, sentry_key=<the DSN's public key>, sentry_client=fs-uae/<version>`. The body is the envelope on disk with the log copy and the memory dump added as attachments as chosen (`FS-UAE-5.log.txt`, `text/plain`; `minidump.dmp`, `event.minidump`, which Sentry processes with the event), a file that is missing left out. The answers:

- **2xx:** the report's `.envelope`, `.json`, `.dmp` and `.send` are deleted (its log copy stays), and a line, the local time and the event ID, is added to `Sent.txt` in the crash reports folder, which keeps its last 100 lines (`Crash report sent: <event id>`).
- **Another 4xx:** the report is deleted the same way; the server will never take it.
- **A rate limit:** `X-Sentry-Rate-Limits` for the categories `error` or `attachment`, or for all, or else `Retry-After` (seconds or an HTTP date), with any status, a 200 too, or a 429 with neither (60 s): every marked report is held until that time (`not_before`), also those marked later, and nothing is sent before then; no connection is made while it holds.
- **A 5xx or a network error:** the report is kept for a later start.

After a hold, a 5xx or a network error, the rest are not tried in that run. With nothing marked, no connection is made. One upload runs at a time (the start's and those of *Send*). After an upload that tried something, the service emits `uploaded` on the UI thread with what it did; when the upload fails with an error (`Could not send the crash reports, kept for a later start` in the log, for example a development build with a DSN but without the Python packages), with every marked report kept and `failed` set.

The HTTPS helper, `fsuae/https.py` ([HTTPS](HTTPS.md)), is the one module every network call goes through: a `requests` session with the operating system's certificates (a `truststore.SSLContext` on the session's adapter: the system's verifier on macOS and Windows, OpenSSL with the distribution's CA file on Linux), `certifi`'s bundle where no CA file is found, the user agent `FS-UAE/<version> (<operating system>; <architecture>)`, a timeout for every request (a report's `POST` gets 10 s to connect and 60 s to read), retries of idempotent requests only (a `POST` is sent once), and the proxies of the environment and, on Windows and macOS, of the system. `requests`, `urllib3`, `idna`, `charset_normalizer`, `certifi` and `truststore` are pinned in `pyproject.toml` and `uv.lock`; the dists bundle them in `Python/Packages` ([Distributions](Distributions.md)), and a development build gets them from `make` ([Building FS-UAE](Building%20FS-UAE.md#third-party-python-packages)).

## Python exceptions

Python exceptions are not sent as reports; they go to the log. `fsapp/log.py` sets `sys.excepthook`, `threading.excepthook` and `sys.unraisablehook` right after Python is initialised: each logs the exception and its traceback as error lines, with a header line where Python's own hook has one (`Exception in thread <name>:`, `Exception ignored in: <object>`), and `threading.excepthook` stays silent about `SystemExit`, as Python's does. An exception that ends the UI thread is logged by fsapp's C side instead (`fsapp-pythonthread.cpp`), also as error lines, and not twice. These hooks do not open the crash window.

## Debug symbols and looking up addresses

The dists are stripped. Each has a symbols archive next to it, `FS-UAE_<version>_<triplet>_symbols.tar.xz`, with the debug file (Linux), dSYM (macOS) or PDB (Windows) of FS-UAE's executable (and, with the SDK, of the helper), at their paths relative to the dist. What it holds, how it is made and checked, and where it is kept (with a tagged release on its GitHub Release, otherwise as an artifact of the workflow run) is in [Distributions](Distributions.md#debug-symbols).

To look up the instruction of a crash line (`FS-UAE+0x<offset>`), use the build's unstripped executable, or unpack the dist and its symbols archive into one directory. On Linux, the offset into the position-independent executable is the address to look up in the debug file (or the unstripped executable):

```sh
mkdir fs-uae
tar -xJf FS-UAE_<version>_x86_64-linux-gnu.tar.xz -C fs-uae
tar -xJf FS-UAE_<version>_x86_64-linux-gnu_symbols.tar.xz -C fs-uae
addr2line -f -C -i -e fs-uae/FS-UAE.debug 0x1a2b3c
gdb -batch -ex "info symbol 0x1a2b3c" -ex "info line *0x1a2b3c" fs-uae/FS-UAE
```

`gdb` reads `FS-UAE.debug` through the executable's debug link, so a backtrace or a core dump of the dist's `FS-UAE` (`gdb fs-uae/FS-UAE core`) gets function names and lines too. For a development build: `addr2line -f -C -i -e fs-uae 0x1a2b3c`.

On macOS, the offset is from the executable's Mach-O header, the start of its `__TEXT` segment, which is at `0x100000000` in the file (`otool -l` shows it as `vmaddr`). `atos` takes that address as the load address (`-l`) and the address to look up as the two added (for a development build, `-o fs-uae`); on an x86_64 Mac, use `-arch x86_64` and the x86_64 dist's symbols archive:

```sh
mkdir fs-uae-symbols
tar -xJf FS-UAE_<version>_arm64-apple-darwin_symbols.tar.xz -C fs-uae-symbols
atos -o fs-uae-symbols/FS-UAE.app.dSYM/Contents/Resources/DWARF/FS-UAE -arch arm64 \
    -l 0x100000000 $(printf '%#x' $((0x100000000 + 0x1a2b3c)))
```

An address from a macOS crash report (`~/Library/Logs/DiagnosticReports`) is looked up with the same command and the load address of `FS-UAE` that the report lists under its binary images.

On Windows, the offset is relative to the executable's image base, which is what `llvm-symbolizer --relative-address` takes. It finds the PDB next to the executable through the name in its debug directory; without it there, it says `'FS-UAE.pdb': No such file or directory`:

```sh
mkdir fs-uae
unzip -q FS-UAE_<version>_x86_64-w64-mingw32.zip -d fs-uae
tar -xJf FS-UAE_<version>_x86_64-w64-mingw32_symbols.tar.xz -C fs-uae
llvm-symbolizer --obj=fs-uae/Libs/x86_64-w64-mingw32/FS-UAE.exe --relative-address -i 0x1a2b3c
```

Or add the offset to the image base in the executable's header (`ImageBase` in `objdump -p fs-uae.exe`, `0x400000` for FS-UAE's builds): `llvm-symbolizer --obj=fs-uae.exe 0x5a2b3c`, or `addr2line -f -C -i -e fs-uae.exe 0x5a2b3c` for a build with DWARF debug information (not made with `--enable-pdb`). For a build with the PDB crashed on purpose (`FSUAE_TEST_CRASH=null`), `Crash: EXCEPTION_ACCESS_VIOLATION (write) at 0x0, instruction FS-UAE+0x41d37` looks up to `crash_for_test` in `od-fs/fsuae/fsuae-main.cpp`, the line of the null pointer write. With the unpacked `Libs\x86_64-w64-mingw32` in their symbol path, Visual Studio and WinDbg load the PDB for the dist's `FS-UAE.exe` or a crash dump of it.

In Sentry, the official dists' debug files name the functions and lines of a report's frames ([below](#official-builds)). Frames in the bundled libraries and the system's have the exported names the SDK gave them on the user's machine. JIT-compiled code has no names and no unwind information.

## Building with the SDK

Builds have no crash reporting code unless configured with `--with-sentry`, which links sentry-native statically and copies its helper next to the executable in the build directory (for the default build, `make -C od-fs` copies it next to `od-fs/fs-uae` too, and removes one left from an earlier build). On Linux and macOS, the env system builds sentry-native into the env prefix (`od-fs/build/env/packages/sentry-native`, which `od-fs/build/env/setup` without arguments builds with the other packages), and a bare `--with-sentry` means that prefix:

```sh
od-fs/build/env/setup sentry-native
od-fs/configure --with-sentry --with-sentry-dsn=<dsn>
make -C od-fs
```

This configures the default build, which runs as `od-fs/fs-uae`. To keep a build without the SDK as well, give the one with it a build directory of its own (`FSUAE_BUILD=sentry` for both commands, see [Building FS-UAE](Building%20FS-UAE.md)), and run its `fs-uae` from there: only the default build is copied into `od-fs`.

`--with-sentry=<prefix>` takes sentry-native from another prefix (`include/sentry.h`, `lib/libsentry.a` and `bin/sentry-crash`). For Windows, `od-fs/build/windows/extra-libs.sh` builds it into the MinGW prefix with libmpeg2 and PortMidi (the cross-build's quasi-msys2, or native MSYS2's with `od-fs/build/prepare`), and a bare `--with-sentry` means that prefix (for the cross-build, `od-fs/build/windows/crossbuild/configure --with-sentry --with-sentry-dsn=<dsn>`); the helper is `sentry-crash.exe`, which the layout step puts next to `Libs/x86_64-w64-mingw32/FS-UAE.exe`.

`--with-sentry-dsn=<dsn>` (only with `--with-sentry`, `http(s)://<key>@<host>/<project>`) sets the DSN; configure warns without one, and FS-UAE then does not start the SDK. The project's DSN is not in the repository, so that only builds given it can send to it. A build with the SDK and a DSN is a reporting build: Python gets the DSN as `_fsuae_main.CRASH_REPORTS_DSN` (`""` in other builds; `crashreporter.py`'s `get_dsn()` and `is_reporting_build()`), and the Settings window has the Crash reports page, and the crash window its crash report parts, only there. Sending needs the Python packages ([above](#sending-reports)). Distribution and OBS packages, which do not pass these options, have no SDK and no new dependency.

## Testing crashes

`FSUAE_TEST_CRASH` (a testing aid, not for users) makes FS-UAE crash on purpose: the emulation thread logs `Crashing for the test (FSUAE_TEST_CRASH=<kind>)` and then, with `null`, writes through a null pointer, with `abort`, calls `abort()`, and with `assert`, fails an SDL assertion (with `SDL_ASSERT=abort`, so that SDL does not ask). With `-later` after the kind (`null-later`), a thread of its own, `crash`, does it 2 s after the emulation thread has started, while the emulation runs, after the JIT (when on) has installed its handler.

Everything but the official workflows can be tried on one machine, with nothing sent:

- **A development build with the SDK** ([above](#building-with-the-sdk)) and a DSN that points to an address on your own machine, such as `http://test@127.0.0.1:47391/1`, which the crash tests expect (they listen on that port to see that nothing connects).
- **A crash, then a start:** `FSUAE_TEST_CRASH=null` leaves the envelope and the memory dump in `<cache dir>/sentry-native/cache` and the crash line last in the log; the next start moves and cleans them, and the crash window asks. `FSUAE_TEST_CRASH=null-later` with the JIT on tries the order of the handlers; a boot with the JIT and no crash must leave no report.
- **Sending:** a small HTTP server on the DSN's address that saves what it gets and answers 200, 429 with `Retry-After`, another 4xx or nothing; then *Send*, or `crash_reports = always`. A test project in Sentry takes real reports from local builds and symbolicates them once their debug files are uploaded ([by hand](#uploading-symbols-by-hand)).
- **A dist with the SDK** and such a DSN ([Distributions](Distributions.md#crash-reporting)).

The tests: `od-fs/tests/log` crashes FS-UAE headless and checks the crash line, the kept log, the crash window and, in a build with the SDK and the test's DSN, the report on disk, moved and cleaned at the next start, asked about, and not sent (on Windows, under Wine, by hand); `od-fs/tests/crashes` tests finding crashes, envelopes, cleaning, sending against a local HTTP server, the report service and the crash window, with an envelope from a crash on Linux as the fixture; `od-fs/tests/https` the HTTPS helper; `od-fs/tests/fs` the crash line staying last while other threads log. See [Automated tests](Automated%20tests.md).

## Official builds

The official dists (those the dist workflow, `.github/workflows/dist.yml`, makes in `FrodeSolheim/fs-uae` for tags, pushes to `main` and manual runs, not pull requests: the dists whose origin is "Official build") are made with the SDK (`FSUAE_DIST_SENTRY=1`) and the DSN in the repository variable `SENTRY_DSN` (`FSUAE_DIST_SENTRY_DSN`); reports from the `dev` pre-release and other development versions have the environment `dev`, those from releases `release`. Forks, pull requests and dists made elsewhere get no SDK and no DSN. What to set, and what happens without it, is in [Releasing](Releasing.md#crash-reporting).

### Debug symbols in Sentry

After making and keeping a dist with the SDK, each dist job uploads its debug files to the Sentry project of the DSN, in its "Upload the symbols to Sentry" step (`od-fs/build/dist/upload_symbols.py <triplet>`, with a pinned `sentry-cli`, downloaded and checked against its SHA-256): those of the symbols archive (the debug file, dSYM or PDB of the executable and of the helper), with which Sentry names the functions and lines of a report's frames, and from the dist FS-UAE's executable and the helper, whose unwind information (which the debug files do not have) Sentry walks the stacks of a memory dump with. The bundled libraries and Python's extension modules are not uploaded. `sentry-cli` skips files the project already has. The project is the number at the end of the DSN's path (or `SENTRY_PROJECT`); the organization and its region come from the auth token, `SENTRY_AUTH_TOKEN`, an organization token, which only that step gets (`od-fs/tests/build/test_workflows.py` checks it). Without the token, or without a DSN (the variable not set) and `SENTRY_PROJECT`, the step warns and uploads nothing; a DSN without a project number is an error. A failed upload shows on the run's summary page but does not fail the job, so that it does not hold up a release: upload the files by hand then.

`sentry-cli debug-files check <file>` shows what a file has: the Linux debug file with its compressed sections and the PDB with its line tables have `debug` (and `symtab`), the executables `unwind`.

### Uploading symbols by hand

For a dist made locally to test with (to a project or environment for local testing, not the official builds' one), or for a run whose upload failed, with an auth token of the organization: unpack the dist and its symbols archive (for a run, its artifacts) into directories of their own, and upload the symbols and the dist's executable and helper with `sentry-cli`, giving the project the reports go to (the number at the end of the DSN, or its name):

```sh
mkdir dist symbols
tar -xJf FS-UAE_<version>_x86_64-linux-gnu.tar.xz -C dist
tar -xJf FS-UAE_<version>_x86_64-linux-gnu_symbols.tar.xz -C symbols
SENTRY_AUTH_TOKEN=<token> sentry-cli debug-files upload --wait --project <project> symbols \
    dist/FS-UAE dist/Libs/x86_64-linux-gnu/sentry-crash
```

For a Windows dist, unzip it instead, and upload `Libs/x86_64-w64-mingw32/FS-UAE.exe` and `sentry-crash.exe` next to it (not the `FS-UAE.exe` at the top, which only starts it); for a macOS dist, copy `FS-UAE.app` off the `.dmg`, and upload `FS-UAE.app/Contents/MacOS/FS-UAE` and `sentry-crash` next to it. For a dist just made in a clone, `od-fs/build/dist/upload_symbols.py <triplet>` does the same with the files in the dist build directory, for the project of `FSUAE_DIST_SENTRY_DSN` (or `SENTRY_PROJECT`), downloading the pinned `sentry-cli` (or the one `SENTRY_CLI` names).
