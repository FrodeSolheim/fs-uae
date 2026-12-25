/* cap32fs.h: FSEMU's interface to its host
   Copyright (c) 2026 Frode Solheim

   This program is free software; you can redistribute it and/or modify
   it under the terms of the GNU General Public License as published by
   the Free Software Foundation; either version 2 of the License, or
   (at your option) any later version.

   This program is distributed in the hope that it will be useful,
   but WITHOUT ANY WARRANTY; without even the implied warranty of
   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
   GNU General Public License for more details.

   You should have received a copy of the GNU General Public License along
   with this program; if not, write to the Free Software Foundation, Inc.,
   51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.

   FSEMU (src/fsemu) runs Caprice32's emulation of the Amstrad CPC inside a
   host, FS-UAE. Caprice32 opens no window and no sound device of its own,
   reads no input devices, and reads and writes no files other than the ROMs
   in the host's data folder and the file it is given to run. It may write
   to that file, as Caprice32 would: it does not today (a changed disk is
   not saved), but a later version may save a changed disk back to it. It
   hands the host each emulated picture and its sound, and the host gives it
   the state of the emulated joysticks and keyboard.

   The host paces the emulation: Caprice32 runs each frame as fast as it can
   and then calls end_frame(), which returns when the next frame should
   start. Caprice32 does not sleep or wait for sound on its own. The sound
   follows the emulation: audio_write() takes all the sound Caprice32 makes,
   and the host keeps its buffer at the level it wants (by playing a little
   faster or slower).

   Everything here happens on the thread that runs the emulation, the one
   that called cap32fs_run(). The host's functions are called from that
   thread, and cap32fs_set_joystick(), cap32fs_set_key() and cap32fs_reset()
   are called by the host from its end_frame function.

   Built with the repository's Makefile, Caprice32 is a loadable module
   (caprice32.so) that exports only the functions declared here. The
   interface has the same shape as the ones of VICE's, Hatari's and Fuse's
   FSEMU front ends (vicefs.h, hatarifs.h, fusefs.h).
*/

#ifndef CAP32FS_H
#define CAP32FS_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* The version of this interface, for cap32fs_host_t's version */
#define CAP32FS_VERSION 1

/* The emulated joystick's state, for cap32fs_set_joystick() (the fire
   button is the joystick's first) */
#define CAP32FS_JOYSTICK_UP     0x01
#define CAP32FS_JOYSTICK_DOWN   0x02
#define CAP32FS_JOYSTICK_LEFT   0x04
#define CAP32FS_JOYSTICK_RIGHT  0x08
#define CAP32FS_JOYSTICK_FIRE   0x10

/* The keys of the CPC's keyboard, for cap32fs_set_key(): a key is its line
   of the keyboard matrix (0 to 9) times 8 plus its bit (0 to 7), as the
   CPC's hardware scancodes number them (line 2, bit 2: RETURN, key 18).
   Line 9's bits 0 to 6 are joystick 0's, not keys: they are set with
   cap32fs_set_joystick(). */
#define CAP32FS_KEY(line, bit)  ((line) * 8 + (bit))
#define CAP32FS_KEY_COUNT       80

/*
  What the host does for Caprice32. All functions are required. They are
  called on the emulation thread.
*/
typedef struct cap32fs_host_s {
  /* CAP32FS_VERSION, the version of this interface the host was built
     with */
  int version;

  /* Passed as the first argument to each function */
  void *user;

  /* The directory with Caprice32's data, or NULL for none: the CPC's ROMs,
     named as in Caprice32's rom folder (cpc464.rom, cpc664.rom, cpc6128.rom,
     amsdos.rom, and system.cpr, the 6128 Plus's system cartridge). Without
     it, no machine can start. Read when the machine starts, and when a
     snapshot of another model is opened. */
  const char *data_dir;

  /* The picture of an emulated frame. Called at the end of each emulated
     frame. The pixels are XRGB8888: each a 32-bit value 0x00RRGGBB, in host
     byte order. They are only valid during the call. The picture is always
     768 x 540: the CPC's visible 384 x 270 (with the border), with each line
     drawn twice; a mode 1 pixel is two pixels wide, a mode 0 pixel four and
     a mode 2 pixel one. */
  void (*video_frame)(void *user, const uint32_t *pixels,
                      int width, int height, int pitch);

  /* Open the sound output: signed 16-bit samples, interleaved when there is
     more than one channel (two: the CPC's stereo). buffer_frames is a hint
     for how much the host may buffer (0: no preference). Return false on
     failure (Caprice32 then runs without sound). */
  bool (*audio_open)(void *user, int frequency, int channels,
                     int buffer_frames);

  /* Queue frames frames of sound. Must take all of it and return without
     waiting. Not called while warp is true. */
  void (*audio_write)(void *user, const int16_t *samples, int frames);

  /* Close the sound output */
  void (*audio_close)(void *user);

  /* The end of an emulated frame: pace, and take input. Called once per
     emulated frame, after video_frame(). The host waits here until the next
     frame should start (not while warp is true), handles its events and
     sets the joysticks and keys with cap32fs_set_joystick() and
     cap32fs_set_key().

     frame_rate is the emulated frame rate in Hz, from the CRTC's settings
     (about 50.08 for the CPC's own), and warp is true while the tape plays
     (its motor on and its play button pressed): the CPC loads from tape
     only at the tape's speed, and the host may run it as fast as it can.

     Return false to quit. */
  bool (*end_frame)(void *user, double frame_rate, bool warp);
} cap32fs_host_t;

/*
  Run Caprice32 in host. argc and argv are a command line for FSEMU
  (argv[0] is the program's name): --sound-freq <Hz> (the sound's
  frequency), --model <model> (464, 664, 6128 or 6128+), then the file to
  run, if any: a disk image (.dsk), a tape image (.cdt, .voc), a snapshot
  (.sna) or a cartridge (.cpr). Without --model, a tape runs on a CPC 464, a
  cartridge on a 6128 Plus, and anything else on a 6128; a snapshot then
  chooses its own. The file is started as a user would start it: a disk's
  program with RUN"<name> (or |CPM for a CP/M disk), a tape's with RUN" and
  its play button pressed. Caprice32's own command line and configuration
  files are not used. Returns when end_frame() has returned false and
  Caprice32 has shut down: 0, or a non-zero value if Caprice32 could not be
  started.

  Caprice32 runs once per load of the module, since it keeps its state in
  globals: a second call returns a non-zero value without doing anything.
  To run Caprice32 again, the host unloads the module and loads it again
  (FS-UAE loads it for each run). Nothing of Caprice32's is left running,
  and nothing of it registered outside the module, when this function
  returns.
*/
int cap32fs_run(const cap32fs_host_t *host, int argc, char **argv);

/*
  Set the state of the joystick in a joystick port, CAP32FS_JOYSTICK_*
  values or'ed together: port 1 is the CPC's joystick 0, the one most games
  read (keyboard line 9), and port 0 its joystick 1 (line 6, on the keys 6,
  5, R, T and F). Port 1 is the main one, as on the Amiga.
*/
void cap32fs_set_joystick(int port, unsigned int state);

/*
  Press or release a key of the CPC's keyboard (CAP32FS_KEY above): the key
  is pressed in the keyboard matrix at once. Pressing a key that is down, or
  releasing one that is up, does nothing.
*/
void cap32fs_set_key(int key, bool pressed);

/*
  Reset the emulated machine, as switching it off and on: the machine stays
  the one that runs, with its media. The file is not started again. Called
  by the host from its end_frame function.
*/
void cap32fs_reset(void);

#ifdef __cplusplus
}
#endif

#endif
