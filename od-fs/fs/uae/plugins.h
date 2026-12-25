#ifndef FSUAE_PLUGINS_H
#define FSUAE_PLUGINS_H

#ifdef __cplusplus
extern "C" {
#endif

void fsuae_plugins_init(void);

// Calls callback with each plugin folder (one with a Plugin.ini or Version.txt) in the plugins
// directories, in the order native plugins are looked up in, each folder once.
void fsuae_plugins_for_each_folder(void (*callback)(const char *folder, void *data), void *data);

// The path of a native plugin module (name without its extension, such as capsimg), looked up as
// UAE's plugins are: in the plugin folders of the user's Plugins directory, FS-UAE's own and the
// application's directory, in their Libs/<host triplet> folders first. NULL if there is none. Free
// it with SDL_free.
char *fsuae_plugins_find_module(const char *name);

#ifdef __cplusplus
}
#endif

#endif /* FSUAE_PLUGINS_H */
