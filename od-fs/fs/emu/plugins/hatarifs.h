/*
  Hatari - hatarifs.h

  This file is distributed under the GNU General Public License, version 2
  or at your option any later version. Read the file gpl.txt for details.

  FSEMU's interface to its host.

  FSEMU (src/gui-fsemu, built with ENABLE_FSEMU) runs Hatari inside a host,
  FS-UAE. Hatari opens no window and no sound device of its own, and reads no
  input devices. It hands the host each emulated picture and its sound, and
  the host gives it the state of the emulated joysticks and keyboard.

  The host paces the emulation: Hatari runs each frame (VBL) as fast as it
  can and then calls end_frame(), which returns when the next frame should
  start. Hatari does not sleep or wait for sound on its own. The sound
  follows the emulation: audio_write() takes all the sound Hatari makes, and
  the host keeps its buffer at the level it wants (by playing a little faster
  or slower).

  Everything here happens on the thread that runs the emulation, the one that
  called hatarifs_run(). The host's functions are called from that thread,
  and hatarifs_set_joystick(), hatarifs_set_key() and hatarifs_reset() are
  called by the host
  from its end_frame function.

  Built with ENABLE_FSEMU, Hatari is a loadable module (hatari.so) that
  exports only the functions declared here. The interface has the same shape
  as the one of VICE's FSEMU front end (vicefs.h).
*/

#ifndef HATARI_HATARIFS_H
#define HATARI_HATARIFS_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* The version of this interface, for hatarifs_host_t's version */
#define HATARIFS_VERSION 1

/* The emulated joystick's state, for hatarifs_set_joystick() */
#define HATARIFS_JOYSTICK_UP     0x01
#define HATARIFS_JOYSTICK_DOWN   0x02
#define HATARIFS_JOYSTICK_LEFT   0x04
#define HATARIFS_JOYSTICK_RIGHT  0x08
#define HATARIFS_JOYSTICK_FIRE   0x10

/*
  What the host does for Hatari. All functions are required. They are called
  on the emulation thread.
*/
typedef struct hatarifs_host_s {
	/* HATARIFS_VERSION, the version of this interface the host was built
	   with */
	int version;

	/* Passed as the first argument to each function */
	void *user;

	/* The directory with Hatari's data, or NULL for none. Its tos.img is
	   the TOS ROM unless the command line names another (--tos). Only read
	   by hatarifs_run(). */
	const char *data_dir;

	/* The picture of an emulated frame. Called at the end of an emulated
	   frame when the picture has changed since the last call. The pixels
	   are XRGB8888: each a 32-bit value 0x00RRGGBB, in host byte order.
	   They are only valid during the call. Low and medium resolution are
	   drawn with each line twice (and low resolution's pixels twice as
	   wide), monochrome high resolution as it is. */
	void (*video_frame)(void *user, const uint32_t *pixels,
	                    int width, int height, int pitch);

	/* Open the sound output: signed 16-bit samples, interleaved when there
	   is more than one channel. buffer_frames is a hint for how much the
	   host may buffer (0: no preference). Return false on failure (Hatari
	   then runs without sound). */
	bool (*audio_open)(void *user, int frequency, int channels,
	                   int buffer_frames);

	/* Queue frames frames of sound. Must take all of it and return without
	   waiting. Not called in fast forward mode. */
	void (*audio_write)(void *user, const int16_t *samples, int frames);

	/* Close the sound output */
	void (*audio_close)(void *user);

	/* The end of an emulated frame: pace, and take input. Called once per
	   emulated frame (VBL), after video_frame(). The host waits here until
	   the next frame should start (not in fast forward mode), handles its
	   events and sets the joysticks and keys with hatarifs_set_joystick()
	   and hatarifs_set_key().

	   frame_rate is the emulated machine's frame rate in Hz (about 50.05
	   for a PAL ST, 60.04 for NTSC, 71.4 for monochrome), and warp is true
	   while Hatari runs in fast forward mode, as fast as it can.

	   Return false to quit. */
	bool (*end_frame)(void *user, double frame_rate, bool warp);
} hatarifs_host_t;

/*
  Run Hatari in host. argc and argv are a command line for Hatari (argv[0]
  is the program's name). Hatari's own configuration files are not used.
  Returns when end_frame() has returned false and Hatari has shut down: 0, or
  a non-zero value if Hatari could not be started or stopped with an error.

  Hatari runs once per load of the module, since it keeps its state in
  globals: a second call returns a non-zero value without doing anything.
  To run Hatari again, the host unloads the module and loads it again
  (FS-UAE loads it for each run). Nothing of Hatari's is left running, and
  nothing of it registered outside the module, when this function returns.
*/
int hatarifs_run(const hatarifs_host_t *host, int argc, char **argv);

/*
  Set the state of the joystick in a joystick port: port 0 (shared with the
  mouse) or port 1 (the one most games read), and HATARIFS_JOYSTICK_* values
  or'ed together.
*/
void hatarifs_set_joystick(int port, unsigned int state);

/*
  Press or release a key of the ST's keyboard: scancode is the key's scancode
  as the ST's keyboard processor (IKBD) reports it, from 0x01 (Esc) to 0x72
  (the keypad's Enter). The keys are handed to the emulated keyboard
  processor in the order they were set, soon after (where Hatari's SDL UI
  hands over the host's keys). Pressing a key that is down, or releasing one
  that is up, does nothing.
*/
void hatarifs_set_key(int scancode, bool pressed);

/*
  Reset the emulated machine, as switching it off and on (a cold reset):
  the machine and its floppy images stay. Done soon after (where Hatari's
  SDL UI acts on its reset shortcut). It came after the first modules were
  built: a host runs a module without it, without a reset.
*/
void hatarifs_reset(void);

#ifdef __cplusplus
}
#endif

#endif
