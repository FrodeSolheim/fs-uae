/* fusefs.h: FSEMU's interface to its host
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

   FSEMU (ui/fsemu) runs Fuse inside a host, FS-UAE, on Fuse's host
   interface (fuse-host.h). Fuse opens no window and no sound device of its
   own, and reads no input devices. It hands the host each emulated picture
   and its sound, and the host gives it the state of the emulated joysticks
   and keyboard.

   The host paces the emulation: Fuse runs each frame as fast as it can and
   then calls end_frame(), which returns when the next frame should start.
   Fuse does not sleep or wait for sound on its own. The sound follows the
   emulation: audio_write() takes all the sound Fuse makes, and the host
   keeps its buffer at the level it wants (by playing a little faster or
   slower).

   Everything here happens on the thread that runs the emulation, the one
   that called fusefs_run(). The host's functions are called from that
   thread, and fusefs_set_joystick(), fusefs_set_key() and fusefs_reset()
   are called by the host from its end_frame function.

   Built with ui/fsemu/module.mk, Fuse is a loadable module (fuse.so) that
   exports only the functions declared here. The interface has the same
   shape as the ones of VICE's and Hatari's FSEMU front ends (vicefs.h, hatarifs.h).
*/

#ifndef FUSE_FUSEFS_H
#define FUSE_FUSEFS_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* The version of this interface, for fusefs_host_t's version */
#define FUSEFS_VERSION 1

/* The emulated joystick's state, for fusefs_set_joystick() */
#define FUSEFS_JOYSTICK_UP     0x01
#define FUSEFS_JOYSTICK_DOWN   0x02
#define FUSEFS_JOYSTICK_LEFT   0x04
#define FUSEFS_JOYSTICK_RIGHT  0x08
#define FUSEFS_JOYSTICK_FIRE   0x10

/* The keys for fusefs_set_key(): a host key as Fuse's input layer names it
   (input_key in input.h), which Fuse maps to the Spectrum's keys as its own
   UIs do. The keys below FUSEFS_KEY_MODIFIERS are input_key's values as they
   are: the characters' keys (0x09 to 0x7f, such as 0x61 for A and 0x7f for
   Backspace), the keypad's Enter (0x8d), and the cursor keys, Insert to
   Page Down, Caps Lock and F1 to F12 (0x100 to 0x117). The modifiers, from
   input_key's 0x1000 (left Shift) to 0x100c (Mode switch), are
   FUSEFS_KEY_MODIFIERS + (input_key - 0x1000). */
#define FUSEFS_KEY_MODIFIERS   0x180
#define FUSEFS_KEY_COUNT       0x190

/*
  What the host does for Fuse. All functions are required. They are called
  on the emulation thread.
*/
typedef struct fusefs_host_s {
  /* FUSEFS_VERSION, the version of this interface the host was built
     with */
  int version;

  /* Passed as the first argument to each function */
  void *user;

  /* The directory with Fuse's data, or NULL for none: the Spectrum's ROMs
     (48.rom, 128-0.rom and the others, named as in Fuse's roms folder).
     Without it, no machine can start. Read while Fuse runs. */
  const char *data_dir;

  /* The picture of an emulated frame. Called at the end of an emulated
     frame when the picture has changed since the last call. The pixels are
     XRGB8888: each a 32-bit value 0x00RRGGBB, in host byte order. They are
     only valid during the call. The picture is always 640 x 480: the
     Spectrum's 320 x 240 (with the border) with each pixel drawn twice as
     wide and each line twice, and the Timex machines' high resolution as it
     is. */
  void (*video_frame)( void *user, const uint32_t *pixels,
                       int width, int height, int pitch );

  /* Open the sound output: signed 16-bit samples, interleaved when there is
     more than one channel. buffer_frames is a hint for how much the host may
     buffer (0: no preference). Return false on failure (Fuse then runs
     without sound). */
  bool (*audio_open)( void *user, int frequency, int channels,
                      int buffer_frames );

  /* Queue frames frames of sound. Must take all of it and return without
     waiting. Not called while Fuse loads at full speed. */
  void (*audio_write)( void *user, const int16_t *samples, int frames );

  /* Close the sound output */
  void (*audio_close)( void *user );

  /* The end of an emulated frame: pace, and take input. Called once per
     emulated frame, after video_frame(). The host waits here until the next
     frame should start (not while warp is true), handles its events and
     sets the joysticks and keys with fusefs_set_joystick() and
     fusefs_set_key().

     frame_rate is the emulated machine's frame rate in Hz (about 50.08 for
     a 48K Spectrum, 50.02 for a 128K, 59.94 for the Timex Sinclair 2068),
     and warp is true while Fuse loads a tape at full speed (its "fastload"),
     as fast as it can.

     Return false to quit. */
  bool (*end_frame)( void *user, double frame_rate, bool warp );
} fusefs_host_t;

/*
  Run Fuse in host. argc and argv are a command line for FSEMU (argv[0]
  is the program's name): --sound-freq <Hz> (the sound's frequency),
  --machine <id> (Fuse's machine ids, such as 48, 128, plus2, plus3; Fuse's
  default, the 48K Spectrum, without it), then the file to open, as Fuse's
  File > Open opens it (a tape is loaded with LOAD "", a snapshot started),
  if any. Fuse's own command line and configuration files are not used.
  Returns when end_frame() has returned false and Fuse has shut down: 0, or
  a non-zero value if Fuse could not be started.

  Fuse runs once per load of the module, since it keeps its state in
  globals: a second call returns a non-zero value without doing anything.
  To run Fuse again, the host unloads the module and loads it again (FS-UAE
  loads it for each run). Nothing of Fuse's is left running, and nothing of
  it registered outside the module, when this function returns.
*/
int fusefs_run( const fusefs_host_t *host, int argc, char **argv );

/*
  Set the state of the joystick in a joystick port, FUSEFS_JOYSTICK_* values
  or'ed together: port 1 is Fuse's joystick 1, a Kempston joystick, the one
  most games read, and port 0 Fuse's joystick 2, a Sinclair joystick (keys 6
  to 0). Port 1 is the main one, as on the Amiga and the Atari ST.
*/
void fusefs_set_joystick( int port, unsigned int state );

/*
  Press or release a key of the host's keyboard (FUSEFS_KEY_* above): Fuse
  presses the Spectrum's keys it maps the key to, between frames. Pressing a
  key that is down, or releasing one that is up, does nothing.
*/
void fusefs_set_key( int key, bool pressed );

/*
  Reset the emulated machine, as switching it off and on (a hard reset):
  the machine stays the one that runs, with its media and peripherals.
  Called by the host from its end_frame function. It came after the first
  modules were built: a host runs a module without it, without a reset.
*/
void fusefs_reset( void );

#ifdef __cplusplus
}
#endif

#endif
