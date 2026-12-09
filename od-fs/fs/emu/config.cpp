#define FSEMU_INTERNAL
#include "fs/emu/config.h"

#include "fs/emu/option.h"

int fsemu_config_read_bool_default(const char *name, bool *result, bool default_value)
{
    return fsemu_option_read_bool_default(name, result, default_value);
}
