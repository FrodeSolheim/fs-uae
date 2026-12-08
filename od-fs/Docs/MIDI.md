# MIDI

Amiga programs play MIDI music through the serial port, as if a MIDI interface were connected to it. FS-UAE sends it to a MIDI output: the built-in MT-32 or CM-32L emulation (see [MT-32 emulation](MT-32%20emulation.md)), or a MIDI device on your computer, such as a hardware synthesiser or a software synthesiser like FluidSynth. The serial port's data goes to the MIDI output when a program switches the port to MIDI speed.

## Choosing the MIDI output

A configuration chooses its MIDI output on the Audio page of the configuration window:

- **None**: no MIDI.
- **Auto MT-32** and **Auto General MIDI**: the game's music is for an MT-32 or for a General MIDI synthesiser, and plays on the device chosen for it in Settings (below). The choice shows which device that is, for example "Auto General MIDI (Default MIDI device)".
- **The built-in MT-32 or CM-32L emulation.**
- **A MIDI device** by its name.

The Auto choices keep a configuration independent of the computer it runs on. A WHDLoad archive with `MT32` in its name gets Auto MT-32.

## Settings

In Settings, under MIDI, choose the devices the Auto choices stand for:

- **MT-32 device**: the built-in MT-32 emulation (the default), the built-in CM-32L emulation, a MIDI device or None.
- **General MIDI device**: the system's default MIDI device (the default), another MIDI device or None.

The system's default device depends on the system. On Windows it is usually the Microsoft GS Wavetable Synth, which plays General MIDI. On Linux it is often Midi Through, which plays nothing: choose your synthesiser instead. On macOS there may be no default device.

The devices are kept in `Settings.ini` (see [Folders used by FS-UAE](Folders.md)), as `midi_mt32_device` and `midi_out_device` (left out when they are the default). A change applies to configurations started afterwards; one that runs keeps the device it started with.

## The device lists

The device lists show the MIDI devices found when the window opened. To list a device connected later, or a synthesiser program started since, click Refresh devices in Settings. While a game plays through a MIDI device, the list stays as it was when the game started. A configuration window's list is the one from when the window opened.

FS-UAE finds MIDI devices with the PortMidi library. A build without it lists no devices, and only the built-in emulation can be used.

## Device names

A device is chosen and saved by its name. When the configuration starts, a device that is not connected gives no MIDI output, and the log says `MIDI OUT: '<name>' not found`.

On Linux, a device's name is its ALSA sequencer port's name, for example `Standard` for the Munt program or `Midi Through Port-0`. `aconnect -o` lists the ports that can be played to, under their programs (clients):

    client 14: 'Midi Through' [type=kernel]
        0 'Midi Through Port-0'
    client 128: 'FLUID Synth (11883)' [type=user,pid=11883]
        0 'Synth input port (11883:0)'
    client 129: 'Munt MT-32' [type=user,pid=11907]
        0 'Standard'

Some programs put their process ID in their names, as FluidSynth does above, so the name changes each time the program starts and a device chosen once is not found the next time. Give such a program a fixed name (see FluidSynth below). When two devices have the same name, the first one is used.

## In configuration files

- `fs.midiout_device_name`: the MIDI output. A device's name, `default` (the system's default device), `none`, `Munt MT-32` or `Munt CM-32L` (the built-in emulation), or `auto:mt32` or `auto:gm` (Auto MT-32 and Auto General MIDI). WinUAE's `win32.midiout_device_name` is read too.
- `fs.midiin_device_name`: the MIDI input, a device's name, `default` or `none`. It can only be set in the file for now.
- `fs.midirouter = true`: the MIDI input device's messages also go to the MIDI output device, so that a keyboard connected to the input plays the synthesiser while the Amiga program also gets them (WinUAE's MIDI router; `win32.midirouter` is read too). The default is `false`.
- `sound_volume_midi`: the MIDI volume as an attenuation, from `0` (full volume, the default) to `100` (silent). For a MIDI device it scales the notes' velocities and pressure.
- Older configurations name the devices in the serial port instead: `fs.serial_port = midi:<output>[,<input>]`. It is used when no MIDI output is chosen, and a device that is not found there means the system's default device.

## FluidSynth

FluidSynth is a software synthesiser that plays General MIDI with a SoundFont, such as `FluidR3_GM.sf2` (on Debian and Ubuntu, in the `fluid-soundfont-gm` package).

On Linux, start it with a fixed name, so that its device keeps its name:

    fluidsynth -a alsa -m alsa_seq -l -i -s --portname=FluidSynth \
        /usr/share/sounds/sf2/FluidR3_GM.sf2

Its device is then `FluidSynth`. Without `--portname`, it is named after its process ID, for example `Synth input port (11883:0)`.

On macOS, install it with Homebrew (`brew install fluidsynth`) and start it the same way:

    fluidsynth -l -i -s --portname=FluidSynth FluidR3_GM.sf2

Its device is named after the port, `FluidSynth`.

Then choose it as the General MIDI device in Settings (Refresh devices lists it if Settings were open).

## Munt

The built-in MT-32 emulation is usually all you need. To use the Munt program (mt32emu-qt) instead, choose its device as the MT-32 device in Settings. Its name is `Standard` on Linux, `Mt32EmuPort` on macOS and `MT-32 Synth Emulator` on Windows.

## Credits

MIDI support via the PortMidi library was originally contributed by Christian Vogelgsang.
