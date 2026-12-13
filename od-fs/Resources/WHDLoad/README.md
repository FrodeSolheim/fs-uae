# WHDLoad

The WHDLoad support archives FS-UAE bundles: the files a WHDLoad game needs besides the game itself come from them. Each archive is byte-identical to the one its original site publishes, and FS-UAE reads the files it needs out of it every time a WHDLoad game is started; nothing is unpacked here.

| File | SHA-1 | Source | Files taken from it |
|------|-------|--------|---------------------|
| `WHDLoad_19.2_usr.lzx` | `e5eb76fa73eaf3c0dc68df201caa800ad5d5053f` | `https://whdload.de/whdload/old-whdload/WHDLoad_19.2_usr.lzx` | `C/WHDLoad` |
| `skick346.lha` | `403bc01200e761900b5b80b56809805a1c65f955` | Aminet, `util/boot/skick346.lha` | the Kickstart relocation tables, `Kickstarts/*.RTB`, as `Devs/Kickstarts/*.RTB` |
| `xpk_User.lha` | `e3a3fe89161ae93b7809336fccd0f3055319d0e9` | Aminet, `util/pack/xpk_User.lha` | `xpkmaster.library` and its sublibraries, as `Libs/xpkmaster.library` and `Libs/compressors/xpk*.library` |
| `jst.lha` | `57fb691232a94b636b12b5f189a07254250616d9` | Aminet, `game/patch/jst.lha` | `jst_usr/bin/OSEmu.400`, as `C/OSEmu.400` |

WHDLoad 19.2 is the version a game runs with unless its configuration chooses another (`whdload_version`): `DEFAULT_VERSION` in `fsgameutil/whdloadsupport.py`, the same in FS-UAE Launcher. A change to it needs its release archive here, which a test checks (`od-fs/tests/whdload`). Other versions are looked for as their release archives, under the names whdload.de uses (`WHDLoad_<version>_usr.lzx`), in the `WHDLoad` folder in the `Resources` folder in the data folder, which is looked in before the `Resources` folder of each plugin and this one. A file put there is used instead of the one here.

Every file taken from an archive is checked against its known SHA-1 (`fsgameutil/whdloadsupport.py`), as is `C/WHDLoad` of every known WHDLoad version.

`C/uae-configuration` comes from `../UAE/uae-configuration`.

## Licences

**WHDLoad** is copyright 1995–2019 by Bert Jahn. From its licence (`Docs/en/copy.html` in the archive): "Commercial use is only allowed with an explicit, written permission by the author. It is strictly prohibited to modify any part of the WHDLoad package, except the source files which may be modified for reuse. Redistributing is only allowed if it is absolutely free of charge."

**SKick** 3.46, a Kickstart soft-kicker by Pavel Troller (SinSoft), maintained by Jean-François Fabre since version 3.44. From `SKick.doc`: "This archive may be freely redistributed, but only in totally unchanged state, i.e. no files can be added, deleted, modified etc."

**XPK** 5.2a, by Dirk Stöcker and others. From its readme: "XPK is copyrighted, but freely distributable for non-commercial use. Some parts of XPK have a different legal status, ie. PD, GPL or shareware." From `XpkMaster.guide`, of the sublibraries: "These libraries may be freely distributed, as long as they are kept in their original, complete, and unmodified form."

**JST** 4.7, by Jean-François Fabre and Ralf Huvendiek; OSEmu was "originally written by Harry and maintained/improved by Mr Larmer, Bert Jahn and me" (the JST guide). From its documentation: "JOTDStartup is FREEWARE!", and "JST binary, source and my HD work can be distributed freely. However, I keep intellectual property for all that stuff."
