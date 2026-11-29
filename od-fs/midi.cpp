/*
 * FS-UAE - The Un*x Amiga Emulator
 *
 * Serial-to-MidiPort interface
 *
 * Written by Christian Vogelgsang <chris@vogelgsang.org>
 */

#include "sysconfig.h"
#include "sysdeps.h"

#ifdef WITH_MIDI

#include "midi.h"
#include "midi_parser.h"
#include "options.h"
#include "portmidi.h"
#include "porttime.h"

#include <mutex>
#include <string>
#include <vector>


//#define MIDI_TRACING_ENABLED

#ifdef MIDI_TRACING_ENABLED
#define TRACE(x) do { write_log x; } while(0)
#else
#define TRACE(x)
#endif

#define IN_QUEUE_SIZE 1024
#define OUT_QUEUE_SIZE 1024

// local data
static PmDeviceID in_dev_id = pmNoDevice;
static PmDeviceID out_dev_id = pmNoDevice;
static PortMidiStream *out;
static PortMidiStream *in;

// Held while PortMidi is initialised or terminated, so that midi_list_output_devices (on another
// thread) does not do it at the same time. pm_in_use: midi_open has initialised PortMidi.
static std::mutex pm_mutex;
static bool pm_in_use;

// Held while writing to the output stream, which the emulation thread (the serial port's data) and
// the timer thread (the MIDI router) both do, and while it is closed.
static std::mutex out_mutex;

// The serial port's data, and with the MIDI router the input device's, as MIDI messages.
static midi_parser output_parser;
static midi_parser router_parser;
static bool router_in_sysex;

static void route_input_message(PmMessage msg);

// parameter length of midi commands
static const uae_u8 param_len[128] = {
	2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,
	2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,
	2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,
	2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,
	1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,
	1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,
	2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,
	1,1,2,1,0,0,0,0,0,0,0,0,0,0,0,0
};

#define MY_IN_QUEUE_SIZE 64
static int timer_active = 0;

typedef struct {
	uae_sem_t   sem;
	PmMessage  *buffer;
	int         wr_off;
	int         rd_off;
} msg_buffer_t;
msg_buffer_t *in_buf;

static msg_buffer_t *buffer_init(int size)
{
	msg_buffer_t *buf = (msg_buffer_t *)malloc(sizeof(msg_buffer_t));
	if(buf == NULL) {
		return NULL;
	}
	buf->buffer = (PmMessage *)malloc(sizeof(PmMessage) * size);
	if(buf->buffer == NULL) {
		free(buf);
		return NULL;
	}
	uae_sem_init(&buf->sem, 0, 1);
	buf->wr_off = 0;
	buf->rd_off = 0;
	return buf;
}

static void buffer_free(msg_buffer_t *buf)
{
	free(buf->buffer);
	free(buf);
}

static int buffer_add_msg(msg_buffer_t *buf, PmMessage msg)
{
	int overflow = 0;
	uae_sem_wait(&buf->sem);
	buf->buffer[buf->wr_off] = msg;
	int new_pos = (buf->wr_off + 1) % MY_IN_QUEUE_SIZE;
	if(new_pos == buf->rd_off) {
		overflow = 1;
		buf->rd_off = (buf->rd_off + 1) % MY_IN_QUEUE_SIZE;
	}
	buf->wr_off = new_pos;
	uae_sem_post(&buf->sem);
	return overflow;
}

static int buffer_has_msg(msg_buffer_t *buf)
{
	uae_sem_wait(&buf->sem);
	int res = buf->rd_off != buf->wr_off;
	uae_sem_post(&buf->sem);
	return res;
}

static int buffer_get_msg(msg_buffer_t *buf, PmMessage *msg)
{
	int res = 0;
	uae_sem_wait(&buf->sem);
	if(buf->rd_off != buf->wr_off) {
		*msg = buf->buffer[buf->rd_off];
		buf->rd_off = (buf->rd_off + 1) % MY_IN_QUEUE_SIZE;
		res = 1;
	}
	uae_sem_post(&buf->sem);
	return res;
}

// timer callback
static void timer_callback(PtTimestamp timestamp, void *userData)
{
	if(timer_active && (in != NULL)) {
		// read incoming midi command
		if(Pm_Poll(in) == TRUE) {
			PmEvent ev;
			int err;
			err = Pm_Read(in, &ev, 1);
			if(err == 1) {
				TRACE((_T("<- midi_in:  %08x\n"),ev.message));
				// add to in queue
				int overflow = buffer_add_msg(in_buf, ev.message);
				if(overflow) {
					write_log(_T("MIDI IN: buffer overflow!\n"));
				}
				// MIDI router: the input device's messages go to the output device too
				if (currprefs.host_midirouter) {
					route_input_message(ev.message);
				}
			} else {
				write_log(_T("MIDI IN: read error: %d!\n"), err);
			}
		}
	}
}

static std::string trim(const char *s)
{
	std::string t = s != NULL ? s : "";
	size_t begin = t.find_first_not_of(" \t");
	if (begin == std::string::npos)
		return "";
	return t.substr(begin, t.find_last_not_of(" \t") - begin + 1);
}

// The name FS-UAE shows and stores for each PortMidi device (by device index), with PortMidi
// initialised: PortMidi's own name, trimmed (ALSA pads port names with spaces). On Linux that is
// the ALSA sequencer port's name alone ("Standard" for Munt), as in FS-UAE 4.
static std::vector<std::string> get_device_names(void)
{
	int num = Pm_CountDevices();
	std::vector<std::string> names;
	for (int i = 0; i < num; i++) {
		const PmDeviceInfo *info = Pm_GetDeviceInfo(i);
		names.push_back(trim(info != NULL ? info->name : ""));
	}
	return names;
}

// The device a configured name means (as get_device_names gives it), else -1.
static int find_device(const char *requested, bool input, const std::vector<std::string> &names)
{
	std::string want = trim(requested);
	if (want.empty())
		return -1;
	for (int i = 0; i < (int) names.size(); i++) {
		const PmDeviceInfo *info = Pm_GetDeviceInfo(i);
		if (info == NULL || (input ? !info->input : !info->output))
			continue;
		if (names[i] == want)
			return i;
	}
	return -1;
}

static void log_devices(void)
{
	int num = Pm_CountDevices();
	write_log(_T("MIDI: found devices: %d\n"), num);
	for(int i=0;i<num;i++) {
		const PmDeviceInfo *info = Pm_GetDeviceInfo(i);
		write_log(_T("MIDI: %d: '%s', '%s'  %s %s %s %s\n"),
			i, info->interf, info->name,
			info->input ? "IN" : "  ",
			(i==in_dev_id) ? "*" : " ",
			info->output ? "OUT" : "  ",
			(i==out_dev_id) ? "*" : " ");
	}
}

/* The devices from midiout_device_name and midiin_device_name, as WinUAE: a device's name,
 * "default" (PortMidi's default device), or "none" or empty (no device). A name that is not found
 * opens no device. */
static int select_device(const TCHAR *name, bool input, const std::vector<std::string> &names)
{
	if (!name[0] || !_tcsicmp(name, _T("none")))
		return pmNoDevice;
	if (!_tcsicmp(name, _T("default")))
		return input ? Pm_GetDefaultInputDeviceID() : Pm_GetDefaultOutputDeviceID();
	int id = find_device(name, input, names);
	if (id < 0) {
		write_log(_T("MIDI %s: '%s' not found\n"), input ? "IN" : "OUT", name);
		return pmNoDevice;
	}
	return id;
}

static void select_devices(void)
{
	std::vector<std::string> names = get_device_names();
	out_dev_id = select_device(currprefs.midioutdev, false, names);
	in_dev_id = select_device(currprefs.midiindev, true, names);
	log_devices();
}

/* Older configurations: the devices in the serial port, serial_port=midi:<out>[,<in>], with
 * PortMidi's default devices for those not given or not found. */
static void parse_config(const char *cfg)
{
	// set defaults
	in_dev_id = Pm_GetDefaultInputDeviceID();
	out_dev_id = Pm_GetDefaultOutputDeviceID();

	// split cfg string into out and in separated by comma
	char *out_str = NULL;
	char *in_str = NULL;
	if(cfg != NULL) {
		char *cfg_str = strdup(cfg);
		in_str = strchr(cfg_str, ',');
		if(in_str != NULL) {
			*in_str = '\0';
			in_str++;
		}
		out_str = cfg_str;

		// search device
		std::vector<std::string> names = get_device_names();
		if (in_str != NULL) {
			int id = find_device(in_str, true, names);
			if (id >= 0)
				in_dev_id = id;
		}
		if (out_str != NULL) {
			int id = find_device(out_str, false, names);
			if (id >= 0)
				out_dev_id = id;
			else
				write_log(_T("MIDI OUT: '%s' not found, using the default device\n"), out_str);
		}

		free(out_str);
	}

	log_devices();
}

static PortMidiStream *open_out_stream(void)
{
	PortMidiStream *out;
	PmError err;

	if(out_dev_id == pmNoDevice) {
		write_log(_T("MIDI OUT: no device\n"));
	} else {
		err = Pm_OpenOutput(&out, out_dev_id, NULL, OUT_QUEUE_SIZE,
			NULL, NULL, 0);
		if(err != pmNoError) {
			write_log(_T("MIDI OUT: ERROR: can't open device #%d! code=%d\n"),
			 	out_dev_id, err);
		} else {
			write_log(_T("MIDI OUT: opened device #%d.\n"), out_dev_id);
			return out;
		}
	}
	return NULL;
}

static PortMidiStream *open_in_stream(void)
{
	PortMidiStream *in;
	PmError err;

	if(in_dev_id == pmNoDevice) {
		write_log(_T("MIDI IN: no device\n"));
	} else {
		err = Pm_OpenInput(&in, in_dev_id, NULL, IN_QUEUE_SIZE,
			NULL, NULL);
		if(err != pmNoError) {
			write_log(_T("MIDI IN: ERROR: can't open device #%d! code=%d\n"),
			 	in_dev_id, err);
		} else {
			write_log(_T("MIDI IN: opened device #%d.\n"), in_dev_id);
			return in;
		}
	}
	return NULL;
}

/* cfg: the older serial_port=midi:<out>[,<in>] (after "midi:"), or NULL for midiout_device_name and
 * midiin_device_name. */
static int midi_open_with_config(const char *cfg)
{
	if (cfg != NULL) {
		write_log(_T("midi_open(serial_port midi:%s)\n"), cfg);
	} else {
		write_log(_T("midi_open(out '%s', in '%s')\n"), currprefs.midioutdev, currprefs.midiindev);
	}

	// setup timer
	PtError err = Pt_Start(1, timer_callback, NULL);
	if(err != ptNoError) {
		write_log(_T("MIDI: ERROR: no timer!\n"));
		return 0;
	}

	// setup input buffer
	in_buf = buffer_init(MY_IN_QUEUE_SIZE);
	if(in_buf == NULL) {
		write_log(_T("MIDI: ERROR: no buffer!\n"));
		return 0;
	}

	// init port midi
	{
		std::lock_guard<std::mutex> lock(pm_mutex);
		Pm_Initialize();
		pm_in_use = true;
	}

	if (cfg != NULL) {
		parse_config(cfg);
	} else {
		select_devices();
	}

	midi_parser_reset(&output_parser);
	midi_parser_reset(&router_parser);
	router_in_sysex = false;

	// open streams
	out = open_out_stream();
	in = open_in_stream();

	timer_active = 1;

	// ok if any direction was opened
	if((out != NULL) || (in != NULL)) {
		write_log(_T("midi_open(): ok\n"));
		return 1;
	} else {
		write_log(_T("midi_open(): failed!\n"));
		return 0;
	}
}

int midi_open(void)
{
	const TCHAR *out_name = currprefs.midioutdev;
	bool out_chosen = out_name[0] && _tcsicmp(out_name, _T("none")) != 0;
	if (!out_chosen && _tcsnicmp(currprefs.sername, "midi:", 5) == 0) {
		return midi_open_with_config(currprefs.sername + 5);
	}
	return midi_open_with_config(NULL);
}

void midi_close(void)
{
	write_log(_T("midi_close()\n"));

	// stop timer
	timer_active = 0;
	Pt_Stop();

	// close output
	{
		std::lock_guard<std::mutex> lock(out_mutex);
		if(out != NULL) {
			Pm_Close(out);
			out = NULL;
		}
	}
	// close input
	if(in != NULL) {
		Pm_Close(in);
		in = NULL;
	}

	{
		std::lock_guard<std::mutex> lock(pm_mutex);
		Pm_Terminate();
		pm_in_use = false;
	}

	// free input buffer
	buffer_free(in_buf);
	in_buf = NULL;

	write_log(_T("midi_close(): done\n"));
}

void midi_list_output_devices(void (*callback)(const char *name, void *data), void *data)
{
	std::lock_guard<std::mutex> lock(pm_mutex);
	// While midi_open has PortMidi initialised, its device list is only read here.
	bool initialise = !pm_in_use;
	if (initialise) {
		Pm_Initialize();
	}
	std::vector<std::string> names = get_device_names();
	for (int i = 0; i < (int) names.size(); i++) {
		const PmDeviceInfo *info = Pm_GetDeviceInfo(i);
		if (info != NULL && info->output) {
			callback(names[i].c_str(), data);
		}
	}
	if (initialise) {
		Pm_Terminate();
	}
}

// ----- MIDI OUT -----

// A note's velocity (or a key's or channel's pressure) scaled down by the MIDI volume
// (sound_volume_midi: 0 is full volume, 100 is silent), as WinUAE's Unix port does.
static uint8_t scale_volume(uint8_t value)
{
	int volume = currprefs.sound_volume_midi;
	if (volume <= 0) {
		return value;
	}
	if (volume >= 100) {
		return 0;
	}
	return (uint8_t) ((int) value * (100 - volume) / 100);
}

// One complete MIDI message from a parser (od-generic/midi_parser.cpp): a channel or system
// message of one to three bytes, or a SysEx message from F0 to F7.
static void output_message(const uae_u8 *data, int length)
{
	static PmError last_result;
	std::lock_guard<std::mutex> lock(out_mutex);
	if (out == NULL || length <= 0) {
		return;
	}
	PmError err;
	if (data[0] == 0xf0) {
		// FIXME: Should we use timestamps here? Calculate when a midi events based on frame
		// start time + active line (fraction of frame time)?
		err = Pm_WriteSysEx(out, 0, (unsigned char *) data);
		TRACE((_T("-> midi_out: sysex, %d bytes\n"), length));
	} else {
		uint8_t msg[3] = {data[0], 0, 0};
		for (int i = 1; i < length && i < 3; i++) {
			msg[i] = data[i];
		}
		switch (msg[0] & 0xf0) {
		case 0x80:
		case 0x90:
		case 0xa0:
			msg[2] = scale_volume(msg[2]);
			break;
		case 0xd0:
			msg[1] = scale_volume(msg[1]);
			break;
		}
		err = Pm_WriteShort(out, 0, Pm_Message(msg[0], msg[1], msg[2]));
		TRACE((_T("-> midi_out: %02x %02x %02x\n"), msg[0], msg[1], msg[2]));
	}
	if (err != pmNoError) {
		// Throttle the errors by not logging repeated identical errors.
		if (err != last_result) {
			write_log(_T("MIDI OUT: Write error: %d!\n"), err);
		}
	}
	last_result = err;
}

void midi_send_byte(uint8_t ch)
{
	TRACE((_T("midi_send_byte(%02x)\n"), ch));
	midi_parser_byte(&output_parser, ch, output_message);
}

// The MIDI router (host_midirouter, as WinUAE's): an input message, as PortMidi reads it, to the
// output device, through a parser of its own. PortMidi reads SysEx as messages of four bytes each,
// from the one with F0 to the one with F7; real-time messages can come between them, and any other
// status ends the SysEx. Only on the timer thread.
static void route_input_message(PmMessage msg)
{
	uint8_t status = Pm_MessageStatus(msg);
	if (status >= 0xf8) {
		midi_parser_byte(&router_parser, status, output_message);
		return;
	}
	if (status == 0xf0 || (router_in_sysex && status < 0x80)) {
		router_in_sysex = true;
		for (int i = 0; i < 4; i++) {
			uint8_t b = (uint8_t) (msg >> (8 * i));
			midi_parser_byte(&router_parser, b, output_message);
			if (b == 0xf7) {
				router_in_sysex = false;
				break;
			}
		}
		return;
	}
	router_in_sysex = false;
	if (status < 0x80) {
		return;
	}
	midi_parser_byte(&router_parser, status, output_message);
	for (int i = 1; i <= param_len[status & 0x7f]; i++) {
		midi_parser_byte(&router_parser, (uint8_t) (msg >> (8 * i)), output_message);
	}
}

// ----- MIDI IN -----

static PmMessage in_msg;
static int in_msg_bytes;
static int in_msg_bits;

static int in_sysex_mode;

int midi_has_byte(void)
{
	// still have to send parameter bytes
	if(in_msg_bytes > 0) {
		return 1;
	}

	// are there more commands in the queue?
	return buffer_has_msg(in_buf);
}

static int in_handle_sysex(PmMessage msg, int check_status)
{
	if(check_status) {
		// is a status?
		uint8_t status = Pm_MessageStatus(msg);
		if(status >= 0x80) {
			// system realtime message is allowed
			if(status >= 0xf8) {
				TRACE((_T("midi in sysex: rt msg!\n")));
				in_msg_bytes = 0;
				return 0;
			}
			// invalid other message -> end sysex
			else {
				TRACE((_T("midi in sysex: abort!\n")));
				in_msg_bytes = param_len[status & 0x7f];
				return 1;
			}
		}
	}

	// check for a possible EOX
	if((msg & 0x80808080) != 0) {
		for(int i=0;i<4;i++) {
			if((msg & 0xff) == 0xf7) {
				in_msg_bytes = i;
				return 1;
			}
			msg >>= 8;
		}
	}

	// keep full u32 of data
	in_msg_bytes = 3;
	return 0;
}

int midi_recv_byte(uint8_t *ch)
{
	int res = 0;
	// sitll have to send parameter bytes
	if(in_msg_bytes > 0) {
		*ch = (uint8_t)(in_msg >> in_msg_bits);
		in_msg_bits += 8;
		in_msg_bytes--;
		res = 1;
	}
	else {
		// fetch a new command from buffer
		PmMessage msg;
		if(buffer_get_msg(in_buf, &msg)) {
			in_msg = msg;
			uint8_t status = Pm_MessageStatus(msg);
			// sysex data or possible end EOX?
			if(in_sysex_mode) {
				if(in_handle_sysex(msg, 1)) {
					TRACE((_T("midi in sysex: end\n")));
					in_sysex_mode = 0;
				}
			}
			// SYSEX start
			else if(status == 0xf0) {
				if(!in_handle_sysex(msg, 0)) {
					TRACE((_T("midi in sysex: begin\n")));
					in_sysex_mode = 1;
				} else {
					// sysex fits into u32
					TRACE((_T("midi in sysex: tiny\n")));
				}
			}
			// regular cmd
			else {
				in_msg_bytes = param_len[status & 0x7f];
			}
			in_msg_bits = 8;
			*ch = status;
			res = 1;
			TRACE((_T("in %02x bytes %d\n"), status, in_msg_bytes));
		}
	}
	if(res) {
		TRACE((_T("midi_recv: %02x\n"), *ch));
	}
	return res;
}

// The following functions are added for compatibility with WinUAE / PCem code.
// The Midi_Parse function has not been tested yet, so this might not work
// correctly.

int Midi_Open(void)
{
	return midi_open();
}

void Midi_Close(void)
{
	midi_close();
}

int Midi_Parse(midi_direction_e direction, uint8_t *c)
{
	// Result in WinUAE is always 0
	int result = 0;
	if (direction == midi_output) {
		midi_send_byte(*c);
	} else {
		// FIXME: Log warning?
	}
	return result;
}

#endif /* WITH_MIDI */

#ifdef WITH_MIDIEMU

#include "midiemu.h"

const TCHAR *host_midiemu_output_name(int device)
{
	// FS-UAE does not reopen the MIDI emulation from a MIDI output device (midi_emu_reopen).
	return _T("");
}

bool host_midiemu_rom_path(TCHAR *path, int size)
{
#ifdef _WIN32
	const TCHAR fallback[] = _T("C:\\mt32-rom-data\\");
	if (!path || size < (int)(sizeof fallback / sizeof(TCHAR))) {
		return false;
	}
	_tcscpy(path, fallback);
	return true;
#else
	return false;
#endif
}

#endif /* WITH_MIDIEMU */
