/*
 * The log: what SDL's logging writes to (see log.h).
 *
 * A thread that logs copies its log line into the log queue and returns; the log writer thread
 * takes the lines out in batches and writes them to the log file and stdout. Before the log writer
 * starts and after it stops, the thread that logs writes its line itself (writing directly). Until
 * the log file is opened, what is written to stdout is also kept in the startup backlog, which is
 * written into the log file first.
 *
 * Copyright (c) 2025-2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/log.h"

#include "fs/path.h"
#include "fs/thread.h"

#include <SDL3/SDL.h>
#include <stdio.h>
#include <stdlib.h>

#include <atomic>
#include <deque>
#include <string>
#include <type_traits>
#include <vector>

#if defined(_WIN32)
#include <signal.h>
#include <windows.h>
#else // !defined(_WIN32)
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <time.h>
#include <sys/ucontext.h>
#include <unistd.h>
#if defined(__APPLE__)
#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#elif defined(__linux__)
#include <link.h>
#endif // defined(__APPLE__) / defined(__linux__)
#endif // defined(_WIN32)

// -------------------------------------------------------------------------------------------------
// The log queue: log lines waiting for the log writer, in a byte ring allocated once. Its
// functions are pure (no locking, no I/O, no allocation): the log holds its queue mutex around
// them. Unit tested by od-fs/tests/fs (which includes this file).

// The longest text of a log line; a longer one is cut, with LOG_CUT_MARK at its end.
#define LOG_MAX_TEXT_BYTES 4096
#define LOG_CUT_MARK "[...]"
#define LOG_CUT_MARK_BYTES (sizeof(LOG_CUT_MARK) - 1)

// The thread's name in a log line, with its terminating zero (a longer name is cut).
#define LOG_THREAD_NAME_BYTES 16

// A log line in the ring (and in a batch taken out of it): this header, then its text (without a
// terminating zero), padded to a multiple of 8 bytes. A size of 0 marks the rest of the ring as
// skipped: the next line is at the ring's start. to_stdout says whether the line goes to stdout
// (its priority was at stdout's level or above when it was queued); every line goes to the log
// file.
typedef struct LogLine {
    Uint32 size;
    Uint16 text_length;
    Uint8 priority;
    Uint8 to_stdout;
    Sint64 time_ns;
    char thread[LOG_THREAD_NAME_BYTES];
} LogLine;

typedef struct LogQueue {
    // The ring (8-byte aligned) and its size (a multiple of 8).
    Uint8 *ring;
    size_t size;
    // Where the next line goes, where the oldest one is, and the bytes in use (skipped bytes
    // included), which tells a full ring from an empty one.
    size_t head;
    size_t tail;
    size_t used;
    // Lines that did not fit, since the last batch.
    Uint64 dropped;
    // The lines put in and taken out so far, which place the channel lines among them.
    Uint64 put;
    Uint64 taken;
    // The lowest priority of the lines that go to stdout (SDL_LOG_PRIORITY_INVALID for all).
    int stdout_priority;
} LogQueue;

static void InitLogQueue(LogQueue *queue, void *ring, size_t size)
{
    queue->ring = (Uint8 *)ring;
    queue->size = size / 8 * 8;
    queue->head = 0;
    queue->tail = 0;
    queue->used = 0;
    queue->dropped = 0;
    queue->put = 0;
    queue->taken = 0;
    queue->stdout_priority = SDL_LOG_PRIORITY_INVALID;
}

static size_t GetLogLineBytes(size_t text_length)
{
    return (sizeof(LogLine) + text_length + 7) / 8 * 8;
}

static const char *GetLogLineText(const LogLine *line)
{
    return (const char *)(line + 1);
}

// Room for a line of the given size (a multiple of 8), or NULL when it does not fit. A line that
// would wrap goes at the ring's start, after a skip marker.
static Uint8 *ReserveLogLine(LogQueue *queue, size_t bytes)
{
    if (bytes > queue->size - queue->used) {
        return NULL;
    }
    if (queue->used == 0) {
        queue->head = 0;
        queue->tail = 0;
    }
    size_t place = queue->head;
    if (queue->head >= queue->tail) {
        // Free at the end, and at the start up to the tail.
        size_t at_end = queue->size - queue->head;
        if (bytes > at_end) {
            if (bytes > queue->tail) {
                return NULL;
            }
            // head < size, so the skip marker (a size of 0) has its 8 bytes.
            ((LogLine *)(queue->ring + queue->head))->size = 0;
            queue->used += at_end;
            place = 0;
        }
    } else if (bytes > queue->tail - queue->head) {
        return NULL;
    }
    queue->head = place + bytes;
    if (queue->head == queue->size) {
        queue->head = 0;
    }
    queue->used += bytes;
    return queue->ring + place;
}

// Puts one line of text (length bytes, no newline) in the queue, cut at LOG_MAX_TEXT_BYTES; counts
// it as dropped when it does not fit.
static bool PutLogLine(LogQueue *queue, Sint64 time_ns, const char *thread,
                       SDL_LogPriority priority, const char *text, size_t length)
{
    size_t kept = length;
    bool cut = length > LOG_MAX_TEXT_BYTES;
    if (cut) {
        kept = LOG_MAX_TEXT_BYTES - LOG_CUT_MARK_BYTES;
        // Not in the middle of a UTF-8 sequence.
        while (kept > 0 && ((Uint8)text[kept] & 0xc0) == 0x80) {
            kept--;
        }
    }
    size_t text_length = cut ? kept + LOG_CUT_MARK_BYTES : kept;
    size_t bytes = GetLogLineBytes(text_length);
    Uint8 *place = ReserveLogLine(queue, bytes);
    if (place == NULL) {
        queue->dropped++;
        return false;
    }
    LogLine *line = (LogLine *)place;
    line->size = (Uint32)bytes;
    line->text_length = (Uint16)text_length;
    line->priority = (Uint8)priority;
    line->to_stdout = (int)priority >= queue->stdout_priority;
    line->time_ns = time_ns;
    SDL_utf8strlcpy(line->thread, thread, sizeof(line->thread));
    char *line_text = (char *)(line + 1);
    SDL_memcpy(line_text, text, kept);
    if (cut) {
        SDL_memcpy(line_text + kept, LOG_CUT_MARK, LOG_CUT_MARK_BYTES);
    }
    queue->put++;
    return true;
}

// Puts a text in the queue as log lines: one per line of the text (a final newline ends the last
// line, and a carriage return before a newline goes), all with the same time, thread and priority.
// Returns how many were put in; the others were dropped and counted.
static int PutLogLines(LogQueue *queue, Sint64 time_ns, const char *thread,
                       SDL_LogPriority priority, const char *text)
{
    int count = 0;
    const char *line = text;
    while (true) {
        const char *end = SDL_strchr(line, '\n');
        size_t length = end ? (size_t)(end - line) : SDL_strlen(line);
        if (end && length > 0 && line[length - 1] == '\r') {
            length--;
        }
        if (PutLogLine(queue, time_ns, thread, priority, line, length)) {
            count++;
        }
        if (end == NULL || end[1] == '\0') {
            break;
        }
        line = end + 1;
    }
    return count;
}

// Copies the oldest lines, in order, into the batch (8-byte aligned), as many as fit whole in
// batch_size bytes, and returns the bytes copied. *dropped is the count of lines dropped since the
// last batch, which starts again from 0.
static size_t TakeLogLines(LogQueue *queue, Uint8 *batch, size_t batch_size, Uint64 *dropped)
{
    *dropped = queue->dropped;
    queue->dropped = 0;
    size_t taken = 0;
    while (queue->used > 0) {
        const LogLine *line = (const LogLine *)(queue->ring + queue->tail);
        if (line->size == 0) {
            queue->used -= queue->size - queue->tail;
            queue->tail = 0;
            continue;
        }
        if (line->size > batch_size - taken) {
            break;
        }
        SDL_memcpy(batch + taken, line, line->size);
        taken += line->size;
        queue->taken++;
        queue->used -= line->size;
        queue->tail += line->size;
        if (queue->tail == queue->size) {
            queue->tail = 0;
        }
    }
    if (queue->used == 0) {
        queue->head = 0;
        queue->tail = 0;
    }
    return taken;
}

// The line at *offset in a batch of the given bytes, moving *offset to the next one; NULL after
// the last.
static const LogLine *GetNextLogLine(const Uint8 *batch, size_t bytes, size_t *offset)
{
    if (*offset >= bytes) {
        return NULL;
    }
    const LogLine *line = (const LogLine *)(batch + *offset);
    *offset += line->size;
    return line;
}

// -------------------------------------------------------------------------------------------------
// The log.

// The ring's size, and how often the log writer writes what is queued.
#define LOG_QUEUE_BYTES (1024 * 1024)
#define LOG_WRITER_INTERVAL_NS SDL_MS_TO_NS(10)

// The most the startup backlog keeps: in practice the log file is opened within the first second.
#define LOG_BACKLOG_BYTES (1024 * 1024)

// The variable that puts the log file elsewhere.
#define LOG_FILE_VARIABLE "FS_LOG_FILE"

// A channel line (FS_QueueChannelLine) waiting for the log writer: its text, the number of log
// lines put in the log queue before it (LogQueue's put when it was queued), and whether it may be
// dropped.
typedef struct ChannelLine {
    std::string text;
    Uint64 log_lines_before;
    bool droppable;
} ChannelLine;

// The log's state. It is never destroyed (it has no destructor, and what it allocates is never
// freed), so that a thread that logs after main has returned (a detached thread, while exit()
// runs) and a caller of FS_GetLogFilePath never meet a destroyed object.
typedef struct LogState {
    bool initialized;
    SDL_ThreadID main_thread_id;
    // The queue, and whether the log writer takes lines from it (otherwise the thread that logs
    // writes directly), under the queue mutex. The log writer waits on the wake condition with it.
    SDL_Mutex *queue_mutex;
    SDL_Condition *wake;
    LogQueue queue;
    bool writer_running;
    bool stop_writer;
    SDL_Thread *writer;
    // The writing lock: held while lines are taken out and written, by the log writer and by a
    // thread writing directly, so that they never interleave and come out in order. It protects
    // the batch and the output text too.
    SDL_Mutex *write_mutex;
    Uint8 *batch;
    std::string *output;
    // The channel lines waiting for the log writer, in the order queued, under the queue mutex;
    // how many of them may be dropped, and how many such were dropped. channel_used is set once a
    // channel line has been queued or stdout's level set: from then on, stdout gets an output of
    // its own (until then, it gets the log file's, as it always did).
    std::deque<ChannelLine> *channel_lines;
    int droppable_waiting;
    Uint64 droppable_dropped;
    bool channel_used;
    // Under the writing lock: the channel lines taken out with a batch, and stdout's own output.
    std::vector<ChannelLine> *channel_batch;
    std::string *stdout_output;
    // The log file (an SDL_IOStream, which takes UTF-8 paths on Windows too). Until FS_OpenLogFile
    // has tried to open it, the lines written are also kept in the startup backlog; once a line
    // did not fit there, it is full, and the lines after it are counted. Under the writing lock.
    bool log_file_tried;
    SDL_IOStream *log_file;
    std::string *backlog;
    bool backlog_full;
    Uint64 backlog_dropped;
    // The log file's path (a char *; SDL's atomic pointer, so that it needs no lock), set once
    // when the log file is opened, and the previous log file's, set once when the log file before
    // was kept as it.
    void *log_file_path;
    void *previous_log_file_path;
    // For a crash: the log file's descriptor (-1 when none) or handle (NULL when none; SDL's atomic
    // pointer), set once when the log file is opened, and a batch of its own (allocated at the
    // start, but untouched, and so not in memory, until a crash).
    SDL_AtomicInt crash_file_descriptor;
    void *crash_file_handle;
    Uint8 *crash_batch;
    // For the crash line's time: the performance counter, its frequency and SDL's ticks when the
    // log was set up (SDL_GetTicksNS is not safe in a crash, after SDL_Quit for one).
    Uint64 crash_counter_start;
    Uint64 crash_counter_frequency;
    Sint64 crash_ticks_start_ns;
} LogState;

static LogState g_log;

static_assert(std::is_trivially_destructible<LogState>::value,
              "the log's state must outlive every thread that logs, also at exit");

// The thread's name for its log lines, looked up on its first line.
static thread_local char t_thread_name[LOG_THREAD_NAME_BYTES];

// The name the calling thread was created with (main for the thread that set up the log), or its
// id when it has none.
static void LookUpThreadName(char *name, size_t size)
{
    if (SDL_GetCurrentThreadID() == g_log.main_thread_id) {
        SDL_strlcpy(name, "main", size);
        return;
    }
    const char *thread_name = FS_GetCurrentThreadName();
    // Cut at a character boundary, so that the log line stays UTF-8.
    SDL_utf8strlcpy(name, thread_name != NULL ? thread_name : "", size);
    // SDL 3.6 returns an empty name for a thread that was created with one.
    if (name[0] == '\0') {
        SDL_snprintf(name, size, "%" SDL_PRIu64, (Uint64)SDL_GetCurrentThreadID());
    }
}

// The names of the threads that have logged, by thread id, for the crash line: a crash handler
// cannot read t_thread_name, as a thread's first access to a thread-local variable can allocate
// (lazily allocated TLS on macOS, emulated TLS in the Windows cross-build), and the crashing thread
// may never have logged. A thread takes an entry when it first logs and frees it when it ends; a
// thread that finds none free is named by its id in a crash line.
#define LOG_CRASH_THREAD_NAME_COUNT 128

typedef struct CrashThreadName {
    std::atomic<bool> used;
    // Set after the name is written; 0 when the entry has no thread.
    std::atomic<uintptr_t> thread_id;
    char name[LOG_THREAD_NAME_BYTES];
} CrashThreadName;

static_assert(std::atomic<uintptr_t>::is_always_lock_free && std::atomic<bool>::is_always_lock_free,
              "a crash handler reads the thread names");

static CrashThreadName g_crash_thread_names[LOG_CRASH_THREAD_NAME_COUNT];

namespace
{

// Frees the thread's entry in g_crash_thread_names when the thread ends.
class CrashThreadNameEntry
{
  public:
    CrashThreadName *entry = NULL;

    ~CrashThreadNameEntry()
    {
        if (entry != NULL) {
            entry->thread_id.store(0, std::memory_order_relaxed);
            entry->used.store(false, std::memory_order_release);
        }
    }
};

} // namespace

static thread_local CrashThreadNameEntry t_crash_thread_name;

// Keeps the calling thread's name in g_crash_thread_names, once per thread.
static void KeepThreadNameForCrash(const char *name)
{
    uintptr_t id = (uintptr_t)SDL_GetCurrentThreadID();
    // An entry with this id is left by an ended thread whose entry was not freed (its thread-local
    // destructors did not run), and is taken over, so that the crash handler finds this name.
    for (int i = 0; i < LOG_CRASH_THREAD_NAME_COUNT; i++) {
        CrashThreadName *entry = &g_crash_thread_names[i];
        if (entry->thread_id.load(std::memory_order_acquire) == id) {
            SDL_strlcpy(entry->name, name, sizeof(entry->name));
            t_crash_thread_name.entry = entry;
            return;
        }
    }
    for (int i = 0; i < LOG_CRASH_THREAD_NAME_COUNT; i++) {
        CrashThreadName *entry = &g_crash_thread_names[i];
        bool expected = false;
        if (entry->used.compare_exchange_strong(expected, true, std::memory_order_acquire)) {
            SDL_strlcpy(entry->name, name, sizeof(entry->name));
            entry->thread_id.store(id, std::memory_order_release);
            t_crash_thread_name.entry = entry;
            return;
        }
    }
}

static const char *GetThreadName(void)
{
    if (t_thread_name[0] == '\0') {
        LookUpThreadName(t_thread_name, sizeof(t_thread_name));
        KeepThreadNameForCrash(t_thread_name);
    }
    return t_thread_name;
}

// SDL's priority as one letter.
static char GetPriorityLetter(int priority)
{
    static const char letters[] = "?TVDIWEC";
    return priority >= 0 && priority < (int)sizeof(letters) - 1 ? letters[priority] : '?';
}

// The longest prefix of a line in the log's format, with its terminating zero.
#define LOG_PREFIX_BYTES 64

// Writes the prefix of a line in the log's format into the prefix buffer (LOG_PREFIX_BYTES), and
// returns its length: the time in seconds with six decimals, the thread's name (padded so that the
// texts line up) and the priority's letter. Allocates nothing (a crash handler uses it too).
static size_t FormatLogLinePrefix(char *prefix, Sint64 time_ns, const char *thread, int priority)
{
    Sint64 time_us = (Sint64)SDL_NS_TO_US(time_ns);
    int length =
        SDL_snprintf(prefix, LOG_PREFIX_BYTES, "%6" SDL_PRIs64 ".%06" SDL_PRIs64 " %-6s %c ",
                     (Sint64)(time_us / SDL_US_PER_SECOND), (Sint64)(time_us % SDL_US_PER_SECOND),
                     thread, GetPriorityLetter(priority));
    return length > 0 ? SDL_min((size_t)length, (size_t)LOG_PREFIX_BYTES - 1) : 0;
}

// Adds a line in the log's format to the output: the prefix (FormatLogLinePrefix) and the text.
static void FormatLogLine(std::string &output, Sint64 time_ns, const char *thread, int priority,
                          const char *text, size_t text_length)
{
    char prefix[LOG_PREFIX_BYTES];
    output.append(prefix, FormatLogLinePrefix(prefix, time_ns, thread, priority));
    output.append(text, text_length);
    output.push_back('\n');
}

// What is done with each line of a batch (ForEachLogLine): its time, thread, priority and text.
typedef void (*LogLineFunction)(void *context, Sint64 time_ns, const char *thread, int priority,
                                const char *text, size_t text_length);

// Calls the function for each line of a batch taken out of the log queue, in order, after a line
// that says how many were dropped before them, when any were, with the time now_ns. Allocates
// nothing (a crash handler uses it too).
static void ForEachLogLine(const Uint8 *batch, size_t bytes, Uint64 dropped, Sint64 now_ns,
                           LogLineFunction function, void *context)
{
    if (dropped > 0) {
        char text[64];
        int length =
            SDL_snprintf(text, sizeof(text), "[log] %" SDL_PRIu64 " log lines dropped", dropped);
        function(context, now_ns, "log", SDL_LOG_PRIORITY_WARN, text,
                 (size_t)SDL_clamp(length, 0, (int)sizeof(text) - 1));
    }
    size_t offset = 0;
    const LogLine *line;
    while ((line = GetNextLogLine(batch, bytes, &offset)) != NULL) {
        function(context, line->time_ns, line->thread, line->priority, GetLogLineText(line),
                 line->text_length);
    }
}

// A LogLineFunction: adds the line to the output (a std::string) in the log's format.
static void AppendLogLine(void *output, Sint64 time_ns, const char *thread, int priority,
                          const char *text, size_t text_length)
{
    FormatLogLine(*(std::string *)output, time_ns, thread, priority, text, text_length);
}

// Keeps the whole lines of the output in the startup backlog until one does not fit; from then on,
// it is full, and every line is dropped and counted, so that the backlog has no gaps and the count
// (written into the log file after it) marks where it ends. The caller holds the writing lock.
static void KeepInBacklog(const std::string &output)
{
    size_t start = 0;
    while (start < output.size()) {
        size_t end = output.find('\n', start);
        end = end == std::string::npos ? output.size() : end + 1;
        if (!g_log.backlog_full && g_log.backlog->size() + (end - start) <= LOG_BACKLOG_BYTES) {
            g_log.backlog->append(output, start, end - start);
        } else {
            g_log.backlog_full = true;
            g_log.backlog_dropped++;
        }
        start = end;
    }
}

// Writes the output to the log file, or keeps it in the startup backlog until the log file has
// been tried. The caller holds the writing lock.
static void WriteToLogFile(const std::string &output)
{
    if (g_log.log_file != NULL) {
        SDL_WriteIO(g_log.log_file, output.data(), output.size());
        SDL_FlushIO(g_log.log_file);
    } else if (!g_log.log_file_tried) {
        KeepInBacklog(output);
    }
}

// -------------------------------------------------------------------------------------------------
// Writing to stdout where FS-UAE is about to end abnormally (FS_FlushLog, a crash): a stdout that
// takes nothing (a stopped terminal, a pipe that nobody reads) must not keep the process from
// ending. The writing gives up on stdout when it has taken nothing for LOG_STDOUT_WAIT_NS, and
// uses the operating system's calls only (a crash handler uses it).

#define LOG_STDOUT_WAIT_NS SDL_MS_TO_NS(1000)

typedef struct BoundedStdout {
    bool gave_up;
#ifndef _WIN32
    // stdout's flags to put back, or -1.
    int restore_flags;
#endif
} BoundedStdout;

// Begins writing to stdout: on Linux and macOS, stdout does not block until EndBoundedStdout.
static void BeginBoundedStdout(BoundedStdout *out)
{
    out->gave_up = false;
#ifndef _WIN32
    // The flag is on stdout's open file, which other processes (the shell) may share, so it is put
    // back afterwards.
    out->restore_flags = -1;
    int flags = fcntl(STDOUT_FILENO, F_GETFL);
    if (flags >= 0 && (flags & O_NONBLOCK) == 0 &&
        fcntl(STDOUT_FILENO, F_SETFL, flags | O_NONBLOCK) == 0) {
        out->restore_flags = flags;
    }
#endif
}

#ifdef _WIN32
static void WriteAllInCrash(HANDLE file, const char *text, size_t length);
#endif

// Writes the text to stdout, unless stdout was given up on: waits at most LOG_STDOUT_WAIT_NS at a
// time for stdout to take more, and gives up on it when it takes nothing in that time.
static void WriteBoundedStdout(BoundedStdout *out, const char *text, size_t length)
{
#ifdef _WIN32
    // REVIEW: On Windows, this still waits for as long as stdout takes nothing (a console with a
    // selection, a pipe that nobody reads): the log file has the lines first, but the process
    // does not end. A pipe could be made non-blocking with SetNamedPipeHandleState(PIPE_NOWAIT).
    HANDLE handle = GetStdHandle(STD_OUTPUT_HANDLE);
    if (!out->gave_up && handle != NULL && handle != INVALID_HANDLE_VALUE) {
        WriteAllInCrash(handle, text, length);
    }
#else  // !_WIN32
    while (length > 0 && !out->gave_up) {
        ssize_t written = write(STDOUT_FILENO, text, length);
        if (written > 0) {
            text += written;
            length -= (size_t)written;
            continue;
        }
        if (written < 0 && errno == EINTR) {
            continue;
        }
        if (written < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
            struct pollfd poll_fd;
            poll_fd.fd = STDOUT_FILENO;
            poll_fd.events = POLLOUT;
            poll_fd.revents = 0;
            int ready = poll(&poll_fd, 1, (int)SDL_NS_TO_MS(LOG_STDOUT_WAIT_NS));
            if (ready > 0 || (ready < 0 && errno == EINTR)) {
                continue;
            }
        }
        out->gave_up = true;
    }
#endif // _WIN32
}

static void EndBoundedStdout(BoundedStdout *out)
{
#ifndef _WIN32
    if (out->restore_flags >= 0) {
        fcntl(STDOUT_FILENO, F_SETFL, out->restore_flags);
    }
#else
    (void)out;
#endif
}

// -------------------------------------------------------------------------------------------------

// Set by the crash handler that writes the log queue and the crash line. From then on, nothing
// else is written: not by a second crash (on another thread, or in the handler itself), and not by
// the log writer or a thread writing directly, so that the crash line stays the last line while
// the crash goes on (a crash reporter's handler after the log's may take a while).
static SDL_AtomicInt g_crash_writing;

// Takes what is queued and writes it, to the log file first and then to stdout, so that a stdout
// that takes nothing (a stopped terminal) does not keep the lines from the log file. With bounded,
// stdout is written as where FS-UAE is about to end abnormally (WriteBoundedStdout); otherwise it
// waits for stdout. The caller holds the writing lock.
// Takes the channel lines that come before the end of the batch just taken (all of them, unless
// the batch did not take every log line) into the channel batch. The caller holds the queue mutex
// and the writing lock.
static void TakeChannelLines(void)
{
    std::deque<ChannelLine> &waiting = *g_log.channel_lines;
    while (!waiting.empty() && waiting.front().log_lines_before <= g_log.queue.taken) {
        if (waiting.front().droppable) {
            g_log.droppable_waiting--;
        }
        g_log.channel_batch->push_back(std::move(waiting.front()));
        waiting.pop_front();
    }
}

// Makes stdout's own output while the channel is in use: the log lines of the batch that go to
// stdout, with the channel lines merged in among them, each after the log lines put in the queue
// before it. first is the number of log lines taken out before the batch.
static void FormatStdoutOutput(std::string &output, Uint64 first, size_t bytes, Uint64 dropped,
                               int stdout_priority)
{
    output.clear();
    const std::vector<ChannelLine> &channel = *g_log.channel_batch;
    size_t next_channel = 0;
    auto append_channel_lines = [&](Uint64 log_lines) {
        while (next_channel < channel.size() &&
               channel[next_channel].log_lines_before <= log_lines) {
            output.append(channel[next_channel].text);
            output.push_back('\n');
            next_channel++;
        }
    };
    append_channel_lines(first);
    if (dropped > 0 && SDL_LOG_PRIORITY_WARN >= stdout_priority) {
        char text[64];
        int length =
            SDL_snprintf(text, sizeof(text), "[log] %" SDL_PRIu64 " log lines dropped", dropped);
        FormatLogLine(output, (Sint64)SDL_GetTicksNS(), "log", SDL_LOG_PRIORITY_WARN, text,
                      (size_t)SDL_clamp(length, 0, (int)sizeof(text) - 1));
    }
    Uint64 log_lines = first;
    size_t offset = 0;
    const LogLine *line;
    while ((line = GetNextLogLine(g_log.batch, bytes, &offset)) != NULL) {
        if (line->to_stdout) {
            FormatLogLine(output, line->time_ns, line->thread, line->priority, GetLogLineText(line),
                          line->text_length);
        }
        log_lines++;
        append_channel_lines(log_lines);
    }
    append_channel_lines(UINT64_MAX);
}

// Takes what is queued and writes it, to the log file first and then to stdout, so that a stdout
// that takes nothing (a stopped terminal) does not keep the lines from the log file. With bounded,
// stdout is written as where FS-UAE is about to end abnormally (WriteBoundedStdout); otherwise it
// waits for stdout. After a crash, writes nothing. The caller holds the writing lock.
static void WriteQueuedLines(bool bounded)
{
    // The crash handler takes the writing lock before it writes (if it can), so a batch that was
    // begun before the crash is written whole, before the handler's lines.
    if (SDL_GetAtomicInt(&g_crash_writing) != 0) {
        return;
    }
    Uint64 dropped;
    SDL_LockMutex(g_log.queue_mutex);
    Uint64 first = g_log.queue.taken;
    size_t bytes = TakeLogLines(&g_log.queue, g_log.batch, LOG_QUEUE_BYTES, &dropped);
    bool channel_used = g_log.channel_used;
    int stdout_priority = g_log.queue.stdout_priority;
    g_log.channel_batch->clear();
    TakeChannelLines();
    SDL_UnlockMutex(g_log.queue_mutex);
    if (bytes == 0 && dropped == 0 && g_log.channel_batch->empty()) {
        return;
    }
    std::string &output = *g_log.output;
    output.clear();
    ForEachLogLine(g_log.batch, bytes, dropped, (Sint64)SDL_GetTicksNS(), AppendLogLine, &output);
    if (!output.empty()) {
        WriteToLogFile(output);
    }
    const std::string *to_stdout = &output;
    if (channel_used) {
        FormatStdoutOutput(*g_log.stdout_output, first, bytes, dropped, stdout_priority);
        to_stdout = g_log.stdout_output;
    }
    if (bounded) {
        // Under the writing lock, stdout's buffer has none of the log's lines.
        BoundedStdout out;
        BeginBoundedStdout(&out);
        WriteBoundedStdout(&out, to_stdout->data(), to_stdout->size());
        EndBoundedStdout(&out);
    } else {
        fwrite(to_stdout->data(), 1, to_stdout->size(), stdout);
        fflush(stdout);
    }
}

// Puts a channel line in the channel queue, or drops and counts it when it may be dropped and the
// queue has enough of those, and returns whether it was queued. The caller holds the queue mutex.
static bool PutChannelLine(const char *text, bool droppable)
{
    g_log.channel_used = true;
    if (droppable) {
        if (g_log.droppable_waiting >= FS_LOG_DROPPABLE_CHANNEL_LINES) {
            g_log.droppable_dropped++;
            return false;
        }
        g_log.droppable_waiting++;
    }
    g_log.channel_lines->push_back({text, g_log.queue.put, droppable});
    return true;
}

// Queues a channel line and wakes the log writer, or writes it directly when the log writer is not
// running, as OutputLogMessage does a log line.
static bool QueueChannelLine(const char *text, bool droppable)
{
    if (!g_log.initialized) {
        return false;
    }
    SDL_LockMutex(g_log.queue_mutex);
    if (g_log.writer_running) {
        bool queued = PutChannelLine(text, droppable);
        SDL_SignalCondition(g_log.wake);
        SDL_UnlockMutex(g_log.queue_mutex);
        return queued;
    }
    SDL_UnlockMutex(g_log.queue_mutex);
    SDL_LockMutex(g_log.write_mutex);
    SDL_LockMutex(g_log.queue_mutex);
    bool queued = PutChannelLine(text, droppable);
    SDL_UnlockMutex(g_log.queue_mutex);
    WriteQueuedLines(false);
    SDL_UnlockMutex(g_log.write_mutex);
    return queued;
}

// SDL's log output function: puts the line in the log queue, or writes it directly when the log
// writer is not running.
static void SDLCALL OutputLogMessage(void *userdata, int category, SDL_LogPriority priority,
                                     const char *message)
{
    (void)userdata;
    (void)category;
    Sint64 now_ns = (Sint64)SDL_GetTicksNS();
    const char *thread = GetThreadName();
    SDL_LockMutex(g_log.queue_mutex);
    if (g_log.writer_running) {
        PutLogLines(&g_log.queue, now_ns, thread, priority, message);
        SDL_UnlockMutex(g_log.queue_mutex);
        return;
    }
    SDL_UnlockMutex(g_log.queue_mutex);
    // Writing directly: the line is queued and written at once, after what was queued before it.
    SDL_LockMutex(g_log.write_mutex);
    SDL_LockMutex(g_log.queue_mutex);
    PutLogLines(&g_log.queue, now_ns, thread, priority, message);
    SDL_UnlockMutex(g_log.queue_mutex);
    WriteQueuedLines(false);
    SDL_UnlockMutex(g_log.write_mutex);
}

static int SDLCALL RunLogWriter(void *data)
{
    (void)data;
    SDL_LockMutex(g_log.queue_mutex);
    while (!g_log.stop_writer) {
        // A channel line queued while the writer was writing has signalled no one: it is written
        // at once, without the wait.
        if (g_log.channel_lines->empty()) {
            SDL_WaitConditionTimeout(g_log.wake, g_log.queue_mutex,
                                     (Sint32)SDL_NS_TO_MS(LOG_WRITER_INTERVAL_NS));
        }
        if (g_log.stop_writer) {
            break;
        }
        SDL_UnlockMutex(g_log.queue_mutex);
        SDL_LockMutex(g_log.write_mutex);
        WriteQueuedLines(false);
        SDL_UnlockMutex(g_log.write_mutex);
        SDL_LockMutex(g_log.queue_mutex);
    }
    SDL_UnlockMutex(g_log.queue_mutex);
    return 0;
}

// Writes what is queued, at quit and at exit: waits for the writing lock and for stdout.
static void FlushLogAtQuit(void)
{
    if (!g_log.initialized) {
        return;
    }
    SDL_LockMutex(g_log.write_mutex);
    WriteQueuedLines(false);
    SDL_UnlockMutex(g_log.write_mutex);
}

// -------------------------------------------------------------------------------------------------
// Ending abnormally: a failed assertion, a fatal error (FS_FlushLog) and a crash (a crash signal
// on Linux and macOS, an unhandled exception on Windows) first write what is still in the log
// queue.

// How often, and how far apart, a thread that is about to end abnormally tries to take a lock
// before it goes on without it: another thread holds the queue's lock briefly, and the writing
// lock for as long as stdout takes its lines, which may be never (a stopped terminal).
#define LOG_LOCK_TRIES 100
#define LOG_LOCK_TRY_INTERVAL_NS SDL_MS_TO_NS(1)

static void SleepBeforeLockTry(void)
{
#ifdef _WIN32
    Sleep((DWORD)SDL_NS_TO_MS(LOG_LOCK_TRY_INTERVAL_NS));
#else
    // nanosleep is async-signal-safe.
    struct timespec interval = {0, (long)LOG_LOCK_TRY_INTERVAL_NS};
    nanosleep(&interval, NULL);
#endif
}

// Tries to take the lock for a while, without waiting on it. (SDL's mutexes are recursive: a
// thread that holds the lock gets it at once.)
static bool TryLockForAWhile(SDL_Mutex *mutex)
{
    for (int i = 0; i < LOG_LOCK_TRIES; i++) {
        if (SDL_TryLockMutex(mutex)) {
            return true;
        }
        SleepBeforeLockTry();
    }
    return false;
}

// Writes all of the text to a file, with the operating system's call (no buffer, no lock).
#ifdef _WIN32
static void WriteAllInCrash(HANDLE file, const char *text, size_t length)
{
    while (length > 0) {
        DWORD written = 0;
        if (!WriteFile(file, text, (DWORD)length, &written, NULL) || written == 0) {
            return;
        }
        text += written;
        length -= written;
    }
}
#else  // !_WIN32
static void WriteAllInCrash(int file, const char *text, size_t length)
{
    while (length > 0) {
        ssize_t written = write(file, text, length);
        if (written < 0 && errno == EINTR) {
            continue;
        }
        if (written <= 0) {
            return;
        }
        text += written;
        length -= (size_t)written;
    }
}
#endif // _WIN32

// The line in the log's format that the crash handler writes (it has it to itself, as only the
// crash handler that writes the log queue writes lines).
static char g_crash_line[LOG_PREFIX_BYTES + LOG_MAX_TEXT_BYTES + 1];

// Formats a line in the log's format into g_crash_line and returns its length.
static size_t FormatLogLineInCrash(Sint64 time_ns, const char *thread, int priority,
                                   const char *text, size_t text_length)
{
    size_t length = FormatLogLinePrefix(g_crash_line, time_ns, thread, priority);
    text_length = SDL_min(text_length, (size_t)LOG_MAX_TEXT_BYTES);
    SDL_memcpy(g_crash_line + length, text, text_length);
    length += text_length;
    g_crash_line[length++] = '\n';
    return length;
}

// A LogLineFunction for a crash: writes the line to the log file, when it is open.
static void WriteLogLineToFileInCrash(void *context, Sint64 time_ns, const char *thread,
                                      int priority, const char *text, size_t text_length)
{
    (void)context;
    size_t length = FormatLogLineInCrash(time_ns, thread, priority, text, text_length);
#ifdef _WIN32
    HANDLE file = (HANDLE)SDL_GetAtomicPointer(&g_log.crash_file_handle);
    if (file != NULL) {
        WriteAllInCrash(file, g_crash_line, length);
    }
#else
    int file = SDL_GetAtomicInt(&g_log.crash_file_descriptor);
    if (file >= 0) {
        WriteAllInCrash(file, g_crash_line, length);
    }
#endif
}

// A LogLineFunction for a crash: writes the line to stdout (the context, a BoundedStdout).
static void WriteLogLineToStdoutInCrash(void *context, Sint64 time_ns, const char *thread,
                                        int priority, const char *text, size_t text_length)
{
    BoundedStdout *out = (BoundedStdout *)context;
    if (!out->gave_up) {
        size_t length = FormatLogLineInCrash(time_ns, thread, priority, text, text_length);
        WriteBoundedStdout(out, g_crash_line, length);
    }
}

// The time on SDL's clock in a crash, from the performance counter.
static Sint64 GetTicksNSInCrash(void)
{
    Uint64 frequency = g_log.crash_counter_frequency;
    Uint64 elapsed = SDL_GetPerformanceCounter() - g_log.crash_counter_start;
    Uint64 elapsed_ns = frequency == 0 ? 0
                                       : elapsed / frequency * SDL_NS_PER_SECOND +
                                             elapsed % frequency * SDL_NS_PER_SECOND / frequency;
    return g_log.crash_ticks_start_ns + (Sint64)elapsed_ns;
}

// The crashing thread's name for the crash line, without looking it up or reading thread-local
// variables (neither is safe in a crash handler): main, its name in the log when it has logged
// (g_crash_thread_names), else its id.
static const char *GetThreadNameInCrash(char *buffer, size_t size)
{
    Uint64 id = (Uint64)SDL_GetCurrentThreadID();
    if (id == (Uint64)g_log.main_thread_id) {
        return "main";
    }
    for (int i = 0; i < LOG_CRASH_THREAD_NAME_COUNT; i++) {
        const CrashThreadName *entry = &g_crash_thread_names[i];
        if (entry->thread_id.load(std::memory_order_acquire) == (uintptr_t)id) {
            return entry->name;
        }
    }
    size_t length = 0;
    do {
        buffer[length++] = (char)('0' + id % 10);
        id /= 10;
    } while (id > 0 && length < size - 1);
    buffer[length] = '\0';
    for (size_t i = 0; i < length / 2; i++) {
        char c = buffer[i];
        buffer[i] = buffer[length - 1 - i];
        buffer[length - 1 - i] = c;
    }
    return buffer;
}

// Writes what is in the log queue to the log file and then to stdout in a crash, each followed by
// the crash line when there is one (its message, of crash_length bytes, or NULL): with the
// operating system's calls only, without allocating, and taking the locks only with a try. The
// writing lock lets the log writer finish the batch it is writing first, so that the lines come
// in order; the queue's lock keeps the lines whole. Without the writing lock (the log writer is
// stuck on a stdout that takes nothing, or slow), the handler goes on: the batch the log writer is
// writing is its last (see g_crash_writing), but its lines may cut the handler's, and follow the
// crash line in the log file if it was still writing them there. Without the queue's lock, the
// handler writes only the crash line. The log file comes first, and stdout is given up on when it
// takes nothing (WriteBoundedStdout), so that a stopped stdout neither keeps the last lines from
// the log file nor keeps the process from ending. Before the log file is opened, the lines go to
// stdout only (the startup backlog is left alone).
// REVIEW: The channel lines still queued are not written in a crash (taking them out would
// allocate and free); the client sees the process end without their replies. A failed assertion
// and FS_FlushLog do write them.
static void WriteQueuedLinesInCrash(const char *crash_message, size_t crash_length)
{
    if (!g_log.initialized || !SDL_CompareAndSwapAtomicInt(&g_crash_writing, 0, 1)) {
        return;
    }
    bool writing = TryLockForAWhile(g_log.write_mutex);
    size_t bytes = 0;
    Uint64 dropped = 0;
    if (TryLockForAWhile(g_log.queue_mutex)) {
        bytes = TakeLogLines(&g_log.queue, g_log.crash_batch, LOG_QUEUE_BYTES, &dropped);
        SDL_UnlockMutex(g_log.queue_mutex);
    }
    char thread_buffer[LOG_THREAD_NAME_BYTES + 8];
    const char *thread = GetThreadNameInCrash(thread_buffer, sizeof(thread_buffer));
    Sint64 now_ns = GetTicksNSInCrash();
    ForEachLogLine(g_log.crash_batch, bytes, dropped, now_ns, WriteLogLineToFileInCrash, NULL);
    if (crash_message != NULL) {
        WriteLogLineToFileInCrash(NULL, now_ns, thread, SDL_LOG_PRIORITY_ERROR, crash_message,
                                  crash_length);
    }
    BoundedStdout out;
    BeginBoundedStdout(&out);
    ForEachLogLine(g_log.crash_batch, bytes, dropped, now_ns, WriteLogLineToStdoutInCrash, &out);
    if (crash_message != NULL) {
        WriteLogLineToStdoutInCrash(&out, now_ns, thread, SDL_LOG_PRIORITY_ERROR, crash_message,
                                    crash_length);
    }
    EndBoundedStdout(&out);
    if (writing) {
        SDL_UnlockMutex(g_log.write_mutex);
    }
}

// Keeps the log file's descriptor (or handle on Windows) for a crash handler, which cannot use the
// SDL_IOStream, and returns whether it has one. The caller holds the writing lock.
static bool KeepLogFileForCrash(SDL_IOStream *file)
{
    SDL_PropertiesID properties = SDL_GetIOProperties(file);
#ifdef _WIN32
    void *handle =
        SDL_GetPointerProperty(properties, SDL_PROP_IOSTREAM_WINDOWS_HANDLE_POINTER, NULL);
    SDL_SetAtomicPointer(&g_log.crash_file_handle, handle);
    bool kept = handle != NULL;
#else
    int descriptor =
        (int)SDL_GetNumberProperty(properties, SDL_PROP_IOSTREAM_FILE_DESCRIPTOR_NUMBER, -1);
    if (descriptor < 0) {
        FILE *stdio_file =
            (FILE *)SDL_GetPointerProperty(properties, SDL_PROP_IOSTREAM_STDIO_FILE_POINTER, NULL);
        if (stdio_file != NULL) {
            descriptor = fileno(stdio_file);
        }
    }
    SDL_SetAtomicInt(&g_log.crash_file_descriptor, descriptor);
    bool kept = descriptor >= 0;
#endif
    return kept;
}

// The crash line's message, put together in a crash without formatting functions or allocation.
typedef struct CrashMessage {
    char text[160];
    size_t length;
} CrashMessage;

static void AppendToCrashMessage(CrashMessage *message, const char *text)
{
    while (*text != '\0' && message->length < sizeof(message->text)) {
        message->text[message->length++] = *text++;
    }
}

// Appends the value in hexadecimal, with 0x and without leading zeros.
static void AppendHexToCrashMessage(CrashMessage *message, Uint64 value)
{
    char digits[2 + 16 + 1];
    char *end = digits + sizeof(digits) - 1;
    char *start = end;
    *end = '\0';
    do {
        *--start = "0123456789abcdef"[value & 0xf];
        value >>= 4;
    } while (value != 0);
    *--start = 'x';
    *--start = '0';
    AppendToCrashMessage(message, start);
}

// FS-UAE's executable in memory, recorded when the log is initialised (RecordExecutable): an
// instruction in [start, end) is given in the crash line as an offset from base.
typedef struct ExecutableRange {
    uintptr_t base;
    uintptr_t start;
    uintptr_t end;
} ExecutableRange;

static ExecutableRange g_executable;

// Appends an instruction's address: FS-UAE+<offset> when it is in FS-UAE's executable, the raw
// address otherwise.
static void AppendInstructionToCrashMessage(CrashMessage *message, uintptr_t address)
{
    if (address >= g_executable.start && address < g_executable.end) {
        AppendToCrashMessage(message, "FS-UAE+");
        AppendHexToCrashMessage(message, (Uint64)(address - g_executable.base));
    } else {
        AppendHexToCrashMessage(message, (Uint64)address);
    }
}

// Records where FS-UAE's executable is in memory, for the crash line: on Linux, the main
// program's loadable segments, with offsets from its load address (so that an offset is the
// address in the executable's file, which addr2line and gdb take); on macOS, the main image's
// __TEXT segment, with offsets from its header; on Windows, the main module's image, with offsets
// from its base (relative virtual addresses: add the image base in its header for a lookup).
#if defined(__linux__)
static int RecordMainProgram(struct dl_phdr_info *info, size_t size, void *data)
{
    (void)size;
    (void)data;
    // The first object is the main program.
    uintptr_t start = UINTPTR_MAX;
    uintptr_t end = 0;
    for (int i = 0; i < info->dlpi_phnum; i++) {
        const ElfW(Phdr) *header = &info->dlpi_phdr[i];
        if (header->p_type == PT_LOAD) {
            start = SDL_min(start, (uintptr_t)header->p_vaddr);
            end = SDL_max(end, (uintptr_t)(header->p_vaddr + header->p_memsz));
        }
    }
    if (start < end) {
        g_executable.base = (uintptr_t)info->dlpi_addr;
        g_executable.start = g_executable.base + start;
        g_executable.end = g_executable.base + end;
    }
    return 1;
}
#endif // defined(__linux__)

static void RecordExecutable(void)
{
#if defined(__linux__)
    dl_iterate_phdr(RecordMainProgram, NULL);
#elif defined(__APPLE__) && defined(__LP64__)
    // Image 0 is the main executable.
    const struct mach_header_64 *header = (const struct mach_header_64 *)_dyld_get_image_header(0);
    if (header == NULL || header->magic != MH_MAGIC_64) {
        return;
    }
    const Uint8 *command = (const Uint8 *)(header + 1);
    for (uint32_t i = 0; i < header->ncmds; i++) {
        const struct load_command *load = (const struct load_command *)command;
        if (load->cmd == LC_SEGMENT_64) {
            const struct segment_command_64 *segment = (const struct segment_command_64 *)load;
            if (SDL_strncmp(segment->segname, SEG_TEXT, sizeof(segment->segname)) == 0) {
                g_executable.base = (uintptr_t)header;
                g_executable.start = (uintptr_t)header;
                g_executable.end = (uintptr_t)header + (uintptr_t)segment->vmsize;
                return;
            }
        }
        command += load->cmdsize;
    }
#elif defined(_WIN32)
    const Uint8 *base = (const Uint8 *)GetModuleHandleW(NULL);
    if (base == NULL) {
        return;
    }
    const IMAGE_DOS_HEADER *dos_header = (const IMAGE_DOS_HEADER *)base;
    if (dos_header->e_magic != IMAGE_DOS_SIGNATURE) {
        return;
    }
    const IMAGE_NT_HEADERS *headers = (const IMAGE_NT_HEADERS *)(base + dos_header->e_lfanew);
    if (headers->Signature != IMAGE_NT_SIGNATURE) {
        return;
    }
    g_executable.base = (uintptr_t)base;
    g_executable.start = (uintptr_t)base;
    g_executable.end = (uintptr_t)base + headers->OptionalHeader.SizeOfImage;
#endif // defined(__linux__) / defined(__APPLE__) && defined(__LP64__) / defined(_WIN32)
}

// A switch case that returns the name of the constant.
#define LOG_CASE_NAME(name)                                                                        \
    case name:                                                                                     \
        return #name

#ifdef _WIN32
static LPTOP_LEVEL_EXCEPTION_FILTER g_previous_exception_filter;
// Set when a handler begins: with FS_ReinstallCrashHandlers, the handler before the log's may be
// one that calls the log's in turn (a crash reporter's SIGABRT handler calls the handler before
// it), which must then return at once instead of calling that one again.
static SDL_AtomicInt g_handling_exception;
static SDL_AtomicInt g_handling_abort;

// The name of an exception code, or NULL when it is not known.
static const char *GetCrashExceptionName(DWORD code)
{
    switch (code) {
        LOG_CASE_NAME(EXCEPTION_ACCESS_VIOLATION);
        LOG_CASE_NAME(EXCEPTION_ARRAY_BOUNDS_EXCEEDED);
        LOG_CASE_NAME(EXCEPTION_BREAKPOINT);
        LOG_CASE_NAME(EXCEPTION_DATATYPE_MISALIGNMENT);
        LOG_CASE_NAME(EXCEPTION_FLT_DENORMAL_OPERAND);
        LOG_CASE_NAME(EXCEPTION_FLT_DIVIDE_BY_ZERO);
        LOG_CASE_NAME(EXCEPTION_FLT_INEXACT_RESULT);
        LOG_CASE_NAME(EXCEPTION_FLT_INVALID_OPERATION);
        LOG_CASE_NAME(EXCEPTION_FLT_OVERFLOW);
        LOG_CASE_NAME(EXCEPTION_FLT_STACK_CHECK);
        LOG_CASE_NAME(EXCEPTION_FLT_UNDERFLOW);
        LOG_CASE_NAME(EXCEPTION_GUARD_PAGE);
        LOG_CASE_NAME(EXCEPTION_ILLEGAL_INSTRUCTION);
        LOG_CASE_NAME(EXCEPTION_IN_PAGE_ERROR);
        LOG_CASE_NAME(EXCEPTION_INT_DIVIDE_BY_ZERO);
        LOG_CASE_NAME(EXCEPTION_INT_OVERFLOW);
        LOG_CASE_NAME(EXCEPTION_INVALID_DISPOSITION);
        LOG_CASE_NAME(EXCEPTION_INVALID_HANDLE);
        LOG_CASE_NAME(EXCEPTION_NONCONTINUABLE_EXCEPTION);
        LOG_CASE_NAME(EXCEPTION_PRIV_INSTRUCTION);
        LOG_CASE_NAME(EXCEPTION_SINGLE_STEP);
        LOG_CASE_NAME(EXCEPTION_STACK_OVERFLOW);
    }
    return NULL;
}

// Puts the crash line's message together: the exception code's name (or "exception" and the code
// in hex), for an access violation or an in-page error whether it was a read, a write or an
// execution and the address accessed, and the instruction.
static void FormatCrashMessage(CrashMessage *message, const EXCEPTION_RECORD *record)
{
    message->length = 0;
    AppendToCrashMessage(message, FS_LOG_CRASH_PREFIX);
    const char *name = GetCrashExceptionName(record->ExceptionCode);
    if (name != NULL) {
        AppendToCrashMessage(message, name);
    } else {
        AppendToCrashMessage(message, "exception ");
        AppendHexToCrashMessage(message, (Uint64)record->ExceptionCode);
    }
    if ((record->ExceptionCode == EXCEPTION_ACCESS_VIOLATION ||
         record->ExceptionCode == EXCEPTION_IN_PAGE_ERROR) &&
        record->NumberParameters >= 2) {
        ULONG_PTR access = record->ExceptionInformation[0];
        AppendToCrashMessage(message, access == 0   ? " (read)"
                                      : access == 1 ? " (write)"
                                      : access == 8 ? " (execute)"
                                                    : " (access)");
        AppendToCrashMessage(message, " at ");
        AppendHexToCrashMessage(message, (Uint64)record->ExceptionInformation[1]);
    }
    uintptr_t instruction = (uintptr_t)record->ExceptionAddress;
    if (instruction != 0) {
        AppendToCrashMessage(message, ", instruction ");
        AppendInstructionToCrashMessage(message, instruction);
    }
}

// The unhandled exception filter: writes the log queue and the crash line, and leaves the
// exception to the filter before it (or to Windows, which ends the program as it would have). The
// JIT's vectored handler, which sees an exception first, passes on those that are not the faults
// of its direct memory access.
static LONG WINAPI HandleUnhandledException(EXCEPTION_POINTERS *info)
{
    if (!SDL_CompareAndSwapAtomicInt(&g_handling_exception, 0, 1)) {
        return EXCEPTION_CONTINUE_SEARCH;
    }
    CrashMessage message;
    FormatCrashMessage(&message, info->ExceptionRecord);
    WriteQueuedLinesInCrash(message.text, message.length);
    if (g_previous_exception_filter != NULL) {
        return g_previous_exception_filter(info);
    }
    return EXCEPTION_CONTINUE_SEARCH;
}

typedef void (*AbortHandler)(int);
static AbortHandler g_previous_abort_handler;

// The C runtime's SIGABRT handler: abort() ends the program without an exception, so this writes
// the log queue and the crash line (as on Linux and macOS), and abort() then ends the program as
// it would have.
// REVIEW: New with the crash line on Windows (before it, abort() lost the queued lines there).
// Check on real Windows (only Wine was tried): that abort() calls it, before msvcrt's "Runtime
// Error" box or Windows Error Reporting, so the log ends with the crash line; that an SDL assertion
// with SDL_ASSERT=abort goes through it too; and that a handler installed before it (none is
// expected) is still called.
static void HandleAbortSignal(int signal_number)
{
    if (!SDL_CompareAndSwapAtomicInt(&g_handling_abort, 0, 1)) {
        return;
    }
    CrashMessage message;
    message.length = 0;
    AppendToCrashMessage(&message, FS_LOG_CRASH_PREFIX "SIGABRT (sent)");
    WriteQueuedLinesInCrash(message.text, message.length);
    if (g_previous_abort_handler != SIG_DFL && g_previous_abort_handler != SIG_IGN &&
        g_previous_abort_handler != SIG_ERR && g_previous_abort_handler != NULL) {
        g_previous_abort_handler(signal_number);
    }
}
#else // !_WIN32
static const int g_crash_signals[] = {SIGSEGV, SIGBUS, SIGILL, SIGFPE, SIGABRT};
#define LOG_CRASH_SIGNAL_COUNT (sizeof(g_crash_signals) / sizeof(g_crash_signals[0]))
static struct sigaction g_previous_crash_actions[LOG_CRASH_SIGNAL_COUNT];

// The instruction that crashed, from the signal handler's context, or 0 where it is not known.
static uintptr_t GetCrashInstruction(void *context)
{
    if (context == NULL) {
        return 0;
    }
    ucontext_t *user_context = (ucontext_t *)context;
#if defined(__APPLE__) && defined(__x86_64__)
    return (uintptr_t)user_context->uc_mcontext->__ss.__rip;
#elif defined(__APPLE__) && defined(__aarch64__)
    return (uintptr_t)__darwin_arm_thread_state64_get_pc(user_context->uc_mcontext->__ss);
#elif defined(__linux__) && defined(__x86_64__)
    return (uintptr_t)user_context->uc_mcontext.gregs[REG_RIP];
#elif defined(__linux__) && defined(__aarch64__)
    return (uintptr_t)user_context->uc_mcontext.pc;
#else
    (void)user_context;
    return 0;
#endif
}

static const char *GetCrashSignalName(int signal_number)
{
    switch (signal_number) {
        LOG_CASE_NAME(SIGSEGV);
        LOG_CASE_NAME(SIGBUS);
        LOG_CASE_NAME(SIGILL);
        LOG_CASE_NAME(SIGFPE);
        LOG_CASE_NAME(SIGABRT);
    }
    return "signal";
}

// The name of a fault's code (si_code), or NULL when it is not known.
static const char *GetCrashCodeName(int signal_number, int code)
{
    switch (signal_number) {
    case SIGSEGV:
        switch (code) {
            LOG_CASE_NAME(SEGV_MAPERR);
            LOG_CASE_NAME(SEGV_ACCERR);
#ifdef SEGV_BNDERR
            LOG_CASE_NAME(SEGV_BNDERR);
#endif
#ifdef SEGV_PKUERR
            LOG_CASE_NAME(SEGV_PKUERR);
#endif
        }
        break;
    case SIGBUS:
        switch (code) {
            LOG_CASE_NAME(BUS_ADRALN);
            LOG_CASE_NAME(BUS_ADRERR);
            LOG_CASE_NAME(BUS_OBJERR);
        }
        break;
    case SIGILL:
        switch (code) {
            LOG_CASE_NAME(ILL_ILLOPC);
            LOG_CASE_NAME(ILL_ILLOPN);
            LOG_CASE_NAME(ILL_ILLADR);
            LOG_CASE_NAME(ILL_ILLTRP);
            LOG_CASE_NAME(ILL_PRVOPC);
            LOG_CASE_NAME(ILL_PRVREG);
            LOG_CASE_NAME(ILL_COPROC);
            LOG_CASE_NAME(ILL_BADSTK);
        }
        break;
    case SIGFPE:
        switch (code) {
            LOG_CASE_NAME(FPE_INTDIV);
            LOG_CASE_NAME(FPE_INTOVF);
            LOG_CASE_NAME(FPE_FLTDIV);
            LOG_CASE_NAME(FPE_FLTOVF);
            LOG_CASE_NAME(FPE_FLTUND);
            LOG_CASE_NAME(FPE_FLTRES);
            LOG_CASE_NAME(FPE_FLTINV);
            LOG_CASE_NAME(FPE_FLTSUB);
        }
        break;
    }
    return NULL;
}

// Whether the signal was sent (abort(), raise(), kill) rather than raised by the CPU for a fault.
static bool IsSentSignal(int signal_number, const siginfo_t *info)
{
    return signal_number == SIGABRT || info == NULL || info->si_code <= 0 ||
           info->si_code == SI_USER || info->si_code == SI_QUEUE;
}

// Puts the crash line's message together: the signal and its code's name, and for a fault the
// faulting address (for SIGSEGV and SIGBUS, whose si_addr is the memory accessed; for SIGILL and
// SIGFPE, it is the instruction) and the instruction; a signal that was sent has neither.
static void FormatCrashMessage(CrashMessage *message, int signal_number, const siginfo_t *info,
                               void *context)
{
    message->length = 0;
    AppendToCrashMessage(message, FS_LOG_CRASH_PREFIX);
    AppendToCrashMessage(message, GetCrashSignalName(signal_number));
    if (IsSentSignal(signal_number, info)) {
        AppendToCrashMessage(message, " (sent)");
        return;
    }
    const char *code_name = GetCrashCodeName(signal_number, info->si_code);
    AppendToCrashMessage(message, " (");
    if (code_name != NULL) {
        AppendToCrashMessage(message, code_name);
    } else {
        AppendToCrashMessage(message, "code ");
        AppendHexToCrashMessage(message, (Uint64)(Uint32)info->si_code);
    }
    AppendToCrashMessage(message, ")");
    if (signal_number == SIGSEGV || signal_number == SIGBUS) {
        AppendToCrashMessage(message, " at ");
        AppendHexToCrashMessage(message, (Uint64)(uintptr_t)info->si_addr);
    }
    uintptr_t instruction = GetCrashInstruction(context);
    if (instruction != 0) {
        AppendToCrashMessage(message, ", instruction ");
        AppendInstructionToCrashMessage(message, instruction);
    }
}

// The crash signals' handler: writes the log queue and the crash line, restores the signal's
// previous handler and lets the signal happen again, so that the crash goes on as it would have
// (a core dump, a crash report). A fault that the CPU raised happens again when the handler
// returns; a signal that was sent (abort(), raise(), kill) is sent again. The JIT's handler for
// the faults of its direct memory access is installed after this one and passes the other faults
// on to it (see the JIT's exception handlers).
static void HandleCrashSignal(int signal_number, siginfo_t *info, void *context)
{
    int saved_errno = errno;
    CrashMessage message;
    FormatCrashMessage(&message, signal_number, info, context);
    WriteQueuedLinesInCrash(message.text, message.length);
    for (size_t i = 0; i < LOG_CRASH_SIGNAL_COUNT; i++) {
        if (g_crash_signals[i] == signal_number) {
            sigaction(signal_number, &g_previous_crash_actions[i], NULL);
        }
    }
    errno = saved_errno;
    if (IsSentSignal(signal_number, info)) {
        raise(signal_number);
    }
}
#endif // _WIN32

#undef LOG_CASE_NAME

#ifdef _WIN32
// Installs the unhandled exception filter and the SIGABRT handler, keeping the ones they replace
// (not the log's own, when they are installed again) to pass the crash on to.
static void InstallWindowsCrashHandlers(void)
{
    LPTOP_LEVEL_EXCEPTION_FILTER previous_filter =
        SetUnhandledExceptionFilter(HandleUnhandledException);
    if (previous_filter != HandleUnhandledException) {
        g_previous_exception_filter = previous_filter;
    }
    AbortHandler previous_abort_handler = signal(SIGABRT, HandleAbortSignal);
    if (previous_abort_handler != SIG_ERR && previous_abort_handler != HandleAbortSignal) {
        g_previous_abort_handler = previous_abort_handler;
    }
}
#endif

static void InstallCrashHandlers(void)
{
    RecordExecutable();
#ifdef _WIN32
    InstallWindowsCrashHandlers();
#else
    struct sigaction action;
    SDL_zero(action);
    action.sa_sigaction = HandleCrashSignal;
    sigemptyset(&action.sa_mask);
    action.sa_flags = SA_SIGINFO;
    for (size_t i = 0; i < LOG_CRASH_SIGNAL_COUNT; i++) {
        sigaction(g_crash_signals[i], &action, &g_previous_crash_actions[i]);
    }
#endif
}

// SDL's assertion handler: writes the log queue, lets SDL's default handler log the assertion and
// decide (it may ask), and writes the log queue again before SDL acts on the decision (aborting,
// for one).
static SDL_AssertState SDLCALL HandleAssertion(const SDL_AssertData *data, void *userdata)
{
    FS_FlushLog();
    SDL_AssertState state = SDL_GetDefaultAssertionHandler()(data, userdata);
    FS_FlushLog();
    return state;
}

void FS_InitLog(void)
{
    if (g_log.initialized) {
        return;
    }
    g_log.main_thread_id = SDL_GetCurrentThreadID();
    g_log.crash_counter_frequency = SDL_GetPerformanceFrequency();
    g_log.crash_ticks_start_ns = (Sint64)SDL_GetTicksNS();
    g_log.crash_counter_start = SDL_GetPerformanceCounter();
    g_log.queue_mutex = SDL_CreateMutex();
    g_log.write_mutex = SDL_CreateMutex();
    g_log.wake = SDL_CreateCondition();
    void *ring = SDL_malloc(LOG_QUEUE_BYTES);
    g_log.batch = (Uint8 *)SDL_malloc(LOG_QUEUE_BYTES);
    g_log.crash_batch = (Uint8 *)SDL_malloc(LOG_QUEUE_BYTES);
    SDL_SetAtomicInt(&g_log.crash_file_descriptor, -1);
    if (g_log.queue_mutex == NULL || g_log.write_mutex == NULL || g_log.wake == NULL ||
        ring == NULL || g_log.batch == NULL || g_log.crash_batch == NULL) {
        // SDL's own output stays.
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "Could not set up the log: %s", SDL_GetError());
        return;
    }
    InitLogQueue(&g_log.queue, ring, LOG_QUEUE_BYTES);
    // Never deleted (see LogState).
    g_log.output = new std::string();
    g_log.output->reserve(64 * 1024);
    g_log.backlog = new std::string();
    g_log.channel_lines = new std::deque<ChannelLine>();
    g_log.channel_batch = new std::vector<ChannelLine>();
    g_log.stdout_output = new std::string();
    g_log.initialized = true;
    // The modules' level variables decide which of their lines are logged, so SDL must let every
    // priority through in the application category (by default it drops debug, verbose and trace
    // there). SDL_LOGGING, when set, decides instead.
    if (SDL_GetHint(SDL_HINT_LOGGING) == NULL) {
        SDL_SetLogPriority(SDL_LOG_CATEGORY_APPLICATION, SDL_LOG_PRIORITY_TRACE);
    }
    SDL_SetLogOutputFunction(OutputLogMessage, NULL);
    // What is still queued when the process exits (exit() from anywhere) is written then, and when
    // it ends abnormally (a failed assertion, a crash) before it does.
    atexit(FlushLogAtQuit);
    SDL_SetAssertionHandler(HandleAssertion, NULL);
    InstallCrashHandlers();
}

void FS_ReinstallCrashHandlers(void)
{
#ifdef _WIN32
    if (g_log.initialized) {
        InstallWindowsCrashHandlers();
    }
#endif
}

void FS_StartLogWriter(void)
{
    if (!g_log.initialized || g_log.writer != NULL) {
        return;
    }
    SDL_LockMutex(g_log.queue_mutex);
    g_log.writer_running = true;
    g_log.stop_writer = false;
    SDL_UnlockMutex(g_log.queue_mutex);
    g_log.writer = SDL_CreateThread(RunLogWriter, "log", NULL);
    if (g_log.writer == NULL) {
        SDL_LockMutex(g_log.queue_mutex);
        g_log.writer_running = false;
        SDL_UnlockMutex(g_log.queue_mutex);
        SDL_LogError(SDL_LOG_CATEGORY_APPLICATION, "Could not start the log writer: %s",
                     SDL_GetError());
    }
}

// The previous log file's path for a log file's path: ".previous" before the file name's extension
// (".log.txt" counts as one), or at the end of a name without one.
static std::string GetPreviousLogFilePath(const std::string &path)
{
    static const char log_txt[] = ".log.txt";
    const size_t log_txt_length = sizeof(log_txt) - 1;
    size_t name_start = path.size();
    while (name_start > 0 && !FS_IsPathSeparator(path[name_start - 1])) {
        name_start--;
    }
    size_t name_length = path.size() - name_start;
    size_t extension = path.size();
    if (name_length > log_txt_length &&
        path.compare(path.size() - log_txt_length, log_txt_length, log_txt) == 0) {
        extension = path.size() - log_txt_length;
    } else {
        size_t dot = path.rfind('.');
        // A dot that starts the name (.log) does not start an extension.
        if (dot != std::string::npos && dot > name_start) {
            extension = dot;
        }
    }
    return path.substr(0, extension) + ".previous" + path.substr(extension);
}

// Renames the log file of the session before, if there is one, to the previous log file, which it
// replaces. Returns whether it did; *failed and *error say when the rename failed.
static bool KeepPreviousLogFile(const std::string &path, const std::string &previous_path,
                                bool *failed, std::string *error)
{
    SDL_PathInfo info;
    if (!SDL_GetPathInfo(path.c_str(), &info) || info.type != SDL_PATHTYPE_FILE) {
        return false;
    }
    if (!SDL_RenamePath(path.c_str(), previous_path.c_str())) {
        *failed = true;
        *error = SDL_GetError();
        return false;
    }
    return true;
}

bool FS_OpenLogFile(const char *path)
{
    if (!g_log.initialized) {
        return false;
    }
    const char *variable = SDL_getenv(LOG_FILE_VARIABLE);
    if (variable != NULL && variable[0] != '\0') {
        path = variable;
    }
    // A path that cannot be made absolute (the working directory is not known) is not opened, so
    // that FS_GetLogFilePath's path is always absolute.
    char *absolute = FS_GetAbsolutePath(path);
    bool is_absolute = absolute != NULL;
    std::string absolute_path = is_absolute ? absolute : path;
    std::string error = is_absolute ? "" : SDL_GetError();
    SDL_free(absolute);

    SDL_LockMutex(g_log.write_mutex);
    if (g_log.log_file_tried) {
        bool open = g_log.log_file != NULL;
        SDL_UnlockMutex(g_log.write_mutex);
        return open;
    }
    // What is still queued goes into the backlog first, so that the file has every line in order.
    WriteQueuedLines(false);
    g_log.log_file_tried = true;
    bool kept_for_crash = false;
    std::string previous_path = GetPreviousLogFilePath(absolute_path);
    bool previous_kept = false;
    bool previous_failed = false;
    std::string previous_error;
    SDL_IOStream *file = NULL;
    if (is_absolute) {
        previous_kept =
            KeepPreviousLogFile(absolute_path, previous_path, &previous_failed, &previous_error);
        if (previous_kept) {
            // Never freed (see FS_GetLogFilePath).
            SDL_SetAtomicPointer(&g_log.previous_log_file_path, SDL_strdup(previous_path.c_str()));
        }
        file = SDL_IOFromFile(absolute_path.c_str(), "wb");
        error = file == NULL ? SDL_GetError() : "";
    }
    if (file != NULL) {
        SDL_WriteIO(file, g_log.backlog->data(), g_log.backlog->size());
        if (g_log.backlog_dropped > 0) {
            char text[96];
            int length = SDL_snprintf(text, sizeof(text),
                                      "[log] %" SDL_PRIu64 " log lines did not fit in the log file",
                                      g_log.backlog_dropped);
            std::string line;
            FormatLogLine(line, (Sint64)SDL_GetTicksNS(), "log", SDL_LOG_PRIORITY_WARN, text,
                          (size_t)SDL_clamp(length, 0, (int)sizeof(text) - 1));
            SDL_WriteIO(file, line.data(), line.size());
        }
        SDL_FlushIO(file);
        // Never freed (see FS_GetLogFilePath).
        SDL_SetAtomicPointer(&g_log.log_file_path, SDL_strdup(absolute_path.c_str()));
        g_log.log_file = file;
        kept_for_crash = KeepLogFileForCrash(file);
    }
    // The backlog is not needed any more.
    std::string().swap(*g_log.backlog);
    SDL_UnlockMutex(g_log.write_mutex);

    if (previous_failed) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                    "Could not keep the previous log file %s: %s (the log file is overwritten)",
                    previous_path.c_str(), previous_error.c_str());
    }
    if (file != NULL) {
        SDL_Log("Log file: %s", absolute_path.c_str());
        if (!kept_for_crash) {
            SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,
                        "The log file has no file descriptor: after a crash, it may not have the "
                        "last lines (stdout has them)");
        }
    } else {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "Could not open the log file %s: %s",
                    absolute_path.c_str(), error.c_str());
    }
    if (previous_kept) {
        SDL_Log("Previous log file: %s", previous_path.c_str());
    }
    return file != NULL;
}

const char *FS_GetLogFilePath(void)
{
    return (const char *)SDL_GetAtomicPointer(&g_log.log_file_path);
}

const char *FS_GetPreviousLogFilePath(void)
{
    return (const char *)SDL_GetAtomicPointer(&g_log.previous_log_file_path);
}

void FS_QueueChannelLine(const char *line)
{
    QueueChannelLine(line, false);
}

bool FS_QueueDroppableChannelLine(const char *line)
{
    return QueueChannelLine(line, true);
}

Uint64 FS_GetDroppedChannelLineCount(void)
{
    if (!g_log.initialized) {
        return 0;
    }
    SDL_LockMutex(g_log.queue_mutex);
    Uint64 dropped = g_log.droppable_dropped;
    SDL_UnlockMutex(g_log.queue_mutex);
    return dropped;
}

void FS_SetStdoutLogPriority(SDL_LogPriority priority)
{
    if (!g_log.initialized) {
        return;
    }
    SDL_LockMutex(g_log.queue_mutex);
    g_log.channel_used = true;
    g_log.queue.stdout_priority = (int)priority;
    SDL_UnlockMutex(g_log.queue_mutex);
}

void FS_FlushLog(void)
{
    if (!g_log.initialized) {
        return;
    }
    // The log writer holds the writing lock for as long as stdout takes nothing (a stopped
    // terminal): then the lines stay queued, for the log writer, or for the crash handler of the
    // abort() that usually follows.
    if (!TryLockForAWhile(g_log.write_mutex)) {
        return;
    }
    WriteQueuedLines(true);
    SDL_UnlockMutex(g_log.write_mutex);
}

void FS_QuitLog(void)
{
    if (!g_log.initialized || g_log.writer == NULL) {
        return;
    }
    // From now on, the threads that log write directly; the rest of the queue is written here.
    SDL_LockMutex(g_log.queue_mutex);
    g_log.writer_running = false;
    g_log.stop_writer = true;
    SDL_SignalCondition(g_log.wake);
    SDL_UnlockMutex(g_log.queue_mutex);
    SDL_WaitThread(g_log.writer, NULL);
    g_log.writer = NULL;
    FlushLogAtQuit();
}
