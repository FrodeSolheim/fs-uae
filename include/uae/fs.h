#ifndef UAE_FS_H
#define UAE_FS_H

#ifdef HAVE_CONFIG_H
#include "config.h"
#endif

#include "uae/types.h"
#include "uae/uae.h"

// --------- cfgfile ---

// The configuration report: the options the session runs with (currprefs), for the UI, or those of
// other preferences in the same form.
struct uae_prefs;
uae_u8 *cfgfile_save_report(struct uae_prefs *p, size_t *len);

// --------- main ---

// Restarts the session with the configuration file as a launch of the UI's (launch > 0), with the
// configuration's base directory (absolute; NULL or "" for none). The number and the base are kept
// with the restart configuration, so a restart that replaces this one before it runs replaces them
// too. The base becomes the session's before the configuration is parsed (parsing opens files),
// the number the current launch after it.
void uae_fs_restart_with_launch(const char *cfgfile, int launch, const char *base);
// The launch whose configuration the session runs with (0 before the first).
int uae_fs_current_launch(void);
// Stops the session (FS-UAE's stop command): it ends as uae_quit ends it, through the core's normal
// shutdown (leave_program), and then, instead of quitting, the core calls
// uae_fs_wait_between_sessions. A restart the core asks for before the session has ended is not
// made.
void uae_fs_stop_session(void);
// Implemented by FS-UAE (od-fs/fs/uae/messages.cpp): the stopped session of the launch has
// been shut down. Waits for the next start (uae_fs_restart_with_launch) or a quit, and returns.
void uae_fs_wait_between_sessions(int launch);

// --------- paths ---

// The session's base directory (absolute; NULL or "" for none), set when a configuration is about
// to be parsed. fullpath resolves relative paths against it: the files the configuration names,
// its search paths (fs.floppy_path and the others), and paths sent during the session; with none,
// they are relative to the working directory, which FS-UAE never changes.
void uae_fs_set_session_base(const char *base);

// --------- disk ---

// The disk code tells the floppy requests (od-fs/fs/uae/floppy.h) where an insertion into a
// drive begins and ends, so that a request's outcome is made when the drive has its image, or is
// empty. An insertion of the path ("" for an eject) begins: it supersedes the request waiting in
// the drive for another path, and the request queued for this path waits now.
void uae_fs_floppy_insertion_begun(int drive, const char *path);
// The insertion of the path ended: the drive has the image (inserted), or is empty. With no request
// waiting for the path, a drive whose contents changed reports a change made in the session.
void uae_fs_floppy_insertion_ended(int drive, const char *path, bool inserted);
// A new session begins (DISK_init): what the drive has when its insertion ends is the session's
// start, not a change made in the session.
void uae_fs_floppy_session_begun(int drive);
// The path was put into the drive's changed_prefs by the cause ("disk swapper"), which the change
// made in the session names when the path's insertion ends ("session" otherwise).
void uae_fs_floppy_change_made_by(int drive, const char *path, const char *cause);
// Whether an insertion waits in the drive (the old disk to be ejected, or the delay before the new
// one is inserted); disk.cpp.
bool uae_fs_disk_insertion_waiting(int drive);

// --------- midiemu ---

// The built-in MT-32 (cm32l false) or CM-32L emulation could not be opened (midiemu.cpp's
// midi_emu_open, when the guest set the MIDI baud rate). rom_folder is the folder the ROMs were
// looked for in, NULL when none of the folders exists; has_control_rom and has_pcm_rom say whether
// mt32emu recognised a ROM of each kind there. Sends the mt32-roms session warning for the current
// launch, once per launch (fs/uae/midi.cpp).
void uae_fs_midi_emu_open_failed(bool cm32l, const char *rom_folder, bool has_control_rom,
                                 bool has_pcm_rom);

// --------- caps ---

// The CAPSImg plugin, which .ipf floppy images need, could not be used (caps_win32.cpp's
// caps_init, when such an image is inserted): it was not found, or (old_library) it is too old.
// Sends the capsimg-plugin session warning for the current launch, once per launch
// (fs/uae/plugins.cpp).
void uae_fs_caps_open_failed(bool old_library);

// --------- bridge ---


void uae_fs_begin_frame(float vblank_hz);
void uae_fs_end_frame();
// A savestate (or a rewind) has been restored (savestate.cpp's savestate_restore_finish): memory
// was replaced, between frames.
void uae_fs_on_state_restored(void);
// Called around WinUAE's framewait, for the timing trace and the performance graph.
void uae_fs_begin_framewait(void);
void uae_fs_end_framewait(void);
// For the performance graph's background stripe: called around posting a slice (custom.cpp's
// render_slice_fsuae), and when the frame's last line was emulated, before its last slice
// (emulation done, which the slot margin is also measured from).
void uae_fs_begin_slice(void);
void uae_fs_end_slice(void);
void uae_fs_on_frame_lines_done(void);

// The scanline pacer, which paces the emulation instead of WinUAE's framewait and line sync. At the
// start of each line of a frame but the first, the core waits until the line's planned time on
// fsemu's timeline, `line` of the frame's `lines` (custom.cpp's vpos and the lines in the frame); a
// line already past its time does not wait. Nothing is paced while warping.
void uae_fs_wait_for_line(int line, int lines);
// With "fastest possible" CPU speed, the CPU gets extra time instead of a wait, with the chipset
// stopped (is_syncline = UAE_FS_SYNCLINE_EXTRA_CPU, events.cpp), while the emulation is more than
// UAE_FS_EXTRA_CPU_MIN_NS (1 ms) ahead of the line's planned time. Returns whether it does; then
// uae_fs_has_line_extra_cpu_time says when the extra time is over.
#define UAE_FS_SYNCLINE_EXTRA_CPU -99
#define UAE_FS_EXTRA_CPU_MIN_NS 1000000
bool uae_fs_begin_line_extra_cpu(int line, int lines);
bool uae_fs_has_line_extra_cpu_time(void);
// Called when a block of extra CPU time ends (events.cpp), for the timing trace.
void uae_fs_end_line_extra_cpu(void);
// Called at the start of each line but the first, before its wait or extra CPU time, for the timing
// trace: whether the line begins with the CPU stopped (STOP), and whether the CPU speed is one where
// the lines can get extra CPU time ("fastest possible").
void uae_fs_on_line_start(bool cpu_stopped, bool fastest);

// FS-UAE's slices (custom.cpp): set while the core posts a slice of the frame being emulated
// (render_screen while its lines are drawn, and at their end). Not posting otherwise, when the
// picture is posted whole after the end of the frame whose lines it has (WinUAE's framewait at the
// display's vertical sync, a few lines into the next frame, and RTG). The glue tags the picture
// with its frame by it, and posts the rows drawn so far (video_fs.cpp).
struct uae_fs_slice {
	bool posting;
	// The rows of the picture drawn so far.
	int rows;
	// The frame's last slice, at the end of its lines: the whole picture when all of its rows are
	// drawn. When some are not (rows the display frame draws after the frame's last line, up to
	// the display's vertical sync), the glue posts the rows drawn and render_screen returns false,
	// so that WinUAE's framewait posts the whole picture.
	bool last;
};
extern struct uae_fs_slice uae_fs_slice;

// 

void romlist_init (void);
void romlist_patch_rom(uae_u8 *buf, size_t size);
void keyboard_settrans (void);

extern int g_amiga_savestate_docompress;
extern bool g_fs_uae_jit_compiler;

#include <stdio.h>
#include <stdint.h>

int64_t uae_ftello64(FILE *stream);
int uae_fseeko64(FILE *stream, int64_t offset, int whence);

char *uae_expand_path(const char *path);

struct tm *uae_get_amiga_time();

#include "../callbacks.h"

typedef struct _libamiga_callbacks {
    display_function display;
    event_function event;
    render_function render;
    init_function init;
    log_function log;
} libamiga_callbacks;

extern log_function g_amiga_gui_message_function;

extern libamiga_callbacks g_libamiga_callbacks;
extern char *g_libamiga_save_image_path;
extern int g_amiga_paused;

int amiga_handle_input_event (int nr, int state, int max,
        int autofire, bool canstopplayback, bool playbackevent);

void amiga_configure_port_from_input_event(int input_event);

extern int g_amiga_video_format;
extern int g_amiga_video_bpp;
extern int g_amiga_rtg_modes[];

extern int g_uae_min_first_line_pal;
extern int g_uae_min_first_line_ntsc;

void od_fs_update_leds(void);

extern int g_uae_vsync_counter;

int uae_get_memory_checksum(void *data, int size);

#endif  /* UAE_FS_H */
