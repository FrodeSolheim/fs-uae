/*
 * The floppy commands and their outcomes (see fs/uae/floppy.h).
 *
 * Each drive has at most one request queued (its path set in changed_prefs, the insertion not
 * begun yet) and one waiting (its insertion begun in the disk code). The disk code reports where an
 * insertion begins and ends (include/uae/fs.h); a request whose path is not the one that begins is
 * superseded, so that each request gets exactly one outcome.
 *
 * Each drive's contents (the image's path, or "" for empty) are kept as of the last insertion that
 * ended: an insertion that ends with no request waiting for its path and leaves the drive with
 * other contents is a change made in the session. With the disk code's word on whether the drive is
 * empty, they are what an outcome reports the drive has. Reinserting the image the drive has (write
 * protection) changes nothing, and neither does the insertion that begins a session.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/uae/floppy.h"

#include <SDL3/SDL.h>

#include <optional>
#include <string>

#define DUMMY_KEEP_INCLUDE_ORDER
#include "sysconfig.h"
#include "sysdeps.h"
#undef DUMMY_KEEP_INCLUDE_ORDER

#include "disk.h"
#include "options.h"
#include "uae/fs.h"

#include "fs/uae/report.h"

namespace
{

struct floppy_request {
    int launch;
    int request;
    std::string path;
};

// What put a path into a drive's changed_prefs, when the core knows it.
struct floppy_cause {
    std::string path;
    std::string cause;
};

} // namespace

#define FSUAE_FLOPPY_DRIVES 4

// The disk code copies at most this many characters of a path (disk.cpp's drive_insert).
#define FSUAE_FLOPPY_MAX_PATH 255

static struct {
    std::optional<floppy_request> queued[FSUAE_FLOPPY_DRIVES];
    std::optional<floppy_request> waiting[FSUAE_FLOPPY_DRIVES];
    // None until the session's first insertion into the drive has ended.
    std::optional<std::string> contents[FSUAE_FLOPPY_DRIVES];
    std::optional<floppy_cause> cause[FSUAE_FLOPPY_DRIVES];
} fsuae_floppy;

static void fsuae_floppy_get_key(int drive, char *key, size_t size)
{
    SDL_snprintf(key, size, "floppy%d", drive);
}

// What the drive has now: the image whose insertion ended last, or "" while it is empty (also when
// its disk has been ejected for an insertion that waits).
static const char *fsuae_floppy_get_contents(int drive)
{
    if (disk_empty(drive)) {
        return "";
    }
    const std::optional<std::string> &contents = fsuae_floppy.contents[drive];
    return contents ? contents->c_str() : currprefs.floppyslots[drive].df;
}

static void fsuae_floppy_add_outcome(int drive, const floppy_request &request,
                                     fsuae_report_outcome_kind_t kind, const char *value)
{
    char key[16];
    fsuae_floppy_get_key(drive, key, sizeof(key));
    fsuae_report_add_outcome(request.launch, request.request, key, kind, value);
}

// Ends the request with superseded: the insertion that goes ahead in its place is in
// changed_prefs.
static void fsuae_floppy_supersede(int drive, std::optional<floppy_request> &request)
{
    if (request) {
        fsuae_floppy_add_outcome(drive, *request, FSUAE_REPORT_OUTCOME_SUPERSEDED,
                                 fsuae_floppy_get_contents(drive));
        request.reset();
    }
}

// Rejects the request (if it is one), with the reason and what the drive has.
static void fsuae_floppy_reject(int drive, const floppy_request &request, const char *reason)
{
    if (request.request == 0) {
        return;
    }
    char key[16];
    fsuae_floppy_get_key(drive, key, sizeof(key));
    fsuae_report_add_rejection(request.launch, request.request, key,
                               fsuae_floppy_get_contents(drive), "%s", reason);
}

void fsuae_floppy_handle_command(int launch, int request, int drive, const char *path)
{
    if (drive < 0 || drive >= FSUAE_FLOPPY_DRIVES) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "A floppy command for drive %d, ignored", drive);
        return;
    }
    SDL_Log("Floppy command: DF%d \"%s\" (launch %d, request %d)", drive, path, launch, request);
    floppy_request command{launch, request, path};
    struct floppyslot *slot = &changed_prefs.floppyslots[drive];
    if (path[0] && slot->dfxtype < 0) {
        std::string reason = "DF" + std::to_string(drive) + " is disabled; enable it first";
        fsuae_floppy_reject(drive, command, reason.c_str());
        return;
    }
    if (SDL_strlen(path) > FSUAE_FLOPPY_MAX_PATH) {
        fsuae_floppy_reject(drive, command, "The path is too long");
        return;
    }
    // A queued request's insertion has not begun: this one replaces it.
    fsuae_floppy_supersede(drive, fsuae_floppy.queued[drive]);
    SDL_strlcpy(slot->df, path, sizeof(slot->df));
    config_changed = 1;
    if (request == 0) {
        return;
    }
    if (SDL_strcmp(currprefs.floppyslots[drive].df, path) != 0) {
        // The disk code begins the insertion at the end of the frame.
        fsuae_floppy.queued[drive] = command;
    } else if (uae_fs_disk_insertion_waiting(drive)) {
        // The insertion of this path waits already: the request takes it over.
        fsuae_floppy_supersede(drive, fsuae_floppy.waiting[drive]);
        fsuae_floppy.waiting[drive] = command;
    } else {
        // The drive has the path already (an image, or empty).
        fsuae_floppy_add_outcome(drive, command, FSUAE_REPORT_OUTCOME_APPLIED, path);
    }
}

void uae_fs_floppy_session_begun(int drive)
{
    if (drive < 0 || drive >= FSUAE_FLOPPY_DRIVES) {
        return;
    }
    fsuae_floppy.contents[drive].reset();
    fsuae_floppy.cause[drive].reset();
}

void uae_fs_floppy_change_made_by(int drive, const char *path, const char *cause)
{
    if (drive < 0 || drive >= FSUAE_FLOPPY_DRIVES) {
        return;
    }
    fsuae_floppy.cause[drive] = floppy_cause{path, cause};
}

void uae_fs_floppy_insertion_begun(int drive, const char *path)
{
    if (drive < 0 || drive >= FSUAE_FLOPPY_DRIVES) {
        return;
    }
    std::optional<floppy_cause> &cause = fsuae_floppy.cause[drive];
    if (cause && cause->path != path) {
        cause.reset();
    }
    std::optional<floppy_request> &waiting = fsuae_floppy.waiting[drive];
    std::optional<floppy_request> &queued = fsuae_floppy.queued[drive];
    if (waiting && waiting->path != path) {
        fsuae_floppy_supersede(drive, waiting);
    }
    if (queued) {
        if (queued->path == path) {
            fsuae_floppy_supersede(drive, waiting);
            waiting = std::move(queued);
            queued.reset();
        } else {
            // Something else changed the drive's path after the command.
            fsuae_floppy_supersede(drive, queued);
        }
    }
}

// Reports the drive's new contents as a change made in the session when they differ from what it
// had (not when the insertion began the session).
static void fsuae_floppy_contents_changed(int drive, const char *path, const char *contents)
{
    std::optional<std::string> &known = fsuae_floppy.contents[drive];
    std::optional<floppy_cause> &cause = fsuae_floppy.cause[drive];
    bool made_by_cause = cause && cause->path == path;
    if (known && *known != contents) {
        char key[16];
        fsuae_floppy_get_key(drive, key, sizeof(key));
        fsuae_report_add_change(uae_fs_current_launch(), key, contents,
                                made_by_cause ? cause->cause.c_str() : "session");
    }
    known = contents;
    if (made_by_cause) {
        cause.reset();
    }
}

void uae_fs_floppy_insertion_ended(int drive, const char *path, bool inserted)
{
    if (drive < 0 || drive >= FSUAE_FLOPPY_DRIVES) {
        return;
    }
    std::optional<floppy_request> &waiting = fsuae_floppy.waiting[drive];
    if (!waiting || waiting->path != path) {
        fsuae_floppy_contents_changed(drive, path, inserted ? path : "");
        return;
    }
    fsuae_floppy.contents[drive] = inserted ? path : "";
    if (inserted || path[0] == '\0') {
        fsuae_floppy_add_outcome(drive, *waiting, FSUAE_REPORT_OUTCOME_APPLIED,
                                 inserted ? path : "");
    } else {
        fsuae_floppy_reject(
            drive, *waiting,
            (std::string("The floppy image ") + path + " could not be opened").c_str());
    }
    waiting.reset();
}
