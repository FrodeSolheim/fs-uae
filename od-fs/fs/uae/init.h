#ifndef FSUAE_INIT_H
#define FSUAE_INIT_H

#include <stdbool.h>
#include <stdio.h>

#include "fs/uae/directories.h"

#ifdef __cplusplus
extern "C" {
#endif

bool fsuae_init(int argc, char *argv[], int *error);

// The default data directory, where Paths.ini is, also in a chosen or portable run (which does not
// create it); "" when it was not found. NULL before fsuae_init.
const char *fsuae_init_get_default_data_dir(void);

// What chose the data directory: "option" (--base-dir), "environment" (FS_UAE_BASE_DIR),
// "portable" or "default_data_dir" (the default data directory's Paths.ini, or the default data
// directory itself); "" before fsuae_init.
const char *fsuae_init_get_base_dir_source(void);

// The directories resolved at startup. NULL before fsuae_init has resolved them.
const fsuae_directories_result_t *fsuae_init_get_directories(void);

// A known directory, absolute. NULL before fsuae_init has resolved the directories.
const char *fsuae_init_get_known_dir(fsuae_directories_known_dir_t dir);

#ifdef __cplusplus
}
#endif

#endif /* FSUAE_INIT_H */
