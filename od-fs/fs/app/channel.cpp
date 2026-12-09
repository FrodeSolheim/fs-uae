/*
 * Channels: typed text messages posted from any thread and read on one thread.
 *
 * Copyright (c) 2025-2026 Frode Solheim
 */

#include <Python.h>

#include "fs/app/channel.h"

#include <SDL3/SDL.h>
#include <glib.h>

#include "fs/app/frame.h"
#include "fs/app/main.h"
#include "fs/app/util.h"

typedef struct fsapp_channel_message {
    int type;
    char *data;
} fsapp_channel_message_t;

struct fsapp_channel {
    SDL_Mutex *mutex;
    GList *messages;
    fsapp_channel_message_t *read_message;
    // Signalled when a message is posted or the channel is woken (fsapp_channel_wait), under the
    // mutex; woken is set by fsapp_channel_wake until a wait sees it.
    SDL_Condition *condition;
    bool woken;
};

void fsapp_channel_lock(fsapp_channel_t *channel)
{
    SDL_LockMutex(channel->mutex);
}

void fsapp_channel_unlock(fsapp_channel_t *channel)
{
    SDL_UnlockMutex(channel->mutex);
}

void fsapp_channel_post_message(fsapp_channel_t *channel, int type, const char *data)
{
    fsapp_channel_message_t *message = FSAPP_UTIL_MALLOC0(fsapp_channel_message_t);
    message->type = type;
    message->data = g_strdup(data);

    fsapp_channel_lock(channel);
    channel->messages = g_list_append(channel->messages, message);
    SDL_SignalCondition(channel->condition);
    fsapp_channel_unlock(channel);

    // The main channel is read by the main loop (in a frame hook), which is woken so the message
    // is handled promptly also when the loop is waiting.
    if (channel == g_fsapp_main_channel) {
        fsapp_frame_wake();
    }
}

bool fsapp_channel_get_next_message(fsapp_channel_t *channel, int *type, const char **data)
{
    fsapp_channel_message_t *message = channel->read_message;

    if (message) {
        g_free(message->data);
        free(message);
        channel->read_message = NULL;
    }

    fsapp_channel_lock(channel);

    if (channel->messages) {
        message = (fsapp_channel_message_t *)channel->messages->data;
        *type = message->type;
        *data = message->data;
        channel->read_message = message;

        GList *first = channel->messages;
        channel->messages = g_list_remove_link(first, channel->messages);
        g_list_free_1(first);

        fsapp_channel_unlock(channel);
        return true;
    }

    fsapp_channel_unlock(channel);
    return false;
}

bool fsapp_channel_has_message_of_type(fsapp_channel_t *channel, int type)
{
    fsapp_channel_lock(channel);
    bool found = false;
    for (GList *item = channel->messages; item && !found; item = item->next) {
        found = ((fsapp_channel_message_t *)item->data)->type == type;
    }
    fsapp_channel_unlock(channel);
    return found;
}

bool fsapp_channel_wait(fsapp_channel_t *channel, int64_t timeout_ns)
{
    // SDL's timeout is in milliseconds, rounded up so that the wait does not end early.
    int64_t timeout_ms = SDL_NS_TO_MS(SDL_max(timeout_ns, (int64_t)0) + SDL_NS_PER_MS - 1);
    fsapp_channel_lock(channel);
    if (channel->messages == NULL && !channel->woken) {
        SDL_WaitConditionTimeout(channel->condition, channel->mutex,
                                 (Sint32)SDL_min(timeout_ms, SDL_MAX_SINT32));
    }
    channel->woken = false;
    bool waiting = channel->messages != NULL;
    fsapp_channel_unlock(channel);
    return waiting;
}

void fsapp_channel_wake(fsapp_channel_t *channel)
{
    fsapp_channel_lock(channel);
    channel->woken = true;
    SDL_SignalCondition(channel->condition);
    fsapp_channel_unlock(channel);
}

static void fsapp_channel_python_destructor(PyObject *font_capsule)
{
#ifdef FSAPP_DEBUG_CLEANUP
    printf("fsapp_channel_python_destructor FIXME: Not implemented\n");
#endif

    // FIXME: Maybe unref fsapp_channel
}

fsapp_channel_t *fsapp_channel_create(void)
{
    fsapp_channel_t *channel = FSAPP_UTIL_MALLOC0(fsapp_channel_t);
    channel->mutex = SDL_CreateMutex();
    channel->messages = NULL;
    channel->condition = SDL_CreateCondition();
    return channel;
}

static PyObject *fsapp_channel_python_create(PyObject *self, PyObject *args)
{
    if (!PyArg_ParseTuple(args, ":create")) {
        return NULL;
    }

    fsapp_channel_t *channel = fsapp_channel_create();

    // FIXME: fsapp_refable?
    // FIXME: Maybe make fsapp_channel refable!
    // fsapp_refable_init_with_finalizer(font, fsapp_font_finalize);

    PyObject *capsule = PyCapsule_New(channel, "fsapp_channel_t", fsapp_channel_python_destructor);
    return capsule;
}

static PyObject *fsapp_channel_python_add_message(PyObject *self, PyObject *args)
{
    PyObject *channel_capsule;
    int type;
    const char *data;
    if (!PyArg_ParseTuple(args, "Ois:add_message", &channel_capsule, &type, &data)) {
        return NULL;
    }
    fsapp_channel_t *channel =
        (fsapp_channel_t *)PyCapsule_GetPointer(channel_capsule, "fsapp_channel_t");
    if (channel == NULL) {
        return NULL;
    }
    fsapp_channel_post_message(channel, type, data);
    Py_RETURN_NONE;
}

static PyMethodDef fsapp_channel_python_methods[] = {
    {"create", fsapp_channel_python_create, METH_VARARGS, "..."},
    {"add_message", fsapp_channel_python_add_message, METH_VARARGS, "..."},
    {NULL, NULL, 0, NULL}};

static PyModuleDef fsapp_events_python_module = {PyModuleDef_HEAD_INIT,
                                                 "_fsapp_channel",
                                                 NULL,
                                                 -1,
                                                 fsapp_channel_python_methods,
                                                 NULL,
                                                 NULL,
                                                 NULL,
                                                 NULL};

static PyObject *fsapp_channel_python_init(void)
{
    return PyModule_Create(&fsapp_events_python_module);
}

void fsapp_channel_init(void)
{
    static bool initialized;
    if (initialized) {
        return;
    }
    initialized = true;

    PyImport_AppendInittab("_fsapp_channel", &fsapp_channel_python_init);
}
