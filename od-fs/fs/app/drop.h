/*
 * Files dragged over and dropped on the host window, passed on to the UI thread.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSAPP_DROP_H
#define FSAPP_DROP_H

#include <SDL3/SDL.h>

#ifdef __cplusplus
extern "C" {
#endif

// The app events (fs/app/events.h) of a drag and a drop. Those with a position name the surface
// under it (fsapp_input_find_drop_target), by its id as surface events name it
// (_fsapp_surface.get_id), in decimal as strdata2 (NULL over no surface), and give the position in
// that surface's buffer pixels as floatdata and floatdata2 (in the host window's pixels over no
// surface).
//
// A file dropped, with its path as strdata.
#define FSAPP_DROP_FILE_EVENT "FSAPP_DROP_FILE"
// Something dragged over the host window has moved to a position (SDL tells nothing of what it is
// until it is dropped).
#define FSAPP_DROP_POSITION_EVENT "FSAPP_DROP_POSITION"
// The drag has ended: dropped, or left the host window.
#define FSAPP_DROP_COMPLETE_EVENT "FSAPP_DROP_COMPLETE"

// Passes the drop events of the host window on to the UI thread as app events, whatever the file
// is: what it is for is the UI's to decide. A dropped file (SDL_EVENT_DROP_FILE, one per file)
// becomes FSAPP_DROP_FILE, a drag's position FSAPP_DROP_POSITION and its end FSAPP_DROP_COMPLETE;
// dropped text and the drag's begin are ignored. The positions are in pixels already
// (fsapp_main_convert_event_to_pixels). Returns true for every drop event, which goes nowhere else
// (not to the event hooks or the raw copy for the UI thread, which would point at data SDL frees
// after the event), and false for any other event. The host window side.
bool fsapp_drop_handle_event(const SDL_Event *event);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_DROP_H */
