#ifndef FSUAE_MESSAGES_H
#define FSUAE_MESSAGES_H

#include <stdbool.h>

#include "fs/app/channel.h"

#ifdef __cplusplus
extern "C" {
#endif

// The FS-UAE messages are the ordered command channel to the session: every command to the session
// (options, floppies, reset, restarts, write protection, stop) is posted on it and handled in order
// at one point of the frame boundary, before the report (uae_fs_end_frame), at most
// FSUAE_MESSAGES_MAX_PER_FRAME at one boundary; the rest wait for the next ones, in order. While
// paused, the commands wait (so does a stop command; Python resumes a paused emulation when it
// sends one).
//
// The session's lifecycle: a start message (FSUAE_MESSAGES_RESTART_WITH_CONFIG) starts a session
// only when there is none, the first (handled with the early messages) or after a stop; one that
// comes while a session runs or is stopping is logged and ignored. The stop command ends the
// running session through the core's normal shutdown (uae_fs_stop_session); then the emulation
// thread tells fsemu that the session has ended (the main loop's no-session mode), sends the
// session's stopped event with the launch (fs/uae/report.h, outside a frame), and waits in the
// core's restart loop for the next start, handling the messages that come meanwhile
// (uae_fs_wait_between_sessions): a start (one with a newer one behind it in the queue is skipped),
// and ROMs added; the others are logged and dropped, since there is no session for them. A quit
// request (fsemu_quit_maybe, then fsuae_messages_wake) ends the wait, and with it the core's
// restart loop.
//
// An emulator plugin's session (FSUAE_MESSAGES_START_PLUGIN, fs/emu/emulatorplugin.h) runs where a
// start message would start one, with the early messages or between sessions: on the emulation
// thread, until it is stopped (Python stops it directly, fsemu_emulatorplugin_request_stop, since
// the channel is not read while it runs) or FS-UAE quits. When it has shut down, the emulation
// thread tells fsemu that the session has ended and sends its stopped event with the launch, as for
// the core's session, and goes on waiting for the next start. The core starts once, at the first
// start message, which the early messages wait for.

void fsuae_messages_set_channel(fsapp_channel_t *channel);

// The session as the messages see it, for the automation channel's session status. Any thread.
typedef enum {
    // A session is starting or running (from the start message on).
    FSUAE_MESSAGES_SESSION_ACTIVE,
    // The stop command was handled: the session shuts down, until its stopped event is sent.
    FSUAE_MESSAGES_SESSION_STOPPING,
    // The session has stopped: the core waits for the next start.
    FSUAE_MESSAGES_SESSION_STOPPED,
} fsuae_messages_session_t;

fsuae_messages_session_t fsuae_messages_get_session(void);

// Ends the wait between sessions so that it sees a quit request (fsemu_quit_maybe). Any thread.
void fsuae_messages_wake(void);

// The session has ended: stopped by the stop command (uae_fs_wait_between_sessions), or the core's
// last (amiga_main has returned). Tells fsemu (fsemu_frame_on_session_ended), once per session.
// Emulation thread only.
void fsuae_messages_on_session_ended(void);

// Handles the early messages, before the core's first session (adding ROMs, the first restart, and
// plugins' sessions, which run here), waiting for them, up to the early stop; false when FS-UAE is
// to quit first (fsemu_quit_check), and the core is not to start. Emulation thread only.
bool fsuae_messages_process_early(void);
// Handles the queued commands at the frame boundary.
void fsuae_messages_process(void);

#define FSUAE_MESSAGES_MAX_PER_FRAME 16

enum {
    // A hard reset, which takes changed_prefs (the options set before it) into currprefs.
    FSUAE_MESSAGES_RESET = 10001,
    // The start message: starts a session with a configuration as a launch, when there is none (see
    // above). The data is the launch number on the first line, the configuration's base directory
    // (absolute, an empty line for none) on the second, then the configuration (UAE options, one
    // key=value per line).
    FSUAE_MESSAGES_RESTART_WITH_CONFIG = 10002,
    FSUAE_MESSAGES_ADD_ROM = 10003,
    FSUAE_MESSAGES_EARLY_STOP = 10004,
    // Sets a UAE option: <launch>\n<request>\n<name>=<value>. A request (request ID > 0) of a
    // launch that is not current is dropped; a request gets an outcome: processed, or rejected
    // when the option fails to parse. Request 0 is a command that is not a request.
    FSUAE_MESSAGES_SET_OPTION = 10015,
    // Inserts an image into a floppy drive, or ejects its disk (the path ""):
    // <launch>\n<request>\n<drive>\n<path>. A request gets an outcome when the drive has the
    // image, or is empty (fs/uae/floppy.h).
    FSUAE_MESSAGES_FLOPPY = 10016,
    // Write-protects a floppy drive's disk (1), or makes it writable (0), reinserting the disk; an
    // empty drive keeps the protection for the disk inserted next:
    // <launch>\n<request>\n<drive>\n<1|0>.
    // A request gets an outcome for floppy<drive>wp: processed, or rejected when the disk's
    // protection cannot be changed.
    FSUAE_MESSAGES_WRITE_PROTECT = 10017,
    // Stops the running session of the launch: <launch>. Ignored (logged) when no session runs,
    // the session is stopping, or the session is another launch's. FSUAE_TEST_STOP_DELAY=<ms>
    // (for tests) holds the stopped event back that long after the shutdown, with the session
    // stopping.
    FSUAE_MESSAGES_STOP = 10018,
    // Runs an emulator plugin's session as the launch, when there is no session of the core (see
    // above): <launch>\n<plugin's name>\n<its module's path>\n<the ROMs folder, or
    // nothing>\n<the file>. Ignored (logged) while the core's session runs.
    FSUAE_MESSAGES_START_PLUGIN = 10019,
};

#ifdef __cplusplus
}
#endif

#endif /* FSUAE_MESSAGES_H */
