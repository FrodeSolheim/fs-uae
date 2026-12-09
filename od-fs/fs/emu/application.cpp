#define FSEMU_INTERNAL
#include "fs/emu/application.h"

#include "fs/log.h"
#include "fs/app/util.h"
#include "fs/emu/module.h"

// ----------------------------------------------------------------------------

int fsemu_application_log_level = SDL_LOG_PRIORITY_INFO;

static struct {
    bool initialized;
    char *name;
} fsemu_application;

void fsemu_application_set_name(const char *name)
{
    fsapp_assert_release(name != NULL);
    if (fsemu_application.name) {
        fsemu_application_log("Changing name might not work in practice\n");
        free(fsemu_application.name);
    }
    fsemu_application.name = strdup(name);
}

const char *fsemu_application_name(void)
{
    fsapp_assert_release(fsemu_application.name != NULL);
    return fsemu_application.name;
}

// ----------------------------------------------------------------------------

static void fsemu_application_quit(void)
{
}

// ----------------------------------------------------------------------------

void fsemu_application_init(void)
{
    if (FSEMU_MODULE_INIT(application)) {
        return;
    }
}
