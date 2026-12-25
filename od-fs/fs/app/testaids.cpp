/*
 * Test aids for headless runs of the main loop (see fs/app/testaids.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/app/testaids.h"

#include <SDL3/SDL.h>

#include <algorithm>
#include <string>
#include <vector>

#include "fs/app/main.h"
#include "fs/app/synthetic.h"
#include "fs/app/time.h"

// The simulated display: set when the main loop starts, and only read after that.
static struct {
    bool enabled;
    double refresh_rate_hz;
    // Tick 0, when the main loop started.
    int64_t first_tick_ns;
    // How late the swap returns on the late ticks (FSAPP_SIMULATED_DISPLAY_LATE_US), 0 for never.
    int64_t late_swap_ns;
    // The compositor's lead (FSAPP_SIMULATED_DISPLAY_LEAD_US), 0 for none, and the swap held
    // before (its number and tick, 0 for none), whose presentation the next frame record reports.
    int64_t lead_ns;
    int64_t held_swap_number;
    int64_t held_tick_ns;
    // Whether its refreshes are reported (FSAPP_SIMULATED_DISPLAY_REFRESHES), and the next tick to
    // report (its number).
    bool reports_refreshes;
    // How early or late they are reported at most (FSAPP_SIMULATED_DISPLAY_NOISE_US).
    int64_t refresh_noise_ns;
    int64_t next_refresh;
} simulated_display;

// The simulated drawing delay: set when the main loop starts.
static struct {
    // The delay, 0 when it is off.
    int64_t delay_ns;
    // The one swap that is delayed, or 0 for every swap.
    int64_t swap_number;
} simulated_render;

// An event of the test input's sequence: a key's press or release, a file dragged to a position,
// the drag's end, a file dropped, a click, text typed, the input method's composition, or the
// system's theme changing.
struct test_input_event {
    enum event_kind { KEY, DRAG, DRAG_END, DROP, CLICK, TEXT, EDIT, THEME };
    // When, in nanoseconds from when the main loop started.
    int64_t at_ns;
    event_kind kind;
    // A key event's.
    SDL_Scancode scancode;
    bool down;
    // A drop's path, or the text of a text or edit event (which outlives the event pushed).
    std::string text;
    // A drag's position, in window coordinates.
    float x;
    float y;
    // A theme change's new theme.
    SDL_SystemTheme theme;

    static test_input_event key(int64_t at_ns, SDL_Scancode scancode, bool down)
    {
        return {at_ns, KEY, scancode, down, {}, 0.0f, 0.0f, SDL_SYSTEM_THEME_UNKNOWN};
    }

    static test_input_event drag(int64_t at_ns, float x, float y)
    {
        return {at_ns, DRAG, SDL_SCANCODE_UNKNOWN, false, {}, x, y, SDL_SYSTEM_THEME_UNKNOWN};
    }

    static test_input_event drag_end(int64_t at_ns)
    {
        return {at_ns, DRAG_END, SDL_SCANCODE_UNKNOWN,    false, {},
                0.0f,  0.0f,     SDL_SYSTEM_THEME_UNKNOWN};
    }

    static test_input_event click(int64_t at_ns, float x, float y)
    {
        return {at_ns, CLICK, SDL_SCANCODE_UNKNOWN, false, {}, x, y, SDL_SYSTEM_THEME_UNKNOWN};
    }

    static test_input_event drop(int64_t at_ns, const std::string &path)
    {
        return {at_ns, DROP, SDL_SCANCODE_UNKNOWN,    false, path,
                0.0f,  0.0f, SDL_SYSTEM_THEME_UNKNOWN};
    }

    static test_input_event typed(int64_t at_ns, event_kind kind, const std::string &text)
    {
        return {at_ns, kind, SDL_SCANCODE_UNKNOWN,    false, text,
                0.0f,  0.0f, SDL_SYSTEM_THEME_UNKNOWN};
    }

    static test_input_event system_theme(int64_t at_ns, SDL_SystemTheme theme)
    {
        return {at_ns, THEME, SDL_SCANCODE_UNKNOWN, false, {}, 0.0f, 0.0f, theme};
    }
};

// Test input: set when the main loop starts, then used by its timer's callback only.
static struct {
    SDL_Scancode scancode;
    // Whether the next event is the press (else the release).
    bool press;
    // The sequence (empty for a key pressed and released in a loop), the next event in it, when the
    // main loop started, and the modifiers its keys hold down.
    std::vector<test_input_event> sequence;
    size_t next;
    int64_t start_ns;
    SDL_Keymod modifiers;
    // The timer that pushes the events, 0 when the test input is off.
    SDL_TimerID timer;
    // Whether a drag is under way, and its last position (window coordinates), where a drop is.
    bool dragging;
    float drag_x;
    float drag_y;
} test_input;

// The test display scale: read at the first call, 0 when it is off.
static struct {
    bool read;
    float scale;
} test_display_scale;

// Turns the simulated display on when FSAPP_SIMULATED_DISPLAY_HZ gives a refresh rate (such as 50
// or 59.94), with its first tick now.
static void simulated_display_init(void)
{
    const char *value = SDL_getenv("FSAPP_SIMULATED_DISPLAY_HZ");
    if (!value || !value[0]) {
        return;
    }
    double refresh_rate_hz = SDL_strtod(value, NULL);
    if (!(refresh_rate_hz >= 1.0 && refresh_rate_hz <= 1000.0)) {
        SDL_Log("FSAPP_SIMULATED_DISPLAY_HZ=%s is not a refresh rate (1 to 1000 Hz), ignored",
                value);
        return;
    }
    simulated_display.enabled = true;
    simulated_display.refresh_rate_hz = refresh_rate_hz;
    simulated_display.first_tick_ns = (int64_t)SDL_GetTicksNS();
    SDL_Log("Simulated display: %.3f Hz (FSAPP_SIMULATED_DISPLAY_HZ), the swap waits for its next "
            "tick unless the swap interval is 0",
            refresh_rate_hz);
    const char *refreshes = SDL_getenv("FSAPP_SIMULATED_DISPLAY_REFRESHES");
    if (refreshes && SDL_strcmp(refreshes, "1") == 0) {
        simulated_display.reports_refreshes = true;
        SDL_Log("Simulated display: its refreshes are reported "
                "(FSAPP_SIMULATED_DISPLAY_REFRESHES)");
        const char *noise = SDL_getenv("FSAPP_SIMULATED_DISPLAY_NOISE_US");
        if (noise && noise[0]) {
            long long noise_us = SDL_strtoll(noise, NULL, 10);
            if (noise_us < 1 || noise_us >= 1000000.0 / refresh_rate_hz / 2) {
                SDL_Log("FSAPP_SIMULATED_DISPLAY_NOISE_US=%s is not a time in microseconds shorter "
                        "than half the refresh period, ignored",
                        noise);
            } else {
                simulated_display.refresh_noise_ns = (int64_t)SDL_US_TO_NS(noise_us);
                SDL_Log("Simulated display: its refreshes are reported up to %lld us early or late "
                        "(FSAPP_SIMULATED_DISPLAY_NOISE_US)",
                        noise_us);
            }
        }
    }
    const char *late = SDL_getenv("FSAPP_SIMULATED_DISPLAY_LATE_US");
    if (late && late[0]) {
        long long late_us = SDL_strtoll(late, NULL, 10);
        if (late_us < 1 || late_us >= 1000000.0 / refresh_rate_hz) {
            SDL_Log("FSAPP_SIMULATED_DISPLAY_LATE_US=%s is not a time in microseconds shorter than "
                    "the refresh period, ignored",
                    late);
        } else {
            simulated_display.late_swap_ns = (int64_t)SDL_US_TO_NS(late_us);
            SDL_Log("Simulated display: the swap returns %lld us late on about half the ticks "
                    "(FSAPP_SIMULATED_DISPLAY_LATE_US)",
                    late_us);
        }
    }
    const char *lead = SDL_getenv("FSAPP_SIMULATED_DISPLAY_LEAD_US");
    if (lead && lead[0]) {
        long long lead_us = SDL_strtoll(lead, NULL, 10);
        if (lead_us < 1 || lead_us >= 1000000.0 / refresh_rate_hz / 2) {
            SDL_Log("FSAPP_SIMULATED_DISPLAY_LEAD_US=%s is not a time in microseconds shorter than "
                    "half the refresh period, ignored",
                    lead);
        } else {
            simulated_display.lead_ns = (int64_t)SDL_US_TO_NS(lead_us);
            SDL_Log(
                "Simulated display: the swap returns %lld us before its tick, which is reported "
                "as its presentation (FSAPP_SIMULATED_DISPLAY_LEAD_US)",
                lead_us);
        }
    }
}

// Turns the simulated drawing delay on when FSAPP_SIMULATED_RENDER_US gives a delay in microseconds
// (up to a second), for every swap, or followed by @ and the number of the one swap to delay (such
// as 3000 or 8000@60).
static void simulated_render_init(void)
{
    const char *value = SDL_getenv("FSAPP_SIMULATED_RENDER_US");
    if (!value || !value[0]) {
        return;
    }
    char *end = NULL;
    long long delay_us = SDL_strtoll(value, &end, 10);
    long long swap_number = 0;
    bool valid = end != value && delay_us >= 1 && delay_us <= 1000000;
    if (valid && *end == '@') {
        const char *swap = end + 1;
        swap_number = SDL_strtoll(swap, &end, 10);
        valid = end != swap && swap_number >= 1;
    }
    if (!valid || *end != '\0') {
        SDL_Log("FSAPP_SIMULATED_RENDER_US=%s is not a delay in microseconds (1 to 1000000), "
                "optionally followed by @ and a swap number, ignored",
                value);
        return;
    }
    simulated_render.delay_ns = (int64_t)SDL_US_TO_NS(delay_us);
    simulated_render.swap_number = swap_number;
    if (swap_number) {
        SDL_Log("Simulated drawing delay: rendering finished %lld us late on swap %lld "
                "(FSAPP_SIMULATED_RENDER_US)",
                delay_us, swap_number);
    } else {
        SDL_Log("Simulated drawing delay: rendering finished %lld us late on every swap "
                "(FSAPP_SIMULATED_RENDER_US)",
                delay_us);
    }
}

// Pushes a key event, with the modifiers the test input holds down.
static void push_key(SDL_Scancode scancode, bool down)
{
    fsapp_synthetic_push_key(scancode, down, &test_input.modifiers);
}

// Pushes a drop event for the host window, as SDL sends one. data is the sequence's path (or NULL),
// which outlives the event.
static void push_drop_event(SDL_EventType type, float x, float y, const char *data)
{
    SDL_Event event;
    SDL_zero(event);
    event.type = type;
    event.drop.timestamp = SDL_GetTicksNS();
    event.drop.windowID = fsapp_synthetic_get_host_window_id();
    event.drop.x = x;
    event.drop.y = y;
    event.drop.data = data;
    SDL_PushEvent(&event);
}

// Pushes a drag's position, after its begin when it is the first.
static void push_drag(float x, float y)
{
    if (!test_input.dragging) {
        test_input.dragging = true;
        push_drop_event(SDL_EVENT_DROP_BEGIN, 0.0f, 0.0f, NULL);
    }
    test_input.drag_x = x;
    test_input.drag_y = y;
    push_drop_event(SDL_EVENT_DROP_POSITION, x, y, NULL);
}

// Pushes a left click (a press and its release) at a position in window coordinates, after the
// mouse's motion there.
static void push_click(float x, float y)
{
    fsapp_synthetic_push_mouse_motion(x, y, 0.0f, 0.0f, 0);
    fsapp_synthetic_push_mouse_button(SDL_BUTTON_LEFT, true, 1, x, y);
    fsapp_synthetic_push_mouse_button(SDL_BUTTON_LEFT, false, 1, x, y);
}

// Pushes text typed, or the input method's composition, as SDL sends them while text input is on.
// text is the sequence's, which outlives the event.
static void push_text(bool typed, const std::string &text)
{
    if (typed) {
        fsapp_synthetic_push_text(text.c_str());
    } else {
        fsapp_synthetic_push_text_editing(text.c_str());
    }
}

static void push_drag_end(void)
{
    test_input.dragging = false;
    push_drop_event(SDL_EVENT_DROP_COMPLETE, 0.0f, 0.0f, NULL);
}

// Pushes a file dropped on the host window: at the drag's position, and then the drag's end, while
// a drag is under way, else at 0, 0 alone.
static void push_drop(const std::string &path)
{
    if (test_input.dragging) {
        push_drop_event(SDL_EVENT_DROP_FILE, test_input.drag_x, test_input.drag_y, path.c_str());
        push_drag_end();
    } else {
        push_drop_event(SDL_EVENT_DROP_FILE, 0.0f, 0.0f, path.c_str());
    }
}

// The test input's timer (on SDL's timer thread): pushes the next key event, as input that comes
// from outside the main loop does, whatever the main thread is doing. Returns the period, so that
// it is called again then.
static Uint64 SDLCALL test_input_push(void *userdata, SDL_TimerID timer_id, Uint64 interval_ns)
{
    (void)userdata;
    (void)timer_id;
    push_key(test_input.scancode, test_input.press);
    test_input.press = !test_input.press;
    return interval_ns;
}

// The sequence's timer (on SDL's timer thread): pushes the events that are due, in order, and
// returns the time to the next one (0, which ends the timer, after the last).
static Uint64 SDLCALL test_input_push_sequence(void *userdata, SDL_TimerID timer_id,
                                               Uint64 interval_ns)
{
    (void)userdata;
    (void)timer_id;
    (void)interval_ns;
    int64_t now_ns = (int64_t)SDL_GetTicksNS() - test_input.start_ns;
    while (test_input.next < test_input.sequence.size() &&
           test_input.sequence[test_input.next].at_ns <= now_ns) {
        const test_input_event &event = test_input.sequence[test_input.next++];
        if (event.kind == test_input_event::DROP) {
            SDL_Log("Test input: drop %s (FSAPP_TEST_INPUT)", event.text.c_str());
            push_drop(event.text);
            continue;
        }
        if (event.kind == test_input_event::TEXT || event.kind == test_input_event::EDIT) {
            SDL_Log("Test input: %s \"%s\" (FSAPP_TEST_INPUT)",
                    event.kind == test_input_event::TEXT ? "text" : "edit", event.text.c_str());
            push_text(event.kind == test_input_event::TEXT, event.text);
            continue;
        }
        if (event.kind == test_input_event::DRAG) {
            SDL_Log("Test input: drag %g %g (FSAPP_TEST_INPUT)", event.x, event.y);
            push_drag(event.x, event.y);
            continue;
        }
        if (event.kind == test_input_event::CLICK) {
            SDL_Log("Test input: click %g %g (FSAPP_TEST_INPUT)", event.x, event.y);
            push_click(event.x, event.y);
            continue;
        }
        if (event.kind == test_input_event::DRAG_END) {
            SDL_Log("Test input: drag end (FSAPP_TEST_INPUT)");
            push_drag_end();
            continue;
        }
        if (event.kind == test_input_event::THEME) {
            SDL_Log("Test input: theme %s (FSAPP_TEST_INPUT)",
                    event.theme == SDL_SYSTEM_THEME_DARK ? "dark" : "light");
            // The system's theme changing, as SDL tells it (SDL_SetSystemTheme is SDL's own).
            fsapp_main_set_test_system_theme(event.theme);
            SDL_Event theme_event;
            SDL_zero(theme_event);
            theme_event.type = SDL_EVENT_SYSTEM_THEME_CHANGED;
            theme_event.common.timestamp = SDL_GetTicksNS();
            SDL_PushEvent(&theme_event);
            continue;
        }
        SDL_Log("Test input: %s %s (FSAPP_TEST_INPUT)", SDL_GetScancodeName(event.scancode),
                event.down ? "down" : "up");
        push_key(event.scancode, event.down);
    }
    if (test_input.next == test_input.sequence.size()) {
        return 0;
    }
    int64_t wait_ns = test_input.sequence[test_input.next].at_ns - now_ns;
    return (Uint64)SDL_max(wait_ns, (int64_t)1);
}

// A key of the sequence by its name: SDL's scancode name (such as "B", "Return", "Left Alt" or
// "Application", the Menu key), or Mod for the shortcut modifier (Left Alt, Left GUI on macOS).
static SDL_Scancode get_scancode(const std::string &name)
{
    if (name == "Mod") {
        return fsapp_main_get_shortcut_mod_scancode();
    }
    return SDL_GetScancodeFromName(name.c_str());
}

// Adds an item of the sequence (<ms>:<keys>, <ms>:click <x> <y>, <ms>:drag <x> <y>, <ms>:dragend,
// <ms>:drop <path>, <ms>:text <text>, <ms>:edit [<text>] or <ms>:theme <light|dark>) to it;
// returns false when it is not one. The keys
// are a chord (names joined by +, pressed in order and released in reverse order), or "down " or
// "up " and one key, pressed or released alone.
static bool add_sequence_item(const std::string &item)
{
    size_t colon = item.find(':');
    if (colon == std::string::npos || colon == 0) {
        return false;
    }
    char *end = NULL;
    long long ms = SDL_strtoll(item.c_str(), &end, 10);
    if (end != item.c_str() + colon || ms < 0) {
        return false;
    }
    int64_t at_ns = (int64_t)SDL_MS_TO_NS(ms);
    std::string keys = item.substr(colon + 1);
    if (keys == "dragend") {
        test_input.sequence.push_back(test_input_event::drag_end(at_ns));
        return true;
    }
    if (keys == "theme light" || keys == "theme dark") {
        SDL_SystemTheme theme =
            keys == "theme dark" ? SDL_SYSTEM_THEME_DARK : SDL_SYSTEM_THEME_LIGHT;
        test_input.sequence.push_back(test_input_event::system_theme(at_ns, theme));
        return true;
    }
    if (keys.rfind("click ", 0) == 0) {
        float x, y;
        char rest;
        if (SDL_sscanf(keys.c_str() + 6, "%f %f%c", &x, &y, &rest) != 2) {
            return false;
        }
        test_input.sequence.push_back(test_input_event::click(at_ns, x, y));
        return true;
    }
    if (keys.rfind("drag ", 0) == 0) {
        float x, y;
        char rest;
        if (SDL_sscanf(keys.c_str() + 5, "%f %f%c", &x, &y, &rest) != 2) {
            return false;
        }
        test_input.sequence.push_back(test_input_event::drag(at_ns, x, y));
        return true;
    }
    if (keys.rfind("text ", 0) == 0 || keys.rfind("edit ", 0) == 0 || keys == "edit") {
        bool typed = keys[0] == 't';
        std::string text = keys.size() > 5 ? keys.substr(5) : "";
        if (typed && text.empty()) {
            return false;
        }
        test_input.sequence.push_back(test_input_event::typed(
            at_ns, typed ? test_input_event::TEXT : test_input_event::EDIT, text));
        return true;
    }
    if (keys.rfind("drop ", 0) == 0) {
        std::string path = keys.substr(5);
        if (path.empty()) {
            return false;
        }
        test_input.sequence.push_back(test_input_event::drop(at_ns, path));
        return true;
    }
    bool down = keys.rfind("down ", 0) == 0;
    if (down || keys.rfind("up ", 0) == 0) {
        SDL_Scancode scancode = get_scancode(keys.substr(down ? 5 : 3));
        if (scancode == SDL_SCANCODE_UNKNOWN) {
            return false;
        }
        test_input.sequence.push_back(test_input_event::key(at_ns, scancode, down));
        return true;
    }
    std::vector<SDL_Scancode> chord;
    size_t start = 0;
    while (true) {
        size_t plus = keys.find('+', start);
        SDL_Scancode scancode = get_scancode(keys.substr(start, plus - start));
        if (scancode == SDL_SCANCODE_UNKNOWN) {
            return false;
        }
        chord.push_back(scancode);
        if (plus == std::string::npos) {
            break;
        }
        start = plus + 1;
    }
    for (SDL_Scancode scancode : chord) {
        test_input.sequence.push_back(test_input_event::key(at_ns, scancode, true));
    }
    for (size_t i = chord.size(); i > 0; i--) {
        test_input.sequence.push_back(test_input_event::key(at_ns, chord[i - 1], false));
    }
    return true;
}

// Turns the test input's sequence on (FSAPP_TEST_INPUT with items <ms>:<keys>, <ms>:click <x> <y>,
// <ms>:drag <x> <y>, <ms>:dragend, <ms>:drop <path>, <ms>:text <text>, <ms>:edit [<text>] or
// <ms>:theme <light|dark>, comma-separated).
static void test_input_init_sequence(const char *value)
{
    std::string text = value;
    size_t start = 0;
    while (start <= text.size()) {
        size_t comma = text.find(',', start);
        std::string item = text.substr(start, comma - start);
        if (!add_sequence_item(item)) {
            SDL_Log(
                "FSAPP_TEST_INPUT: \"%s\" is not <ms>:<keys> (a chord such as Mod+B, down or up "
                "and a key, click or drag and a position, dragend, drop and a path, text and a "
                "text, edit and a text or none, or theme light or dark), ignored",
                item.c_str());
            test_input.sequence.clear();
            return;
        }
        if (comma == std::string::npos) {
            break;
        }
        start = comma + 1;
    }
    // In time order; the events of one time keep their order.
    std::stable_sort(
        test_input.sequence.begin(), test_input.sequence.end(),
        [](const test_input_event &a, const test_input_event &b) { return a.at_ns < b.at_ns; });
    test_input.start_ns = (int64_t)SDL_GetTicksNS();
    int64_t first_ns = test_input.sequence[0].at_ns;
    test_input.timer =
        SDL_AddTimerNS((Uint64)SDL_max(first_ns, (int64_t)1), test_input_push_sequence, NULL);
    if (test_input.timer == 0) {
        SDL_Log("Test input: could not add its timer: %s", SDL_GetError());
        return;
    }
    SDL_Log("Test input: a sequence of %d events (FSAPP_TEST_INPUT=%s)",
            (int)test_input.sequence.size(), value);
}

// Turns the test input on when FSAPP_TEST_INPUT gives its period in milliseconds, and optionally
// SDL's name of the key after a comma (such as 37 or "37,Right Ctrl"), or a sequence of timed
// keys (such as "4000:F12,5000:Application,5500:Right,6000:Return,8000:Mod+B").
static void test_input_init(void)
{
    const char *value = SDL_getenv("FSAPP_TEST_INPUT");
    if (!value || !value[0]) {
        return;
    }
    if (SDL_strchr(value, ':')) {
        test_input_init_sequence(value);
        return;
    }
    int period_ms = SDL_atoi(value);
    const char *comma = SDL_strchr(value, ',');
    SDL_Scancode scancode = comma ? SDL_GetScancodeFromName(comma + 1) : SDL_SCANCODE_LSHIFT;
    if (period_ms < 1 || scancode == SDL_SCANCODE_UNKNOWN) {
        SDL_Log("FSAPP_TEST_INPUT=%s is not a period in milliseconds (and a key name), ignored",
                value);
        return;
    }
    test_input.scancode = scancode;
    test_input.press = true;
    Uint64 period_ns = (Uint64)period_ms * SDL_NS_PER_MS;
    test_input.timer = SDL_AddTimerNS(period_ns, test_input_push, NULL);
    if (test_input.timer == 0) {
        SDL_Log("Test input: could not add its timer: %s", SDL_GetError());
        return;
    }
    SDL_Log("Test input: %s pressed or released every %d ms (FSAPP_TEST_INPUT)",
            SDL_GetScancodeName(scancode), period_ms);
}

void fsapp_testaids_init(void)
{
    simulated_display_init();
    simulated_render_init();
    test_input_init();
}

bool fsapp_testaids_is_display_simulated(void)
{
    return simulated_display.enabled;
}

double fsapp_testaids_get_simulated_refresh_rate_hz(void)
{
    return simulated_display.refresh_rate_hz;
}

int64_t fsapp_testaids_get_next_simulated_tick_ns(int64_t now_ns)
{
    double period_ns = (double)SDL_NS_PER_SECOND / simulated_display.refresh_rate_hz;
    int64_t tick =
        (int64_t)SDL_floor((double)(now_ns - simulated_display.first_tick_ns) / period_ns);
    int64_t tick_ns;
    do {
        tick++;
        tick_ns = simulated_display.first_tick_ns + (int64_t)SDL_floor(tick * period_ns + 0.5);
    } while (tick_ns <= now_ns);
    return tick_ns;
}

int64_t fsapp_testaids_get_simulated_late_swap_ns(int64_t tick_ns)
{
    if (simulated_display.late_swap_ns == 0) {
        return 0;
    }
    double period_ns = (double)SDL_NS_PER_SECOND / simulated_display.refresh_rate_hz;
    uint32_t tick =
        (uint32_t)SDL_lround((double)(tick_ns - simulated_display.first_tick_ns) / period_ns);
    // The top bit of a multiplicative hash of the tick's number, so the pattern is irregular but
    // the same in every run.
    uint32_t hash = tick * 2654435761u;
    return hash >> 31 ? simulated_display.late_swap_ns : 0;
}

int64_t fsapp_testaids_get_simulated_lead_ns(void)
{
    return simulated_display.lead_ns;
}

bool fsapp_testaids_take_simulated_presentation(int64_t swap_number, int64_t tick_ns,
                                                fsapp_frame_presented_t *presented)
{
    bool taken = false;
    if (simulated_display.held_tick_ns != 0) {
        SDL_zerop(presented);
        presented->swap_number = simulated_display.held_swap_number;
        presented->presented_ns = simulated_display.held_tick_ns;
        presented->refresh_ns =
            (int64_t)SDL_round((double)SDL_NS_PER_SECOND / simulated_display.refresh_rate_hz);
        presented->sequence = (uint64_t)simulated_display.held_swap_number;
        presented->flags = FSAPP_FRAME_PRESENTED_VSYNC | FSAPP_FRAME_PRESENTED_HW_CLOCK |
                           FSAPP_FRAME_PRESENTED_HW_COMPLETION;
        presented->mode = FSAPP_FRAME_PRESENTED_MODE_NONE;
        taken = true;
    }
    simulated_display.held_swap_number = swap_number;
    simulated_display.held_tick_ns = tick_ns;
    return taken;
}

int fsapp_testaids_take_simulated_refreshes(int64_t now_ns,
                                            fsapp_frame_display_refresh_t *refreshes, int max)
{
    if (!simulated_display.reports_refreshes || now_ns < simulated_display.first_tick_ns) {
        return 0;
    }
    double period_ns = (double)SDL_NS_PER_SECOND / simulated_display.refresh_rate_hz;
    int64_t last =
        (int64_t)SDL_floor((double)(now_ns - simulated_display.first_tick_ns) / period_ns);
    int64_t first = SDL_max(simulated_display.next_refresh, last - max + 1);
    int count = 0;
    for (int64_t tick = first; tick <= last; tick++) {
        fsapp_frame_display_refresh_t *refresh = &refreshes[count++];
        SDL_zerop(refresh);
        refresh->refresh_ns =
            simulated_display.first_tick_ns + (int64_t)SDL_floor((double)tick * period_ns + 0.5);
        if (simulated_display.refresh_noise_ns > 0) {
            // -100 to 100, the same in every run.
            refresh->refresh_ns +=
                simulated_display.refresh_noise_ns * (tick * 7919 % 201 - 100) / 100;
        }
        refresh->period_ns = (int64_t)SDL_round(period_ns);
    }
    simulated_display.next_refresh = last + 1;
    return count;
}

int64_t fsapp_testaids_get_simulated_render_delay_ns(int64_t swap_number)
{
    if (simulated_render.swap_number != 0 && swap_number != simulated_render.swap_number) {
        return 0;
    }
    return simulated_render.delay_ns;
}

// REVIEW: Only the display scale is replaced, not the host window's size or pixel density, so the
// window is as large in pixels as on a display at that scale with a pixel density of 1 (Windows,
// X11), not as on macOS or Wayland.
float fsapp_testaids_override_display_scale(float display_scale)
{
    if (!test_display_scale.read) {
        test_display_scale.read = true;
        const char *value = SDL_getenv("FSAPP_TEST_DISPLAY_SCALE");
        if (value && value[0]) {
            float scale = (float)SDL_atof(value);
            if (scale > 0.0f) {
                test_display_scale.scale = scale;
                SDL_Log("Test display scale: %g (FSAPP_TEST_DISPLAY_SCALE)", scale);
            } else {
                SDL_Log("FSAPP_TEST_DISPLAY_SCALE=%s is not a scale more than 0, ignored", value);
            }
        }
    }
    return test_display_scale.scale > 0.0f ? test_display_scale.scale : display_scale;
}

void fsapp_testaids_quit(void)
{
    if (test_input.timer != 0) {
        SDL_RemoveTimer(test_input.timer);
        test_input.timer = 0;
    }
}
