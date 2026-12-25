#ifndef FSUAE_PYTHONPLUGINS_H
#define FSUAE_PYTHONPLUGINS_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Python plugins' emulation halves: Python code in the plugin folders (Plugin.ini's [python]
// emulation entry point) that runs on the emulation thread at the frame boundary, in a Python
// interpreter of its own with its own GIL, so that it never waits for the UI thread (nor the UI
// thread for it). The interpreter is created at a session's first frame boundary and ended with
// the session. The plugins' API is the emulation API (od-fs/Python/fsuae/api/emulation),
// implemented in fsuae.api.plugin._host on top of the _fsuae_plugin extension module here.
// FSUAE_PYTHON_PLUGINS=0 turns them off, and the plugins' UI halves too (loaded in the main
// interpreter by fsuae.api.plugin._uihost, which gets the plugin folders from the module, chooses the
// plugins once a run and hands those with an emulation half to every session through it).

// Registers the _fsuae_plugin extension module; before Python is initialised.
void fsuae_pythonplugins_init(void);

// At the frame boundary, after the frame has been handed to fsemu, on the emulation thread, with
// the frame that has just ended (fsuae.api.emulation.v1.Frame): its frame number, the emulated
// frame's nominal length, whether the emulation is warping, and whether a savestate has been
// restored since the last call (fsuae_pythonplugins_on_state_restored) in the session.
void fsuae_pythonplugins_on_frame_end(int64_t number, double duration_ms, bool warp);

// A savestate has been restored, on the emulation thread: the next frame end says so.
void fsuae_pythonplugins_on_state_restored(void);

// The session has ended, on the emulation thread: ends the emulation interpreter, and forgets a
// restore no frame end has reported.
void fsuae_pythonplugins_on_session_ended(void);

#ifdef __cplusplus
}
#endif

#endif // FSUAE_PYTHONPLUGINS_H
