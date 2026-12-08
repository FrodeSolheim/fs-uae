/*
 * The built-in MT-32 and CM-32L emulation (midiemu.cpp): the session warning sent when its ROMs
 * cannot be used (uae_fs_midi_emu_open_failed in include/uae/fs.h), and a test aid that opens it.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSUAE_MIDI_H
#define FSUAE_MIDI_H

#ifdef __cplusplus
extern "C" {
#endif

// FSUAE_TEST_OPEN_MIDI=<n>: the guest's serial port is set to the MIDI baud rate (setbaud) at each
// of the launch's first n emulated frames, as a game does when its music starts, so that the MIDI
// output (the built-in MT-32 emulation, for example) opens without a game. Called by the emulation
// thread at the end of every emulated frame; does nothing without the variable.
void fsuae_midi_test_open_midi(void);

#ifdef __cplusplus
}
#endif

#endif /* FSUAE_MIDI_H */
