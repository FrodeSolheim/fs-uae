#ifndef FSUAE_PLUGINS_H
#define FSUAE_PLUGINS_H

#ifdef __cplusplus
extern "C" {
#endif

void fsuae_plugins_init(void);

// Calls callback with each plugin folder (one with a Plugin.ini or Version.txt) in the plugins
// directories, in the order native plugins are looked up in, each folder once.
void fsuae_plugins_for_each_folder(void (*callback)(const char *folder, void *data), void *data);

#ifdef __cplusplus
}
#endif

#endif /* FSUAE_PLUGINS_H */
