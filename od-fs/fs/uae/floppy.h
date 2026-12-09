/*
 * The floppy commands and their outcomes. A floppy command inserts an image into a drive, or ejects
 * its disk (the path ""); as a request (request ID > 0) of the current launch it gets one outcome,
 * made when the drive has the image, or is empty:
 *
 * - applied: the drive has the image, or is empty for an eject;
 * - rejected: the drive is disabled (an insertion only), the path is too long, or the image could
 *   not be opened (the drive is then empty, and so are its paths in currprefs and changed_prefs);
 *   the value is what the drive has (its image, or "" while it is empty), not a path that waits;
 * - superseded: another insertion began in the drive before the request's took effect (a newer
 *   command, or a path changed in changed_prefs by anything else), which then goes ahead.
 *
 * The command sets the drive's path in changed_prefs and the disk code inserts it as any other
 * change, after the usual delay; the disk code tells this module where an insertion begins and ends
 * (include/uae/fs.h). A drive reset (a hard reset, a drive type change, another session) ends the
 * waiting request by inserting the drive's path at once.
 *
 * A change of a drive's image that no request made (the disk swapper, disk previous and next, the
 * eject input events, a drive reset inserting another path) is reported as a change made in the
 * session when the image is in the drive, or the drive is empty (also after a failed insertion),
 * with what made it: "disk swapper" where the core says so, else "session". Reinserting the image
 * the drive has (write protection) is not a change. Emulation thread only.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSUAE_FLOPPY_H
#define FSUAE_FLOPPY_H

#ifdef __cplusplus
extern "C" {
#endif

// Handles a floppy command for the drive (0 to 3), with the launch and request it belongs to
// (request 0: not a request; a request is of the current launch, the caller drops the others).
void fsuae_floppy_handle_command(int launch, int request, int drive, const char *path);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSUAE_FLOPPY_H */
