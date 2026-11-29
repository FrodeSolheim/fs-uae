#include "sysconfig.h"
#include "sysdeps.h"

#include "options.h"
#include "traps.h"
#include "uaenative.h"
#include "uae/fs.h"
#include "uae.h"

// FIXME: Maybe call this fs.cpp (corresponding to win32.cpp)

#include <string>

char *g_libamiga_save_image_path = NULL;

static const char **g_native_library_dirs;
static char *g_module_ripper_dir = NULL;
static std::string g_rom_dir;

// The session's base directory (absolute), empty for none: relative paths of the session's
// configuration, and those sent during the session, are relative to it; with none, to the working
// directory, which FS-UAE never changes. Set on the emulation thread before a configuration is
// parsed, while no other thread of the session resolves paths.
static std::string g_session_base;

static bool is_absolute_path(const TCHAR *path)
{
	if (path[0] == '/' || path[0] == '\\') {
		return true;
	}
#ifdef _WIN32
	if (path[0] && path[1] == ':') {
		return true;
	}
#endif
	return false;
}

static bool is_separator(TCHAR c)
{
#ifdef _WIN32
	return c == '/' || c == '\\';
#else
	return c == '/';
#endif
}

// The session's base directory with a separator at the end, or "" for none: the directory that
// WinUAE's fetch_*path functions give for files the session reads or writes without a folder of
// their own (as the working directory did when FS-UAE changed it to the configuration's).
static void fetch_session_base(TCHAR *out, int size)
{
	uae_tcslcpy(out, g_session_base.c_str(), size);
	if (out[0]) {
		fixtrailing(out);
	}
}

void uae_fs_set_session_base(const char *base)
{
	g_session_base = base ? base : "";
	while (g_session_base.size() > 1 && is_separator(g_session_base.back())) {
		g_session_base.pop_back();
	}
	if (!g_session_base.empty() && !is_absolute_path(g_session_base.c_str())) {
		write_log("Session base directory '%s' is not absolute: none\n", g_session_base.c_str());
		g_session_base.clear();
	}
	write_log("Session base directory: %s\n",
	          g_session_base.empty() ? "none" : g_session_base.c_str());
}

// FIXME:
extern int relativepaths;

const TCHAR **uaenative_get_library_dirs(void)
{
	if (g_native_library_dirs) {
		return g_native_library_dirs;
	}

	static const char *paths[1];
	return paths;
}

void fixtrailing(TCHAR *p)
{
	int len = strlen(p);
	if (len == 0) {
		return;
	}
	if (len > MAX_DPATH - 2) {
		/* No room for additional character (and terminating 0) */
		return;
	}
	if (p[len - 1] == '/') {
		return;
	}
#ifdef _WIN32
	if (p[len - 1] == '\\') {
		return;
	}
#endif
	p[len] = FSDB_DIR_SEPARATOR;
	p[len + 1] = '\0';
}

void getpathpart(TCHAR *outpath, int size, const TCHAR *inpath)
{
	strcpy(outpath, inpath);
	TCHAR *p = strrchr(outpath, '/');
#ifdef _WIN32
	if (!p) {
		p = strrchr(outpath, '\\');
	}
#endif
	if (p) {
		p[0] = 0;
	}
	fixtrailing(outpath);
}

void getfilepart(TCHAR *out, int size, const TCHAR *path)
{
	out[0] = 0;
	const TCHAR *p = strrchr(path, '/');
#ifdef _WIN32
	if (!p) {
		p = strrchr(path, '\\');
	}
#endif
	if (p) {
		strcpy(out, p + 1);
	} else {
		strcpy(out, path);
	}
}

// convert path to absolute or relative
void fullpath(TCHAR *path, int size, bool userelative)
{
	// FIXME: forward/backslash fix needed
	if (path[0] == 0 || (path[0] == '\\' && path[1] == '\\') ||
	    path[0] == ':') {
		return;
	}
#ifdef FSUAE
	// A relative path is relative to the session's base directory; FS-UAE writes no relative
	// paths (userelative), and leaves absolute ones as they are.
	if (g_session_base.empty() || is_absolute_path(path)) {
		return;
	}
	std::string full = g_session_base;
	if (!is_separator(full.back())) {
		full += FSDB_DIR_SEPARATOR;
	}
	full += path;
	if (full.size() >= (size_t)size) {
		write_log("fullpath: '%s' is too long, left as '%s'\n", full.c_str(), path);
		return;
	}
	uae_tcslcpy(path, full.c_str(), size);
#endif
	/* <drive letter>: is supposed to mean same as <drive letter>:\ */
#if 0
	if (path[0] == 0 || (path[0] == '\\' && path[1] == '\\') || path[0] == ':')
		return;
	// has one or more environment variables? do nothing.
	if (_tcschr(path, '%'))
		return;
	if (_tcslen(path) >= 2 && path[_tcslen(path) - 1] == '.')
		return;
	/* <drive letter>: is supposed to mean same as <drive letter>:\ */
	if (_istalpha (path[0]) && path[1] == ':' && path[2] == 0)
		_tcscat (path, _T("\\"));
	if (userelative) {
		TCHAR tmp1[MAX_DPATH], tmp2[MAX_DPATH];
		tmp1[0] = 0;
		GetCurrentDirectory (sizeof tmp1 / sizeof (TCHAR), tmp1);
		fixtrailing (tmp1);
		tmp2[0] = 0;
		int ret = GetFullPathName (path, sizeof tmp2 / sizeof (TCHAR), tmp2, NULL);
		if (ret == 0 || ret >= sizeof tmp2 / sizeof (TCHAR))
			return;
		if (_tcslen(tmp1) > 2 && _tcsnicmp(tmp1, tmp2, 3) == 0 && tmp1[1] == ':' && tmp1[2] == '\\') {
			// same drive letter
			path[0] = 0;
			if (PathRelativePathTo(path, tmp1, FILE_ATTRIBUTE_DIRECTORY, tmp2, tmp2[_tcslen(tmp2) - 1] == '\\' ? FILE_ATTRIBUTE_DIRECTORY : 0)) {
				if (path[0]) {
					if (path[0] == '.' && path[1] == 0) {
						_tcscpy(path, _T(".\\"));
					} else if (path[0] == '\\') {
						_tcscpy(tmp1, path + 1);
						_stprintf(path, _T(".\\%s"), tmp1);
					} else if (path[0] != '.') {
						_tcscpy(tmp1, path);
						_stprintf(path, _T(".\\%s"), tmp1);
					}
				} else {
					_tcscpy (path, tmp2);
				}
				goto done;
			}
		}
		if (_tcsnicmp (tmp1, tmp2, _tcslen (tmp1)) == 0) {
			// tmp2 is inside tmp1
			_tcscpy (path, _T(".\\"));
			_tcscat (path, tmp2 + _tcslen (tmp1));
		} else {
			_tcscpy (path, tmp2);
		}
done:;
	} else {
		TCHAR tmp[MAX_DPATH];
		_tcscpy(tmp, path);
		DWORD err = GetFullPathName (tmp, size, path, NULL);
	}
#endif
}

// convert path to absolute or relative
void fullpath (TCHAR *path, int size)
{
	fullpath(path, size, relativepaths);
}

bool target_isrelativemode(void)
{
	return relativepaths != 0;
}

bool samepath(const TCHAR *p1, const TCHAR *p2)
{
	// FIXME: Copied minimal version from WinUAE, haven't checked usage
	if (!_tcsicmp(p1, p2))
		return true;
	return false;
}

static void fetch_path (const TCHAR *name, TCHAR *out, int size)
{
	//int size2 = size;
	//printf("fetch_path %s\n", name);
	//_tcscpy (start_path_data, "./");
	_tcscpy (start_path_data, "");
	_tcscpy (out, start_path_data);
	// No folders of their own (yet): the configuration's directory.
	fetch_session_base(out, size);
	/*
	   if (!name) {
	    return;
	   }
	   if (!_tcscmp (name, "FloppyPath")) {
	    _tcscat (out, "./");
	   }
	   else if (!_tcscmp (name, "CDPath")) {
	    _tcscat (out, "./");
	   }
	   else if (!_tcscmp (name, "hdfPath")) {
	    _tcscat (out, "./");
	   }
	   else if (!_tcscmp (name, "KickstartPath")) {
	    _tcscat (out, "./");
	   }
	   else if (!_tcscmp (name, "ConfigurationPath")) {
	    _tcscat (out, "./");
	   }
	 */
}

void fetch_saveimagepath (TCHAR *out, int size, int dir)
{
	if (g_libamiga_save_image_path) {
		_tcscpy(out, g_libamiga_save_image_path);
	} else {
		fetch_session_base(out, size);
	}
}

void fetch_configurationpath (TCHAR *out, int size)
{
	fetch_path("ConfigurationPath", out, size);
}

void fetch_luapath (TCHAR *out, int size)
{
	fetch_path (_T("LuaPath"), out, size);
}

void fetch_nvrampath(TCHAR *out, int size)
{
	fetch_path(_T("NVRAMPath"), out, size);
}

void fetch_screenshotpath (TCHAR *out, int size)
{
	fetch_path("ScreenshotPath", out, size);
}

void fetch_ripperpath (TCHAR *out, int size)
{
	if (g_module_ripper_dir) {
		_tcscpy(out, g_module_ripper_dir);
		fixtrailing(out);
	} else {
		fetch_session_base(out, size);
	}
}

void fetch_statefilepath (TCHAR *out, int size)
{
	fetch_path("StatefilePath", out, size);
}

void fetch_inputfilepath (TCHAR *out, int size)
{
	fetch_path("InputPath", out, size);
}

void fetch_datapath (TCHAR *out, int size)
{
	fetch_path (NULL, out, size);
}

// Like WinUAE's KickstartPath: the host's ROM folder, not the configuration's rom_path (which is
// for ROM file names in the configuration). The core finds ROMs by name here (MT-32, flash ROMs,
// CPU board and graphics card ROMs).
void fetch_rompath(TCHAR *out, int size)
{
	uae_tcslcpy(out, g_rom_dir.c_str(), size);
}

void fetch_videopath(TCHAR* out, int size)
{
	fetch_path(_T("VideoPath"), out, size);
}

extern "C" {

void amiga_set_native_library_dirs(const char **library_dirs)
{
	g_native_library_dirs = library_dirs;
}

void amiga_set_save_image_dir(const char *path)
{
	write_log("amiga_set_save_image_dir %s\n", path);
	g_libamiga_save_image_path = strdup(path);
}

void amiga_set_module_ripper_dir(const char *path)
{
	write_log("amiga_set_module_ripper_dir %s\n", path);
	g_module_ripper_dir = strdup(path);
}

void amiga_set_rom_dir(const char *path)
{
	write_log("ROM folder: %s\n", path);
	g_rom_dir = path;
	if (!g_rom_dir.empty() && g_rom_dir.back() != '/' && g_rom_dir.back() != FSDB_DIR_SEPARATOR) {
		g_rom_dir += FSDB_DIR_SEPARATOR;
	}
}

} // extern "C"
