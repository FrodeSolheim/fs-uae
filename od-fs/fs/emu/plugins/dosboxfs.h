// SPDX-FileCopyrightText:  2026 Frode Solheim
// SPDX-License-Identifier: GPL-2.0-or-later

// dosboxfs.h: FSEMU's interface to its host
//
// FSEMU (src/fsemu) runs DOSBox Staging's emulation of a PC with DOS inside
// a host, FS-UAE. DOSBox opens no window and no sound device of its own, reads
// no input devices and no configuration files, and leaves no files of its own.
// It reads its data from the host's data folder, and the folder with the file
// it is given to run is the PC's drive C: the programs run there read and write
// its files. It hands the host each emulated picture and its sound, and
// the host gives it the state of the emulated joysticks and keyboard.
//
// The host paces the emulation: DOSBox runs each frame (one vertical refresh of
// the emulated video card) as fast as it can and then calls end_frame(), which
// returns when the next frame should start. DOSBox does not sleep or wait for
// sound on its own, and every emulated frame is handed over in full, also when
// nothing has changed in it. The sound follows the emulation: audio_write()
// takes all the sound DOSBox makes, and the host keeps its buffer at the level
// it wants (by playing a little faster or slower).
//
// Everything here happens on the thread that runs the emulation, the one that
// called dosboxfs_run(). The host's functions are called from that thread, and
// dosboxfs_set_joystick(), dosboxfs_set_key(), dosboxfs_reset() and
// dosboxfs_picture_format() are called by the host from its functions below.
// (The emulation of a 3dfx Voodoo has threads of its own that draw triangles.
// They call nothing of the host's, and have ended when dosboxfs_run()
// returns.)
//
// Built with the repository's Makefile, DOSBox is a loadable module (dosbox.so)
// that exports only the functions declared here. The interface has the same
// shape as the ones of VICE's, Hatari's, Fuse's and Caprice32's FSEMU front ends
// (vicefs.h, hatarifs.h, fusefs.h, cap32fs.h).

#ifndef DOSBOXFS_H
#define DOSBOXFS_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// The version of this interface, for dosboxfs_host_t's version
#define DOSBOXFS_VERSION 1

// The emulated joystick's state, for dosboxfs_set_joystick() (the fire button
// is the joystick's first)
#define DOSBOXFS_JOYSTICK_UP    0x01
#define DOSBOXFS_JOYSTICK_DOWN  0x02
#define DOSBOXFS_JOYSTICK_LEFT  0x04
#define DOSBOXFS_JOYSTICK_RIGHT 0x08
#define DOSBOXFS_JOYSTICK_FIRE  0x10

// The keys of the PC's keyboard, for dosboxfs_set_key(): a key is its make code
// in the PC's scancode set 1 (Escape 0x01, Return 0x1c), plus
// DOSBOXFS_KEY_EXTENDED for the keys whose code has the prefix 0xe0 (right Ctrl
// 0x9d, cursor up 0xc8). Print Screen is 0xb7 and Pause 0xc5.
#define DOSBOXFS_KEY_EXTENDED 0x80
#define DOSBOXFS_KEY_COUNT    0x100

// What dosboxfs_run() returns
#define DOSBOXFS_OK      0
#define DOSBOXFS_FAILED  1
// The PC was reset (dosboxfs_reset(), or a program that restarted it): the host
// should load the module again and run the same file
#define DOSBOXFS_RESTART 2

// What the host does for DOSBox. All functions are required. They are called on
// the emulation thread.
typedef struct dosboxfs_host_s {
	// DOSBOXFS_VERSION, the version of this interface the host was built
	// with
	int version;

	// Passed as the first argument to each function
	void* user;

	// The folder with DOSBox's data, or NULL for none: the code pages,
	// keyboard layouts and character mappings, and the DOS tools of drive Y,
	// in the same folders as in Staging's resources folder. Without it, DOS
	// starts with the built-in font and the US keyboard layout only.
	const char* data_dir;

	// The picture of an emulated frame. Called at the end of each emulated
	// frame. The pixels are XRGB8888: each a 32-bit value 0x00RRGGBB, in host
	// byte order. They are only valid during the call. The size changes with
	// the video mode, and so do the pixels' shape and the number of rows per
	// line: see dosboxfs_picture_format().
	void (*video_frame)(void* user, const uint32_t* pixels, int width,
	                    int height, int pitch);

	// Open the sound output: signed 16-bit samples, interleaved when there is
	// more than one channel (two). buffer_frames is a hint for how much the
	// host may buffer (0: no preference). Return false on failure (DOSBox
	// then runs without sound).
	bool (*audio_open)(void* user, int frequency, int channels,
	                   int buffer_frames);

	// Queue frames frames of sound. Must take all of it and return without
	// waiting. Not called while warp is true.
	void (*audio_write)(void* user, const int16_t* samples, int frames);

	// Close the sound output
	void (*audio_close)(void* user);

	// The end of an emulated frame: pace, and take input. Called once per
	// emulated frame, after video_frame(). The host waits here until the next
	// frame should start, handles its events and sets the joysticks and keys
	// with dosboxfs_set_joystick() and dosboxfs_set_key().
	//
	// frame_rate is the emulated video card's refresh rate in Hz (about 70.09
	// for a VGA's 320 x 200 and text modes, 59.94 for 640 x 480). It changes
	// with the video mode. warp is always false.
	//
	// Return false to quit.
	bool (*end_frame)(void* user, double frame_rate, bool warp);
} dosboxfs_host_t;

// The functions the module exports (everything else in it is hidden)
#ifdef __GNUC__
#pragma GCC visibility push(default)
#endif

// Run DOSBox in host. argc and argv are a command line for FSEMU (argv[0]
// is the program's name): --sound-freq <Hz> (the sound's frequency, 48000 by
// default) and --set <setting>=<value> (one of Staging's settings, as its own
// --set), then the batch file (.bat) or program (.exe or .com) to run, if any.
// The folder the file is in becomes drive C, the current drive, and the file is
// called from Z:\AUTOEXEC.BAT. Without a file, DOS starts at its prompt, with
// no drive C.
//
// Returns when end_frame() has returned false, when the file has ended
// (or EXIT is run in DOS) or when the PC is reset, after DOSBox has shut down:
// DOSBOXFS_OK, DOSBOXFS_RESTART, or DOSBOXFS_FAILED if DOSBox could not be
// started or had to give up.
//
// DOSBox runs once per load of the module, since it keeps its state in globals:
// a second call returns DOSBOXFS_FAILED without doing anything. To run DOSBox
// again, the host unloads the module and loads it again (FS-UAE loads it for
// each run). Nothing of DOSBox's is left running, and nothing of it registered
// outside the module, when this function returns.
int dosboxfs_run(const dosboxfs_host_t* host, int argc, char** argv);

// Set the state of the joystick in a joystick port, DOSBOXFS_JOYSTICK_* values
// or'ed together: port 1 is the PC's joystick A, the one most games read, and
// port 0 its joystick B, which is plugged in when it is first used. Port 1 is
// the main one, as on the Amiga.
void dosboxfs_set_joystick(int port, unsigned int state);

// Press or release a key of the PC's keyboard (DOSBOXFS_KEY_* above). Pressing a
// key that is down, or releasing one that is up, does nothing. Numbers that are
// no key are ignored.
void dosboxfs_set_key(int key, bool pressed);

// Reset the PC: dosboxfs_run() returns DOSBOXFS_RESTART as soon as the current
// frame has ended, and the host then runs DOSBox again.
void dosboxfs_reset(void);

// The format of the picture last handed to video_frame(): the pixels' aspect
// ratio (a pixel's width over its height), and the number of rows each of the
// video mode's lines takes (2 when the lines are drawn twice, as a VGA does in
// 320 x 200).
void dosboxfs_picture_format(double* pixel_aspect_ratio, int* rows_per_line);

#ifdef __GNUC__
#pragma GCC visibility pop
#endif

#ifdef __cplusplus
}
#endif

#endif // DOSBOXFS_H
