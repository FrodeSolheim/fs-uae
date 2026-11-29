#include "sysconfig.h"
#include "sysdeps.h"

#include "options.h"

// FIXME: No longer a stub!!
// Cfgfile callback to save target-specific options to config file
void target_save_options (struct zfile *f, struct uae_prefs *p) {
    // LOG_STUB("zfile=%p p=%p", f, p);

    // As WinUAE (and Amiberry): a MIDI device's name, "default", "none", or a built-in synthesizer
    // ("Munt MT-32", "Munt CM-32L").
    cfgfile_target_dwrite_str_escape(f, _T("midiout_device_name"), p->midioutdev[0] ? p->midioutdev : _T("none"));
    cfgfile_target_dwrite_str_escape(f, _T("midiin_device_name"), p->midiindev[0] ? p->midiindev : _T("none"));
    // As WinUAE: the MIDI input device's messages also go to the MIDI output device.
    cfgfile_target_dwrite_bool(f, _T("midirouter"), p->host_midirouter);
    // As WinUAE's win32.serial_port: a host serial device or tcp:...; older configurations name MIDI
    // devices here, midi:<output>[,<input>] (od-fs/midi.cpp).
    cfgfile_target_dwrite_str_escape(f, _T("serial_port"), p->sername[0] ? p->sername : _T("none"));
}

static const TCHAR *obsolete[] = {
	_T("killwinkeys"), _T("sound_force_primary"), _T("iconified_highpriority"),
	_T("sound_sync"), _T("sound_tweak"), _T("directx6"), _T("sound_style"),
	_T("file_path"), _T("iconified_nospeed"), _T("activepriority"), _T("magic_mouse"),
	_T("filesystem_codepage"), _T("aspi"), _T("no_overlay"), _T("soundcard_exclusive"),
	_T("specialkey"), _T("sound_speed_tweak"), _T("sound_lag"),
	nullptr
};

static int target_parse_option_hardware(uae_prefs *p, const TCHAR *option, const TCHAR *value)
{
	return 0;
}

static int target_parse_option_host(uae_prefs *p, const TCHAR *option, const TCHAR *value)
{
	// printf("target_parse_option_host option %s value %s\n", option, value);
	if (false
		|| cfgfile_string(option, value, _T("midi_device"), p->midioutdev, sizeof p->midioutdev)
		|| cfgfile_string_escape(option, value, _T("midiout_device_name"), p->midioutdev, sizeof p->midioutdev)
		|| cfgfile_string_escape(option, value, _T("midiin_device_name"), p->midiindev, sizeof p->midiindev)
		|| cfgfile_yesno(option, value, _T("midirouter"), &p->host_midirouter)
		)
		return 1;

	if (cfgfile_string_escape(option, value, _T("serial_port"), p->sername, sizeof p->sername / sizeof(TCHAR))) {
		if (!_tcsicmp(p->sername, _T("none"))) {
			p->sername[0] = 0;
		}
		p->use_serial = p->sername[0] != 0;
		return 1;
	}

	return 0;
}

// WinUAE's options (win32.<option>) that FS-UAE has, with the same meaning.
static const TCHAR *compat_options[] = {
	_T("midiout_device_name"), _T("midiin_device_name"), _T("midirouter"), _T("serial_port"),
	nullptr
};

int target_parse_compat_option(struct uae_prefs *p, const TCHAR *option, const TCHAR *value, int type)
{
	for (int i = 0; compat_options[i]; i++) {
		if (!_tcsicmp(compat_options[i], option)) {
			return target_parse_option(p, option, value, type);
		}
	}
	return 0;
}

// Common with WinUAE and Amiberry
int target_parse_option(struct uae_prefs *p, const TCHAR *option, const TCHAR *value, int type)
{
	int v = 0;
	if (type & CONFIG_TYPE_HARDWARE) {
		v = target_parse_option_hardware(p, option, value);
	} else if (type & CONFIG_TYPE_HOST) {
		v = target_parse_option_host(p, option, value);
	}
	if (v) {
		return v;
	}
	
	int i = 0;
	while (obsolete[i]) {
		if (!strcasecmp(obsolete[i], option)) {
			write_log(_T("obsolete config entry '%s'\n"), option);
			return 1;
		}
		i++;
	}
	return 0;
}
