#include <Python.h>

#define FSEMU_INTERNAL
#include "fs/emu/input.h"

#include <atomic>

#include "fs/app/events.h"
#include "fs/emu/action.h"
#include "fs/emu/control.h"
#include "fs/emu/controller.h"
#include "fs/emu/frame.h"
#include "fs/emu/glib.h"
#include "fs/emu/inputdevice.h"
#include "fs/emu/key.h"
#include "fs/emu/keyboard.h"
#include "fs/emu/mouse.h"
#include "fs/emu/option.h"
#include "fs/emu/sdlinput.h"

#ifdef FSFUSE
int fsemu_input_log_level = SDL_LOG_PRIORITY_DEBUG;
#else
int fsemu_input_log_level = SDL_LOG_PRIORITY_INFO;
#endif

typedef struct {
    int16_t action;
} keyboard_t;

static struct {
    uint16_t action_table[1024 * 1024]; // FIXME
    // Queued input actions pending input to emulator
    GQueue *action_queue;
    // How many input actions are queued, so that the emulation thread can check for them at every
    // scanline without locking the mutex (fsemu_input_has_actions). The main thread adds one after
    // pushing an action, and the emulation thread takes one off for each action it pops.
    std::atomic<int> queued_actions;
    // Queued command actions pending input to emulator
    GQueue *command_queue;
    bool initialized;
    keyboard_t keyboard[FSEMU_KEY_NUM_KEYS * FSEMU_KEYBOARD_NUM_MODS];
    int num_ports;
    fsemu_inputport_t *ports[FSEMU_INPUT_MAX_PORTS];
    int num_devices;
    fsemu_inputdevice_t *devices[FSEMU_INPUT_MAX_DEVICES];

    // Emulation thread synchronization for fetching actions
    SDL_Mutex *mutex;
} fsemu_input;

bool fsemu_input_reconfigure_needed = false;

// ----------------------------------------------------------------------------

void fsemu_input_add_port(fsemu_inputport_t *port)
{
    if (fsemu_input.num_ports == FSEMU_INPUT_MAX_PORTS) {
        // FIXM
        fsemu_input_log_warning("Max input ports reached\n");
        return;
    }
    port->index = fsemu_input.num_ports;
    fsemu_input.ports[fsemu_input.num_ports] = port;
    fsemu_input.num_ports++;
    fsemu_input_log("Added input port[%d] %s\n", port->index, fsemu_inputport_name(port));
}

// ----------------------------------------------------------------------------

typedef struct {
    int port_index;
    Uint16 low;
    Uint16 high;
    Uint32 duration_ms;
} fsemu_input_rumble_t;

static void SDLCALL fsemu_input_rumble_on_main_thread(void *data)
{
    fsemu_input_rumble_t *rumble = (fsemu_input_rumble_t *)data;
    int index = rumble->port_index;
    fsemu_inputport_t *port =
        index >= 0 && index < fsemu_input.num_ports ? fsemu_input.ports[index] : NULL;
    fsemu_inputdevice_t *device = port ? fsemu_inputport_device(port) : NULL;
    bool done = false;
    if (device && device->gamepad) {
        done = SDL_RumbleGamepad(device->gamepad, rumble->low, rumble->high, rumble->duration_ms);
    } else if (device && device->joystick) {
        done = SDL_RumbleJoystick(device->joystick, rumble->low, rumble->high, rumble->duration_ms);
    }
    SDL_Log("Rumble port[%d] (%s): %d %d for %d ms: %s", rumble->port_index,
            device && device->name ? device->name : "no device", rumble->low, rumble->high,
            (int)rumble->duration_ms,
            done ? "done" : (device ? SDL_GetError() : "no controller in the port"));
    SDL_free(rumble);
}

static Uint16 fsemu_input_rumble_strength(float strength)
{
    return (Uint16)(SDL_clamp(strength, 0.0f, 1.0f) * 0xffff);
}

void fsemu_input_rumble_port(int port_index, float low, float high, uint32_t duration_ms)
{
    fsemu_input_rumble_t *rumble = (fsemu_input_rumble_t *)SDL_malloc(sizeof(*rumble));
    rumble->port_index = port_index;
    rumble->low = fsemu_input_rumble_strength(low);
    rumble->high = fsemu_input_rumble_strength(high);
    rumble->duration_ms = duration_ms;
    if (!SDL_RunOnMainThread(fsemu_input_rumble_on_main_thread, rumble, false)) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "Could not rumble port[%d]: %s", port_index,
                    SDL_GetError());
        SDL_free(rumble);
    }
}

// ----------------------------------------------------------------------------

int fsemu_input_port_count(void)
{
    // SDL_assert(SDL_IsMainThread());

    return fsemu_input.num_ports;
}

// -------------------------------------------------------------------------------------------------

fsemu_inputport_t *fsemu_input_port_by_index(int index)
{
    // SDL_assert(SDL_IsMainThread());
    fsapp_assert(index >= 0 && index < fsemu_input.num_ports);

    return fsemu_input.ports[index];
}

// -------------------------------------------------------------------------------------------------

fsemu_inputport_t *fsemu_input_find_port_by_instance_id(int instance_id)
{
    int port_count = fsemu_input_port_count();
    for (int i = 0; i < port_count; i++) {
        fsemu_inputport_t *port = fsemu_input_port_by_index(i);
        if (port->instance_id == instance_id) {
            return port;
        }
    }
    return NULL;
}

// -------------------------------------------------------------------------------------------------

static void fsemu_input_log_port_summary(void)
{
    fsemu_input_log_debug("----------\n");
    for (int i = 0; i < fsemu_input.num_ports; i++) {
        fsemu_inputport_t *port = fsemu_input.ports[i];
        const char *device_name = "";
        if (port->device_index >= 0) {
            device_name = fsemu_inputdevice_name(fsemu_input.devices[port->device_index]);
        }
        fsemu_input_log_debug("Input port[%d] (%s) <- %d %s\n", i, fsemu_inputport_name(port),
                              port->device_index, device_name);
    }
    fsemu_input_log_debug("----------\n");
}

static void fsemu_input_push_event(const char *event_type, fsemu_inputdevice_t *device)
{
    int type = fsemu_inputdevice_type(device);
    // const char *device_type_name = NULL;
    // if (type == FSEMU_INPUTDEVICE_TYPE_CONTROLLER) {
    //     device_type_name = "FSEMU_INPUTDEVICE_TYPE_CONTROLLER";
    // } else if (type == FSEMU_INPUTDEVICE_TYPE_JOYSTICK) {
    //     device_type_name = "FSEMU_INPUTDEVICE_TYPE_JOYSTICK";
    // } else if (type == FSEMU_INPUTDEVICE_TYPE_MOUSE) {
    //     device_type_name = "FSEMU_INPUTDEVICE_TYPE_MOUSE";
    // } else if (type == FSEMU_INPUTDEVICE_TYPE_KEYBOARD) {
    //     device_type_name = "FSEMU_INPUTDEVICE_TYPE_KEYBOARD";
    // }

    // FIXME: Add some kind of unique device id ... ???
    // fsapp_events_push("FSEMU_INPUTDEVICE_ADDED", fsemu_inputdevice_name(device), NULL, type, 0,
    // 0.0,
    //                   0.0);
    // FIXME: Removed...
}

fsemu_error_t fsemu_input_add_device(fsemu_inputdevice_t *device)
{
#if 0
    if (fsemu_input.num_devices == FSEMU_INPUT_MAX_DEVICES) {
        fsemu_input_log_warning("Max input devices reached\n");
        return FSEMU_ERROR_GENERIC;
    }
    device->index = fsemu_input.num_devices;
    fsemu_input.devices[fsemu_input.num_devices] = device;
    fsemu_input.num_devices++;
#endif
    int device_index = -1;
    for (int i = 0; i < FSEMU_INPUT_MAX_DEVICES; i++) {
        if (fsemu_input.devices[i] == NULL) {
            fsemu_input_log_debug("Next free device index %d\n", i);
            device_index = i;
            break;
        }
    }
    device->index = device_index;
    fsemu_input.devices[device_index] = device;

    // fsemu_input_log_debug("Added input device %s\n", fsemu_inputdevice_name(device));
    fsemu_inputdevice_ref(device);

    // FIXME: Maybe postpone to module update
    // fsemu_input_autofill_devices();
    // fsemu_input_reconfigure();
    fsemu_input_reconfigure_needed = true;

    fsemu_input_push_event("FSEMU_INPUTDEVICE_ADDED", device);

    return FSEMU_ERROR_NONE;
}

// ----------------------------------------------------------------------------

void fsemu_input_remove_device(fsemu_inputdevice_t *device)
{
    fsemu_input_log_error("fsemu_input_remove_device %p (index %d)\n", device, device->index);
    if (device == NULL) {
        fsemu_input_log_error("Input device was null\n");
        return;
    }
    int device_index = -1;
    // FIXME: We don't really need to iterate here since we've got
    // device->index.
    for (int i = 0; i < FSEMU_INPUT_MAX_DEVICES; i++) {
        if (device == fsemu_input.devices[i]) {
            device_index = i;
            break;
            return;
        }
    }

    if (device_index < 0) {
        fsemu_input_log_error("Did not find input device to be removed\n");
        return;
    }

    // We have device->port_index, but let's iterate over ports instead, in
    // case of bugs that could be more reliable to make sure that device_index
    // is not used.

    for (int i = 0; i < fsemu_input.num_ports; i++) {
        fsemu_inputport_t *port = fsemu_input.ports[i];
        if (port->device_index == device_index) {
            // FIXME:
            // fsemu_inputport_detach_device();
            // fsemu_input_attach_device_to_port
            port->device_index = -1;
            if (device->port_index != i) {
                fsemu_input_log_error("device->port_index was not set correctly\n");
            }
            device->port_index = -1;
            fsemu_input_log("Removing input device from port[%d]\n", i);
        }
    }

    // if (device->port_index) {
    //     fsemu_inputport_t *port = fsemu_input.ports[device->port_index];
    // }
    fsemu_input.devices[device_index] = NULL;
    fsemu_inputdevice_unref(device);

    // FIXME: Maybe postpone to module update
    // fsemu_input_reconfigure();
    fsemu_input_reconfigure_needed = true;
}

// ----------------------------------------------------------------------------

void fsemu_input_remove_device_by_index(int device_index)
{
    fsemu_inputdevice_t *device = fsemu_input.devices[device_index];
    fsemu_input_remove_device(device);
}

// ----------------------------------------------------------------------------

void fsemu_input_work(int timeout)
{
    fsemu_sdlinput_work();
}

// ----------------------------------------------------------------------------

void fsemu_input_replace_keyboard(fsemu_input_configure_keyboard_t mapping[])
{
    // REVIEW: Written on the UI thread while the main thread may read it (as the mapping always
    // was), between sessions: a key pressed at that moment may be dropped.
    for (keyboard_t &key : fsemu_input.keyboard) {
        key.action = 0;
    }
    fsemu_input_configure_keyboard(mapping);
}

void fsemu_input_configure_keyboard(fsemu_input_configure_keyboard_t mapping[])
{
    fsemu_input_log("Configure keyboard\n");
    fsemu_input_configure_keyboard_t *item;
    for (item = mapping; item->key; item++) {
        fsemu_input_log_debug("Keyboard key %d%s -> action %d (0x%x)\n", item->key,
                              item->mod ? " (modifier FIXME)" : "", item->action, item->action);
        if (item->key >= FSEMU_KEY_NUM_KEYS) {
            // FIXME: WARNING
            fsemu_input_log_warning("Key (%d) >= FSEMU_KEY_NUM_KEYS (%d); ignoring\n", item->key,
                                    FSEMU_KEY_NUM_KEYS);
            continue;
        }
        if (item->mod >= FSEMU_KEYBOARD_NUM_MODS) {
            // FIXME: WARNING
            fsemu_input_log_warning("Modifier (%d) >= FSEMU_KEYBOARD_NUM_MODS (%d); ignoring\n",
                                    item->mod, FSEMU_KEYBOARD_NUM_MODS);
            continue;
        }
        if (item->mod == -1) {
            // Using -1 for any/all modifiers. This could be done nicer.
            for (int i = 0; i < FSEMU_KEYBOARD_NUM_MODS; i++) {
                fsemu_input.keyboard[i * FSEMU_KEY_NUM_KEYS + item->key].action = item->action;
            }
        } else {
            fsemu_input.keyboard[item->mod * FSEMU_KEY_NUM_KEYS + item->key].action = item->action;
        }
    }

    // fsemu_input_reconfigure();
    fsemu_input_reconfigure_needed = true;
}

// ----------------------------------------------------------------------------

static int fsemu_input_action_table_index_from_key(fsemu_key_t key, int mod)
{
    return mod * FSEMU_KEY_NUM_KEYS + key;
}

// ----------------------------------------------------------------------------

static int fsemu_input_action_table_index_from_input(int device_index, int input_index)
{
    return device_index * FSEMU_INPUTDEVICE_MAX + input_index;
}

// ----------------------------------------------------------------------------

void fsemu_input_handle_controller(int device_index, int slot, int16_t state)
{
    fsemu_input_log_debug("fsemu_input_handle_controller %d %d %d\n", device_index, slot, state);

    // FIXME: Verify
    int input_index = FSEMU_INPUTDEVICE_CONTROLLER_OFFSET + slot;
    int action_table_index = fsemu_input_action_table_index_from_input(device_index, input_index);
    // FIXME: action_table
    int action = fsemu_input.action_table[action_table_index]; // .action;
    fsemu_input_log_debug(" input -> action table index %d action %d\n", action_table_index,
                          action);

    fsemu_input_process_action(action, state);
}

// ----------------------------------------------------------------------------

void fsemu_input_handle_keyboard(fsemu_key_t key, bool pressed)
{
    // FIXME: modifier!
    int mod = 0;
    int32_t state = pressed ? FSEMU_ACTION_STATE_MAX : 0;

    fsemu_input_log_debug("Handle keyboard scancode=%d pressed=%d\n", key, pressed);

    if (key >= FSEMU_KEY_NUM_KEYS) {
        // FIXME: WARNING
        fsemu_input_log_warning("Key (%d) >= FSEMU_KEY_NUM_KEYS (%d); ignoring\n", key,
                                FSEMU_KEY_NUM_KEYS);
        return;
    }

    int action_table_index = fsemu_input_action_table_index_from_key(key, mod);
    // FIXME: action_table
    // int action =
    // fsemu_input.keyboard[action_table_index].action;

    int action = fsemu_input.action_table[action_table_index];
    fsemu_input_log_debug("keyboard input action_table_index %d => %d\n", action_table_index,
                          action);
    fsemu_input_process_action(action, state);
}

// ----------------------------------------------------------------------------

void fsemu_input_handle_mouse(int device_index, int slot, int16_t state)
{
    // fsemu_input_log_debug("fsemu_input_handle_mouse %d %d %d\n",
    // device_index, slot, state);

    // FIXME: Verify
    int input_index = FSEMU_INPUTDEVICE_MOUSE_OFFSET + slot;
    int action_table_index = fsemu_input_action_table_index_from_input(device_index, input_index);
    // FIXME: action_table
    int action = fsemu_input.action_table[action_table_index]; // .action;
    // fsemu_input_log_debug(" input -> action table index %d action %d\n",
    //        action_table_index,
    //        action);

    // printf(" input -> action table index %d action %d\n",
    //        action_table_index,
    //        action);

    fsemu_input_process_action(action, state);
}

// ----------------------------------------------------------------------------

fsemu_action_and_state_t fsemu_input_pack_action_state(uint16_t action, int16_t state)
{
    return (state & 0xffff) << 16 | (action & 0xffff);
}

// ----------------------------------------------------------------------------

void fsemu_input_unpack_action_state(fsemu_action_and_state_t action_and_state, uint16_t *action,
                                     int16_t *state)
{
    *action = (action_and_state & 0xffff);
    *state = (int16_t)((action_and_state & 0xffff0000) >> 16);
}

// ----------------------------------------------------------------------------

void fsemu_input_process_action(uint16_t action, int16_t state)
{
    if (action == FSEMU_ACTION_NONE) {
        // No action - not considered an error, it's convenient to allow code
        // to just look up an action in a table and process it without
        // checking for "null action".
        return;
    }
#if 0
    if (action < 0 || action > 0xffff) {
        // FIXME: WARNING
        SDL_Log("action < 0 || action > 0xffff; ignoring\n");
        return;
    }
    if (state < FSEMU_ACTION_STATE_MIN || state > FSEMU_ACTION_STATE_MAX) {
        // FIXME: WARNING
        SDL_Log(
            "state < FSEMU_ACTION_STATE_MIN || state > "
            "FSEMU_ACTION_STATE_MAX; ignoring\n");
        return;
    }
#endif

    // FIXME: If we get a command such as (toggle) pause or warp mode, we
    // should consider doing some preprocessing here, updating the main thread
    // state so we know if toggling it again from UI should enable/disable it
    // (the current command might come from an input device)
    // So basically "commands" such be processed in two steps.
    // - Firstly in main (immediate)
    // - Secondly in emu thread (frame start)

    // fsemu_input_log_debug(".... %04x %04x\n", action, state);

    fsemu_action_and_state_t action_state = fsemu_input_pack_action_state(action, state);

    if (action & FSEMU_ACTION_COMMAND_FLAG) {
        fsemu_action_process_command_in_main(action, state);

        SDL_LockMutex(fsemu_input.mutex);
        g_queue_push_tail(fsemu_input.command_queue, GUINT_TO_POINTER(action_state));
        SDL_UnlockMutex(fsemu_input.mutex);
        // A paused emulation thread sleeps until a command comes (the one that resumes it).
        fsemu_frame_wake_paused();
        // fsemu_input_log_debug("(command) pushed %04x %04x\n", action,
        // state);
    } else if (action & FSEMU_ACTION_NONEMU_FLAG) {
        fsemu_action_process_non_emu(action, state);
    } else {
        SDL_LockMutex(fsemu_input.mutex);
        g_queue_push_tail(fsemu_input.action_queue, GUINT_TO_POINTER(action_state));
        SDL_UnlockMutex(fsemu_input.mutex);
        fsemu_input.queued_actions.fetch_add(1, std::memory_order_release);
        // fsemu_input_log_debug("(input) pushed %04x %04x\n", action, state);
    }
}

// ----------------------------------------------------------------------------

static bool fsemu_input_next_from_queue(GQueue *queue, uint16_t *action, int16_t *state,
                                        bool command)
{
    fsapp_assert(fsemu_input.initialized);

    // FIXME: Double-locking?
    SDL_LockMutex(fsemu_input.mutex);
    gpointer action_state_p = g_queue_pop_head(queue);
    SDL_UnlockMutex(fsemu_input.mutex);
    if (action_state_p == NULL) {
        *action = 0;
        *state = 0;
        return false;
    }
    guint action_state = GPOINTER_TO_UINT(action_state_p);
    // *action = (action_state & 0xffff0000) >> 16;
    // *state = (int16_t)(action_state & 0xffff);
    // *action = (action_state & 0xffff);
    // *state = (int16_t)((action_state & 0xffff0000) >> 16);
    fsemu_input_unpack_action_state(action_state, action, state);
#if 0
    if (command) {
        fsemu_input_log_debug("fsemu_input_next_command %04x %04x\n", *action, *state);
    } else {
        fsemu_input_log_debug("fsemu_input_next_action %04x %04x\n", *action, *state);
    }
#endif
    return true;
}

// ----------------------------------------------------------------------------

bool fsemu_input_has_actions(void)
{
    // Acquire and release ordering is all this needs: a stale zero only leaves an action for the
    // next check (the next scanline, 64 µs later), and a stale non-zero only costs one look at the
    // queue under the mutex. The count can be -1 for a moment, when an action is popped before the
    // main thread has counted it.
    return fsemu_input.queued_actions.load(std::memory_order_acquire) > 0;
}

bool fsemu_input_next_action(uint16_t *action, int16_t *state)
{
    if (!fsemu_input_next_from_queue(fsemu_input.action_queue, action, state, false)) {
        return false;
    }
    fsemu_input.queued_actions.fetch_sub(1, std::memory_order_release);
    return true;
}

// ----------------------------------------------------------------------------

bool fsemu_input_next_command(uint16_t *action, int16_t *state)
{
    return fsemu_input_next_from_queue(fsemu_input.command_queue, action, state, true);
}

// ----------------------------------------------------------------------------

void fsemu_input_add_action(fsemu_input_action_t *action)
{
    fsemu_input_log("FIXME: TODO: Register action %s = %d (0x%x)\n", action->name, action->value,
                    action->value);
}

// ----------------------------------------------------------------------------

void fsemu_input_add_actions(fsemu_input_action_t actions[])
{
    fsemu_input_action_t *action = actions;
    while (action->name) {
        fsemu_input_add_action(action);
        action++;
    }
}

// -------------------------------------------------------------------------------------------------

fsemu_inputdevice_t *fsemu_input_get_device(int index)
{
    // SDL_assert(SDL_IsMainThread());
    fsapp_assert(index >= 0 && index < FSEMU_INPUT_MAX_DEVICES);

    return fsemu_input.devices[index];
}

// -------------------------------------------------------------------------------------------------

fsemu_inputdevice_t *fsemu_input_find_device_by_type_and_instance_id(int type, int instance_id)
{
    for (int i = 0; i < FSEMU_INPUT_MAX_DEVICES; i++) {
        fsemu_inputdevice_t *device = fsemu_input_get_device(i);
        if (device == NULL) {
            continue;
        }
        fsemu_input_log_debug("Check %d, %d\n", device->type, device->instance_id);
        if (fsemu_inputdevice_matches(device, type, instance_id)) {
            return device;
        }
    }
    return NULL;
}

// -------------------------------------------------------------------------------------------------

static fsemu_inputdevice_t *fsemu_input_find_available_device(bool mouse)
{
    // FIXME: If device_index is going to be persistent when other devices
    // are unplugged, then we get holes, and using num_devices to iterate
    // does not make any sense...

    // for (int i = 0; i < fsemu_input.num_devices; i++) {
    for (int i = 0; i < FSEMU_INPUT_MAX_DEVICES; i++) {
        fsemu_inputdevice_t *device = fsemu_input_get_device(i);
        if (device == NULL) {
            continue;
        }
        if (mouse && device->type != FSEMU_INPUTDEVICE_TYPE_MOUSE) {
            continue;
        }
        if (!mouse && device->type == FSEMU_INPUTDEVICE_TYPE_MOUSE) {
            continue;
        }
        if (device->type == FSEMU_INPUTDEVICE_TYPE_KEYBOARD) {
            // Ignore keyboard the first time through
            // FIXME: Might want to only ignore the system keyboard device;
            // devices such as X-Arcade "controllers" should perhaps be
            // prioritized here.
            continue;
        }
        if (device->port_index == -1) {
            return device;
        }
    }

    if (mouse) {
        return NULL;
    }

    // This time also allow for keyboard devices.
    for (int i = 0; i < FSEMU_INPUT_MAX_DEVICES; i++) {
        fsemu_inputdevice_t *device = fsemu_input_get_device(i);
        if (device && device->port_index == -1) {
            return device;
        }
    }
    return NULL;
}

// ----------------------------------------------------------------------------
#if 0
void fsemu_input_autofill_devices(void) {
    fsemu_input_log("Autofill devices\n");
    for (int i = 0; i < fsemu_input.num_ports; i++) {
        fsemu_inputport_t* port = fsemu_input.ports[i];
        fsemu_input_log("Input port %d: (%s)\n", i, fsemu_inputport_name(port));
        if (port->device_index >= 0) {
            // Already has device inserted
            continue;
        }

        bool mouse = false;
        if (strcmp(fsemu_inputport_mode_name(port), "Mouse") == 0) {
            mouse = true;
        }

        fsemu_inputdevice_t* device = fsemu_input_find_available_device(mouse);
        if (device) {
            fsemu_input_log("Found input device %d: (%s)\n", device->index,
                            fsemu_inputdevice_name(device));
            port->device_index = device->index;
            device->port_index = port->index;
        } else {
        }
    }
}
#endif
// ----------------------------------------------------------------------------

void fsemu_input_reconfigure(void)
{
    fsemu_input_log_debug("fsemu_input_reconfigure\n");

    // FIXME: Do we need to clear the action table? Maybe...
    memset(fsemu_input.action_table, 0, sizeof(fsemu_input.action_table));

    fsemu_input_log_debug("Add keyboard actions first\n");
    // FIXME: Include mods as well (check!)
    // for (int i = 0; i > FSEMU_KEY_NUM_KEYS * FSEMU_KEYBOARD_NUM_MODS; i++) {
    for (int i = 0; i < FSEMU_KEY_NUM_KEYS; i++) {
        int action = fsemu_input.keyboard[i].action;
        fsemu_input.action_table[i] = action;
    }

    fsemu_input_log_debug("Num ports: %d\n", fsemu_input.num_ports);
    for (int i = 0; i < fsemu_input.num_ports; i++) {
        fsemu_inputport_t *port = fsemu_input.ports[i];
        fsemu_input_log_debug("Input port %d: (%s)\n", i, fsemu_inputport_name(port));
        if (port->device_index == -1) {
            // No device in port
            fsemu_input_log_debug(" - no input device\n");
            continue;
        }
        fsemu_inputdevice_t *device = fsemu_input.devices[port->device_index];
        // if (device == NULL) {
        //     continue;
        // }
        fsemu_input_log_debug(" - input device %d: (%s) with mode index %d\n", device->index,
                              fsemu_inputdevice_name(device), port->mode_index);
        // if (device) {
        //     port->device_index = device->index;
        //     device->port_index = port->index;
        // } else {
        // }

        fsemu_inputmode_t *mode = port->modes[port->mode_index];
        fsemu_input_log_debug(" - input mode: %s\n", fsemu_inputmode_name(mode));

        for (int j = 0; j < FSEMU_INPUTDEVICE_MAX; j++) {
            int action = mode->mapping[j];
            if (action) {
                int action_table_index =
                    fsemu_input_action_table_index_from_input(device->index, j);
                fsemu_input_log_debug(" - action table index: %d = %04x\n", action_table_index,
                                      action);
                fsemu_input.action_table[action_table_index] = action;
            }
        }
    }

    fsemu_input_log_port_summary();
}

// ----------------------------------------------------------------------------

// FIXME: DEPRECATED
void fsemu_input_init(void)
{
    fsemu_input_init_module();
}

// ----------------------------------------------------------------------------

static PyObject *fsemu_input_python_add_device(PyObject *self, PyObject *args)
{
    PyObject *capsule;
    if (!PyArg_ParseTuple(args, "O:add_device", &capsule)) {
        return NULL;
    }
    fsemu_inputdevice_t *device =
        (fsemu_inputdevice_t *)PyCapsule_GetPointer(capsule, "fsemu_inputdevice_t");

    fsemu_input_add_device(device);
    Py_RETURN_NONE;
}

// ----------------------------------------------------------------------------

static PyObject *fsemu_input_python_add_port(PyObject *self, PyObject *args)
{
    PyObject *capsule;
    if (!PyArg_ParseTuple(args, "O:add_port", &capsule)) {
        return NULL;
    }
    fsemu_inputport_t *port =
        (fsemu_inputport_t *)PyCapsule_GetPointer(capsule, "fsemu_inputport_t");
    fsemu_input_add_port(port);
    Py_RETURN_NONE;
}

// ----------------------------------------------------------------------------

static PyObject *fsemu_input_python_map_keyboard(PyObject *self, PyObject *args)
{
    PyObject *list;
    if (!PyArg_ParseTuple(args, "O:map_keyboard", &list)) {
        return NULL;
    }

    fsemu_input_configure_keyboard_t keyboard_mapping[1024 + 1];

    PyObject *iterator = PyObject_GetIter(list);
    PyObject *item;
    int k = 0;
    while ((item = PyIter_Next(iterator))) {
        int key;
        int action;
        if (!PyArg_ParseTuple(item, "ii", &key, &action)) {
            Py_DECREF(item);
            Py_DECREF(iterator);
            return NULL;
        }

        if (k > 1023) {
            fsemu_input_log_warning("More than 1024 keyboard shortcuts");
        } else {
            keyboard_mapping[k].key = key;
            keyboard_mapping[k].mod = 0; // FIXME: or -1?
            keyboard_mapping[k].action = action;
        }

        Py_DECREF(item);
        k += 1;
    }
    Py_DECREF(iterator);

    if (k > 1024) {
        k = 1024;
    }
    keyboard_mapping[k].key = 0;
    keyboard_mapping[k].mod = 0;
    keyboard_mapping[k].action = 0;

    // The whole mapping: the keys not in the list are mapped to nothing (an emulator plugin's
    // mapping replaces the Amiga's, and the other way around).
    fsemu_input_replace_keyboard(keyboard_mapping);

    Py_RETURN_NONE;
}

// ----------------------------------------------------------------------------

static PyMethodDef fsemu_input_python_methods[] = {
    {"add_device", fsemu_input_python_add_device, METH_VARARGS, "..."},
    {"add_port", fsemu_input_python_add_port, METH_VARARGS, "..."},
    {"map_keyboard", fsemu_input_python_map_keyboard, METH_VARARGS, "..."},
    {NULL, NULL, 0, NULL}};

// ----------------------------------------------------------------------------

static PyModuleDef fsemu_input_python_module = {PyModuleDef_HEAD_INIT,
                                                "_fsemu_input",
                                                NULL,
                                                -1,
                                                fsemu_input_python_methods,
                                                NULL,
                                                NULL,
                                                NULL,
                                                NULL};

// ----------------------------------------------------------------------------

static PyObject *fsemu_input_python_init(void)
{
    return PyModule_Create(&fsemu_input_python_module);
}

// ----------------------------------------------------------------------------

void fsemu_input_init_module(void)
{
    if (fsemu_input.initialized) {
        return;
    }
    fsemu_input.initialized = true;

    // fsemu_application_init();
    // fsemu_option_init();

    fsemu_keyboard_init_module();
    fsemu_mouse_init_module();

    // FIXME: Could perhaps be added to fsemu_keyboard_init(_module)
    fsemu_keyboard_add_devices();
    // FIXME: Could perhaps be added to fsemu_mouse_init(_module)
    fsemu_mouse_add_devices();

    fsemu_sdlinput_init();

    fsemu_input_log("Initializing input module\n");

    fsemu_input.mutex = SDL_CreateMutex();
    // fsemu_option_read_int(FSEMU_OPTION_LOG_INPUT, &fsemu_input_log_level);
    fsemu_input.action_queue = g_queue_new();
    fsemu_input.command_queue = g_queue_new();

    // Initial warp mode is enabled here because the input system needs to be
    // initialized before calling fseme_control_set_warp.
    // if (fsemu_option_int_default(FSEMU_OPTION_WARP_MODE, 0)) {
    //     fsemu_control_set_warp(true);
    // }

    PyImport_AppendInittab("_fsemu_input", &fsemu_input_python_init);
}
