/******************************************************************************/
/* Mednafen - Multi-system Emulator                                           */
/******************************************************************************/
/* mednafenfs.h - FSEMU's interface to its host
**  Copyright (C) 2026 Frode Solheim
**
** This program is free software; you can redistribute it and/or
** modify it under the terms of the GNU General Public License
** as published by the Free Software Foundation; either version 2
** of the License, or (at your option) any later version.
**
** This program is distributed in the hope that it will be useful,
** but WITHOUT ANY WARRANTY; without even the implied warranty of
** MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
** GNU General Public License for more details.
**
** You should have received a copy of the GNU General Public License
** along with this program; if not, write to the Free Software Foundation, Inc.,
** 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301, USA.
*/

/*
 FSEMU (src/fsemu) runs Mednafen's emulation of game consoles inside a host,
 FS-UAE. Mednafen opens no window and no sound device of its own, reads no input
 devices and no configuration files, and writes no files: what a game saves
 (battery-backed memory, memory cards) is gone when it ends. It hands the host
 each emulated picture and its sound, and the host gives it the state of the
 emulated gamepads.

 The host paces the emulation: Mednafen runs each frame as fast as it can and the
 FSEMU then calls end_frame(), which returns when the next frame should start.
 Mednafen does not sleep or wait for sound on its own, and every emulated frame
 is handed over in full, also when nothing has changed in it. The sound follows
 the emulation: audio_write() takes all the sound Mednafen makes, and the host
 keeps its buffer at the level it wants (by playing a little faster or slower).

 Everything here happens on the thread that runs the emulation, the one that
 called mednafenfs_run(). The host's functions are called from that thread, and
 mednafenfs_set_joystick(), mednafenfs_reset() and mednafenfs_picture_format()
 are called by the host from its functions below. (Mednafen has threads of its
 own that read the CD image and draw the Sega Saturn's picture. They call nothing
 of the host's, and have ended when mednafenfs_run() returns.)

 Built with the repository's Makefile, Mednafen is a loadable module
 (mednafen.so) that exports only the functions declared here. The interface has
 the same shape as the ones of the FSEMU front ends of VICE, Hatari, Fuse, Caprice32 and
 DOSBox (vicefs.h, hatarifs.h, fusefs.h, cap32fs.h, dosboxfs.h), but with
 gamepads in place of joysticks with one button, and without a keyboard.
*/

#ifndef __MDFN_FSEMU_MEDNAFENFS_H
#define __MDFN_FSEMU_MEDNAFENFS_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* The version of this interface, for mednafenfs_host_t's version */
#define MEDNAFENFS_VERSION 1

/* The emulated gamepad's state, for mednafenfs_set_joystick(): the directional
   pad and the buttons by their places on a modern gamepad. Each console's buttons
   are on the ones in the same places (mednafenfs.cpp, ButtonMap). FIRE is the
   lower of the four buttons on the right. The second stick is for the consoles
   with two directional pads (Virtual Boy, WonderSwan). */
#define MEDNAFENFS_JOYSTICK_UP            0x00001
#define MEDNAFENFS_JOYSTICK_DOWN          0x00002
#define MEDNAFENFS_JOYSTICK_LEFT          0x00004
#define MEDNAFENFS_JOYSTICK_RIGHT         0x00008
#define MEDNAFENFS_JOYSTICK_FIRE          0x00010
#define MEDNAFENFS_JOYSTICK_EAST          0x00020
#define MEDNAFENFS_JOYSTICK_WEST          0x00040
#define MEDNAFENFS_JOYSTICK_NORTH         0x00080
#define MEDNAFENFS_JOYSTICK_LEFTSHOULDER  0x00100
#define MEDNAFENFS_JOYSTICK_RIGHTSHOULDER 0x00200
#define MEDNAFENFS_JOYSTICK_LEFTTRIGGER   0x00400
#define MEDNAFENFS_JOYSTICK_RIGHTTRIGGER  0x00800
#define MEDNAFENFS_JOYSTICK_SELECT        0x01000
#define MEDNAFENFS_JOYSTICK_START         0x02000
#define MEDNAFENFS_JOYSTICK_UP2           0x04000
#define MEDNAFENFS_JOYSTICK_DOWN2         0x08000
#define MEDNAFENFS_JOYSTICK_LEFT2         0x10000
#define MEDNAFENFS_JOYSTICK_RIGHT2        0x20000

/*
 What the host does for Mednafen. All functions are required. They are called on
 the emulation thread.
*/
typedef struct mednafenfs_host_s
{
 /* MEDNAFENFS_VERSION, the version of this interface the host was built with */
 int version;

 /* Passed as the first argument to each function */
 void *user;

 /* The folder with the plugin's data, or NULL. Not used: Mednafen needs none.
    (The consoles' BIOS files are the user's, see --firmware-dir below.) */
 const char *data_dir;

 /* The picture of an emulated frame. Called at the end of each emulated frame.
    The pixels are 32-bit values in host byte order, 0x??RRGGBB, with anything in
    the top byte. They are only valid during the call. pitch is in bytes. The size
    changes with the console's video mode, and so does the pixels' shape: see
    mednafenfs_picture_format(). */
 void (*video_frame)(void *user, const uint32_t *pixels, int width, int height, int pitch);

 /* Open the sound output: signed 16-bit samples, interleaved when there is more
    than one channel (two). buffer_frames is a hint for how much the host may
    buffer (0: no preference). Return false on failure (Mednafen then runs
    without sound). */
 bool (*audio_open)(void *user, int frequency, int channels, int buffer_frames);

 /* Queue frames frames of sound. Must take all of it and return without
    waiting. */
 void (*audio_write)(void *user, const int16_t *samples, int frames);

 /* Close the sound output */
 void (*audio_close)(void *user);

 /* The end of an emulated frame: pace, and take input. Called once per emulated
    frame, after video_frame() and audio_write(). The host waits here until the
    next frame should start, handles its events and sets the gamepads with
    mednafenfs_set_joystick().

    frame_rate is the emulated console's frame rate in Hz (about 59.94 for most
    NTSC consoles, 49.7 to 50 for PAL, 75.47 for the WonderSwan), and warp is
    always false. Return false to quit. */
 bool (*end_frame)(void *user, double frame_rate, bool warp);
} mednafenfs_host_t;

/* The functions the module exports (everything else in it is hidden) */
#ifdef __GNUC__
#pragma GCC visibility push(default)
#endif

/*
 Run Mednafen in host. argc and argv are a command line for FSEMU (argv[0] is
 the program's name), with the options

  --sound-freq <Hz>           the sound's frequency, 48000 by default
  --firmware-dir <folder>     where the consoles' BIOS files are: looked for in
                              it, in its subfolders (PlayStation, say, in the
                              order of their names) and in the game's folder, by
                              Mednafen's names for them, in any case
  --set <setting>=<value>     one of Mednafen's settings, as in its configuration
                              file

 then the file to run: a game, a .zip file with one in it, or a CD image (.cue,
 .ccd, .toc, .iso or .m3u; a raw .bin of one data track too). Mednafen recognises
 the console by the file.

 Returns when end_frame() has returned false and Mednafen has shut down: 0, or a
 non-zero value if the file could not be started (the reason is on stderr).

 Mednafen runs once per load of the module, since it keeps its state in globals:
 a second call returns a non-zero value without doing anything. To run Mednafen
 again, the host unloads the module and loads it again (FS-UAE loads it for each
 run). Nothing of Mednafen's is left running, and nothing of it registered outside
 the module, when this function returns.
*/
int mednafenfs_run(const mednafenfs_host_t *host, int argc, char **argv);

/*
 Set the state of the gamepad in a port, MEDNAFENFS_JOYSTICK_* values or'ed
 together: port 1 is the console's first controller, the one for the first player
 and on a handheld its own buttons, and port 0 its second. Port 1 is the main one,
 as on the Amiga.
*/
void mednafenfs_set_joystick(int port, unsigned int state);

/*
 Reset the console, as switching it off and on. Called by the host from its
 end_frame function.
*/
void mednafenfs_reset(void);

/*
 The format of the picture last handed to video_frame(): the pixels' aspect ratio
 (a pixel's width over its height), and the number of rows each of the console's
 lines takes (always 1).
*/
void mednafenfs_picture_format(double *pixel_aspect_ratio, int *rows_per_line);

#ifdef __GNUC__
#pragma GCC visibility pop
#endif

#ifdef __cplusplus
}
#endif

#endif
