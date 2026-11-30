/*
 * The automation channel's synthetic input (see fsapp-automation-input.h): the sdl commands and the
 * holds of presses.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fsapp-automation-input.h"

#include <SDL3/SDL.h>

#include <vector>

#ifdef _WIN32
#include <windows.h>
#endif

#include "fsapp-automation.h"
#include "fsapp-clicks.h"
#include "fsapp-input.h"
#include "fsapp-keynames.h"
#include "fsapp-main.h"
#include "fsapp-synthetic.h"

namespace
{

// A hold that counts frames: over once the frame number is release_frame.
struct FrameHold {
    int64_t release_frame;
    fsapp_automation_after_events_callback_t release;
    void *data;
};

// A hold of host time, while its timer runs.
struct TimerHold {
    fsapp_automation_after_events_callback_t release;
    void *data;
};

// A key pressed by sdl.key.press: released when its hold is over, then done.
struct Press {
    SDL_Scancode scancode;
    int64_t frames;
    fsapp_automation_pending_t *pending;
};

// A mouse button clicked by sdl.mouse.click: released when its hold is over, then done.
struct Click {
    Uint8 button;
    int64_t frames;
    fsapp_automation_pending_t *pending;
};

// Text typed by sdl.text, kept until the main thread has handled its event (SDL_PushEvent copies
// the event, not the text).
struct Text {
    char *text;
    fsapp_automation_pending_t *pending;
};

} // namespace

static struct {
    // Guards frame_holds (the main thread and the emulation thread).
    SDL_Mutex *mutex;
    std::vector<FrameHold> *frame_holds;
    // The number of frame_holds, read without the mutex at every frame run.
    SDL_AtomicInt frame_hold_count;
    // Main thread only: the modifiers of the keys the channel holds down, and the keys held down
    // with sdl.key.down (not yet released with sdl.key.up).
    SDL_Keymod modifiers;
    bool keys_down[SDL_SCANCODE_COUNT];
    // Main thread only: the mouse. The last position the channel moved it to (host window
    // pixels), SDL's click motion (window coordinates: the motion summed, as SDL sums it for its
    // double-click radius), the buttons held (SDL_BUTTON_MASK bits) and each button's clicks.
    float mouse_x;
    float mouse_y;
    float click_motion_x;
    float click_motion_y;
    SDL_MouseButtonFlags buttons;
    fsapp_clicks_t clicks[3];
} g_input;

// ------------------------------------------------------------------------------------------------
// Holds.

// Ends the frame holds whose release frame the frame number (now) has reached, or all of them:
// each release goes to the main thread, after the events pushed before. Any thread.
static void end_frame_holds(int64_t now, bool all)
{
    if (SDL_GetAtomicInt(&g_input.frame_hold_count) == 0) {
        return;
    }
    std::vector<FrameHold> ended;
    SDL_LockMutex(g_input.mutex);
    std::vector<FrameHold> &holds = *g_input.frame_holds;
    for (size_t i = 0; i < holds.size();) {
        if (all || holds[i].release_frame <= now) {
            ended.push_back(holds[i]);
            holds.erase(holds.begin() + (ptrdiff_t)i);
        } else {
            i++;
        }
    }
    SDL_SetAtomicInt(&g_input.frame_hold_count, (int)holds.size());
    SDL_UnlockMutex(g_input.mutex);
    for (const FrameHold &hold : ended) {
        fsapp_automation_call_after_events(hold.release, hold.data);
    }
}

void fsapp_automation_on_frame_run(int64_t frame)
{
    end_frame_holds(frame + 1, false);
}

// The keys still held down with sdl.key.down are released (main thread).
static void release_keys_down(void *data);

void fsapp_automation_on_session_ended(void)
{
    end_frame_holds(0, true);
    fsapp_automation_call_after_events(release_keys_down, NULL);
}

// The timer of a hold of host time (on SDL's timer thread): once, then it ends.
static Uint64 SDLCALL end_timer_hold(void *userdata, SDL_TimerID timer_id, Uint64 interval_ns)
{
    (void)timer_id;
    (void)interval_ns;
    TimerHold *hold = (TimerHold *)userdata;
    fsapp_automation_call_after_events(hold->release, hold->data);
    delete hold;
    return 0;
}

void fsapp_automation_input_hold(int64_t frames, fsapp_automation_after_events_callback_t release,
                                 void *data)
{
    int64_t frame;
    if (fsapp_automation_get_frame(&frame)) {
        SDL_LockMutex(g_input.mutex);
        g_input.frame_holds->push_back({frame + frames, release, data});
        SDL_SetAtomicInt(&g_input.frame_hold_count, (int)g_input.frame_holds->size());
        SDL_UnlockMutex(g_input.mutex);
        // The emulation may have run the frames since the frame number was read (its frame runs
        // before the hold was added did not see it).
        if (fsapp_automation_get_frame(&frame)) {
            end_frame_holds(frame, false);
        } else {
            // The session has ended meanwhile.
            end_frame_holds(0, true);
        }
        return;
    }
    TimerHold *hold = new TimerHold{release, data};
    if (SDL_AddTimerNS(FSAPP_AUTOMATION_INPUT_HOLD_NS, end_timer_hold, hold) == 0) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] Could not add a hold's timer: %s",
                    SDL_GetError());
        delete hold;
        fsapp_automation_call_after_events(release, data);
    }
}

// Holds still running when the main loop ends (FS-UAE quits) are never released: nothing handles
// the main thread's events from then on. Their commands are cancelled at quit
// (fsapp_automation_quit), as are the other commands that wait for the main thread, such as sync.

// ------------------------------------------------------------------------------------------------
// The commands.

static const fsapp_automation_field_t g_key_fields[] = {
    {"key", FSAPP_AUTOMATION_STRING, true},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

static const fsapp_automation_field_t g_press_fields[] = {
    {"key", FSAPP_AUTOMATION_STRING, true},
    {"frames", FSAPP_AUTOMATION_INTEGER, false},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

static const fsapp_automation_field_t g_text_fields[] = {
    {"text", FSAPP_AUTOMATION_STRING, true},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

static void send_pending_done(void *pending)
{
    fsapp_automation_send_reply(
        fsapp_automation_create_pending_done((fsapp_automation_pending_t *)pending));
}

// The request's key, by its name (fsapp-keynames.h); replies err and returns false for an unknown
// name.
static bool find_key(fsapp_automation_request_t *request, SDL_Scancode *scancode)
{
    const char *name = fsapp_automation_request_get_string(request, "key", "");
    *scancode = (SDL_Scancode)fsapp_keynames_find_scancode(name);
    if (*scancode == SDL_SCANCODE_UNKNOWN) {
        fsapp_automation_send_error(request, "unknown key: %s", name);
        return false;
    }
    return true;
}

// Pushes the key's press or release with the modifiers the channel holds down.
static bool push_key(SDL_Scancode scancode, bool down)
{
    SDL_LogDebug(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] Key %s %s", SDL_GetScancodeName(scancode),
                 down ? "down" : "up");
    if (!fsapp_synthetic_push_key(scancode, down, &g_input.modifiers)) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] Could not push a key event: %s",
                    SDL_GetError());
        return false;
    }
    return true;
}

// sdl.key.down and sdl.key.up: done once the main thread has handled the event.
static void handle_key(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    SDL_Scancode scancode;
    if (!find_key(request, &scancode)) {
        return;
    }
    bool down = SDL_strcmp(fsapp_automation_request_get_command(request), "sdl.key.down") == 0;
    if (!push_key(scancode, down)) {
        fsapp_automation_send_error(request, "could not push the event: %s", SDL_GetError());
        return;
    }
    g_input.keys_down[scancode] = down;
    fsapp_automation_call_after_events(send_pending_done, fsapp_automation_defer(request));
}

// REVIEW: Not checked by a run: a session ends only when FS-UAE quits, and when it quits for a
// client's quit (or the host window's close), the main loop has ended first, so this is never
// called. It is called when the Amiga side quits (uae-configuration SPC_QUIT), which AROS's runs
// cannot do.
static void release_keys_down(void *data)
{
    (void)data;
    for (int i = 0; i < SDL_SCANCODE_COUNT; i++) {
        if (g_input.keys_down[i]) {
            g_input.keys_down[i] = false;
            push_key((SDL_Scancode)i, false);
        }
    }
}

// The press's release, on the main thread when its hold is over; done once the main thread has
// handled it.
static void release_press(void *data)
{
    Press *press = (Press *)data;
    // REVIEW: If the release cannot be pushed (SDL's queue is full), the key stays down for the
    // UI and the emulation; the press is done all the same.
    push_key(press->scancode, false);
    fsapp_automation_call_after_events(send_pending_done, press->pending);
    delete press;
}

// The main thread has handled the press: the hold starts.
static void hold_press(void *data)
{
    Press *press = (Press *)data;
    fsapp_automation_input_hold(press->frames, release_press, press);
}

// sdl.key.press: the press, then the release after the hold; done after the release.
static void handle_press(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    SDL_Scancode scancode;
    if (!find_key(request, &scancode)) {
        return;
    }
    int64_t frames =
        fsapp_automation_request_get_integer(request, "frames", FSAPP_AUTOMATION_INPUT_HOLD_FRAMES);
    if (frames < 1) {
        fsapp_automation_send_error(request, "frames must be 1 or more");
        return;
    }
    if (!push_key(scancode, true)) {
        fsapp_automation_send_error(request, "could not push the event: %s", SDL_GetError());
        return;
    }
    Press *press = new Press{scancode, frames, fsapp_automation_defer(request)};
    fsapp_automation_call_after_events(hold_press, press);
}

// The main thread has handled the text's event: the text can go.
static void send_text_done(void *data)
{
    Text *text = (Text *)data;
    SDL_free(text->text);
    send_pending_done(text->pending);
    delete text;
}

// sdl.text: one text input event; done once the main thread has handled it.
static void handle_text(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    const char *value = fsapp_automation_request_get_string(request, "text", "");
    if (value[0] == '\0') {
        fsapp_automation_send_error(request, "text is empty");
        return;
    }
    char *copy = SDL_strdup(value);
    if (!fsapp_synthetic_push_text(copy)) {
        SDL_free(copy);
        fsapp_automation_send_error(request, "could not push the event: %s", SDL_GetError());
        return;
    }
    fsapp_automation_call_after_events(send_text_done,
                                       new Text{copy, fsapp_automation_defer(request)});
}

// ------------------------------------------------------------------------------------------------
// The mouse.

static const fsapp_automation_field_t g_move_fields[] = {
    {"x", FSAPP_AUTOMATION_NUMBER, true},
    {"y", FSAPP_AUTOMATION_NUMBER, true},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

static const fsapp_automation_field_t g_move_by_fields[] = {
    {"dx", FSAPP_AUTOMATION_NUMBER, true},
    {"dy", FSAPP_AUTOMATION_NUMBER, true},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

static const fsapp_automation_field_t g_button_fields[] = {
    {"button", FSAPP_AUTOMATION_STRING, true},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

static const fsapp_automation_field_t g_click_fields[] = {
    {"button", FSAPP_AUTOMATION_STRING, true},
    {"frames", FSAPP_AUTOMATION_INTEGER, false},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

// The channel's mouse position in window coordinates, for the events.
static void get_window_position(float *x, float *y)
{
    fsapp_main_convert_to_window_position(g_input.mouse_x, g_input.mouse_y, x, y);
}

// Pushes motion to the channel's position (in window coordinates) with the relative motion.
static bool push_motion(float xrel, float yrel)
{
    float x, y;
    get_window_position(&x, &y);
    SDL_LogDebug(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] Mouse motion to %g,%g (relative %g,%g)",
                 g_input.mouse_x, g_input.mouse_y, xrel, yrel);
    g_input.click_motion_x += xrel;
    g_input.click_motion_y += yrel;
    if (!fsapp_synthetic_push_mouse_motion(x, y, xrel, yrel, g_input.buttons)) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] Could not push a mouse event: %s",
                    SDL_GetError());
        return false;
    }
    return true;
}

// sdl.mouse.move: to a position in host window pixels, sent in window coordinates (as a real
// mouse's), with the relative motion from the last position; done once the main thread has
// handled it.
static void handle_move(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    float old_x, old_y;
    get_window_position(&old_x, &old_y);
    g_input.mouse_x = (float)fsapp_automation_request_get_number(request, "x", 0.0);
    g_input.mouse_y = (float)fsapp_automation_request_get_number(request, "y", 0.0);
    float x, y;
    get_window_position(&x, &y);
    if (!push_motion(x - old_x, y - old_y)) {
        fsapp_automation_send_error(request, "could not push the event: %s", SDL_GetError());
        return;
    }
    fsapp_automation_call_after_events(send_pending_done, fsapp_automation_defer(request));
}

// sdl.mouse.move_by: relative motion, as from a grabbed mouse (in relative mouse mode, which hides
// the pointer), at the channel's position, which stays; done once the main thread has handled it.
// REVIEW: dx and dy are the event's xrel and yrel as they are (the units of a mouse's relative
// motion, which the emulation's mouse takes), not pixels; the position does not move, so with the
// grab off the UI sees motion that goes nowhere.
static void handle_move_by(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    float dx = (float)fsapp_automation_request_get_number(request, "dx", 0.0);
    float dy = (float)fsapp_automation_request_get_number(request, "dy", 0.0);
    if (!push_motion(dx, dy)) {
        fsapp_automation_send_error(request, "could not push the event: %s", SDL_GetError());
        return;
    }
    fsapp_automation_call_after_events(send_pending_done, fsapp_automation_defer(request));
}

// The request's button, by its name (left, middle or right); replies err and returns false for
// another name.
static bool find_button(fsapp_automation_request_t *request, Uint8 *button)
{
    const char *name = fsapp_automation_request_get_string(request, "button", "");
    if (SDL_strcmp(name, "left") == 0) {
        *button = SDL_BUTTON_LEFT;
    } else if (SDL_strcmp(name, "middle") == 0) {
        *button = SDL_BUTTON_MIDDLE;
    } else if (SDL_strcmp(name, "right") == 0) {
        *button = SDL_BUTTON_RIGHT;
    } else {
        fsapp_automation_send_error(request, "unknown button: %s (left, middle or right)", name);
        return false;
    }
    return true;
}

// SDL's double-click time (milliseconds in its hint and on Windows): its hint, else the system's on
// Windows, else 500 ms.
static int64_t get_double_click_ns(void)
{
    const char *hint = SDL_GetHint(SDL_HINT_MOUSE_DOUBLE_CLICK_TIME);
    if (hint != NULL && hint[0] != '\0') {
        return SDL_MS_TO_NS((int64_t)SDL_atoi(hint));
    }
#ifdef _WIN32
    return SDL_MS_TO_NS((int64_t)GetDoubleClickTime());
#else
    return SDL_MS_TO_NS(500);
#endif
}

// SDL's double-click radius in window coordinates: its hint, else 32.
static float get_double_click_radius(void)
{
    const char *hint = SDL_GetHint(SDL_HINT_MOUSE_DOUBLE_CLICK_RADIUS);
    if (hint != NULL && hint[0] != '\0') {
        return (float)SDL_atoi(hint);
    }
    return 32.0f;
}

// Pushes the button's press or release at the channel's position, with the click count SDL would
// give: a press is counted (fsapp-clicks.h), a release has its press's count.
static bool push_button(Uint8 button, bool down)
{
    fsapp_clicks_t *clicks = &g_input.clicks[button - 1];
    if (down) {
        fsapp_clicks_press(clicks, (int64_t)SDL_GetTicksNS(), g_input.click_motion_x,
                           g_input.click_motion_y, get_double_click_ns(),
                           get_double_click_radius());
        g_input.buttons |= SDL_BUTTON_MASK(button);
    } else {
        g_input.buttons &= ~SDL_BUTTON_MASK(button);
    }
    float x, y;
    get_window_position(&x, &y);
    SDL_LogDebug(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] Mouse button %d %s at %g,%g (clicks %d)",
                 button, down ? "down" : "up", g_input.mouse_x, g_input.mouse_y, clicks->count);
    if (!fsapp_synthetic_push_mouse_button(button, down, (Uint8)clicks->count, x, y)) {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[AUTO] Could not push a mouse event: %s",
                    SDL_GetError());
        return false;
    }
    return true;
}

// sdl.mouse.down and sdl.mouse.up: done once the main thread has handled the event.
static void handle_button(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    Uint8 button;
    if (!find_button(request, &button)) {
        return;
    }
    bool down = SDL_strcmp(fsapp_automation_request_get_command(request), "sdl.mouse.down") == 0;
    if (!push_button(button, down)) {
        fsapp_automation_send_error(request, "could not push the event: %s", SDL_GetError());
        return;
    }
    fsapp_automation_call_after_events(send_pending_done, fsapp_automation_defer(request));
}

// The click's release, on the main thread when its hold is over; done once the main thread has
// handled it.
static void release_click(void *data)
{
    Click *click = (Click *)data;
    // REVIEW: As for a key's press: if the release cannot be pushed, the button stays down for the
    // UI and the emulation; the click is done all the same.
    push_button(click->button, false);
    fsapp_automation_call_after_events(send_pending_done, click->pending);
    delete click;
}

// The main thread has handled the click's press: the hold starts.
static void hold_click(void *data)
{
    Click *click = (Click *)data;
    fsapp_automation_input_hold(click->frames, release_click, click);
}

// sdl.mouse.click: the press, then the release after the hold (as sdl.key.press's); done after the
// release.
static void handle_click(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    Uint8 button;
    if (!find_button(request, &button)) {
        return;
    }
    int64_t frames =
        fsapp_automation_request_get_integer(request, "frames", FSAPP_AUTOMATION_INPUT_HOLD_FRAMES);
    if (frames < 1) {
        fsapp_automation_send_error(request, "frames must be 1 or more");
        return;
    }
    if (!push_button(button, true)) {
        fsapp_automation_send_error(request, "could not push the event: %s", SDL_GetError());
        return;
    }
    Click *click = new Click{button, frames, fsapp_automation_defer(request)};
    fsapp_automation_call_after_events(hold_click, click);
}

// ------------------------------------------------------------------------------------------------
// The input grab.

static const fsapp_automation_field_t g_grab_fields[] = {
    {"on", FSAPP_AUTOMATION_BOOLEAN, true},
    {NULL, FSAPP_AUTOMATION_STRING, false},
};

// The grab's done, once the main thread has handled the events after the toggle: the program's
// frame hook has set relative mouse mode by then (it runs after the events of the main loop's pass
// that toggled it).
static void send_grab_done(void *pending)
{
    fsapp_automation_reply_t *reply =
        fsapp_automation_create_pending_done((fsapp_automation_pending_t *)pending);
    fsapp_automation_reply_add_boolean(reply, "grab", fsapp_input_is_grab_wanted());
    fsapp_automation_send_reply(reply);
}

// grab: the input grab on or off, toggled as the shortcut (Mod+G) and the middle button do, which
// change nothing while a UI surface is the key target: then err.
// REVIEW: err rather than done with the state unchanged, so that a test cannot go on unaware. Off
// while the grab is suspended (wanted, but a UI surface has the keys) gives err too, since the
// toggle does nothing then.
static void handle_grab(fsapp_automation_request_t *request, void *data)
{
    (void)data;
    bool on = fsapp_automation_request_get_boolean(request, "on", false);
    if (fsapp_input_is_grab_wanted() != on) {
        SDL_Log("[AUTO] Input grab %s (grab command)", on ? "on" : "off");
        fsapp_input_toggle_grab();
    }
    if (fsapp_input_is_grab_wanted() != on) {
        fsapp_automation_send_error(request,
                                    "the input grab cannot be turned %s while a UI window has the "
                                    "keyboard focus (as with the shortcut)",
                                    on ? "on" : "off");
        return;
    }
    fsapp_automation_call_after_events(send_grab_done, fsapp_automation_defer(request));
}

// status's grab: whether the input grab is on (wanted; suspended while a UI window has the keys).
static void add_status_fields(fsapp_automation_reply_t *reply, void *data)
{
    (void)data;
    fsapp_automation_reply_add_boolean(reply, "grab", fsapp_input_is_grab_wanted());
}

// ------------------------------------------------------------------------------------------------

void fsapp_automation_input_init(void)
{
    if (g_input.mutex != NULL) {
        return;
    }
    g_input.mutex = SDL_CreateMutex();
    // Never deleted: for the program's lifetime.
    g_input.frame_holds = new std::vector<FrameHold>();
    fsapp_automation_add_command("sdl.key.down", g_key_fields, handle_key, NULL);
    fsapp_automation_add_command("sdl.key.up", g_key_fields, handle_key, NULL);
    fsapp_automation_add_command("sdl.key.press", g_press_fields, handle_press, NULL);
    fsapp_automation_add_command("sdl.text", g_text_fields, handle_text, NULL);
    fsapp_automation_add_command("sdl.mouse.move", g_move_fields, handle_move, NULL);
    fsapp_automation_add_command("sdl.mouse.move_by", g_move_by_fields, handle_move_by, NULL);
    fsapp_automation_add_command("sdl.mouse.down", g_button_fields, handle_button, NULL);
    fsapp_automation_add_command("sdl.mouse.up", g_button_fields, handle_button, NULL);
    fsapp_automation_add_command("sdl.mouse.click", g_click_fields, handle_click, NULL);
    fsapp_automation_add_command("grab", g_grab_fields, handle_grab, NULL);
    fsapp_automation_add_status_fields(add_status_fields, NULL);
}
