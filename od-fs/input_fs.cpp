#include "sysconfig.h"
#include "sysdeps.h"

#include "custom.h"
#include "gui.h"
#include "inputdevice.h"
#include "moduleripper.h"
#include "options.h"
#include "uae/fs.h"
#include "xwin.h"

#include <SDL3/SDL.h>

int tablet_log = 0;

int key_swap_hack = 0;

static int g_joystick_port_autofire[4];

void amiga_set_joystick_port_autofire(int port, int autofire)
{
    if (port < 0 || port > 3) {
        return;
    }
    g_joystick_port_autofire[port] = (autofire > 0);
}

static int handle_custom_action(int action, int state)
{
    write_log("handle_custom_action %d\n", action);
    if (action >= INPUTEVENT_SPC_DISKSWAPPER_0_0 &&
        action <= INPUTEVENT_SPC_DISKSWAPPER_3_19) {
        if (state) {
            int offset = action - INPUTEVENT_SPC_DISKSWAPPER_0_0;
            int drive = offset / AMIGA_FLOPPY_LIST_SIZE;
            int entry = offset % AMIGA_FLOPPY_LIST_SIZE;
            // disk_swap(drive, entry);
            amiga_floppy_set_from_list(drive, entry);
        }
        return 1;
    }

    switch (action) {
#ifdef PROWIZARD
        case INPUTEVENT_UAE_MODULE_RIPPER:
            if (state) {
                moduleripper();
            }
            return 1;
#endif
#ifdef DRIVESOUND
        case INPUTEVENT_UAE_MUTE_FLOPPY_SOUNDS:
            if (state) {
                bool mute = false;
                if (currprefs.floppyslots[0].dfxclick) {
                    mute = true;
                }
                write_log("mute floppy sounds? %d\n", mute);
                for (int i = 0; i < 4; i++) {
                    // changed_prefs.floppyslots[i].dfxclick = !mute;
                    currprefs.floppyslots[i].dfxclick = !mute;
                }
                /* FIXME: Use notification instead */
                if (!mute) {
                    error_log("%s", "Floppy sounds enabled");
                } else {
                    error_log("%s", "Floppy sounds disabled");
                }
            }
            return 1;
#endif
    }
    return 0;
}

// #include <fs/emu/hacks.h>

extern "C" {

int amiga_send_input_event(int input_event, int state)
{
    static bool caps_lock_state;

    // #ifdef DEBUG_SYNC
    write_sync_log("apply action %d state=%d\n", input_event, state);
    // printf("apply action %d state=%d\n", input_event, state);
    // #endif

    // if (g_fs_log_input) {
    //     write_log("amiga_send_input_event %d %d\n", input_event, state);
    // }

    // These MOUSEXNEG/POS events are > INPUTEVENT_PRIVATE_START, so we need
    // to convert these to HORIZ/VERT input events before the check for
    // private events below.
    if (input_event == INPUTEVENT_JOYPORT0_MOUSEXNEG) {
        input_event = INPUTEVENT_MOUSE1_HORIZ;
        state = -state;
    } else if (input_event == INPUTEVENT_JOYPORT0_MOUSEXPOS) {
        input_event = INPUTEVENT_MOUSE1_HORIZ;
        // printf("converted into %d\n", input_event);
    } else if (input_event == INPUTEVENT_JOYPORT0_MOUSEYNEG) {
        input_event = INPUTEVENT_MOUSE1_VERT;
        state = -state;
    } else if (input_event == INPUTEVENT_JOYPORT0_MOUSEYPOS) {
        input_event = INPUTEVENT_MOUSE1_VERT;
    } else if (input_event == INPUTEVENT_JOYPORT1_MOUSEXNEG) {
        input_event = INPUTEVENT_MOUSE2_HORIZ;
        state = -state;
    } else if (input_event == INPUTEVENT_JOYPORT1_MOUSEXPOS) {
        input_event = INPUTEVENT_MOUSE2_HORIZ;
    } else if (input_event == INPUTEVENT_JOYPORT1_MOUSEYNEG) {
        input_event = INPUTEVENT_MOUSE2_VERT;
        state = -state;
    } else if (input_event == INPUTEVENT_JOYPORT1_MOUSEYPOS) {
        input_event = INPUTEVENT_MOUSE2_VERT;
    }

    if (input_event > INPUTEVENT_PRIVATE_START) {
        return handle_custom_action(input_event, state);
    }

    int max = 1; /* FIXME: is max = 1 always appropriate? */
    bool magic_mouse = currprefs.input_mouse_untrap & MOUSEUNTRAP_MAGIC;
    if (uae_deterministic_mode()) {
        magic_mouse = false;
    }

    switch (input_event) {
        case INPUTEVENT_MOUSE1_HORIZ:
        case INPUTEVENT_MOUSE1_VERT:
            // printf("magic mouse %d\n", currprefs.input_magic_mouse);
            if (magic_mouse) {
                // printf("magic mouse %d %d\n",
                //        fs_emu_mouse_absolute_x, fs_emu_mouse_absolute_y);
#ifdef FSUAE_LEGACY
                uae_mousehack_helper(fs_emu_mouse_absolute_x,
                                     fs_emu_mouse_absolute_y);
#endif
                return 1;
            }
        case INPUTEVENT_MOUSE1_WHEEL:
        case INPUTEVENT_MOUSE2_HORIZ:
        case INPUTEVENT_MOUSE2_VERT:
            max = 0;
            break;
        case INPUTEVENT_KEY_CAPS_LOCK:
            if (state && !caps_lock_state) {
                caps_lock_state = true;
            } else if (state && caps_lock_state) {
                caps_lock_state = false;
            }
            state = caps_lock_state;
#if 0
        // handled specially because of toggle mode
        // keyboard 0, using input event as scan code (correctly mapped
        // in keymap.cpp)
        inputdevice_translatekeycode(0, INPUTEVENT_KEY_CAPS_LOCK, state);
        return 1;
#endif
    }
    int autofire = 0;

    if (input_event == INPUTEVENT_JOY1_FIRE_BUTTON &&
        g_joystick_port_autofire[0]) {
        autofire = 1;
    } else if (input_event == INPUTEVENT_JOY2_FIRE_BUTTON &&
               g_joystick_port_autofire[1]) {
        autofire = 1;
    } else if (input_event == INPUTEVENT_PAR_JOY1_FIRE_BUTTON &&
               g_joystick_port_autofire[2]) {
        autofire = 1;
    } else if (input_event == INPUTEVENT_PAR_JOY2_FIRE_BUTTON &&
               g_joystick_port_autofire[3]) {
        autofire = 1;
    } else if ((input_event > INPUTEVENT_AUTOFIRE_BEGIN) &&
               (input_event < INPUTEVENT_AUTOFIRE_END)) {
        autofire = 1;
    }
    bool canstopplayback = 1;
    bool playbackevent = 0;

    // amiga_configure_port_from_input_event(input_event);
    int result = amiga_handle_input_event(
        input_event, state, max, autofire, canstopplayback, playbackevent);
    if (input_event >= INPUTEVENT_SPC_START && state == 0 && result == 0) {
        /* SPC / AKS keys do nothing for state 0 */
        result = 1;
    }
    if (result != 1) {
        write_log(
            "amiga_handle_input_event(%d, %d, ...) failed with "
            "result %d\n",
            input_event,
            state,
            result);
    }
    return result;
}

}  // extern "C"

bool handle_events(void)
{
#ifdef DEBUG_SYNC
    static int count = 0;
    write_sync_log(" -- event handler for frame -- frame=%d\n", count);
    count++;
#endif

    if (g_libamiga_callbacks.event) {
        g_libamiga_callbacks.event(-1);
    }

    // frame_wait_for_filesys();
    // filesys_handle_events();
    return false;
}

int input_get_default_lightpen (struct uae_input_device *uid, int i, int port, int af, bool gp, bool joymouseswap, int submode)
{
    return 0;
}

void gui_gameport_axis_change(int port, int axis, int state, int max)
{
}

// FSUAE_TEST_LOG_PORTS=1 (for od-fs/tests/configreport): logs each change of a button on the
// Amiga's joystick ports as the core makes it, button 0 being fire.
void gui_gameport_button_change(int port, int button, int onoff)
{
    static int enabled = -1;
    static int buttons[MAX_JPORTS];
    if (enabled == -1) {
        const char *value = SDL_getenv("FSUAE_TEST_LOG_PORTS");
        enabled = value && SDL_strcmp(value, "1") == 0;
    }
    if (!enabled || port < 0 || port >= MAX_JPORTS) {
        return;
    }
    int bit = 1 << button;
    if (((buttons[port] & bit) != 0) == (onoff != 0)) {
        return;
    }
    buttons[port] ^= bit;
    char name[16];
    if (button == JOYBUTTON_1) {
        SDL_strlcpy(name, "fire", sizeof(name));
    } else {
        SDL_snprintf(name, sizeof(name), "button %d", button);
    }
    SDL_Log("Amiga port %d: %s %s (FSUAE_TEST_LOG_PORTS)", port, name,
            onoff ? "pressed" : "released");
}

#ifdef _WIN32
#include <winsock2.h>
#include <windows.h>
#endif

// Takes in the host's pending input (the event callback), at most once per scanline. Called from:
// - inputdevice_read (maybe_read_input: inputdevice_hsync at every line, and while recording at
//   line 0 only)
// - inputdevice_read_msg (the vsync line)
// - inputdevice_hsync (line 0, while playing back a recording)
int handle_msgpump(bool vblank)
{
    // A second call on the same line (the vsync line's, after that line's read) is skipped
    // quietly: it happens every frame. The line count tells the same line of two frames apart.
    static int last_vpos = -1;
    static uae_u32 last_hsync_counter;
    if (vpos != last_vpos || hsync_counter != last_hsync_counter) {
        if (g_libamiga_callbacks.event) {
            g_libamiga_callbacks.event(vpos);
        }
        last_vpos = vpos;
        last_hsync_counter = hsync_counter;
    }
#ifdef WINDOWS
    // this message queue is used to dispatch messages for bsdsocket emulation
    // on Windows. Socket functions are run asynchronously with results posted
    // to a dummy Window.
    int got = 0;
    MSG msg;

    while (PeekMessage(&msg, 0, 0, 0, PM_REMOVE)) {
        got = 1;
        TranslateMessage(&msg);
        DispatchMessage(&msg);
    }
    return got;
#else
    return 0;
#endif
}

int is_tablet(void)
{
    return 0;
}

bool target_can_autoswitchdevice(void)
{
    return false;
}

void release_keys(void)
{
    UAE_LOG_STUB("");
}