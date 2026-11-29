#ifndef FSUAE_MESSAGES_H
#define FSUAE_MESSAGES_H

#include "fsapp-channel.h"

#ifdef __cplusplus
extern "C" {
#endif

// The FS-UAE messages are the ordered command channel to the session: every command to the session
// (options, floppies, reset, restarts, write protection) is posted on it and handled in order at
// one point of the frame boundary, before the report (uae_fs_end_frame), at most
// FSUAE_MESSAGES_MAX_PER_FRAME at one boundary; the rest wait for the next ones, in order. A
// restart with a newer one behind it in the queue is skipped. While paused, the commands wait.

void fsuae_messages_set_channel(fsapp_channel_t *channel);

// Handles the early messages, before the session (adding ROMs, the first restart), up to the early
// stop.
void fsuae_messages_process_early(void);
// Handles the queued commands at the frame boundary.
void fsuae_messages_process(void);

#define FSUAE_MESSAGES_MAX_PER_FRAME 16

enum {
    // A hard reset, which takes changed_prefs (the options set before it) into currprefs.
    FSUAE_MESSAGES_RESET = 10001,
    // Restarts the session with a configuration as a launch: the data is the launch number on the
    // first line, the configuration's base directory (absolute, an empty line for none) on the
    // second, then the configuration (UAE options, one key=value per line).
    FSUAE_MESSAGES_RESTART_WITH_CONFIG = 10002,
    FSUAE_MESSAGES_ADD_ROM = 10003,
    FSUAE_MESSAGES_EARLY_STOP = 10004,
    // Sets a UAE option: <launch>\n<request>\n<name>=<value>. A request (request ID > 0) of a
    // launch that is not current is dropped; a request gets an outcome: processed, or rejected
    // when the option fails to parse. Request 0 is a command that is not a request.
    FSUAE_MESSAGES_SET_OPTION = 10015,
    // Inserts an image into a floppy drive, or ejects its disk (the path ""):
    // <launch>\n<request>\n<drive>\n<path>. A request gets an outcome when the drive has the
    // image, or is empty (fsuae-floppy.h).
    FSUAE_MESSAGES_FLOPPY = 10016,
    // Write-protects a floppy drive's disk (1), or makes it writable (0), reinserting the disk; an
    // empty drive keeps the protection for the disk inserted next:
    // <launch>\n<request>\n<drive>\n<1|0>.
    // A request gets an outcome for floppy<drive>wp: processed, or rejected when the disk's
    // protection cannot be changed.
    FSUAE_MESSAGES_WRITE_PROTECT = 10017,
};

#ifdef __cplusplus
}
#endif

#endif /* FSUAE_MESSAGES_H */
