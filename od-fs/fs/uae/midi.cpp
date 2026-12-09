/*
 * The built-in MT-32 and CM-32L emulation's session warning, and its test aid (see fs/uae/midi.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/uae/midi.h"

#include <SDL3/SDL.h>

#include <string>

#define DUMMY_KEEP_INCLUDE_ORDER
#include "sysconfig.h"
#include "sysdeps.h"
#undef DUMMY_KEEP_INCLUDE_ORDER

#include "options.h"
#include "serial_host.h"
#include "uae.h"
#include "uae/fs.h"

#include "fs/uae/report.h"

// The rate a game sets the serial port to for MIDI (serial.cpp passes it to setbaud as the
// original rate).
#define MIDI_BAUD_RATE 31400

// The folder without the separator at its end, as the warning's path.
static std::string shown_folder(const char *folder)
{
    std::string shown = folder;
    while (shown.size() > 1 && (shown.back() == '/' || shown.back() == '\\')) {
        shown.pop_back();
    }
    return shown;
}

// The ROMs that are missing, as the log names them.
static const char *missing_roms(bool has_control_rom, bool has_pcm_rom)
{
    if (!has_control_rom && !has_pcm_rom) {
        return "control and PCM ROMs are";
    }
    return has_control_rom ? "PCM ROM is" : "control ROM is";
}

void uae_fs_midi_emu_open_failed(bool cm32l, const char *rom_folder, bool has_control_rom,
                                 bool has_pcm_rom)
{
    const std::string model = cm32l ? "CM-32L" : "MT-32";
    std::string title = model + " ROMs not found";
    // The same for every case, without the folder: the alert's Open MT-32 ROM folder opens it.
    const std::string body = "Games play without " + model +
                             " music. The control and PCM ROMs are missing from your ROMs "
                             "folder, or weren’t recognised.";
    std::string folder;
    // What exactly went wrong and the folder, for the log.
    std::string details;
    if (rom_folder == nullptr) {
        TCHAR roms_dir[MAX_DPATH];
        fetch_rompath(roms_dir, MAX_DPATH);
        folder = std::string(roms_dir) + "MT-32";
        details = "the folder for the " + model + " ROMs does not exist";
    } else if (!has_control_rom || !has_pcm_rom) {
        folder = shown_folder(rom_folder);
        details = "the " + model + " " + missing_roms(has_control_rom, has_pcm_rom) +
                  " missing or not recognised";
    } else {
        title = model + " ROMs could not be used";
        folder = shown_folder(rom_folder);
        details = "the ROMs could not be used together (" +
                  std::string(cm32l ? "a CM-32L control ROM needs a CM-32L PCM ROM"
                                    : "an MT-32 control ROM needs an MT-32 PCM ROM") +
                  ")";
    }
    SDL_Log("%s: %s (%s)", title.c_str(), details.c_str(), folder.c_str());
    fsuae_report_add_warning(uae_fs_current_launch(), "mt32-roms", title.c_str(), body.c_str(), "");
}

void fsuae_midi_test_open_midi(void)
{
    static bool checked;
    static int count;
    static int launch = -1;
    static int remaining;
    if (!checked) {
        checked = true;
        const char *value = SDL_getenv("FSUAE_TEST_OPEN_MIDI");
        if (value && value[0]) {
            count = SDL_max(SDL_atoi(value), 1);
            SDL_Log("Test MIDI opening at the first %d frames of each launch "
                    "(FSUAE_TEST_OPEN_MIDI)",
                    count);
        }
    }
    if (count == 0) {
        return;
    }
    if (uae_fs_current_launch() != launch) {
        launch = uae_fs_current_launch();
        remaining = count;
    }
    if (remaining > 0) {
        remaining -= 1;
        SDL_Log("Test MIDI opening: launch %d, the serial port at the MIDI baud rate "
                "(FSUAE_TEST_OPEN_MIDI)",
                launch);
        setbaud(MIDI_BAUD_RATE, MIDI_BAUD_RATE);
    }
}
