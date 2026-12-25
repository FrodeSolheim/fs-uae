"""FS-UAE's plugin API: what a plugin may use, and all FS-UAE promises.

- fsuae.api.plugin: the core, the plugin objects given to a plugin's entry points (UIPlugin,
  EmulationPlugin), which give the parts;
- fsuae.api.session: FS-UAE's sessions (plugin.session_api(1));
- fsuae.api.picture: the emulated picture, shown with the area fit (plugin.picture_api(1));
- fsuae.api.window: FS-UAE's main window (plugin.window_api(1));
- fsuae.api.emulation: the emulation API, in the emulation interpreter (plugin.emulation_api(1));
- and fsapp.api.surface, the surface API (plugin.surface_api(1)).

The rest of fsuae is FS-UAE's own. Kept light: importing it imports nothing else, and the API's
public modules import in plain Python, without FS-UAE's native modules or its own code, so that a
plugin's logic can be tested outside FS-UAE with fakes of the interfaces. Each part is versioned on
its own (v1, ...); version 1 of each is provisional: it may still change until it is declared
stable."""
