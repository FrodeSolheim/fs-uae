#include "sysconfig.h"
#include "sysdeps.h"

#include "uae/compat/windows2.h"

static bool xD3D_alloctexture (int monid, int w, int h)
{
	UAE_LOG_STUB("monid=%d w=%d h=%d", monid, w, h);

	if (w == 0 || h == 0) {
		return false;
	}
	if (w < 0 || h < 0) {
#ifdef FSUAE
		return true;
#else
		if (d3d->m_bitmapWidth == -w && d3d->m_bitmapHeight == -h && d3d->texture2d) {
			return true;
		}
		return false;
#endif
	}

	return true;
}

bool (*D3D_alloctexture)(int, int, int) = xD3D_alloctexture;

// The buffer that the emulation draws into (the chipset's frames and the RTG screen), with rows of
// VIDEO_MEMORY_SIZE pixels of 4 bytes, and as many rows.
#define VIDEO_MEMORY_SIZE 2048
static uae_u8 *video_memory = NULL;

static uae_u8 *xD3D11_locktexture(int monid, int *pitch, int *width, int *height, int fullupdate)
{
#if 0
	printf("locktexture monid=%d");
#endif
	// FIXME: Temporary hack
	if (video_memory == NULL) {
		video_memory = (uae_u8 *) malloc(VIDEO_MEMORY_SIZE * VIDEO_MEMORY_SIZE * 4);
	}

	*pitch = VIDEO_MEMORY_SIZE * 4;
	if (height)
		*height = VIDEO_MEMORY_SIZE;
	if (width)
		*width = VIDEO_MEMORY_SIZE;

	return video_memory;
}

uae_u8 * (*D3D_locktexture)(int, int *, int *, int *, int) = xD3D11_locktexture;

static void xD3D11_unlocktexture(int monid, int y_start, int y_end)
{
	// UAE_LOG_STUB("");
}

void (*D3D_unlocktexture)(int, int, int) = xD3D11_unlocktexture;

static bool uae_fsvideo_renderframe(int monid, int mode, bool immediate);

// render_screen (win32gfx.cpp, included below) renders through this.
static bool xD3D11_renderframe(int monid, int mode, bool immediate)
{
	// static int counter = 0;
	// printf("RENDER FRAME %d\n", counter);
	// counter += 1;

	// False for a last slice that is not the whole picture, so that WinUAE's framewait posts it.
	return uae_fsvideo_renderframe(monid, mode, immediate);
}

bool (*D3D_renderframe)(int, int, bool) = xD3D11_renderframe;

static void xD3D11_showframe_special(int monid, int mode)
{
	UAE_LOG_STUB("");
}

void (*D3D_showframe_special)(int, int) = xD3D11_showframe_special;

static void xD3D11_showframe(int monid)
{
	UAE_LOG_STUB_MAX(1, "");
}

void (*D3D_showframe)(int) = xD3D11_showframe;

static void xD3D11_flushtexture(int monid, int miny, int maxy)
{
	// WinUAE code does not do anything here...
}

void (*D3D_flushtexture)(int, int, int) = xD3D11_flushtexture;

void D3D_getpixelformat (int *rb, int *gb, int *bb, int *rs, int *gs, int *bs, int *ab, int *as, int *a)
{
	// Bits
	*rb = 8;
	*gb = 8;
	*bb = 8;
	*ab = 8;

	// Shift values
	*rs = 16;
	*gs = 8;
	*bs = 0;
	*as = 24;

	// Important that alpha is 255, so rendering works if OpenGL renderer actually uses the alpha
	// value (observed in VMs) and not ignores in when alpha blending is disabled.
	*a = 255;
}

static int xD3D11_isenabled(int monid)
{
	// In WinUAE, D3D11_isenabled returns false (at least to begin with).
	return 0;
}

int (*D3D_isenabled)(int monid) = xD3D11_isenabled;

static const TCHAR *xD3D11_init(HWND ahwnd, int monid, int w_w, int w_h, int *freq, int mmulth, int mmultv, int *errp)
{
	return NULL;
}

const TCHAR * (*D3D_init)(HWND, int, int, int, int *, int, int, int *) = xD3D11_init;

void d3d_select(struct uae_prefs *p)
{
	UAE_LOG_STUB("");
}

void Screenshot_RGBinfo (int rb, int gb, int bb, int ab, int rs, int gs, int bs, int as)
{
	UAE_LOG_STUB("");
}

void InitializeDarkMode(void)
{
	UAE_LOG_STUB("");
}

#ifdef _WIN32
#else

// Dummy types to allow some (unused) declarations
// FIXME: Move to compat/windows.h

typedef void DISPLAYCONFIG_PATH_INFO;
typedef void DISPLAYCONFIG_DEVICE_INFO_HEADER;
typedef void DISPLAYCONFIG_MODE_INFO;
typedef void DISPLAYCONFIG_TOPOLOGY_ID;

#endif

#include "od-win32/win32gfx.cpp"

#if 0

#include "custom.h"
#include "devices.h"
#include "drawing.h"
#include "od-win32/render.h"
#include "gfxboard.h"
#include "gfxfilter.h"
#include "gui.h"
#include "options.h"
#include "uae.h"
#include "uae/fs.h"

// FIXME: Include WINDOWS COMPAT HEADER FILE?

#ifndef _WIN32
typedef void* HDC;
typedef void* HCURSOR;
typedef bool BOOL;
#endif

#include "od-win32/win32gfx.h"
#include "xwin.h"

#ifdef PICASSO96
#include "picasso96.h"
#endif

// #include <fs/emu/video.h>
#include <limits.h>
#include <stdlib.h>

// #include "win32.h"

#endif

#define uae_fsvideo_log(format, ...) uae_log("[VIDEO] " format, ##__VA_ARGS__)

#if 0

// #define DEBUG_PICASSO96
// #define DEBUG_SHOW_SCREEN

#define AMIGA_WIDTH (AMIGA_WIDTH_MAX * 2)
#define AMIGA_HEIGHT (AMIGA_HEIGHT_MAX * 2)
// #define AMIGA_HEIGHT 574
//  #define AMIGA_HEIGHT 572

#define SET_FLAG(x, y) ((x) |= (y))
#define CLEAR_FLAG(x, y) ((x) &= ~(y))
#define SET_OR_CLEAR_FLAG(x, y, z) \
	((z) ? SET_FLAG((x), (y)) : CLEAR_FLAG((x), (y)))

static struct {
	// The actual frame buffer for chipset video emulation
	uint8_t *chipset_framebuffer;
	// Size in bytes of allocated chipset frame buffer
	int chipset_framebuffer_bytes;
	// The actual frame buffer for RTG screens
	uint8_t *picasso_framebuffer;
	// Size in bytes of allocated RTG screen buffer
	int picasso_framebuffer_bytes;
	// Defaults to 4 (32-bit), but can be set to two when only using 16-bit
	// color to use less memory for buffers.
	int bytes_per_pixel = 4;

	// bool picasso_on;

	int picasso_width;
	int picasso_height;
	int picasso_depth;
	int picasso_format;
} uae_fsvideo;

int max_uae_width = 3072;
int max_uae_height = 2048;

uae_u32 redc[3 * 256], grec[3 * 256], bluc[3 * 256];

uae_s32 tyhrgb[65536];
uae_s32 tylrgb[65536];
uae_s32 tcbrgb[65536];
uae_s32 tcrrgb[65536];

struct MultiDisplay Displays[MAX_DISPLAYS + 1] = {};
struct AmigaMonitor AMonitors[MAX_AMIGAMONITORS] = {};

#if 0
static int g_has_flushed_line = 0;
static int g_has_flushed_block = 0;
static int g_has_flushed_screen = 0;
#endif

static int g_largest_width = 0;
static int g_largest_height = 0;

#ifdef GFXFILTER
struct uae_filter uaefilters[] = {
	{UAE_FILTER_NULL,
	 0,
	 1,
	 _T("Null filter"),
	 _T("null"),
	 UAE_FILTER_MODE_16_16 | UAE_FILTER_MODE_32_32},
	{0}};
#endif

int busywait = 0;
bool beamracer_debug = 0;

volatile bool vblank_found_chipset = 0;
volatile bool vblank_found_rtg = 0;

static volatile bool render_ok, wait_render;

volatile bool thread_vblank_found;
// --- win32gfx.c
int screen_is_picasso = 0;
struct uae_filter *usedfilter;

static double remembered_vblank;
static int vblankbasewait, vblankbasefull;
RenderData g_renderdata;
static int g_screen_updated = 0;

int vsync_activeheight = 0, vsync_totalheight = 0;
float vsync_vblank = 0, vsync_hblank = 0;

int minimized = 0;
int monitor_off = 0;

#endif

int g_uae_vsync_counter = 0;

int g_amiga_rtg_modes[] = {
	// 640, 360, // 16:9
	// 800, 450, // 16:9
	// 800, 500, // 16:10
	// 672, 540,
	692,
	540,
	800,
	600,
	960,
	540,
	1024,
	576,  // 16:9
	// 1024, 600, // 16:10
	1024,
	768,
	1280,
	720,  // 16:9
	1280,
	800,  // 16:10
	// 1344, 1080, // 672 * 2, 540 * 2,
	1384,
	1080,  // 692 * 2, 540 * 2,
	1920,
	1080,
	0,
	0,
	0,
	0,
	0,
	0,
	0,
	0,
	0,
	0,
	0,
	0,
	0,
	0,
	0,
	0,
	-1,
	-1,
};

bool uae_fsvideo_renderframe(int monid, int mode, bool immediate);

#if 0

#if 0
// FIXME
extern "C" {
int fs_ml_get_vblank_count();
}
#endif

#if 0
void uae_line_update(int line, int update) {
	uae_log("%d %d\n", line, update);
	if (!update) {
		return;
	}
	// mark this line as not needing copy from the previous render buffer
	g_renderdata.line[line] = 0;
	g_screen_updated = 1;
}
#endif

#if 0
double vblank_calibrate (double approx_vblank, bool waitonly) {
	UAE_LOG_STUB("");
	return -1;
}
#endif

// FIXME: What is this?
int extraframewait = 0;
int extraframewait2 = 0;
static int frame_missed, frame_counted, frame_errors;
static int frame_usage, frame_usage_avg, frame_usage_total;
// extern int log_vsync;
static bool dooddevenskip;
static volatile frame_time_t vblank_prev_time, thread_vblank_time;
// static bool vblankbaselace;
static int vblankbaselace_chipset;
// static bool vblankthread_oddeven;

int log_vsync = 0, debug_vsync_min_delay = 0, debug_vsync_forced_delay = 0;

#if 0
void vsync_busywait_start(void)
{
	UAE_LOG_STUB("");
	//changevblankthreadmode_fast (VBLANKTH_ACTIVE_START);
	vblank_prev_time = thread_vblank_time;
}

static bool isthreadedvsync (void) {
	return isvsync_chipset () <= -2 || isvsync_rtg () < 0;
}

int vsync_busywait_do (int *freetime, bool lace, bool oddeven) {
	UAE_LOG_STUB("");
	return false;
#if 0
	bool v;
	static bool framelost;
	int ti;
	frame_time_t t;
	frame_time_t prevtime = vblank_prev_time;

	dooddevenskip = false;

	if (lace)
		vblankbaselace_chipset = oddeven;
	else
		vblankbaselace_chipset = -1;

	t = read_processor_time ();
	ti = t - prevtime;
	//if (ti > 2 * vblankbasefull || ti < -2 * vblankbasefull) {
	if (ti > 1 * vblankbasefull || ti < -1 * vblankbasefull) {
#if 0
		waitvblankstate (false, NULL);
#endif
		t = read_processor_time ();
		vblank_prev_time = t;
		thread_vblank_time = t;
		frame_missed++;
		return true;
	}

	//if (log_vsync) {
	//    console_out_f(_T("F:%8d M:%8d E:%8d %3d%% (%3d%%) %10d\r"), frame_counted, frame_missed, frame_errors, frame_usage, frame_usage_avg, (t - vblank_prev_time) - vblankbasefull);
	//}

	if (freetime)
		*freetime = 0;
	if (currprefs.turbo_emulation) {
		frame_missed++;
		return true;
	}
#if 0
	frame_usage = (t - prevtime) * 100 / vblankbasefull;
	if (frame_usage > 99)
		frame_usage = 99;
	else if (frame_usage < 0)
		frame_usage = 0;
	frame_usage_total += frame_usage;
	if (freetime)
		*freetime = frame_usage;
	if (frame_counted)
		frame_usage_avg = frame_usage_total / frame_counted;
#endif
	v = false;

	if (isthreadedvsync ()) {

		framelost = false;
		v = true;

	} else {
#if 0
		bool doskip = false;

		if (!framelost && t - prevtime > vblankbasefull) {
			framelost = true;
			frame_missed++;
			return true;
		}

		if (vblanklaceskip ()) {
			doskip = true;
			dooddevenskip = true;
		}

		if (!doskip) {
			while (!framelost && read_processor_time () - prevtime < vblankbasewait1) {
				vsync_sleep (false);
			}
			v = vblank_wait ();
		} else {
			v = true;
		}
		framelost = false;
#endif
	}

	if (v) {
		vblank_prev_time = read_processor_time ();
		frame_counted++;
		return true;
	}
	frame_errors++;
	return false;
#endif
}

static void vsync_sleep (bool preferbusy) {
	struct apmode *ap = picasso_on ? &currprefs.gfx_apmode[1] : &currprefs.gfx_apmode[0];
	bool dowait;
	if (vsync_busy_wait_mode == 0) {
		dowait = ap->gfx_vflip || !preferbusy;
	} else if (vsync_busy_wait_mode < 0) {
		dowait = true;
	} else {
		dowait = false;
	}
	dowait = true;
	if (dowait && currprefs.m68k_speed >= 0)
		sleep_millis_main (1);
}

static void vsync_notvblank (void) {
	return;
	for (;;) {
		int vp;
		if (!getvblankpos (&vp))
			return;
		if (vp > 0) {
			//write_log (_T("%d "), vpos);
			break;
		}
		vsync_sleep (true);
	}
}
#endif

#if 0
frame_time_t vsync_busywait_end (int *flipdelay) {
#if 0
	uae_log("vsync_busywait_end\n");
	show_screen ();

	static int last_vblank = 0;
	while (fs_ml_get_vblank_count() == last_vblank) {

	}
	last_vblank++;// = fs_ml_get_vblank_count();

	if (!dooddevenskip) {
#if 0
		vsync_notvblank ();
		while (!vblank_found && vblankthread_mode == VBLANKTH_ACTIVE) {
			vsync_sleep (currprefs.m68k_speed < 0);
		}
#endif
	}
	//changevblankthreadmode_fast (VBLANKTH_ACTIVE_WAIT);
#if 0
	return thread_vblank_time;

	write_log("vsync_busywait_end\n");
#endif
#endif
	return read_processor_time();
}
#endif

static int uae_bits_in_mask(unsigned int mask)
{
	int n = 0;
	while (mask) {
		n += mask & 1;
		mask >>= 1;
	}
	return n;
}

static int uae_mask_shift(unsigned int mask)
{
	int n = 0;
	while (!(mask & 1)) {
		n++;
		mask >>= 1;
	}
	return n;
}

// #include <fs/emu/hacks.h>

void gfx_lock(void)
{
#if FSUAE
	// No locking needed, all related code runs in UAE thread.
#else
	EnterCriticalSection(&screen_cs);
#endif
}
void gfx_unlock(void)
{
#if FSUAE
	// No locking needed, all related code runs in UAE thread.
#else
	LeaveCriticalSection(&screen_cs);
#endif
}

int WIN32GFX_IsPicassoScreen(struct AmigaMonitor *mon)
{
	return mon->screen_is_picasso ? 1 : 0;
}

static int isscreen(struct AmigaMonitor *mon)
{
	return mon->monitor_id == 0;
}

static void clearscreen(void)
{
#ifdef FSUAE
	// FIXME: Schedule a clear (draw black) on both front and back buffers?
	// Probably not necessary since the WinUAE code only does this for
	// DirectDraw (?)
	STUB("");
#else
	DirectDraw_FillPrimary();
#endif
}

#if 0
static int isfullscreen_2(struct uae_prefs *p)
{
	struct AmigaMonitor *mon = &AMonitors[0];
	int idx = mon->screen_is_picasso ? 1 : 0;
	return p->gfx_apmode[idx].gfx_fullscreen == GFX_FULLSCREEN ? 1 : (p->gfx_apmode[idx].gfx_fullscreen == GFX_FULLWINDOW ? -1 : 0);
}
int isfullscreen(void)
{
	return isfullscreen_2(&currprefs);
}

int WIN32GFX_GetDepth(struct AmigaMonitor *mon, int real)
{
	if (!mon->currentmode.native_depth)
		return mon->currentmode.current_depth;
	return real ? mon->currentmode.native_depth : mon->currentmode.current_depth;
}

int WIN32GFX_GetWidth(struct AmigaMonitor *mon)
{
	return mon->currentmode.current_width;
}

int WIN32GFX_GetHeight(struct AmigaMonitor *mon)
{
	return mon->currentmode.current_height;
}

#endif

static BOOL doInit(struct AmigaMonitor *);

#if 0
int default_freq = 60;

static uae_u8 *scrlinebuf;
#endif

void desktop_coords(
	int monid, int *dw, int *dh, int *ax, int *ay, int *aw, int *ah)
{
	STUB("");
#if 0
		struct MultiDisplay *md = getdisplay (&currprefs);

		*dw = md->rect.right - md->rect.left;
		*dh = md->rect.bottom - md->rect.top;
		*ax = amigawin_rect.left;
		*ay = amigawin_rect.top;
		*aw = amigawin_rect.right - *ax;
		*ah = amigawin_rect.bottom - *ay;
#endif
}

int target_get_display(const TCHAR *name)
{
	if (strcmp(name, "Dummy Display") == 0) {
		return 0;
	}
	return -1;
}

int target_get_display_scanline(int displayindex)
{
	return -2;
}

void target_cpu_speed(void)
{
#ifdef FSUAE
	STUB("");
#else
	display_vblank_thread(&AMonitors[0]);
#endif
}

const TCHAR *target_get_display_name(int num, bool friendlyname)
{
	static TCHAR name[] = "Dummy Display";
	return name;
}

void getgfxoffset(int monid, float *dxp, float *dyp, float *mxp, float *myp)
{
	/* Offset and scale factors used for magic mouse (in order to translate
	 * mouse coordinates to Amiga coordinates) */

	// FIXME: fsemu support
#warning getgfxoffset
#ifdef FSUAE_LEGACY
	*dxp = fs_emu_video_offset_x;
	*dyp = fs_emu_video_offset_y;
	*mxp = fs_emu_video_scale_x;
	*myp = fs_emu_video_scale_y;
#endif
}

int isfullscreen(void)
{
	return 0;
}

static void grow_render_buffer(int width, int height)
{
	if (fsemu) {
		uae_log("grow_render_buffer %d %d UNUSED\n", width, height);
		return;
	}

	struct vidbuf_description *vidinfo = &adisplays[0].gfxvidinfo;
	unsigned char *new_pixels =
		(unsigned char *) g_renderdata.grow(width, height);
	if (new_pixels != g_renderdata.pixels) {
		// uae_log("new %p old %p\n", new_pixels, g_renderdata.pixels);
		// uae_log("grow_render_buffer %d %d\n", width, height);
		g_renderdata.pixels = new_pixels;
		vidinfo->drawbuffer.bufmem = new_pixels;
		init_row_map();
		// uae_log("grow_render_buffer %d %d done\n", width, height);
	}
}

void amiga_set_render_buffer(void *data,
							 int size,
							 int need_redraw,
							 void *(*grow)(int width, int height))
{
	if (fsemu) {
		uae_log("amiga_set_render_buffer UNUSED\n");
		return;
	}

	struct vidbuf_description *avidinfo = &adisplays[0].gfxvidinfo;
	avidinfo->drawbuffer.pixbytes = g_amiga_video_bpp;
	avidinfo->drawbuffer.rowbytes = AMIGA_WIDTH * g_amiga_video_bpp;
	avidinfo->drawbuffer.height_allocated = AMIGA_HEIGHT;
	avidinfo->drawbuffer.inheight = AMIGA_HEIGHT;
	avidinfo->drawbuffer.outheight = AMIGA_HEIGHT;
	avidinfo->drawbuffer.width_allocated = AMIGA_WIDTH;
	avidinfo->drawbuffer.inwidth = AMIGA_WIDTH;
	avidinfo->drawbuffer.outwidth = AMIGA_WIDTH;

	// uae_log("set render buffer %p\n", data);
	g_renderdata.grow = grow;
	g_renderdata.pixels = (unsigned char *) data;

	// uae_log("\n\n\n\n\n\n\n\n set buffer %p %d\n", data, size);
	// g_renderdata.pixels = (unsigned char*) data;
	// g_renderdata.pixels = (unsigned char*) data;

	memset(g_renderdata.line, 1, AMIGA_MAX_LINES);
	avidinfo->drawbuffer.bufmem = (unsigned char *) data;

	grow_render_buffer(g_largest_width, g_largest_height);
	init_row_map();
}

uint8_t *uae_get_render_buffer()
{
	return g_renderdata.pixels;
}

#define RGBA_MASK_R 0x000000ff
#define RGBA_MASK_G 0x0000ff00
#define RGBA_MASK_B 0x00ff0000
#define RGBA_MASK_A 0xff000000

#define R5G6B5_MASK_R 0xf800
#define R5G6B5_MASK_G 0x07e0
#define R5G6B5_MASK_B 0x001f

#define R5G5B5A1_MASK_R 0xf800
#define R5G5B5A1_MASK_G 0x07c0
#define R5G5B5A1_MASK_B 0x003e
#define R5G5B5A1_MASK_A 0x0001

#endif

#if 0

#if 0
void flush_line(struct vidbuffer *buffer, int line_no)
{
	// uae_log("- flush_line %d\n", line_no);
}
#endif

#if 0

void flush_line (struct vidbuffer *buffer, int line_no)
{
	//uae_log("- flush_line %d\n", line_no);

	//scrlinebuf

	// mark this line as not needing copy from the previous render buffer
	g_renderdata.line[line_no] = 0;
	g_screen_updated = 1;   
	g_has_flushed_line = 1;
}

void flush_block (struct vidbuffer *buffer, int first_line, int last_line)
{
	//uae_log("- flush_block %d %d\n", first_line, last_line);
	//g_screen_updated = 1;
	g_has_flushed_block = 1;
}

void flush_screen (struct vidbuffer *buffer, int first_line, int last_line)
{
	write_log("flush_screen\n");
	g_has_flushed_screen = 1;
}

#endif

int dx_islost(void)
{
	return 0;
}

bool render_screen(int monid, int mode, bool immediate)
{
	struct AmigaMonitor *mon = &AMonitors[monid];
	struct amigadisplay *ad = &adisplays[monid];
	bool v = false;
	int cnt;

	render_ok = false;
	if (minimized || ad->picasso_on || monitor_off || dx_islost())
		return render_ok;
	cnt = 0;
	while (wait_render) {
		uae_log("sleep for wait_render\n");
		sleep_millis(1);
		cnt++;
		if (cnt > 500)
			return render_ok;
	}
#if 0
	flushymin = 0;
	flushymax = currentmode->amiga_height;
#endif
	gfx_lock();
#ifdef FSUAE
	v = uae_fsvideo_renderframe(monid, mode, immediate);
#else
	if (mon->currentmode.flags & DM_D3D) {
		v = D3D_renderframe(monid, mode, immediate);
	} else if (mon->currentmode.flags & DM_SWSCALE) {
		S2X_render(monid, -1, -1);
		v = true;
	} else if (mon->currentmode.flags & DM_DDRAW) {
		v = true;
	}
#endif
	mon->render_ok = v;
	gfx_unlock();
	return mon->render_ok;
}

bool show_screen_maybe(int monid, bool show)
{
	struct AmigaMonitor *mon = &AMonitors[monid];
	struct amigadisplay *ad = &adisplays[monid];
	struct apmode *ap =
		ad->picasso_on ? &currprefs.gfx_apmode[1] : &currprefs.gfx_apmode[0];

#ifdef DEBUG_SHOW_SCREEN
	uae_log("show_screen_maybe monid=%d show=%d (picasso_on=%d)\n",
			monid,
			show,
			ad->picasso_on);
#endif

	if (!ap->gfx_vflip || ap->gfx_vsyncmode == 0 || !ap->gfx_vsync) {
		if (show) {
			// if (show && !picasso_on) {
			show_screen(monid, 0);
		}
		return false;
	}
#if 0
	if (ap->gfx_vflip < 0) {
		doflipevent ();
		return true;
	}
#endif
	return false;
}

float target_adjust_vblank_hz(int monid, float hz)
{
#ifdef FSUAE
	/* FIXME: Can make small adjustments to vblank hertz here if rate
	 * almost matches native vblank, but not quite? */
#else
	struct AmigaMonitor *mon = &AMonitors[monid];
	int maxrate;
	if (!currprefs.lightboost_strobo)
		return hz;
	if (isfullscreen() > 0) {
		maxrate = mon->currentmode.freq;
	} else {
		maxrate = deskhz;
	}
	double nhz = hz * 2.0;
	if (nhz >= maxrate - 1 && nhz < maxrate + 1)
		hz -= 0.5;
#endif
	return hz;
}

void show_screen(int monid, int mode)
{
	struct AmigaMonitor *mon = &AMonitors[monid];
	struct amigadisplay *ad = &adisplays[monid];

#ifdef DEBUG_SHOW_SCREEN
	uae_log("show_screen mode=%d\n", mode);
#endif

	if (g_libamiga_callbacks.display) {
		g_libamiga_callbacks.display();
	}
}

int lockscr(struct vidbuffer *vb, bool fullupdate, bool first)
{
#ifdef FSUAE_XXX
	if (first) {
		uae_fsvideo_log("lockscr first=%d\n", first);
	} else {
		uae_fsvideo_log("lockscr first=%d\n", first);
	}
#endif
	struct AmigaMonitor *mon = &AMonitors[vb->monitor_id];
	int ret = 0;

	if (!isscreen(mon))
		return ret;
#if 0
	flushymin = mon->currentmode.amiga_height;
	flushymax = 0;
#endif
	ret = 1;
#ifdef FSUAE
	if (!vb->bufmem) {
		if (fsemu) {
			if (uae_fsvideo.chipset_framebuffer == NULL) {
				// FIXME * bytesperpixel instead
				int max_bytes =
					uae_fsvideo.bytes_per_pixel * AMIGA_WIDTH * AMIGA_HEIGHT;
				uae_fsvideo.chipset_framebuffer_bytes = max_bytes;
				uae_fsvideo.chipset_framebuffer =
					(uae_u8 *) malloc(uae_fsvideo.chipset_framebuffer_bytes);
				uae_fsvideo_log("chipset framebuffer: %d bytes (%d bytes per pixel)\n",
					uae_fsvideo.chipset_framebuffer_bytes, uae_fsvideo.bytes_per_pixel);
				//memset(frame->buffer, 0xff, frame->width * frame->height * g_amiga_video_bpp);
				/*
				for (int i = 0; i < max_bytes; i+=4) {
					//printf("%\n", frame->buffer[i]);
					uae_fsvideo.chipset_framebuffer[i + 0] = 0xff;
					uae_fsvideo.chipset_framebuffer[i + 1] = 0x00;
					uae_fsvideo.chipset_framebuffer[i + 2] = 0x00;
					uae_fsvideo.chipset_framebuffer[i + 3] = 0xff;
				}
				*/
			}
			vb->bufmem = uae_fsvideo.chipset_framebuffer;
		} else {
			vb->bufmem = g_renderdata.pixels;
		}
		init_row_map();
	}
#else
	if (mon->currentmode.flags & DM_D3D) {
#ifdef D3D
		if (mon->currentmode.flags & DM_SWSCALE) {
			ret = 1;
		} else {
			ret = 0;
			vb->bufmem = D3D_locktexture(
				vb->monitor_id, &vb->rowbytes, NULL, fullupdate);
			if (vb->bufmem) {
				if (first)
					init_row_map();
				ret = 1;
			}
		}
#endif
	} else if (mon->currentmode.flags & DM_SWSCALE) {
		ret = 1;
	} else if (mon->currentmode.flags & DM_DDRAW) {
		ret = ddraw_dolock() != 0;
	}
#endif
	return ret;
}

void unlockscr(struct vidbuffer *vb, int y_start, int y_end)
{
#ifdef FSUAE
#else
	struct AmigaMonitor *mon = &AMonitors[vb->monitor_id];
	if (mon->currentmode.flags & DM_D3D) {
		if (mon->currentmode.flags & DM_SWSCALE) {
			S2X_render(vb->monitor_id, y_start, y_end);
		} else {
			vb->bufmem = NULL;
		}
		D3D_unlocktexture(vb->monitor_id, y_start, y_end);
	} else if (mon->currentmode.flags & DM_SWSCALE) {
		return;
	} else if (mon->currentmode.flags & DM_DDRAW) {
		DirectDraw_SurfaceUnlock();
		vb->bufmem = NULL;
	}
#endif
}

#if 0
void flush_clear_screen (struct vidbuffer *vb)
{
	STUB("");
}
#endif

static uae_u8 *gfx_lock_picasso2(int monid, bool fullupdate)
{
	struct picasso_vidbuf_description *vidinfo = &picasso_vidinfo[monid];
#ifdef FSUAE
#ifdef DEBUG_PICASSO96
	uae_log("gfx_lock_picasso2\n");
#endif
	if (currprefs.gfx_api) {  // true
		int pitch = vidinfo->width * g_amiga_video_bpp;
		uae_u8 *p;

		// FIXME: Make sure the render buffer is big enough!!
		// FIXME: Can grow here if necessary?
		// Or return NULL or use temp buffer if not?
		// This is currently done in gfx_set_picasso_modeinfo, maybe it should
		// be moved here...

		if (fsemu) {
			if (uae_fsvideo.picasso_framebuffer == NULL) {
				// FIXME: Allocating 32 MB currently (needlessly), also, will
				// crash if someone tries to use RTG screens > 4K
				int max_rtg_width = 1920 * 2;
				int max_rtg_height = 1080 * 2;
				int max_bytes = uae_fsvideo.bytes_per_pixel * max_rtg_width *
								max_rtg_height;
				uae_fsvideo.picasso_framebuffer_bytes = max_bytes;
				uae_fsvideo.picasso_framebuffer =
					(uint8_t *) malloc(uae_fsvideo.picasso_framebuffer_bytes);
			}
			p = uae_fsvideo.picasso_framebuffer;
		} else {
			p = uae_get_render_buffer();
		}
		vidinfo->rowbytes = pitch;
		return p;
	}
	uae_log("WARNING: Should not be reached\n");
	return 0;
#else
	if (currprefs.gfx_api) {
		int pitch;
		uae_u8 *p = D3D_locktexture(monid, &pitch, NULL, fullupdate);
		vidinfo->rowbytes = pitch;
		return p;
	} else {
		if (!DirectDraw_SurfaceLock()) {
			dx_check();
			return 0;
		}
		vidinfo->rowbytes = DirectDraw_GetSurfacePitch();
		return DirectDraw_GetSurfacePointer();
	}
#endif
}

uae_u8 *gfx_lock_picasso(int monid, bool fullupdate, bool doclear)
{
#ifdef FSUAE
#ifdef DEBUG_PICASSO96
	uae_log("gfx_lock_picasso\n");
#endif
	if (fsemu) {
		uae_fsvideo_log("[RTG] gfx_lock_picasso\n");
	}
#endif
	struct AmigaMonitor *mon = &AMonitors[monid];
	struct picasso_vidbuf_description *vidinfo = &picasso_vidinfo[monid];
	static uae_u8 *p;
	if (mon->rtg_locked) {
		return p;
	}
	gfx_lock();
	p = gfx_lock_picasso2(monid, fullupdate);
	if (!p) {
		gfx_unlock();
	} else {
		mon->rtg_locked = true;
		if (doclear) {
			uae_u8 *p2 = p;
			for (int h = 0; h < vidinfo->height; h++) {
				memset(p2, 0, vidinfo->width * vidinfo->pixbytes);
				p2 += vidinfo->rowbytes;
			}
		}
	}
#ifdef FSUAE
#ifdef DEBUG_PICASSO96
	uae_log("gfx_lock_picasso -> %p\n", p);
#endif
#endif
	return p;
}

void gfx_unlock_picasso(int monid, bool dorender)
{
	struct AmigaMonitor *mon = &AMonitors[monid];
	if (!mon->rtg_locked)
		gfx_lock();
	mon->rtg_locked = false;
#ifdef FSUAE
#ifdef DEBUG_PICASSO96
	uae_log("gfx_unlock_picasso monid %d dorender %d\n", monid, dorender);
#endif
	if (fsemu) {
		uae_fsvideo_log("[RTG] gfx_unlock_picasso monid %d dorender %d\n",
						monid,
						dorender);
	}

	if (currprefs.gfx_api) {  // true // use something like uae_likely?
		if (dorender) {
			if (uae_fsvideo_renderframe(monid, true, false)) {
				gfx_unlock();
				mon->render_ok = true;
				show_screen_maybe(monid, true);
			} else {
				gfx_unlock();
			}
		} else {
			gfx_unlock();
		}
	}
#else
	if (currprefs.gfx_api) {
		if (dorender) {
			if (mon->p96_double_buffer_needs_flushing) {
				D3D_flushtexture(monid,
								 mon->p96_double_buffer_first,
								 mon->p96_double_buffer_last);
				mon->p96_double_buffer_needs_flushing = 0;
			}
		}
		D3D_unlocktexture(monid, -1, -1);
		if (dorender) {
			if (D3D_renderframe(monid, true, false)) {
				gfx_unlock();
				mon->render_ok = true;
				show_screen_maybe(monid, true);
			} else {
				gfx_unlock();
			}
		} else {
			gfx_unlock();
		}
	} else {
		DirectDraw_SurfaceUnlock();
		if (dorender) {
			if (mon->p96_double_buffer_needs_flushing) {
				DX_Blit96(mon,
						  mon->p96_double_buffer_firstx,
						  mon->p96_double_buffer_first,
						  mon->p96_double_buffer_lastx -
							  mon->p96_double_buffer_firstx + 1,
						  mon->p96_double_buffer_last -
							  mon->p96_double_buffer_first + 1);
				mon->p96_double_buffer_needs_flushing = 0;
			}
		}
		gfx_unlock();
	}
#endif
}

static void closeblankwindows(void)
{
	STUB("");
}
static void createblankwindows(void)
{
	STUB("");
}

static void close_hwnds(struct AmigaMonitor *mon)
{
	STUB("");
}

static bool canmatchdepth(void)
{
	return false;
}

static void updatemodes(struct AmigaMonitor *mon)
{
#if 0
	struct uae_filter *usedfilter = mon->usedfilter;
	DWORD flags;

	mon->currentmode.fullfill = 0;
	flags = DM_DDRAW;
	if (isfullscreen () > 0)
		flags |= DM_DX_FULLSCREEN;
	else if (isfullscreen () < 0)
		flags |= DM_W_FULLSCREEN;
#if defined(GFXFILTER)
	if (usedfilter) {
		flags |= DM_SWSCALE;
		if (mon->currentmode.current_depth < 15)
			mon->currentmode.current_depth = 16;
	}
#endif
	if (currprefs.gfx_api) {
		flags |= DM_D3D;
		if (flags & DM_DX_FULLSCREEN) {
			flags &= ~DM_DX_FULLSCREEN;
			flags |= DM_D3D_FULLSCREEN;
		}
		flags &= ~DM_DDRAW;
	}
	mon->currentmode.flags = flags;
	if (flags & DM_SWSCALE)
		mon->currentmode.fullfill = 1;
	if (flags & DM_W_FULLSCREEN) {
		RECT rc = getdisplay(&currprefs, mon->monitor_id)->rect;
		mon->currentmode.native_width = rc.right - rc.left;
		mon->currentmode.native_height = rc.bottom - rc.top;
		mon->currentmode.current_width = mon->currentmode.native_width;
		mon->currentmode.current_height = mon->currentmode.native_height;
	} else {
		mon->currentmode.native_width = mon->currentmode.current_width;
		mon->currentmode.native_height = mon->currentmode.current_height;
	}
#endif
}

static void update_gfxparams(struct AmigaMonitor *mon)
{
	struct picasso96_state_struct *state = &picasso96_state[mon->monitor_id];

	updatewinfsmode(mon->monitor_id, &currprefs);
#ifdef PICASSO96
	mon->currentmode.vsync = 0;
	if (mon->screen_is_picasso) {
		mon->currentmode.current_width =
			(int) (state->Width * currprefs.rtg_horiz_zoom_mult);
		mon->currentmode.current_height =
			(int) (state->Height * currprefs.rtg_vert_zoom_mult);
		currprefs.gfx_apmode[1].gfx_interlaced = false;
		if (currprefs.host_rtgvblankrate == 0) {
			currprefs.gfx_apmode[1].gfx_refreshrate =
				currprefs.gfx_apmode[0].gfx_refreshrate;
			if (currprefs.gfx_apmode[0].gfx_interlaced) {
				currprefs.gfx_apmode[1].gfx_refreshrate *= 2;
			}
		} else if (currprefs.host_rtgvblankrate < 0) {
			currprefs.gfx_apmode[1].gfx_refreshrate = 0;
		} else {
			currprefs.gfx_apmode[1].gfx_refreshrate =
				currprefs.host_rtgvblankrate;
		}
		if (currprefs.gfx_apmode[1].gfx_vsync)
			mon->currentmode.vsync = 1 + currprefs.gfx_apmode[1].gfx_vsyncmode;
	} else {
#endif
		mon->currentmode.current_width =
			currprefs.gfx_monitor[mon->monitor_id].gfx_size.width;
		mon->currentmode.current_height =
			currprefs.gfx_monitor[mon->monitor_id].gfx_size.height;
		if (currprefs.gfx_apmode[0].gfx_vsync)
			mon->currentmode.vsync = 1 + currprefs.gfx_apmode[0].gfx_vsyncmode;
#ifdef PICASSO96
	}
#endif
#if FORCE16BIT
	mon->currentmode.current_depth = 16;
#else
	mon->currentmode.current_depth = currprefs.color_mode < 5 ? 16 : 32;
#endif
	if (mon->screen_is_picasso && canmatchdepth() && isfullscreen() > 0) {
		int pbits = state->BytesPerPixel * 8;
		if (pbits <= 8) {
			if (mon->currentmode.current_depth == 32)
				pbits = 32;
			else
				pbits = 16;
		}
		if (pbits == 24)
			pbits = 32;
		mon->currentmode.current_depth = pbits;
	}
	mon->currentmode.amiga_width = mon->currentmode.current_width;
	mon->currentmode.amiga_height = mon->currentmode.current_height;

	mon->scalepicasso = 0;
	if (mon->screen_is_picasso) {
		if (isfullscreen() < 0) {
			if ((currprefs.gf[1].gfx_filter_autoscale == RTG_MODE_CENTER ||
				 currprefs.gf[1].gfx_filter_autoscale == RTG_MODE_SCALE ||
				 currprefs.host_rtgallowscaling) &&
				(state->Width != mon->currentmode.native_width ||
				 state->Height != mon->currentmode.native_height))
				mon->scalepicasso = 1;
			if (currprefs.gf[1].gfx_filter_autoscale == RTG_MODE_CENTER)
				mon->scalepicasso = currprefs.gf[1].gfx_filter_autoscale;
			if (!mon->scalepicasso && currprefs.host_rtgscaleaspectratio)
				mon->scalepicasso = -1;
		} else if (isfullscreen() > 0) {
			if (!canmatchdepth()) {  // can't scale to different color depth
				if (mon->currentmode.native_width > state->Width &&
					mon->currentmode.native_height > state->Height) {
					if (currprefs.gf[1].gfx_filter_autoscale)
						mon->scalepicasso = 1;
				}
				if (currprefs.gf[1].gfx_filter_autoscale == RTG_MODE_CENTER)
					mon->scalepicasso = currprefs.gf[1].gfx_filter_autoscale;
				if (!mon->scalepicasso && currprefs.host_rtgscaleaspectratio)
					mon->scalepicasso = -1;
			}
		} else if (isfullscreen() == 0) {
			if (currprefs.gf[1].gfx_filter_autoscale ==
				RTG_MODE_INTEGER_SCALE) {
				mon->scalepicasso = RTG_MODE_INTEGER_SCALE;
				mon->currentmode.current_width =
					currprefs.gfx_monitor[mon->monitor_id].gfx_size.width;
				mon->currentmode.current_height =
					currprefs.gfx_monitor[mon->monitor_id].gfx_size.height;
			} else if (currprefs.gf[1].gfx_filter_autoscale ==
					   RTG_MODE_CENTER) {
				if (currprefs.gfx_monitor[mon->monitor_id].gfx_size.width <
						state->Width ||
					currprefs.gfx_monitor[mon->monitor_id].gfx_size.height <
						state->Height) {
					if (!currprefs.host_rtgallowscaling) {
						;
					} else if (currprefs.host_rtgscaleaspectratio) {
						mon->scalepicasso = -1;
						mon->currentmode.current_width =
							currprefs.gfx_monitor[mon->monitor_id]
								.gfx_size.width;
						mon->currentmode.current_height =
							currprefs.gfx_monitor[mon->monitor_id]
								.gfx_size.height;
					}
				} else {
					mon->scalepicasso = 2;
					mon->currentmode.current_width =
						currprefs.gfx_monitor[mon->monitor_id].gfx_size.width;
					mon->currentmode.current_height =
						currprefs.gfx_monitor[mon->monitor_id].gfx_size.height;
				}
			} else if (currprefs.gf[1].gfx_filter_autoscale ==
					   RTG_MODE_SCALE) {
				if (currprefs.gfx_monitor[mon->monitor_id].gfx_size.width >
						state->Width ||
					currprefs.gfx_monitor[mon->monitor_id].gfx_size.height >
						state->Height)
					mon->scalepicasso = 1;
				if ((currprefs.gfx_monitor[mon->monitor_id].gfx_size.width !=
						 state->Width ||
					 currprefs.gfx_monitor[mon->monitor_id].gfx_size.height !=
						 state->Height) &&
					currprefs.host_rtgallowscaling) {
					mon->scalepicasso = 1;
				} else if (currprefs.gfx_monitor[mon->monitor_id]
								   .gfx_size.width < state->Width ||
						   currprefs.gfx_monitor[mon->monitor_id]
								   .gfx_size.height < state->Height) {
					// no always scaling and smaller? Back to normal size and
					// set new configured max size
					mon->currentmode.current_width =
						changed_prefs.gfx_monitor[mon->monitor_id]
							.gfx_size_win.width = state->Width;
					mon->currentmode.current_height =
						changed_prefs.gfx_monitor[mon->monitor_id]
							.gfx_size_win.height = state->Height;
				} else if (currprefs.gfx_monitor[mon->monitor_id]
								   .gfx_size.width == state->Width ||
						   currprefs.gfx_monitor[mon->monitor_id]
								   .gfx_size.height == state->Height) {
					;
				} else if (!mon->scalepicasso &&
						   currprefs.host_rtgscaleaspectratio) {
					mon->scalepicasso = -1;
				}
			} else {
				if ((currprefs.gfx_monitor[mon->monitor_id].gfx_size.width !=
						 state->Width ||
					 currprefs.gfx_monitor[mon->monitor_id].gfx_size.height !=
						 state->Height) &&
					currprefs.host_rtgallowscaling)
					mon->scalepicasso = 1;
				if (!mon->scalepicasso && currprefs.host_rtgscaleaspectratio)
					mon->scalepicasso = -1;
			}
		}

		if (mon->scalepicasso > 0 &&
			(currprefs.gfx_monitor[mon->monitor_id].gfx_size.width !=
				 state->Width ||
			 currprefs.gfx_monitor[mon->monitor_id].gfx_size.height !=
				 state->Height)) {
			mon->currentmode.current_width =
				currprefs.gfx_monitor[mon->monitor_id].gfx_size.width;
			mon->currentmode.current_height =
				currprefs.gfx_monitor[mon->monitor_id].gfx_size.height;
		}
	}
}

static void DirectDraw_Release()
{
}

static bool DirectDraw_Start()
{
	return 1;
}

static int open_windows(struct AmigaMonitor *mon,
						bool mousecapture,
						bool started)
{
#ifdef FSUAE
	uae_fsvideo_log("open_windows\n");
#endif
	bool recapture = false;
	int ret;
#if 0
	mon->screen_is_initialized = 0;
#endif

	updatewinfsmode(mon->monitor_id, &currprefs);
#if 1
	int init_round = 0;
	ret = -2;
	do {
		if (ret < -1) {
			updatemodes(mon);
			update_gfxparams(mon);
		}
		ret = doInit(mon);
		init_round++;
		if (ret < -9) {
			DirectDraw_Release();
			if (!DirectDraw_Start())
				return 0;
		}
	} while (ret < 0);

	if (!ret) {
		DirectDraw_Release();
		return ret;
	}
#endif
	return ret;
}

void graphics_reset(bool force)
{
	UAE_LOG_STUB("force=%d", force);
}

int check_prefs_changed_gfx(void)
{
	// write_log("check_prefs_changed_gfx\n");
	return 0;
}

static int red_bits, green_bits, blue_bits, alpha_bits;
static int red_shift, green_shift, blue_shift, alpha_shift;
static int alpha;

void init_colors(int monid)
{
	struct AmigaMonitor *mon = &AMonitors[monid];
	/* init colors */
#ifdef FSUAE
	uae_fsvideo_log("init_colors\n");

	if (g_amiga_video_format == AMIGA_VIDEO_FORMAT_R5G6B5) {
		currprefs.color_mode = 2;
		red_bits = uae_bits_in_mask(R5G6B5_MASK_R);
		red_shift = uae_mask_shift(R5G6B5_MASK_R);
		green_bits = uae_bits_in_mask(R5G6B5_MASK_G);
		green_shift = uae_mask_shift(R5G6B5_MASK_G);
		blue_bits = uae_bits_in_mask(R5G6B5_MASK_B);
		blue_shift = uae_mask_shift(R5G6B5_MASK_B);
		alpha_bits = 0;
		alpha_shift = 0;
	} else if (g_amiga_video_format == AMIGA_VIDEO_FORMAT_R5G5B5A1) {
		currprefs.color_mode = 2;
		red_bits = uae_bits_in_mask(R5G5B5A1_MASK_R);
		red_shift = uae_mask_shift(R5G5B5A1_MASK_R);
		green_bits = uae_bits_in_mask(R5G5B5A1_MASK_G);
		green_shift = uae_mask_shift(R5G5B5A1_MASK_G);
		blue_bits = uae_bits_in_mask(R5G5B5A1_MASK_B);
		blue_shift = uae_mask_shift(R5G5B5A1_MASK_B);
		alpha_bits = uae_bits_in_mask(R5G5B5A1_MASK_A);
		alpha_shift = uae_mask_shift(R5G5B5A1_MASK_A);
	} else {  // RGBA or BGRA
		currprefs.color_mode = 5;
		if (g_amiga_video_format == AMIGA_VIDEO_FORMAT_RGBA) {
			red_bits = uae_bits_in_mask(RGBA_MASK_R);
			red_shift = uae_mask_shift(RGBA_MASK_R);
			blue_bits = uae_bits_in_mask(RGBA_MASK_B);
			blue_shift = uae_mask_shift(RGBA_MASK_B);
		} else {  // BGRA
			red_bits = uae_bits_in_mask(RGBA_MASK_B);
			red_shift = uae_mask_shift(RGBA_MASK_B);
			blue_bits = uae_bits_in_mask(RGBA_MASK_R);
			blue_shift = uae_mask_shift(RGBA_MASK_R);
		}
		green_bits = uae_bits_in_mask(RGBA_MASK_G);
		green_shift = uae_mask_shift(RGBA_MASK_G);
		alpha_bits = uae_bits_in_mask(RGBA_MASK_A);
		alpha_shift = uae_mask_shift(RGBA_MASK_A);
	}

	// bool use_yuv = false;
	// alloc_colors64k(monid, g_red_bits, g_green_bits, g_blue_bits,
	// g_red_shift, 		g_green_shift, g_blue_shift, 0, 0, 0, 0,
	// use_yuv);

#else
	if (mon->currentmode.flags & DM_D3D) {
		D3D_getpixelformat(mon->currentmode.current_depth,
						   &red_bits,
						   &green_bits,
						   &blue_bits,
						   &red_shift,
						   &green_shift,
						   &blue_shift,
						   &alpha_bits,
						   &alpha_shift,
						   &alpha);
	} else {
		red_bits = bits_in_mask(DirectDraw_GetPixelFormatBitMask(red_mask));
		green_bits =
			bits_in_mask(DirectDraw_GetPixelFormatBitMask(green_mask));
		blue_bits = bits_in_mask(DirectDraw_GetPixelFormatBitMask(blue_mask));
		red_shift = mask_shift(DirectDraw_GetPixelFormatBitMask(red_mask));
		green_shift = mask_shift(DirectDraw_GetPixelFormatBitMask(green_mask));
		blue_shift = mask_shift(DirectDraw_GetPixelFormatBitMask(blue_mask));
		alpha_bits = 0;
		alpha_shift = 0;
	}

	if (!(mon->currentmode.flags & (DM_D3D))) {
		if (mon->currentmode.current_depth != mon->currentmode.native_depth) {
			if (mon->currentmode.current_depth == 16) {
				red_bits = 5;
				green_bits = 6;
				blue_bits = 5;
				red_shift = 11;
				green_shift = 5;
				blue_shift = 0;
			} else {
				red_bits = green_bits = blue_bits = 8;
				red_shift = 16;
				green_shift = 8;
				blue_shift = 0;
			}
		}
	}
#endif
#ifdef GFXFILTER
	alloc_colors64k(monid,
					red_bits,
					green_bits,
					blue_bits,
					red_shift,
					green_shift,
					blue_shift,
					alpha_bits,
					alpha_shift,
					alpha,
					0,
					mon->usedfilter && mon->usedfilter->yuv);
#else
	alloc_colors64k(monid,
					red_bits,
					green_bits,
					blue_bits,
					red_shift,
					green_shift,
					blue_shift,
					alpha_bits,
					alpha_shift,
					alpha,
					0,
					0);
#endif
	notice_new_xcolors();
#ifdef FSUAE
	//
#else
#ifdef GFXFILTER
	S2X_configure(monid,
				  red_bits,
				  green_bits,
				  blue_bits,
				  red_shift,
				  green_shift,
				  blue_shift);
#endif
#ifdef AVIOUTPUT
	AVIOutput_RGBinfo(red_bits,
					  green_bits,
					  blue_bits,
					  alpha_bits,
					  red_shift,
					  green_shift,
					  blue_shift,
					  alpha_shift);
#endif
	Screenshot_RGBinfo(red_bits,
					   green_bits,
					   blue_bits,
					   alpha_bits,
					   red_shift,
					   green_shift,
					   blue_shift,
					   alpha_shift);
#endif
}

int picasso_palette(struct MyCLUTEntry *CLUT, uae_u32 *clut)
{
	int changed = 0;

	for (int i = 0; i < 256; i++) {
		int r = CLUT[i].Red;
		int g = CLUT[i].Green;
		int b = CLUT[i].Blue;
		uae_u32 v = (doMask256(r, red_bits, red_shift) |
					 doMask256(g, green_bits, green_shift) |
					 doMask256(b, blue_bits, blue_shift)) |
					doMask256(0xff, alpha_bits, alpha_shift);
		if (v != clut[i]) {
			// write_log (_T("%d:%08x\n"), i, v);
			clut[i] = v;
			changed = 1;
		}
	}
	return changed;
}

static void open_screen(struct AmigaMonitor *mon)
{
	STUB("");
	close_windows(mon);
	open_windows(mon, true, true);
}

bool vsync_switchmode(int monid, int hz)
{
	STUB("monid=%d mhz=%d", monid, hz);
	return 0;
}

void vsync_clear(void)
{
	// vsync_active = false;
}

// FIXME
int vsync_isdone(frame_time_t *dt)
{
	if (isvsync() == 0)
		return -1;
	// if (dt)
	//	*dt = wait_vblank_timestamp;
	// return vsync_active ? 1 : 0;
	return 1;
	// FIXME ??
	// return vblank_found_chipset || dooddevenskip;
}

static int modeswitchneeded(struct AmigaMonitor *mon,
							struct winuae_currentmode *wc)
{
	return 0;
}

void gfx_set_picasso_state(int monid, int on)
{
#ifdef FSUAE
	uae_log(_T("gfx_set_picasso_state monid=%d on=%d\n"), monid, on);
	// uae_fsvideo.picasso_on = (on != 0);
#endif
	struct AmigaMonitor *mon = &AMonitors[monid];
	struct winuae_currentmode wc;
	struct apmode *newmode, *oldmode;
	struct gfx_filterdata *newf, *oldf;
	int mode;

	if (mon->screen_is_picasso == on)
		return;
	mon->screen_is_picasso = on;
	// rp_rtg_switch ();
	memcpy(&wc, &mon->currentmode, sizeof(wc));

	newmode = &currprefs.gfx_apmode[on ? 1 : 0];
	oldmode = &currprefs.gfx_apmode[on ? 0 : 1];

	newf = &currprefs.gf[on ? 1 : 0];
	oldf = &currprefs.gf[on ? 0 : 1];

	updatemodes(mon);
	update_gfxparams(mon);
	clearscreen();

#ifdef FSUAE
#else
	// if filter changes, need to reset
	mode = 0;
	if (newf->gfx_filter != oldf->gfx_filter)
		mode = -1;
	for (int i = 0; i <= 2 * MAX_FILTERSHADERS; i++) {
		if (_tcscmp(newf->gfx_filtershader[i], oldf->gfx_filtershader[i]))
			mode = -1;
		if (_tcscmp(newf->gfx_filtermask[i], oldf->gfx_filtermask[i]))
			mode = -1;
	}
	// if screen parameter changes, need to reopen window
	if (newmode->gfx_fullscreen != oldmode->gfx_fullscreen ||
		(newmode->gfx_fullscreen &&
		 (newmode->gfx_backbuffers != oldmode->gfx_backbuffers ||
		  newmode->gfx_display != oldmode->gfx_display ||
		  newmode->gfx_refreshrate != oldmode->gfx_refreshrate ||
		  newmode->gfx_strobo != oldmode->gfx_strobo ||
		  newmode->gfx_vflip != oldmode->gfx_vflip ||
		  newmode->gfx_vsync != oldmode->gfx_vsync))) {
		mode = 1;
	}
	if (mode <= 0) {
		int m = modeswitchneeded(mon, &wc);
		if (m > 0)
			mode = m;
		if (m < 0 && !mode)
			mode = m;
		if (!mode)
			goto end;
	}
	if (mode < 0) {
		open_windows(mon, true, true);
	} else {
		open_screen(mon);  // reopen everything
	}
end:
#ifdef RETROPLATFORM
	rp_set_hwnd(mon->hAmigaWnd);
#endif
#endif
}

void gfx_set_picasso_modeinfo(int monid, RGBFTYPE rgbfmt)
{
	struct AmigaMonitor *mon = &AMonitors[monid];
	int need;
#ifdef DEBUG_PICASSO96
	write_log(
		_T("gfx_set_picasso_modeinfo rgbfmt=%d mon->screen_is_picasso=%d\n"),
		rgbfmt,
		mon->screen_is_picasso);
#endif

#ifdef DEBUG_PICASSO96
	if (!mon->screen_is_picasso) {
		uae_log("!mon->screen_is_picasso, RETURNING\n");
	}
#endif

	if (!mon->screen_is_picasso)
		return;

#ifdef FSUAE
	uae_fsvideo.picasso_format = rgbfmt;

#ifdef DEBUG_PICASSO96
	write_log("====================== rgbfmt = %d\n ===============\n",
			  uae_fsvideo.picasso_format);
#endif

	// FIXME: Clean up mess

	struct picasso_vidbuf_description *vidinfo = &picasso_vidinfo[monid];
	write_log("gfx_set_picasso_modeinfo %dx%d:%d rgbfmt=%d/%d\n",
			  vidinfo->width,
			  vidinfo->height,
			  vidinfo->depth,
			  vidinfo->selected_rgbformat,
			  rgbfmt);
#if 1
	uae_fsvideo.picasso_width = vidinfo->width;
	uae_fsvideo.picasso_height = vidinfo->height;
	uae_fsvideo.picasso_depth = vidinfo->depth;
	uae_fsvideo.picasso_format = vidinfo->selected_rgbformat;
/*
		uae_fsvideo.picasso_width = picasso96_state_uaegfx.Width;
		uae_fsvideo.picasso_height = picasso96_state_uaegfx.Height;
		uae_fsvideo.picasso_depth = picasso96_state_uaegfx.GC_Depth;
		uae_fsvideo.picasso_format = picasso96_state_uaegfx.RGBFormat;
		*/
/*
		if((picasso_vidinfo.width == ) &&
				(picasso_vidinfo.height == ) &&
				(picasso_vidinfo.depth == ( >> 3)) &&
				(picasso_vidinfo.selected_rgbformat == ))
				*/
#else
	uae_fsvideo.picasso_width = w;
	uae_fsvideo.picasso_height = h;
	uae_fsvideo.picasso_depth = depth;
	uae_fsvideo.picasso_format = rgbfmt;
#endif
#endif  // FSUAE

	clearscreen();
	gfx_set_picasso_colors(monid, rgbfmt);
	updatemodes(mon);
	need = modeswitchneeded(mon, &mon->currentmode);
	update_gfxparams(mon);
	if (need > 0) {
		open_screen(mon);
	} else if (need < 0) {
		open_windows(mon, true, true);
	}
#ifdef RETROPLATFORM
	rp_set_hwnd(mon->hAmigaWnd);
#endif

#ifdef FSUAE
	// register largest width seen, so render buffers can be adjusted if
	// necessary
	if (uae_fsvideo.picasso_width > g_largest_width) {
		g_largest_width = uae_fsvideo.picasso_width;
	}
	if (uae_fsvideo.picasso_height > g_largest_height) {
		g_largest_height = uae_fsvideo.picasso_height;
	}
	grow_render_buffer(g_largest_width, g_largest_height);

	vidinfo->width = uae_fsvideo.picasso_width;
	vidinfo->height = uae_fsvideo.picasso_height;
#endif
}

void gfx_set_picasso_colors(int monid, RGBFTYPE rgbfmt)
{
#ifdef FSUAE
#ifdef DEBUG_PICASSO96
	uae_p96_log(
		_T("gfx_set_picasso_colors monid=%d rgbfmt=%d\n"), monid, rgbfmt);
#endif
#endif
	alloc_colors_picasso(red_bits,
						 green_bits,
						 blue_bits,
						 red_shift,
						 green_shift,
						 blue_shift,
						 rgbfmt,
						 p96_rgbx16);
}

// ---------------------------------------------------------------------------

static void gfxmode_reset(int monid)
{
	struct amigadisplay *ad = &adisplays[monid];
	struct uae_filter **usedfilter = &AMonitors[monid].usedfilter;

#ifdef GFXFILTER
	*usedfilter = NULL;
	if (currprefs.gf[ad->picasso_on].gfx_filter > 0) {
		int i = 0;
		while (uaefilters[i].name) {
			if (uaefilters[i].type ==
				currprefs.gf[ad->picasso_on].gfx_filter) {
				*usedfilter = &uaefilters[i];
				break;
			}
			i++;
		}
	}
#endif
}

int machdep_init(void)
{
	for (int i = 0; i < MAX_AMIGAMONITORS; i++) {
		struct AmigaMonitor *mon = &AMonitors[i];
		struct amigadisplay *ad = &adisplays[i];
		mon->monitor_id = i;
		ad->picasso_requested_on = 0;
		ad->picasso_on = 0;
		mon->screen_is_picasso = 0;
		memset(&mon->currentmode, 0, sizeof(*&mon->currentmode));
	}
#ifdef LOGITECHLCD
	lcd_open();
#endif
#ifdef FSUAE
	//
#else
	systray (hHiddenWnd, FALSE);
#endif
	return 1;
}

// ---------------------------------------------------------------------------

void machdep_free(void)
{
#ifdef LOGITECHLCD
	lcd_close();
#endif
}

// ---------------------------------------------------------------------------

int graphics_init(bool mousecapture)
{
#ifdef FSUAE
	uae_fsvideo_log("graphics_init\n");

	int monid = 0;
	struct AmigaMonitor *mon = &AMonitors[monid];
	struct amigadisplay *ad = &adisplays[monid];
	struct vidbuf_description *avidinfo = &adisplays[0].gfxvidinfo;

	// FIXME: perhaps modify so custom_limits defaults to -1, -1, -1, -1
	set_custom_limits(-1, -1, -1, -1);
	// set_custom_limits (100, 100, 100, 100);

	if (fsemu) {
		// not using line info
	} else {
		memset(g_renderdata.line, 0, AMIGA_MAX_LINES);
	}

	// FIXME: ??
	// avidinfo->maxblocklines = 0;

	// FIXME: Some of the following code can be removed?

	avidinfo->drawbuffer.emergmem = 0;
	avidinfo->drawbuffer.linemem = 0;

#if 0
	if (fsemu) {

	} else {
		// old code
		avidinfo->drawbuffer.pixbytes = g_amiga_video_bpp;
		avidinfo->drawbuffer.rowbytes = AMIGA_WIDTH * g_amiga_video_bpp;
		avidinfo->drawbuffer.height_allocated = AMIGA_HEIGHT;
		avidinfo->drawbuffer.inheight = AMIGA_HEIGHT;
		avidinfo->drawbuffer.outheight = AMIGA_HEIGHT;
		avidinfo->drawbuffer.width_allocated = AMIGA_WIDTH;
		avidinfo->drawbuffer.inwidth = AMIGA_WIDTH;
		avidinfo->drawbuffer.outwidth = AMIGA_WIDTH;
	}
#endif

	// gfxvidinfo.flush_block = libamiga_flush_block;
	// gfxvidinfo.flush_screen = libamiga_flush_screen;
	// SDL_SetColors (display, arSDLColors, 0, 256);
	write_log("calling reset_drawing\n");

	// reset_drawing resets custom limits
	reset_drawing();
	// set_custom_limits (100, 100, 100, 100);
	// FIXME: No need? Will be called later?
	init_colors(monid);

	// write_log("FIXME: NOT USING VSYNC TRICK\n");
	//  Trick UAE into sending believing we are in vsync / fullscreen
	//  so a flush command is sent for each frame update in do_flush_screen.

	if (currprefs.m68k_speed == -1) {
		// FIXME: Enable full vsync for fsemu!
		write_log("currprefs.m68k_speed is -1, not allowing full sync\n");
	} else {
		// currprefs.gfx_apmode[0].gfx_fullscreen = GFX_FULLSCREEN;
		currprefs.gfx_apmode[0].gfx_vsync = 1;
		// currprefs.gfx_apmode[0].gfx_vsync = 0;
	}

	// currprefs.gfx_apmode[0].gfx_fullscreen = GFX_FULLSCREEN;
	// currprefs.gfx_apmode[0].gfx_vsync = 1;

	// currprefs.gfx_apmode[0].gfx_vsyncmode = 1;
	// currprefs.gfx_apmode[1].gfx_fullscreen = GFX_FULLSCREEN;
	// currprefs.gfx_apmode[1].gfx_vsync = 1;

	// amiga_set_option("gfx_vsync", "true");
	// amiga_set_option("gfx_vsyncmode", "busywait");

	if (fsemu) {
		uae_fsvideo_log("Telling UAE that we are not using vsync\n");
		currprefs.gfx_apmode[0].gfx_vsync = 0;
		currprefs.gfx_apmode[1].gfx_vsync = 0;
	}
#else
	systray(hHiddenWnd, TRUE);
	systray(hHiddenWnd, FALSE);
	d3d_select(&currprefs);
#endif
	gfxmode_reset(0);
	if (open_windows(&AMonitors[0], mousecapture, false)) {
		if (currprefs.monitoremu_mon > 0 && currprefs.monitoremu) {
			gfxmode_reset(currprefs.monitoremu_mon);
			open_windows(
				&AMonitors[currprefs.monitoremu_mon], mousecapture, false);
		}
		return true;
	}
	return false;
}

int graphics_setup(void)
{
#ifdef FSUAE
	write_log("graphics_setup\n");
#else
	if (!screen_cs_allocated) {
		InitializeCriticalSection(&screen_cs);
		screen_cs_allocated = true;
	}
#endif
#ifdef PICASSO96
	InitPicasso96(0);
#endif
	return 1;
}

void graphics_leave(void)
{
	for (int i = 0; i < MAX_AMIGAMONITORS; i++) {
		close_windows(&AMonitors[i]);
	}
}

void close_windows(struct AmigaMonitor *mon)
{
#ifdef FSUAE
	UAE_LOG_STUB("");
#else
	struct vidbuf_description *avidinfo =
		&adisplays[mon->monitor_id].gfxvidinfo;

	setDwmEnableMMCSS(FALSE);
	reset_sound();
#if defined(GFXFILTER)
	S2X_free(mon->monitor_id);
#endif
	freevidbuffer(mon->monitor_id, &avidinfo->drawbuffer);
	freevidbuffer(mon->monitor_id, &avidinfo->tempbuffer);
	DirectDraw_Release();
	close_hwnds(mon);
#endif
}

float target_getcurrentvblankrate(int monid)
{
	UAE_LOG_STUB("");
	if (remembered_vblank) {
		return remembered_vblank;
	}
	return 50;
}

static int oldtex_w, oldtex_h, oldtex_rtg;

static BOOL doInit(struct AmigaMonitor *mon)
{
#ifdef FSUAE
	uae_fsvideo_log("doInit monitor id %d\n", mon->monitor_id);
#endif
	int tmp_depth;
	int ret = 0;

	struct vidbuf_description *avidinfo =
		&adisplays[mon->monitor_id].gfxvidinfo;
	struct amigadisplay *ad = &adisplays[mon->monitor_id];

	gfxmode_reset(mon->monitor_id);
	freevidbuffer(mon->monitor_id, &avidinfo->drawbuffer);
	freevidbuffer(mon->monitor_id, &avidinfo->tempbuffer);

	for (;;) {
		updatemodes(mon);
		mon->currentmode.native_depth = 0;
		tmp_depth = mon->currentmode.current_depth;

#ifdef FSUAE

		mon->currentmode.current_width = AMIGA_WIDTH / 2;
		mon->currentmode.current_height = AMIGA_HEIGHT / 2;
		mon->currentmode.native_depth = g_amiga_video_bpp * 8;
		mon->currentmode.current_depth = g_amiga_video_bpp * 8;
		mon->currentmode.pitch = AMIGA_WIDTH * g_amiga_video_bpp;

#else
		if (mon->currentmode.flags & DM_W_FULLSCREEN) {
			RECT rc = getdisplay(&currprefs, mon->monitor_id)->rect;
			mon->currentmode.native_width = rc.right - rc.left;
			mon->currentmode.native_height = rc.bottom - rc.top;
		}

		if (isfullscreen() <= 0 && !(mon->currentmode.flags & (DM_D3D))) {
			mon->currentmode.current_depth = DirectDraw_GetCurrentDepth();
			updatemodes(mon);
		}
		if (!(mon->currentmode.flags & (DM_D3D)) &&
			DirectDraw_GetCurrentDepth() == mon->currentmode.current_depth) {
			updatemodes(mon);
		}
		if (!create_windows(mon))
			goto oops;
#endif
#ifdef PICASSO96
		if (mon->screen_is_picasso) {
			break;
		} else {
#endif
			struct uae_filter *usedfilter = mon->usedfilter;
			mon->currentmode.native_depth = mon->currentmode.current_depth;

			if (currprefs.gfx_resolution > avidinfo->gfx_resolution_reserved)
				avidinfo->gfx_resolution_reserved = currprefs.gfx_resolution;
			if (currprefs.gfx_vresolution > avidinfo->gfx_vresolution_reserved)
				avidinfo->gfx_vresolution_reserved = currprefs.gfx_vresolution;

			// gfxvidinfo.drawbuffer.gfx_resolution_reserved = RES_SUPERHIRES;

#ifdef FSUAE
			avidinfo->drawbuffer.pixbytes = g_amiga_video_bpp;
			avidinfo->drawbuffer.rowbytes = AMIGA_WIDTH * g_amiga_video_bpp;
			avidinfo->drawbuffer.height_allocated = AMIGA_HEIGHT;
			// avidinfo->drawbuffer.inheight = AMIGA_HEIGHT / 2;
			// avidinfo->drawbuffer.outheight = AMIGA_HEIGHT / 2;
			avidinfo->drawbuffer.width_allocated = AMIGA_WIDTH;
			// avidinfo->drawbuffer.inwidth = AMIGA_WIDTH / 2;
			// avidinfo->drawbuffer.outwidth = AMIGA_WIDTH / 2;
#endif

#if 0  // defined (GFXFILTER)
			if (mon->currentmode.flags & (DM_D3D | DM_SWSCALE)) {
				if (!currprefs.gfx_autoresolution) {
					mon->currentmode.amiga_width = AMIGA_WIDTH_MAX << currprefs.gfx_resolution;
					mon->currentmode.amiga_height = AMIGA_HEIGHT_MAX << currprefs.gfx_vresolution;
				} else {
					mon->currentmode.amiga_width = AMIGA_WIDTH_MAX << avidinfo->gfx_resolution_reserved;
					mon->currentmode.amiga_height = AMIGA_HEIGHT_MAX << avidinfo->gfx_vresolution_reserved;
				}
				if (avidinfo->gfx_resolution_reserved == RES_SUPERHIRES)
					mon->currentmode.amiga_height *= 2;
				if (mon->currentmode.amiga_height > 1280)
					mon->currentmode.amiga_height = 1280;

				avidinfo->drawbuffer.inwidth = avidinfo->drawbuffer.outwidth = mon->currentmode.amiga_width;
				avidinfo->drawbuffer.inheight = avidinfo->drawbuffer.outheight = mon->currentmode.amiga_height;

				if (usedfilter) {
					if ((usedfilter->flags & (UAE_FILTER_MODE_16 | UAE_FILTER_MODE_32)) == (UAE_FILTER_MODE_16 | UAE_FILTER_MODE_32)) {
						mon->currentmode.current_depth = mon->currentmode.native_depth;
					} else {
						mon->currentmode.current_depth = (usedfilter->flags & UAE_FILTER_MODE_32) ? 32 : 16;
					}
				}
				mon->currentmode.pitch = mon->currentmode.amiga_width * mon->currentmode.current_depth >> 3;
			}
			else
#endif
			{
				mon->currentmode.amiga_width = mon->currentmode.current_width;
				mon->currentmode.amiga_height =
					mon->currentmode.current_height;
			}
			avidinfo->drawbuffer.pixbytes =
				mon->currentmode.current_depth >> 3;
			avidinfo->drawbuffer.bufmem = NULL;
			avidinfo->drawbuffer.linemem = NULL;
			avidinfo->drawbuffer.rowbytes = mon->currentmode.pitch;
			break;
#ifdef PICASSO96
		}
#endif
	}

#ifdef FSUAE
#else

#ifdef PICASSO96
	struct picasso_vidbuf_description *vidinfo =
		&picasso_vidinfo[mon->monitor_id];
	vidinfo->rowbytes = 0;
	vidinfo->pixbytes = mon->currentmode.current_depth / 8;
	vidinfo->rgbformat = 0;
	vidinfo->extra_mem = 1;
	vidinfo->height = mon->currentmode.current_height;
	vidinfo->width = mon->currentmode.current_width;
	vidinfo->depth = mon->currentmode.current_depth;
	vidinfo->offset = 0;
#endif
	if (!scrlinebuf)
		scrlinebuf = xmalloc(uae_u8, max_uae_width * g_amiga_video_bpp);
#endif

	mon->screen_is_initialized = 1;

	return 1;

oops:
	close_hwnds(mon);
	return ret;
}

bool target_graphics_buffer_update(int monid)
{
#ifdef FSUAE_XXX
	if (fsemu) {
		//
	} else {
		write_log("target_graphics_buffer_update - clearing buffer\n");
		memset(g_renderdata.pixels,
			   0,
			   AMIGA_WIDTH * AMIGA_HEIGHT * g_amiga_video_bpp);
		memset(g_renderdata.line, 0, AMIGA_MAX_LINES);
	}
#endif

	struct AmigaMonitor *mon = &AMonitors[monid];
	struct picasso_vidbuf_description *vidinfo = &picasso_vidinfo[monid];
	struct vidbuf_description *avidinfo = &adisplays[0].gfxvidinfo;
	struct picasso96_state_struct *state = &picasso96_state[monid];

	static bool graphicsbuffer_retry;
	int w, h;

	graphicsbuffer_retry = false;
	if (mon->screen_is_picasso) {
		w = state->Width > vidinfo->width ? state->Width : vidinfo->width;
		h = state->Height > vidinfo->height ? state->Height : vidinfo->height;
#ifdef FSUAE
		w = state->Width;
		h = state->Height;
		vidinfo->width = w;
		vidinfo->height = w;
		uae_fsvideo.picasso_width = w;
		uae_fsvideo.picasso_height = h;
#endif
	} else {
		struct vidbuffer *vb = avidinfo->drawbuffer.tempbufferinuse
								   ? &avidinfo->tempbuffer
								   : &avidinfo->drawbuffer;
		avidinfo->outbuffer = vb;
		w = vb->outwidth;
		h = vb->outheight;
		uae_log("draw outwidth/height = %dx%d\n", w, h);
	}

	if (oldtex_w == w && oldtex_h == h && oldtex_rtg == mon->screen_is_picasso)
		return false;

	if (!w || !h) {
		oldtex_w = w;
		oldtex_h = h;
		oldtex_rtg = mon->screen_is_picasso;
		return false;
	}

#if 0
	S2X_free(mon->monitor_id);
	if (mon->currentmode.flags & DM_D3D) {
		if (!D3D_alloctexture(mon->monitor_id, w, h)) {
			graphicsbuffer_retry = true;
			return false;
		}
	} else {
		DirectDraw_ClearSurface (NULL);
	}
#endif

	oldtex_w = w;
	oldtex_h = h;
	oldtex_rtg = mon->screen_is_picasso;

	write_log(_T("Buffer size (%d*%d) %s\n"),
			  w,
			  h,
			  mon->screen_is_picasso ? _T("RTG") : _T("Native"));
#if 0
	if ((mon->currentmode.flags & DM_SWSCALE) && !mon->screen_is_picasso) {
		if (!S2X_init(mon->monitor_id, mon->currentmode.native_width, mon->currentmode.native_height, mon->currentmode.native_depth))
			return false;
	}
#endif
	return true;
}

void updatewinfsmode(int monid, struct uae_prefs *p)
{
#ifdef FSUAE
	STUB("");
#else
	struct MultiDisplay *md;

	fixup_prefs_dimensions(p);
	if (isfullscreen_2(p) != 0) {
		p->gfx_monitor[monid].gfx_size = p->gfx_monitor[monid].gfx_size_fs;
	} else {
		p->gfx_monitor[monid].gfx_size = p->gfx_monitor[monid].gfx_size_win;
	}
	md = getdisplay(p, monid);
	set_config_changed();
#endif
}

int rtg_index = -1;

// -2 = default
// -1 = prev
// 0 = chipset
// 1..4 = rtg
// 5 = next

bool toggle_rtg(int monid, int mode)
{
#ifdef DEBUG_PICASSO96
	uae_log("toggle_rtg monid=%d mode=%d\n", monid, mode);
#endif
	struct amigadisplay *ad = &adisplays[monid];

	int old_index = rtg_index;

	if (monid > 0) {
		return true;
	}

	if (mode < -1 && rtg_index >= 0)
		return true;

	for (;;) {
		if (mode == -1) {
			rtg_index--;
		} else if (mode >= 0 && mode <= MAX_RTG_BOARDS) {
			rtg_index = mode - 1;
		} else {
			rtg_index++;
		}
		if (rtg_index >= MAX_RTG_BOARDS) {
			rtg_index = -1;
		} else if (rtg_index < -1) {
			rtg_index = MAX_RTG_BOARDS - 1;
		}
		if (rtg_index < 0) {
			if (ad->picasso_on) {
				gfxboard_rtg_disable(monid, old_index);
				ad->picasso_requested_on = false;
				// statusline_add_message(STATUSTYPE_DISPLAY, _T("Chipset
				// display"));
				set_config_changed();
				return false;
			}
			return false;
		}
		struct rtgboardconfig *r = &currprefs.rtgboards[rtg_index];
		if (r->rtgmem_size > 0 && r->monitor_id == monid) {
			if (r->rtgmem_type >= GFXBOARD_HARDWARE) {
				int idx =
					gfxboard_toggle(r->monitor_id, rtg_index, mode >= -1);
				if (idx >= 0) {
					rtg_index = idx;
					return true;
				}
				if (idx < -1) {
					rtg_index = -1;
					return false;
				}
			} else {
				gfxboard_toggle(r->monitor_id, -1, -1);
				if (mode < -1)
					return true;
				devices_unsafeperiod();
				gfxboard_rtg_disable(monid, old_index);
				// can always switch from RTG to custom
				if (ad->picasso_requested_on && ad->picasso_on) {
					ad->picasso_requested_on = false;
					rtg_index = -1;
					set_config_changed();
					return true;
				}
				if (ad->picasso_on)
					return false;
				// can only switch from custom to RTG if there is some mode
				// active
				if (picasso_is_active(r->monitor_id)) {
					picasso_enablescreen(r->monitor_id, 1);
					ad->picasso_requested_on = true;
					// statusline_add_message(STATUSTYPE_DISPLAY, _T("RTG %d:
					// %s"), rtg_index + 1, _T("UAEGFX"));
					set_config_changed();
					return true;
				}
			}
		}
		if (mode >= 0 && mode <= MAX_RTG_BOARDS) {
			rtg_index = old_index;
			return false;
		}
	}
	return false;

#if 0
		if (mode == 0) {
				if (!picasso_on)
						return false;
		} else if (mode > 0) {
				if (picasso_on)
						return false;
		}
		if (currprefs.rtgmem_type >= GFXBOARD_HARDWARE) {
				return gfxboard_toggle (mode);
		} else {
				// can always switch from RTG to custom
				if (picasso_requested_on && picasso_on) {
						picasso_requested_on = false;
						return true;
				}
				if (picasso_on)
						return false;
				// can only switch from custom to RTG if there is some mode act$
				if (picasso_is_active ()) {
						picasso_requested_on = true;
						return true;
				}
		}
#endif
	return false;
}

void close_rtg(int monid)
{
	STUB("");
}

void toggle_fullscreen(int monid, int mode)
{
	STUB("");
}

#endif

#include "fs/emu/layout.h"
#include "fs/emu/video.h"
#include "uae/fs.h"
#include <vector>

struct uae_fs_slice uae_fs_slice;

// How many rows of the picture make one line, for a pass chain: 2 when the core draws each line
// twice (gfx_vresolution VRES_DOUBLE), not an RTG screen and not interlaced; else 1. As the core's
// own line doubling (linedbl in drawing.cpp), a doublescanned mode (doublescan > 0, such as
// Productivity) draws each line once. Logged when it changes.
// REVIEW: The core's signal for an interlaced frame is interlace_seen (drawing.h), which
// check_interlace (custom.cpp) sets at the vertical blank once LOF has alternated for two fields
// (BPLCON0's LACE): it lags a frame or two behind a switch, so the frames between have the wrong
// rows per line. With progressive scanlines (gfx_pscanlines, off by default) the second row of a
// line is not a copy of the first, and the first is the one taken.
static int uae_fs_get_rows_per_line(struct AmigaMonitor *mon)
{
	static int logged_rows_per_line;
	int rows_per_line = 1;
	if (!mon->screen_is_picasso && currprefs.gfx_vresolution == VRES_DOUBLE &&
		interlace_seen <= 0 && doublescan <= 0) {
		rows_per_line = 2;
	}
	if (rows_per_line != logged_rows_per_line) {
		uae_fsvideo_log("Rows per line: %d (RTG %d, vresolution %d, interlace %d, doublescan %d)\n",
			rows_per_line, mon->screen_is_picasso, currprefs.gfx_vresolution, interlace_seen,
			doublescan);
		logged_rows_per_line = rows_per_line;
	}
	return rows_per_line;
}

// The monitor scaling mode's crop (fs/emu/layout.h): the knobs count hires pixels and lines from the
// standard screen area, PAL's 640x512 and NTSC's 640x400, and a size step takes a pixel or line off
// each side, so that the crop grows and shrinks about its centre. The crop is kept inside the frame
// (a crop that would reach past an edge is moved in). The top's monitor knobs
// (od-fs/Python/fsuae/monitorknobs.py) repeat the sizes.
// The core draws a standard screen (DIWSTRT $2C81) at (76, 38) in PAL and (76, 48) in NTSC, on
// every chipset, and the frame keeps the core's origin (measured, and checked by od-fs/tests/crop).
#define UAE_FS_STANDARD_X 76
#define UAE_FS_STANDARD_Y(ntsc) ((ntsc) ? 48 : 38)
#define UAE_FS_STANDARD_W 640
#define UAE_FS_STANDARD_H(ntsc) ((ntsc) ? 400 : 512)

static void uae_fs_get_monitor_crop(const fsemu_video_frame_t *frame, bool ntsc,
	const fsemu_layout_monitor_knobs_t *knobs, fsemu_rect_t *crop)
{
	const int standard_x = UAE_FS_STANDARD_X;
	const int standard_y = UAE_FS_STANDARD_Y(ntsc);
	const int standard_w = UAE_FS_STANDARD_W;
	const int standard_h = UAE_FS_STANDARD_H(ntsc);
	const int min_w = 64;
	const int min_h = 48;
	int w = SDL_clamp(standard_w - 2 * knobs->h_size, min_w, SDL_max(frame->width, min_w));
	int h = SDL_clamp(standard_h - 2 * knobs->v_size, min_h, SDL_max(frame->height, min_h));
	// Positive positions move the picture right and down, so the crop left and up.
	int x = standard_x + (standard_w - w) / 2 - knobs->h_position;
	int y = standard_y + (standard_h - h) / 2 - knobs->v_position;
	crop->x = SDL_clamp(x, 0, SDL_max(frame->width - w, 0));
	crop->y = SDL_clamp(y, 0, SDL_max(frame->height - h, 0));
	crop->w = w;
	crop->h = h;
}

// Merges uaegfx's hardware sprite into an RTG frame as the frame's patch (fs/emu/video.h): the
// picture's pixels under the sprite with the sprite's opaque pens drawn over them, uploaded over
// the picture before the frame is committed. video_memory itself is not changed, so nothing needs
// to be restored, and the next frame (posted whole) overwrites where the sprite was.
static void uae_fs_set_hardware_sprite_patch(fsemu_video_frame_t *frame)
{
	int x, y, width, height;
	const uae_u8 *pens;
	const uae_u32 *colours;
	if (frame->depth != 32 ||
		!picasso_get_hardware_sprite(&x, &y, &width, &height, &pens, &colours)) {
		return;
	}
	SDL_Rect sprite = {x, y, width, height};
	SDL_Rect picture = {0, 0, frame->width, frame->height};
	SDL_Rect patch;
	if (!SDL_GetRectIntersection(&sprite, &picture, &patch)) {
		return;
	}
	static std::vector<uae_u32> pixels;
	pixels.resize((size_t)patch.w * patch.h);
	for (int row = 0; row < patch.h; row++) {
		const uae_u32 *src =
			(const uae_u32 *)(frame->buffer + (size_t)(patch.y + row) * frame->stride) + patch.x;
		const uae_u8 *pen = pens + (size_t)(patch.y - y + row) * width + (patch.x - x);
		uae_u32 *dst = pixels.data() + (size_t)row * patch.w;
		for (int col = 0; col < patch.w; col++) {
			// The colours are 0xAARRGGBB, which is BGRA in memory on little-endian hosts, as
			// video_memory's RTG pixels are (RGBFB_B8G8R8A8).
			dst[col] = pen[col] > 0 && pen[col] < 4 ? colours[pen[col]] : src[col];
		}
	}
	fsemu_video_set_frame_patch(frame, &patch, pixels.data(), patch.w * 4);
}

bool uae_fsvideo_renderframe(int monid, int mode, bool immediate)
{
	struct AmigaMonitor *mon = &AMonitors[monid];
	struct amigadisplay *ad = &adisplays[monid];
	struct vidbuf_description *avidinfo = &adisplays[0].gfxvidinfo;

	// Static variables to track previous custom limits for change detection
	static int prev_custom_x = -1, prev_custom_y = -1, prev_custom_w = -1, prev_custom_h = -1;
	static int prev_raw_x = -1, prev_raw_y = -1, prev_raw_w = -1, prev_raw_h = -1;

	// Check custom limits for changes and log if different
	static int limits_w, limits_h, limits_x, limits_y, limits_realh, limits_hres, limits_vres;
	static int limits_raw_w, limits_raw_h, limits_raw_x, limits_raw_y;

	// Only for a frame's last slice or a picture posted whole, not for the slices before the last:
	// get_custom_limits works out the limits from the lines drawn so far, so in the middle of a
	// frame they look changed at every slice, and each change resets the core's centering and line
	// state (and counts an interlaced field). The slices before the last keep the limits of the
	// frame before (with the auto crop, the last slice sets the crop).
	if (!uae_fs_slice.posting || uae_fs_slice.last) {
		get_custom_limits(&limits_w, &limits_h, &limits_x, &limits_y, &limits_realh, &limits_hres, &limits_vres);
		get_custom_raw_limits(&limits_raw_w, &limits_raw_h, &limits_raw_x, &limits_raw_y);
	}
	// Copies, which the code below adjusts for this picture only.
	int custom_w = limits_w, custom_h = limits_h, custom_x = limits_x, custom_y = limits_y;
	int raw_w = limits_raw_w, raw_h = limits_raw_h, raw_x = limits_raw_x, raw_y = limits_raw_y;

	const char* changed = NULL;
	// Check if custom limits changed
	if (custom_x != prev_custom_x || custom_y != prev_custom_y || custom_w != prev_custom_w || custom_h != prev_custom_h) {
		changed = "custom";
		prev_custom_x = custom_x;
		prev_custom_y = custom_y;
		prev_custom_w = custom_w;
		prev_custom_h = custom_h;
	}
	// Check if raw limits changed (in case custom limits didn't change but raw did)
	else if (raw_x != prev_raw_x || raw_y != prev_raw_y || raw_w != prev_raw_w || raw_h != prev_raw_h) {
		changed = "raw   ";
		prev_raw_x = raw_x;
		prev_raw_y = raw_y;
		prev_raw_w = raw_w;
		prev_raw_h = raw_h;
	}

	if (changed != NULL) {
		const char *padding = "             ";
		uae_fsvideo_log("Limits changed: %s %s raw: %3d %3d %3d %3d / custom: %3d %3d %3d %3d\n",
			changed, padding,
			raw_x, raw_y, raw_w, raw_h, custom_x, custom_y, custom_w, custom_h);
	}

	// printf("%d\n", avidinfo->drawbuffer.last_drawn_line);
	// printf("%d\n", avidinfo->outbuffer->last_drawn_line);

	// printf("%p\n", avidinfo->outbuffer->bufmem);
	// printf("%d\n", avidinfo->outbuffer->rowbytes);

	// FIXME: immediate is a new parameter
	// FIXME: mode is a new parameter

#if 0
	//write_log("render_screen line: %d block %d screen %d\n",
	//        g_has_flushed_line, g_has_flushed_block, g_has_flushed_screen);
	int flushed = g_has_flushed_line || g_has_flushed_block ||
			g_has_flushed_screen;
#endif

#if 0
	g_renderdata.bpp = g_amiga_video_bpp;
	// uae_log("%d %d %d\n", g_amiga_video_bpp, AMIGA_WIDTH, AMIGA_HEIGHT);

	static int cx, cy, cw, ch, crealh;
#if 0
	uae_log("uae_fsvideo.picasso_on %d\n", uae_fsvideo.picasso_on);
#endif
	if (mon->screen_is_picasso) {
		g_renderdata.width = uae_fsvideo.picasso_width;
		g_renderdata.height = uae_fsvideo.picasso_height;
		g_renderdata.limit_x = 0;
		g_renderdata.limit_y = 0;
		g_renderdata.limit_w = uae_fsvideo.picasso_width;
		g_renderdata.limit_h = uae_fsvideo.picasso_height;
		// g_renderdata.updated = g_screen_updated;
		g_renderdata.flags |= AMIGA_VIDEO_RTG_MODE;

		cx = 0;
		cy = 0;
		cw = uae_fsvideo.picasso_width;
		ch = uae_fsvideo.picasso_height;

		// FIXME
		memset(g_renderdata.line, 0, AMIGA_MAX_LINES);
	} else {
		if (avidinfo->outbuffer) {
			// if gfxvidinfo.outbuffer is not set, get_custom_limits will
			// crash
			// if (flushed) {
			if (true) {
				get_custom_limits(&cw, &ch, &cx, &cy, &crealh);
				// FIXME: crealh is new - find out what it does
			} else {
				// reuse last custom limits
			}
		}
		if (cx < 0) {
			// write_log("WARNING: custom limit x (%d) is < 0 - clamping\n",
			// cx);
			cx = 0;
		}
		if (cy < 0) {
			// write_log("WARNING: custom limit y (%d) is < 0 - clamping\n",
			// cy);
			cy = 0;
		}
		if (cx + cw > AMIGA_WIDTH) {
			// write_log("WARNING: custom limit x (%d) + w (%d) is > "
			//         "AMIGA_WIDTH (%d) - clamping\n", cx, cw, AMIGA_WIDTH);
			cw = AMIGA_WIDTH - cx;
		}
		if (cy + ch > AMIGA_HEIGHT) {
			// write_log("WARNING: custom limit y (%d) + h (%d) is > "
			//         "AMIGA_HEIGHT (%d) - clamping\n", cy, ch, AMIGA_HEIGHT);
			ch = AMIGA_HEIGHT - cy;
		}
		g_renderdata.width = AMIGA_WIDTH;
		g_renderdata.height = AMIGA_HEIGHT;
		g_renderdata.limit_x = cx;
		g_renderdata.limit_y = cy;
		g_renderdata.limit_w = cw;
		g_renderdata.limit_h = ch;
		// g_renderdata.updated = g_screen_updated;
		CLEAR_FLAG(g_renderdata.flags, AMIGA_VIDEO_RTG_MODE);
		SET_OR_CLEAR_FLAG(g_renderdata.flags,
						  AMIGA_VIDEO_LOW_RESOLUTION,
						  currprefs.gfx_resolution == 0);
		SET_OR_CLEAR_FLAG(g_renderdata.flags,
						  AMIGA_VIDEO_LINE_DOUBLING,
						  currprefs.gfx_vresolution == 1);
	}
	// g_renderdata.line[first_line] = 0;
	// g_renderdata.line[first_line + 1] = 0;
	// for (int y = first_line; y <= last_line; y++) {
	//     g_renderdata.line[y] = 0;
	// }
	g_screen_updated = 0;
	// uae_log("flush_screen (%d -> %d) %d %d %d %d\n", first_line, last_line,
	//         cx, cy, cw, ch);

	od_fs_update_leds();

	if (currprefs.turbo_emulation) {
		g_renderdata.refresh_rate = -1;
	} else {
		g_renderdata.refresh_rate = currprefs.chipset_refreshrate;
	}
#if 0
	uae_log("%0.2f\n", g_renderdata.refresh_rate);
#endif
#endif

	// int cx = 0;
	// int cy = 0;
	// int cw;
	// int ch;
	// int crealh;
	//int AMIGA_WIDTH = 752;
	//int AMIGA_HEIGHT = 574;
	int g_amiga_video_bpp = 4;

#ifdef FSUAE_FRAME_DEBUG
	uae_fsvideo_log("send frame to fsemu (draw)\n");
#endif
	// printf("ALLOCATE FRAME!\n");
	fsemu_video_frame_t *frame = fsemu_video_alloc_frame();
	// A slice is posted while the frame's lines are drawn (custom.cpp), and has the lines of the
	// frame being emulated; a whole picture posted otherwise (WinUAE's framewait at the display's
	// vertical sync, RTG) comes after the end of the frame whose lines it has.
	bool slice = uae_fs_slice.posting && !mon->screen_is_picasso;
	bool posted_after_frame_end = !slice;
	frame->number = fsemu_video_get_posting_frame_number(posted_after_frame_end);
	// Whether render_screen tells the core that the picture was posted (whole, or a slice before
	// the last).
	bool rendered = true;
	frame->layer = 0;
	frame->flags = 0;
	frame->depth = g_amiga_video_bpp * 8;
	if (currprefs.turbo_emulation) {
		frame->flags |= FSEMU_FRAME_FLAG_TURBO;
	}
	// The monitor scaling mode: the knobs' crop (below) at exactly 4:3, so PAL's default 692x540
	// has a PAR of 720/692 (close to the real PAR) and NTSC's 672x432 6/7 (the real PAR).
	// Auto-crop has the PAR of the knobs' crop, and RTG square pixels.
	bool ntsc = (beamcon0 & BEAMCON0_PAL) == 0;
	frame->rows_per_line = uae_fs_get_rows_per_line(mon);
	// The core's buffer is hires and line-doubled; RTG screens are as they are.
	frame->half_steps = !mon->screen_is_picasso;
	frame->pixel_aspect_ratio = 1.0;
	if (mon->screen_is_picasso) {
		// RTG pixels are written to video_memory via D3D_locktexture (see gfx_lock_picasso2), a
		// VIDEO_MEMORY_SIZE x VIDEO_MEMORY_SIZE buffer, so clamp to that (fsapp's textures grow with
		// the frame).
		struct picasso96_state_struct *state = &picasso96_state[monid];
		frame->buffer = video_memory;
		frame->stride = VIDEO_MEMORY_SIZE * 4;
		frame->width = state->Width < VIDEO_MEMORY_SIZE ? state->Width : VIDEO_MEMORY_SIZE;
		frame->height = state->Height < VIDEO_MEMORY_SIZE ? state->Height : VIDEO_MEMORY_SIZE;
		frame->partial = 0;
		frame->limits.x = 0;
		frame->limits.y = 0;
		frame->limits.w = frame->width;
		frame->limits.h = frame->height;
		uae_fs_set_hardware_sprite_patch(frame);
#if 0
		frame->buffer = uae_fsvideo.picasso_framebuffer;
		frame->stride =
			uae_fsvideo.picasso_width * g_amiga_video_bpp;  // FIXME
		frame->width = uae_fsvideo.picasso_width;
		frame->height = uae_fsvideo.picasso_height;
		frame->partial = 0;

		frame->limits.x = 0;
		frame->limits.y = 0;
		frame->limits.w = frame->width;
		frame->limits.h = frame->height;
#endif
	} else {
#ifdef FSUAE_FRAME_DEBUG
		uae_fsvideo_log("\n\nsend frame to fsemu last_drawn_line %d\n",
						avidinfo->drawbuffer.last_drawn_line);
#endif

		frame->buffer = video_memory;
		// frame->buffer = uae_fsvideo.chipset_framebuffer;
		// frame->stride = AMIGA_WIDTH * g_amiga_video_bpp;
		frame->stride = VIDEO_MEMORY_SIZE * 4;
		// frame->stride = AMIGA_WIDTH * 4;
		
		// FIXME: AMIGA_WIDTH / HEIGHT ARE NOT ALWAYS CORRECT ANY MORE...?
		// frame->width = AMIGA_WIDTH;
		// frame->height = AMIGA_HEIGHT;
		frame->width = avidinfo->outbuffer->outwidth;
		frame->height = avidinfo->outbuffer->outheight;

		// The frame keeps the core's origin, as WinUAE and Amiberry have it: a standard screen is at
		// x 76 on every chipset. ECS and AGA frames are 756 wide where OCS frames are 752 (both
		// with 2 black columns on the left); the wider frame is cut at the right, 2 columns of
		// border and 2 black ones, so that every frame is 752 wide and the same.
		if (frame->width == 756) {
			frame->width = 752;
		}
		if (frame->height >= 574) {
			// printf("height %d - \"correcting\" to 752\n", frame->height);
			frame->height = 572;
		}

		//printf("%d x %d\n", frame->width, frame->height);

		// printf("%d %d %d %p\n", frame->width, frame->height, g_amiga_video_bpp, frame->buffer);
		//memset(frame->buffer, 0xff, frame->width * frame->height * g_amiga_video_bpp);
		for (int i = 0; i < frame->width * frame->height * g_amiga_video_bpp; i+=4) {
		//     //printf("%\n", frame->buffer[i]);
				//((unsigned char*) frame->buffer)[i + 0] = 0xff;
				//((unsigned char*) frame->buffer)[i + 1] = 0x00;
				//((unsigned char*) frame->buffer)[i + 2] = 0x00;
				//((unsigned char*) frame->buffer)[i + 3] = 0xff;
		}

		// The whole height for a picture posted whole, and for the last slice when all of the
		// picture's rows are drawn. Otherwise the rows drawn so far: for a slice before the last,
		// and for a last slice whose picture has rows drawn after the frame's last line (the
		// display frame ends at the display's vertical sync, a few lines into the next frame),
		// which then is not the last: render_screen returns false, so that WinUAE's framewait
		// posts the whole picture. A slice with no rows, or no more than the frame's slice before
		// it, is not posted: the drawing side would take it for the start of a new frame.
		static int last_slice_number = -1;
		static int last_slice_rows;
		bool whole = !slice || (uae_fs_slice.last && uae_fs_slice.rows >= frame->height);
		if (whole) {
			frame->partial = frame->height;
		} else {
			rendered = !uae_fs_slice.last;
			frame->partial = uae_fs_slice.rows < frame->height ? uae_fs_slice.rows : frame->height - 1;
			if (frame->partial <= 0 ||
				(frame->number == last_slice_number && frame->partial <= last_slice_rows)) {
				fsemu_video_finalize_and_free_frame(frame);
				return rendered;
			}
			last_slice_number = frame->number;
			last_slice_rows = frame->partial;
		}

		// { "692x540", NULL, 48, 22, 692, 540 },

		// frame->buffer = uae_fsvideo.chipset_framebuffer; + 22 *
		// frame->stride + 48 * g_amiga_video_bpp; frame->width = 692;
		// frame->height = 540;
		// frame->limits.x = 48;
		// frame->limits.y = 22;
		// frame->limits.w = 692;
		// frame->limits.h = 540;

		// 540 - 512 = 28 - 14

		// After WinUAE 6 merge?
		// center_x += 2;

		// 16 / 3 * (4 * 480 / 512) = 20
		//frame->limits.w = 672; // 640 + 16 * 2
		//frame->limits.w = 640 + 16; // 656

		// UAE_RECT - defining crop limits here
		// Maybe just show 8 * 2 pixels, might be a better crop rect, and the aspect ratio
		// wil just be a tiny bit off.
		// frame->limits.w = 640 + 16; // 656
		// frame->limits.h = 512 + 16; // 528

		// frame->limits.w = 692;
		// frame->limits.h = 540;
		// frame->limits.x = center_x - frame->limits.w / 2;
		// frame->limits.y = center_y - frame->limits.h / 2;

		// UAE_RECT FULL
		// frame->limits.x = 0;
		// frame->limits.y = 0;
		// frame->limits.w = frame->width;
		// frame->limits.h = frame->height;


		// The frame's crop policy and monitor knobs, read once at its first slice.
		fsemu_layout_monitor_knobs_t knobs;
		fsemu_video_get_frame_monitor_knobs(frame->number,
			ntsc ? FSEMU_LAYOUT_VIDEO_STANDARD_NTSC : FSEMU_LAYOUT_VIDEO_STANDARD_PAL, &knobs);
		fsemu_rect_t monitor_crop;
		uae_fs_get_monitor_crop(frame, ntsc, &knobs, &monitor_crop);
		frame->pixel_aspect_ratio = 4.0 / 3.0 * monitor_crop.h / monitor_crop.w;
		// The area fit (fs/emu/layout.h), when a picture is set: the area is counted
		// from the standard screen area, as the knobs are, and a standard without a picture gets
		// the standard screen area at the knobs' pixel aspect ratio. The whole frame is uploaded,
		// and fsemu decides the part shown from the window (fsemu_fit_area).
		fsemu_layout_area_picture_t area_picture;
		if (fsemu_video_get_frame_area_picture(frame->number,
				ntsc ? FSEMU_LAYOUT_VIDEO_STANDARD_NTSC : FSEMU_LAYOUT_VIDEO_STANDARD_PAL,
				&area_picture)) {
			if (!area_picture.set) {
				area_picture.x = 0;
				area_picture.y = 0;
				area_picture.w = UAE_FS_STANDARD_W;
				area_picture.h = UAE_FS_STANDARD_H(ntsc);
				area_picture.pixel_aspect_ratio = 0.0;
			}
			if (area_picture.pixel_aspect_ratio > 0.0) {
				frame->pixel_aspect_ratio = area_picture.pixel_aspect_ratio;
			}
			frame->area_fit = true;
			frame->area.x = UAE_FS_STANDARD_X + area_picture.x;
			frame->area.y = UAE_FS_STANDARD_Y(ntsc) + area_picture.y;
			frame->area.w = area_picture.w;
			frame->area.h = area_picture.h;
			frame->limits.x = 0;
			frame->limits.y = 0;
			frame->limits.w = frame->width;
			frame->limits.h = frame->height;
		} else if (fsemu_video_get_frame_crop_policy(frame->number) == FSEMU_LAYOUT_CROP_POLICY_AUTO) {
			frame->limits.x = custom_x;
			frame->limits.y = custom_y;
			frame->limits.w = custom_w;
			frame->limits.h = custom_h;
		} else {
			frame->limits = monitor_crop;
		}
	}

	frame->frequency = 0;  // FIXME

#if 0
	printf("FIXME: SENDING BUFFER COPY\n");
	static void *frame_copy;
	if (frame_copy == NULL) {
		frame_copy = malloc(AMIGA_WIDTH * AMIGA_HEIGHT * g_amiga_video_bpp);
	}
	memcpy(frame_copy, frame->buffer, AMIGA_WIDTH * AMIGA_HEIGHT * g_amiga_video_bpp);
	memset(frame->buffer, 0, AMIGA_WIDTH * AMIGA_HEIGHT * g_amiga_video_bpp);
	frame->buffer = frame_copy;
#endif

	// { "704x540", NULL, 42, 22, 704, 540 },
	// { "692x540", NULL, 48, 22, 692, 540 },

	// frame->limits.x = 48;
	// frame->limits.y = 22;
	// frame->limits.w = 692;
	// frame->limits.h = 540;

	// fsemu_video_post_partial_frame(avidinfo->);
	fsemu_video_post_frame(frame);
	// notice_screen_contents_lost(monid);

	return rendered;
}

#if 0
#endif
