/** \file   vicefs.h
 * \brief   FSEMU's interface to its host
 *
 * FSEMU (src/arch/fsemu) runs VICE inside a host: FS-UAE, or the standalone
 * SDL3 host in vicefs-sdl3.c. VICE draws no window and opens no sound device
 * of its own. It hands the host each emulated picture and its sound, and the
 * host gives it the state of the emulated joysticks and keyboard.
 *
 * The host paces the emulation: VICE runs each frame as fast as it can and
 * then calls end_frame(), which returns when the next frame should start.
 * VICE does not sleep or wait for sound on its own. The sound follows the
 * emulation: audio_write() takes all the sound VICE makes, and the host keeps
 * its buffer at the level it wants (by playing a little faster or slower).
 *
 * Everything here happens on the thread that runs the emulation, the one that
 * called vicefs_run(). The host's functions are called from that thread, and
 * vicefs_set_joystick(), vicefs_set_key() and vicefs_reset() are called by
 * the host from its end_frame function.
 *
 * Built with --enable-fsemu, VICE is also a loadable module (vice-x64sc.so and
 * so on) that exports only the functions declared here.
 *
 * \author  Frode Solheim
 */

/*
 * This file is part of VICE, the Versatile Commodore Emulator.
 * See README for copyright notice.
 *
 *  This program is free software; you can redistribute it and/or modify
 *  it under the terms of the GNU General Public License as published by
 *  the Free Software Foundation; either version 2 of the License, or
 *  (at your option) any later version.
 *
 *  This program is distributed in the hope that it will be useful,
 *  but WITHOUT ANY WARRANTY; without even the implied warranty of
 *  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 *  GNU General Public License for more details.
 *
 *  You should have received a copy of the GNU General Public License
 *  along with this program; if not, write to the Free Software
 *  Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA
 *  02111-1307  USA.
 *
 */

#ifndef VICE_VICEFS_H
#define VICE_VICEFS_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* The version of this interface, for vicefs_host_t's version */
#define VICEFS_VERSION 1

/* The emulated joystick's state, for vicefs_set_joystick() */
#define VICEFS_JOYSTICK_UP     0x01
#define VICEFS_JOYSTICK_DOWN   0x02
#define VICEFS_JOYSTICK_LEFT   0x04
#define VICEFS_JOYSTICK_RIGHT  0x08
#define VICEFS_JOYSTICK_FIRE   0x10

/* The keys of the C64's keyboard, for vicefs_set_key(): a key of the keyboard
   matrix is its row times 8 plus its column (0 to 63; RETURN is row 0, column
   1: 1), as VICE's keymaps (.vkm) number them, and RESTORE, which is not in
   the matrix, is VICEFS_KEY_RESTORE */
#define VICEFS_KEY_MATRIX(row, column)  ((row) * 8 + (column))
#define VICEFS_KEY_RESTORE              0x40
/* Or'ed with a key of the matrix: the key is pressed with SHIFT (the right
   SHIFT key, held while the key is), as the C64's cursor left and up are its
   cursor right and down with SHIFT */
#define VICEFS_KEY_SHIFTED              0x80

/** \brief  What the host does for VICE
 *
 * All functions are required. They are called on the emulation thread.
 */
typedef struct vicefs_host_s {
    /** \brief  VICEFS_VERSION, the version of this interface the host was
     *          built with */
    int version;

    /** \brief  Passed as the first argument to each function */
    void *user;

    /** \brief  The directory with VICE's data, or NULL for VICE's own
     *
     * The ROMs and the other files VICE comes with, in the folders of a VICE
     * installation's share/vice: C64, DRIVES, PRINTER and so on. Only read
     * by vicefs_run().
     */
    const char *data_dir;

    /** \brief  The picture of an emulated frame
     *
     * Called at the end of an emulated frame when the picture has changed
     * since the last call (not for frames that warp mode skips). The pixels
     * are XRGB8888: each a 32-bit value 0x00RRGGBB, in host byte order. They
     * are only valid during the call.
     */
    void (*video_frame)(void *user, const uint32_t *pixels,
                        int width, int height, int pitch);

    /** \brief  Open the sound output
     *
     * Signed 16-bit samples, interleaved when there is more than one channel.
     * \a buffer_frames is VICE's sound buffer setting (SoundBufferSize), a
     * hint for how much the host may buffer. Return false on failure (VICE
     * then runs without sound).
     */
    bool (*audio_open)(void *user, int frequency, int channels,
                       int buffer_frames);

    /** \brief  Queue \a frames frames of sound
     *
     * Must take all of it and return without waiting. Not called in warp mode.
     */
    void (*audio_write)(void *user, const int16_t *samples, int frames);

    /** \brief  Close the sound output */
    void (*audio_close)(void *user);

    /** \brief  The end of an emulated frame: pace, and take input
     *
     * Called once per emulated frame, after video_frame(). The host waits
     * here until the next frame should start (not in warp mode), handles its
     * events and sets the joysticks and keys with vicefs_set_joystick() and
     * vicefs_set_key().
     *
     * \a frame_rate is the emulated machine's frame rate in Hz (about 50.12
     * for a PAL C64, 59.83 for NTSC), and \a warp is true while VICE runs in
     * warp mode, as fast as it can (when autostarting, for example).
     *
     * Return false to quit.
     */
    bool (*end_frame)(void *user, double frame_rate, bool warp);
} vicefs_host_t;

/** \brief  Run VICE in \a host
 *
 * \a argc and \a argv are a command line for VICE. VICE reads no files of
 * its own other than its data (in data_dir), and writes none: FSEMU adds
 * -default, so VICE's own saved settings are not used, and keeps no log, RTC
 * or other files of VICE's. VICE may write to the file it is given, as it
 * normally does (a disk or tape the C64 saves to). Returns when end_frame()
 * has returned false and VICE has shut down: 0, or a non-zero value if VICE
 * could not be started.
 *
 * VICE runs once per load of the module, since it keeps its state in
 * globals: a second call returns a non-zero value without doing anything. To
 * run VICE again, the host unloads the module and loads it again (FS-UAE
 * loads it for each run). Nothing of VICE's is left running, and nothing of
 * it registered outside the module, when this function returns.
 */
int vicefs_run(const vicefs_host_t *host, int argc, char **argv);

/** \brief  Set the state of the joystick in a control port
 *
 * \param[in]   port    the control port, 1 or 2
 * \param[in]   state   VICEFS_JOYSTICK_* values or'ed together
 */
void vicefs_set_joystick(int port, unsigned int state);

/** \brief  Press or release a key of the C64's keyboard
 *
 * The key is pressed in the keyboard matrix at once. Pressing a key that is
 * down, or releasing one that is up, does nothing.
 *
 * \param[in]   key       VICEFS_KEY_MATRIX(row, column), optionally or'ed with
 *                        VICEFS_KEY_SHIFTED, or VICEFS_KEY_RESTORE
 * \param[in]   pressed   whether the key is pressed
 */
void vicefs_set_key(int key, bool pressed);

/** \brief  Reset the emulated machine, as switching it off and on
 *
 * A hard reset (VICE's power cycle): the machine and its media stay, and it
 * starts at its power-on screen (the file is not autostarted again). Done
 * when the CPU core runs next. It came after the first modules were built: a
 * host runs a module without it, without a reset.
 */
void vicefs_reset(void);

#ifdef __cplusplus
}
#endif

#endif
