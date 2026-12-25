// license:GPL-2.0+
// copyright-holders:Frode Solheim
/***************************************************************************

    mamefs.h

    FSEMU's interface to its host.

****************************************************************************

    FSEMU (src/osd/fsemu) runs MAME's emulation of arcade machines
    inside a host, FS-UAE. MAME opens no window and no sound device of its
    own, reads no input devices and no configuration files, uses no network,
    and writes no files: what a game keeps (high scores and settings in
    battery-backed memory, changes to a hard disk) is gone when it ends. It
    hands the host each emulated picture and its sound, and the host gives
    it the state of the players' controls. MAME's own frontend, with its
    menus and its Lua plugins, is not part of it.

    The host paces the emulation: MAME runs each frame as fast as it can and
    FSEMU then calls end_frame(), which returns when the next frame
    should start. MAME does not sleep or wait for sound on its own. The
    sound follows the emulation: audio_write() takes all the sound MAME
    makes, and the host keeps its buffer at the level it wants (by playing a
    little faster or slower).

    Everything here happens on the thread that runs the emulation, the one
    that called mamefs_run(). The host's functions are called from that
    thread, and mamefs_set_joystick(), mamefs_reset() and
    mamefs_picture_format() are called by the host from its functions below.
    (MAME has threads of its own that help with the drawing of some games.
    They call nothing of the host's, and have ended when mamefs_run()
    returns.)

    Built with the repository's Makefile, MAME is a loadable module
    (mame.so) that exports only the functions declared here. The interface
    has the same shape as the ones of FSEMU in VICE, Hatari, Fuse,
    Caprice32, DOSBox and Mednafen (vicefs.h, hatarifs.h, fusefs.h,
    cap32fs.h, dosboxfs.h, mednafenfs.h), but with an arcade machine's
    controls in place of a joystick with one button, without a keyboard, and
    with mamefs_error().

***************************************************************************/
#ifndef MAME_OSD_FSEMU_MAMEFS_H
#define MAME_OSD_FSEMU_MAMEFS_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* The version of this interface, for mamefs_host_t's version */
#define MAMEFS_VERSION 1

/* A player's controls, for mamefs_set_joystick(): the joystick, the buttons by
   their numbers in MAME, the coin slot and the start button. The second stick is
   for the games with two (Robotron). TEST is the machine's test switch, inside
   the cabinet, and SERVICE the service button there, which gives a credit: both
   are the machine's, whichever the player. Wheels, trackballs, pedals and guns
   are moved with the joystick and the buttons. */
#define MAMEFS_JOYSTICK_UP       0x00001
#define MAMEFS_JOYSTICK_DOWN     0x00002
#define MAMEFS_JOYSTICK_LEFT     0x00004
#define MAMEFS_JOYSTICK_RIGHT    0x00008
#define MAMEFS_JOYSTICK_FIRE     0x00010 /* button 1 */
#define MAMEFS_JOYSTICK_BUTTON2  0x00020
#define MAMEFS_JOYSTICK_BUTTON3  0x00040
#define MAMEFS_JOYSTICK_BUTTON4  0x00080
#define MAMEFS_JOYSTICK_BUTTON5  0x00100
#define MAMEFS_JOYSTICK_BUTTON6  0x00200
#define MAMEFS_JOYSTICK_BUTTON7  0x00400
#define MAMEFS_JOYSTICK_BUTTON8  0x00800
#define MAMEFS_JOYSTICK_COIN     0x01000
#define MAMEFS_JOYSTICK_START    0x02000
#define MAMEFS_JOYSTICK_UP2      0x04000
#define MAMEFS_JOYSTICK_DOWN2    0x08000
#define MAMEFS_JOYSTICK_LEFT2    0x10000
#define MAMEFS_JOYSTICK_RIGHT2   0x20000
#define MAMEFS_JOYSTICK_SERVICE  0x40000
#define MAMEFS_JOYSTICK_TEST     0x80000

/*
 What the host does for MAME. All functions are required. They are called on the
 emulation thread.
*/
typedef struct mamefs_host_s
{
	/* MAMEFS_VERSION, the version of this interface the host was built with */
	int version;

	/* Passed as the first argument to each function */
	void *user;

	/* The folder with the plugin's data, or NULL. Not used by the module: it has
	   the list of the romsets, for the host (Romsets.txt, make-plugin.sh). */
	const char *data_dir;

	/* The picture of an emulated frame. Called at the end of an emulated frame,
	   but not when nothing in the picture has changed since the last. The pixels
	   are 32-bit values in host byte order, 0x??RRGGBB, with anything in the top
	   byte. They are only valid during the call. pitch is in bytes. The size can
	   change while a game runs, and so can the pixels' shape: see
	   mamefs_picture_format(). The picture of a game with an upright screen is
	   upright. */
	void (*video_frame)(void *user, const uint32_t *pixels, int width, int height, int pitch);

	/* Open the sound output: signed 16-bit samples, interleaved when there is more
	   than one channel (two). buffer_frames is a hint for how much the host may
	   buffer (0: no preference). Return false on failure (MAME then runs without
	   sound). */
	bool (*audio_open)(void *user, int frequency, int channels, int buffer_frames);

	/* Queue frames frames of sound. Must take all of it and return without
	   waiting. */
	void (*audio_write)(void *user, const int16_t *samples, int frames);

	/* Close the sound output */
	void (*audio_close)(void *user);

	/* The end of an emulated frame: pace, and take input. Called once per emulated
	   frame, after video_frame() and audio_write(). The host waits here until the
	   next frame should start, handles its events and sets the controls with
	   mamefs_set_joystick().

	   frame_rate is the frame rate of the machine's (first) screen in Hz (often not
	   quite 60, and for some games far from it), and warp is always false. Return
	   false to quit. */
	bool (*end_frame)(void *user, double frame_rate, bool warp);
} mamefs_host_t;

/* The functions the module exports (everything else in it is hidden) */
#ifdef __GNUC__
#pragma GCC visibility push(default)
#endif

/*
 Run MAME in host. argc and argv are a command line for FSEMU (argv[0] is the
 program's name), with the options

  --sound-freq <Hz>           the sound's frequency, 48000 by default
  --roms-dir <folder>         where other ROMs a game needs can be (its parent's
                              romset, or the ones of the system it runs on, such
                              as neogeo.zip): looked for in the game's folder
                              first, then in this folder and in its subfolders, in
                              the order of their names
  --set <option>=<value>      one of MAME's options, as in its configuration file

 then the file to run: a romset, as a .zip or .7z file with MAME's name for it
 (bublbobl.zip).

 Returns when end_frame() has returned false and MAME has shut down: 0, or a
 non-zero value if the game could not be started or failed (see mamefs_error()).

 MAME runs once per load of the module: a second call returns a non-zero value
 without doing anything. To run MAME again, the host unloads the module and loads
 it again (FS-UAE loads it for each run). Nothing of MAME's is left running, and
 nothing of it registered outside the module, when this function returns.
*/
int mamefs_run(const mamefs_host_t *host, int argc, char **argv);

/*
 Set the state of a player's controls, MAMEFS_JOYSTICK_* values or'ed together:
 port 1 is the first player's, and port 0 the second's. Port 1 is the main one, as
 on the Amiga.
*/
void mamefs_set_joystick(int port, unsigned int state);

/*
 Reset the machine, as its watchdog or its reset switch does: battery-backed memory
 is kept. Called by the host from its end_frame function.
*/
void mamefs_reset(void);

/*
 The format of the picture last handed to video_frame(): the pixels' aspect ratio
 (a pixel's width over its height), by the shape of the machine's screen, and the
 number of rows each of the machine's lines takes (always 1).
*/
void mamefs_picture_format(double *pixel_aspect_ratio, int *rows_per_line);

/*
 Why mamefs_run() returned a non-zero value, for the user: a few lines of text
 (UTF-8), such as the ROMs that are missing. Empty when there is nothing to say.
 Valid until the module is unloaded.
*/
const char *mamefs_error(void);

#ifdef __GNUC__
#pragma GCC visibility pop
#endif

#ifdef __cplusplus
}
#endif

#endif /* MAME_OSD_FSEMU_MAMEFS_H */
