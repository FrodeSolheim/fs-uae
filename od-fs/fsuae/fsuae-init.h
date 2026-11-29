#ifndef FSUAE_INIT_H
#define FSUAE_INIT_H

#include <stdbool.h>
#include <stdio.h>

#include "fsuae-directories.h"

#ifdef __cplusplus
extern "C" {
#endif

bool fsuae_init(int argc, char *argv[], int *error);

// The data directory: the folder Paths.ini is in. NULL before fsuae_init.
const char *fsuae_init_get_data_dir(void);

// The directories resolved at startup, from Paths.ini or directory detection. NULL before
// fsuae_init has resolved them.
const fsuae_directories_result_t *fsuae_init_get_directories(void);

// A known directory, absolute. NULL before fsuae_init has resolved the directories.
const char *fsuae_init_get_known_dir(fsuae_directories_known_dir_t dir);

#ifdef __cplusplus
}
#endif

#endif /* FSUAE_INIT_H */
