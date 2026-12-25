# Makefile.am for FS-UAE

# LIBS="$PTHREAD_LIBS $LIBS"
# AM_CFLAGS="$CFLAGS $PTHREAD_CFLAGS"
# CXXFLAGS="$CXXFLAGS $PTHREAD_CFLAGS"
# CC="$PTHREAD_CC"
# CXX="$PTHREAD_CXX"

SUBDIRS =

# make distcheck configures the unpacked tarball with the PKG_CONFIG_PATH this build was configured
# with (as od-fs/configure passes it for the SDL3 overlay), which configure would otherwise not see
# there unless it is in the environment.
AM_DISTCHECK_CONFIGURE_FLAGS = PKG_CONFIG_PATH='$(PKG_CONFIG_PATH)'

# make dist names the tarball (and the directory in it) for the version FS-UAE shows (FSUAE_VERSION
# in configure.ac): fs-uae-<version>.tar.gz for a release, or for example
# fs-uae-5.0.8-dev.<date>T<time>+g<hash>.tar.gz from another commit. The tarball has the version in
# .tarball-version, which configure reads, so that builds from it show the same version. A version
# from git must still be the checkout's (configure is not run again by a commit).
distdir = $(PACKAGE)-$(FSUAE_VERSION)

dist-hook:
	@if test "$(FSUAE_VERSION_FROM_GIT)" = yes; then \
	  version=`$(PYTHON) "$(srcdir)/od-fs/build/dist/version.py" "$(srcdir)"` || exit 1; \
	  if test "$$version" != "$(FSUAE_VERSION)"; then \
	    echo "Error: configured for the version $(FSUAE_VERSION), but the checkout's is" \
	      "$$version: run configure again" >&2; \
	    exit 1; \
	  fi; \
	fi
	echo '$(FSUAE_VERSION)' > $(distdir)/.tarball-version
	for dir in $(DIST_SOURCE_DIRS); do \
	  find "$(distdir)/$$dir" \( -name '*.o' -o -name '*.a' -o -name .dirstamp \) -type f \
	    -exec rm -f {} + || exit 1; \
	  find "$(distdir)/$$dir" -name .deps -type d -prune -exec rm -rf {} + || exit 1; \
	done

# Directories distributed whole (EXTRA_DIST; add new ones here). In a VPATH build, distdir also
# copies the build directory's directory of the same name, with its objects, which a build from the
# tarball would then take for up to date (found through VPATH) and fail to link.
DIST_SOURCE_DIRS = 86box od-fs/3rdparty/amitools od-fs/3rdparty/cjson od-fs/3rdparty/lhafile \
	od-fs/3rdparty/mt32emu od-fs/3rdparty/plutosvg od-fs/3rdparty/plutovg

WARNINGS =

CM_CFLAGS = -Werror=return-type

AM_CFLAGS = $(PTHREAD_CFLAGS)
AM_CPPFLAGS =
AM_CXXFLAGS = $(PTHREAD_CFLAGS) -std=gnu++17
AM_LDFLAGS =

# FIXME: DEBUG BUILDS ONLY
# CM_CFLAGS += -DDEBUG

CM_CFLAGS += @ALSA_CFLAGS@
CM_CFLAGS += @FLAC_CFLAGS@
CM_CFLAGS += @FREETYPE_CFLAGS@
CM_CFLAGS += @HARFBUZZ_CFLAGS@
CM_CFLAGS += @GLIB_CFLAGS@
CM_CFLAGS += @MIR_CFLAGS@
CM_CFLAGS += @MPG123_CFLAGS@
CM_CFLAGS += @OPENGL_CFLAGS@
# CM_CFLAGS += @OS_CFLAGS@
CM_CFLAGS += @PCAP_CFLAGS@
CM_CFLAGS += @PNG_CFLAGS@
CM_CFLAGS += @PYTHON3_CFLAGS@
CM_CFLAGS += @SDL3_CFLAGS@
CM_CFLAGS += @SDL3_IMAGE_CFLAGS@
CM_CFLAGS += @SENTRY_CFLAGS@
CM_CFLAGS += @X11_CFLAGS@
CM_CFLAGS += @ZLIB_CFLAGS@
CM_CFLAGS += @ZSTD_CFLAGS@
CM_CFLAGS += $(WARNINGS)

if F_NO_STRICT_OVERFLOW
CM_CFLAGS += -fno-strict-overflow
endif

if F_NO_STRICT_ALIASING
CM_CFLAGS += -fno-strict-aliasing
endif

CM_CFLAGS += -fvisibility=hidden

# CM_CFLAGS += $PTHREAD_CFLAGS

AM_CFLAGS += $(CM_CFLAGS)
AM_CFLAGS += -std=gnu11

AM_CXXFLAGS += $(CM_CFLAGS)

# Pre-processor ---------------------------------------------------------------

AM_CPPFLAGS += @OS_CPPFLAGS@
AM_CPPFLAGS += -DUAE -DFSUAE -DFSEMU

# WinUAE/CHD code checks for PTR64 in a header
if IS_64BIT
AM_CPPFLAGS += -DPTR64
endif

if JIT
# The x86-64 JIT works in a PIE build on Linux; other hosts
# still build without PIE until they have been tested. The ARM64 JIT uses
# 64-bit addresses and does not need it (and macOS arm64 executables are
# always PIE).
if !LINUX
if !HOST_AARCH64
if FNO_PIE
AM_CPPFLAGS += -fno-pie
else
if FNO_PIE_CAP
AM_CPPFLAGS += -fno-PIE
endif
endif
if NO_PIE
AM_LDFLAGS += -no-pie
endif
endif
endif
# if WL_TDATA
# AM_LDFLAGS += -Wl,-Tdata=0x10000000
# endif
endif

# Warnings --------------------------------------------------------------------

AM_CFLAGS += -Wall
# AM_CFLAGS += -Werror=missing-declarations

AM_CXXFLAGS += -Wall
AM_CXXFLAGS += -Wno-unused-function
AM_CXXFLAGS += -Wno-unused-variable
AM_CXXFLAGS += -Wno-unused-but-set-variable
AM_CXXFLAGS += -Wno-sign-compare

# if W_CPP11_NARROWING
# AM_CXXFLAGS += -Wno-c++11-narrowing
# endif

# if W_FORMAT_OVERFLOW
# AM_CXXFLAGS += -Wno-format-overflow
# endif

# if W_NO_FORMAT_TRUNCATION
# if MACOS
# # For some reason clang on mac at least passes the configure test for
# # -Wno-format-truncation but annoyingly warns about unknown option. So
# # don't try to use this on macOS for now.
# else
# CM_CFLAGS += -Wno-format-truncation
# endif
# endif

# if W_ADDRESS
# CM_CFLAGS += -Waddress
# endif

# if W_MISSING_FORMAT_ATTRIBUTE
# CM_CFLAGS += -Wmissing-format-attribute
# endif

# if W_MISSING_DECLARATIONS
# CM_CFLAGS += -Wmissing-declarations
# endif

# if W_POINTER_ARITH
# CM_CFLAGS += -Wpointer-arith
# endif

# -----------------------------------------------------------------------------

fs_uae_LDADD =


# AM_LDFLAGS += -rdynamic
AM_LDFLAGS += @OS_LDFLAGS@

# FS-UAE.pdb with --enable-pdb (configure.ac); only for FS-UAE's executable, not the proxy.
fs_uae_LDFLAGS = $(AM_LDFLAGS) @PDB_LDFLAGS@

MSGFMT = @MSGFMT@
ZIP = @ZIP@

bin_PROGRAMS = fs-uae

libexec_PROGRAMS =

dist_doc_DATA =

noinst_PROGRAMS =
#noinst_PROGRAMS += \
#	gen/build68k \
#	gen/genblitter \
#	gen/gencomp \
#	gen/gencpu \
#	gen/genlinetoscr

noinst_LIBRARIES =

BUILT_SOURCES =
#BUILT_SOURCES += \
#	gen/linetoscr.cpp

nodist_fs_uae_SOURCES =

EXTRA_DIST =

fs_uae_SOURCES = \
	od-fs/fs/asyncqueue.cpp \
	od-fs/fs/asyncqueue.h \
	od-fs/fs/file.cpp \
	od-fs/fs/file.h \
	od-fs/fs/log.cpp \
	od-fs/fs/log.h \
	od-fs/fs/path.cpp \
	od-fs/fs/path.h \
	od-fs/fs/thread.cpp \
	od-fs/fs/thread.h \
	od-fs/fs/trace.cpp \
	od-fs/fs/trace.h \
	od-fs/fs/app/adornment.cpp \
	od-fs/fs/app/adornment.h \
	od-fs/fs/app/automation-input.cpp \
	od-fs/fs/app/automation-input.h \
	od-fs/fs/app/automation-protocol.cpp \
	od-fs/fs/app/automation-protocol.h \
	od-fs/fs/app/automation-screenshot.cpp \
	od-fs/fs/app/automation-screenshot.h \
	od-fs/fs/app/automation-ui.cpp \
	od-fs/fs/app/automation-ui.h \
	od-fs/fs/app/automation.cpp \
	od-fs/fs/app/automation.h \
	od-fs/fs/app/bitmap.cpp \
	od-fs/fs/app/bitmap.h \
	od-fs/fs/app/chain-python.cpp \
	od-fs/fs/app/chain-python.h \
	od-fs/fs/app/chain-runner.h \
	od-fs/fs/app/chain.cpp \
	od-fs/fs/app/chain.h \
	od-fs/fs/app/channel.cpp \
	od-fs/fs/app/channel.h \
	od-fs/fs/app/clicks.cpp \
	od-fs/fs/app/clicks.h \
	od-fs/fs/app/color.h \
	od-fs/fs/app/compositor.cpp \
	od-fs/fs/app/compositor.h \
	od-fs/fs/app/config.h \
	od-fs/fs/app/data.cpp \
	od-fs/fs/app/data.h \
	od-fs/fs/app/drop.cpp \
	od-fs/fs/app/drop.h \
	od-fs/fs/app/events.cpp \
	od-fs/fs/app/events.h \
	od-fs/fs/app/file.cpp \
	od-fs/fs/app/file.h \
	od-fs/fs/app/font.cpp \
	od-fs/fs/app/font.h \
	od-fs/fs/app/frame-plan.cpp \
	od-fs/fs/app/frame-plan.h \
	od-fs/fs/app/frame.h \
	od-fs/fs/app/gl.cpp \
	od-fs/fs/app/gl.h \
	od-fs/fs/app/gldraw.cpp \
	od-fs/fs/app/gldraw.h \
	od-fs/fs/app/image.cpp \
	od-fs/fs/app/image.h \
	od-fs/fs/app/input.cpp \
	od-fs/fs/app/input.h \
	od-fs/fs/app/instance.cpp \
	od-fs/fs/app/instance.h \
	od-fs/fs/app/keynames.cpp \
	od-fs/fs/app/keynames.h \
	od-fs/fs/app/main.cpp \
	od-fs/fs/app/main.h \
	od-fs/fs/app/mainthread.cpp \
	od-fs/fs/app/mainthread.h \
	od-fs/fs/app/navigation.cpp \
	od-fs/fs/app/navigation.h \
	od-fs/fs/app/os.h \
	od-fs/fs/app/pacer.h \
	od-fs/fs/app/path.cpp \
	od-fs/fs/app/path.h \
	od-fs/fs/app/pixels.cpp \
	od-fs/fs/app/pixels.h \
	od-fs/fs/app/presentation-backend.h \
	od-fs/fs/app/presentation-macos.cpp \
	od-fs/fs/app/presentation-wayland.cpp \
	od-fs/fs/app/presentation-x11.cpp \
	od-fs/fs/app/presentation.cpp \
	od-fs/fs/app/presentation.h \
	od-fs/fs/app/pyobject.h \
	od-fs/fs/app/pythonthread.cpp \
	od-fs/fs/app/pythonthread.h \
	od-fs/fs/app/refable.cpp \
	od-fs/fs/app/refable.h \
	od-fs/fs/app/routing.cpp \
	od-fs/fs/app/routing.h \
	od-fs/fs/app/shortcuts.cpp \
	od-fs/fs/app/shortcuts.h \
	od-fs/fs/app/snapshot.h \
	od-fs/fs/app/stacking.cpp \
	od-fs/fs/app/stacking.h \
	od-fs/fs/app/stream.cpp \
	od-fs/fs/app/stream.h \
	od-fs/fs/app/streamed.cpp \
	od-fs/fs/app/streamed.h \
	od-fs/fs/app/surface.cpp \
	od-fs/fs/app/surface.h \
	od-fs/fs/app/synthetic.cpp \
	od-fs/fs/app/synthetic.h \
	od-fs/fs/app/testaids.cpp \
	od-fs/fs/app/testaids.h \
	od-fs/fs/app/testscene.cpp \
	od-fs/fs/app/testscene.h \
	od-fs/fs/app/time.cpp \
	od-fs/fs/app/time.h \
	od-fs/fs/app/uisync.cpp \
	od-fs/fs/app/uisync.h \
	od-fs/fs/app/util.cpp \
	od-fs/fs/app/util.h \
	od-fs/fs/app/window.cpp \
	od-fs/fs/app/window.h \
	od-fs/fs/app/app.h \
	od-fs/fs/uae/bridge.cpp \
	od-fs/fs/uae/bridge.h \
	od-fs/fs/uae/buildinfo.cpp \
	od-fs/fs/uae/buildinfo.h \
	od-fs/fs/uae/crashreporter.cpp \
	od-fs/fs/uae/crashreporter.h \
	od-fs/fs/uae/directories.c \
	od-fs/fs/uae/directories.h \
	od-fs/fs/uae/events.cpp \
	od-fs/fs/uae/events.h \
	od-fs/fs/uae/extras.cpp \
	od-fs/fs/uae/extras.h \
	od-fs/fs/uae/floppy.cpp \
	od-fs/fs/uae/floppy.h \
	od-fs/fs/uae/hardware.cpp \
	od-fs/fs/uae/hardware.h \
	od-fs/fs/uae/init.cpp \
	od-fs/fs/uae/init.h \
	od-fs/fs/uae/main.cpp \
	od-fs/fs/uae/main.h \
	od-fs/fs/uae/mainthread.cpp \
	od-fs/fs/uae/mainthread.h \
	od-fs/fs/uae/midi.cpp \
	od-fs/fs/uae/midi.h \
	od-fs/fs/uae/messages.cpp \
	od-fs/fs/uae/messages.h \
	od-fs/fs/uae/path.cpp \
	od-fs/fs/uae/path.h \
	od-fs/fs/uae/plugins.cpp \
	od-fs/fs/uae/plugins.h \
	od-fs/fs/uae/pythonplugins.cpp \
	od-fs/fs/uae/pythonplugins.h \
	od-fs/fs/uae/report.cpp \
	od-fs/fs/uae/report.h \
	od-fs/fs/uae/settings.cpp \
	od-fs/fs/uae/settings.h \
	od-fs/libuae/libuae-config.h \
	od-fs/libuae/libuae-main.cpp \
	od-fs/libuae/libuae-main.h \
	od-fs/libuae/libuae-python.cpp \
	od-fs/libuae/libuae-python.h

if WINDOWS
nodist_fs_uae_SOURCES += od-fs/windows/fs-uae.rc
.rc.o:
	cp $(srcdir)/od-fs/windows/fs-uae.ico $(builddir)/od-fs/windows/fs-uae.ico
	$(WINDRES) $< -o $@ -I$(srcdir)/od-fs/include
else
AM_CPPFLAGS += -I$(srcdir)/od-fs/unix
endif

# -----------------------------------------------------------------------------

noinst_LIBRARIES += libuae.a
AM_CPPFLAGS += -I$(srcdir)/include
AM_CPPFLAGS += -I$(srcdir)/jit
AM_CPPFLAGS += -I$(srcdir)/od-fs
AM_CPPFLAGS += -I$(srcdir)/od-fs/include
# For includes such as "7z/LzmaDec.h" (od-fs/3rdparty/lzma-sdk/7z)
AM_CPPFLAGS += -I$(srcdir)/od-fs/3rdparty/lzma-sdk
AM_CPPFLAGS += -I$(srcdir)/od-win32

if WITH_CHD
AM_CPPFLAGS += -I$(srcdir)/mame/src/osd
AM_CPPFLAGS += -I$(srcdir)/mame/src/lib/util

# FIXME: Only for libarchivers (lzma)
AM_CPPFLAGS += -D UTF8PROC_STATIC -D_7ZIP_ST -DZ7_ST

AM_CPPFLAGS += -I${srcdir}/mame/3rdparty
AM_CPPFLAGS += -I${srcdir}/mame/3rdparty/utf8proc
AM_CPPFLAGS += -I${srcdir}/mame/src/lib
AM_CPPFLAGS += -I${srcdir}/mame/src/lib/util
AM_CPPFLAGS += -I${srcdir}/mame/src/osd
endif

fs_uae_LDADD += libuae.a
# libuae_a_CXXFLAGS = $(CM_CFLAGS) -fpermissive
libuae_a_SOURCES = \
	a2065.cpp \
	a2091.cpp \
	a4092.cpp \
	akiko.cpp \
	amax.cpp \
	ar.cpp \
	arcadia.cpp \
	aros.rom.cpp \
	audio.cpp \
	autoconf.cpp \
	blit.h \
	blitfunc.cpp \
	blitfunc.h \
	blittable.cpp \
	blitter.cpp \
	blkdev_cdimage.cpp \
	blkdev.cpp \
	bsdsocket.cpp \
	bsdsocket_results.cpp \
	calc.cpp \
	cd32_fmv_genlock.cpp \
	cd32_fmv.cpp \
	cdrom.cpp \
	cdtv.cpp \
	cdtvcr.cpp \
	cda_play.cpp \
	cfgfile.cpp \
	cia.cpp \
	consolehook.cpp \
	cpuboard.cpp \
	cpudefs.cpp \
	cpummu.cpp \
	cpummu30.cpp \
	cpustbl.cpp \
	cputbl.h \
	crc32.cpp \
	custom.cpp \
	debug.cpp \
	debuginfo.cpp \
	debugmem.cpp \
	def_icons.cpp \
	devices.cpp \
	disasm.cpp \
	disk.cpp \
	diskutil.cpp \
	dlopen.cpp \
	dongle.cpp \
	drawing.cpp \
	driveclick.cpp \
	enforcer.cpp \
	ethernet.cpp \
	events.cpp \
	expansion.cpp \
	fdi2raw.cpp \
	filesys.cpp \
	flashrom.cpp \
	fpp_native.cpp \
	fpp_softfloat.cpp \
	fpp.cpp \
	framebufferboards.cpp \
	fsdb.cpp \
	fsusage.cpp \
	gayle.cpp \
	gfxboard.cpp \
	gfxutil.cpp \
	hardfile.cpp \
	hrtmon.rom.cpp \
	ide.cpp \
	idecontrollers.cpp \
	identify.cpp \
	include/a2065.h \
	include/a2091.h \
	include/a4092.h \
	include/akiko.h \
	include/amax.h \
	include/ar.h \
	include/arcadia.h \
	include/audio.h \
	include/autoconf.h \
	include/blitter.h \
	include/blkdev.h \
	include/bsdsocket.h \
	include/bsdsocket_host.h \
	include/bsdsocket_netdb.h \
	include/bsdsocket_wait.h \
	include/calc.h \
	include/catweasel.h \
	include/cd32_fmv.h \
	include/cdtv.h \
	include/cdtvcr.h \
	include/cia.h \
	include/cda_play.h \
	include/clipboard.h \
	include/clipboard_common.h \
	include/commpipe.h \
	include/consolehook.h \
	include/cpu_prefetch.h \
	include/cpuboard.h \
	include/cpummu.h \
	include/cpummu030.h \
	include/cputest.h \
	include/crc32.h \
	include/custom.h \
	include/debug.h \
	include/debugmem.h \
	include/devices.h \
	include/disasm.h \
	include/disk.h \
	include/diskutil.h \
	include/dongle.h \
	include/draco.h \
	include/drawing.h \
	include/driveclick.h \
	include/enforcer.h \
	include/epsonprinter.h \
	include/ersatz.h \
	include/ethernet.h \
	include/events.h \
	include/execio.h \
	include/execlib.h \
	include/fdi2raw.h \
	include/filesys.h \
	include/flashrom.h \
	include/fpp.h \
	include/framebufferboards.h \
	include/fsdb.h \
	include/fsusage.h \
	include/gayle.h \
	include/genblitter.h \
	include/gensound.h \
	include/gfxboard.h \
	include/gfxfilter.h \
	include/gui.h \
	include/ide.h \
	include/idecontrollers.h \
	include/identify.h \
	include/ini.h \
	include/inputdevice.h \
	include/inputrecord.h \
	include/isofs_api.h \
	include/isofs.h \
	include/keyboard_mcu.h \
	include/keyboard.h \
	include/keybuf.h \
	include/luascript.h \
	include/mackbd.h \
	include/memory.h \
	include/memory.h \
	include/midi_parser.h \
	include/midiemu.h \
	include/mmu_common.h \
	include/moduleripper.h \
	include/mos6502.h \
	include/native2amiga_api.h \
	include/native2amiga.h \
	include/ncr_scsi.h \
	include/ncr9x_scsi.h \
	include/newcpu.h \
	include/options.h \
	include/osemu.h \
	include/packed.h \
	include/parallel.h \
	include/pci_hw.h \
	include/pci.h \
	include/picasso96.h \
	include/readcpu.h \
	include/rommgr.h \
	include/rtc.h \
	include/rtgmodes.h \
	include/sampler.h \
	include/sana2.h \
	include/savestate.h \
	include/scp.h \
	include/scsi.h \
	include/scsidev.h \
	include/serial.h \
	include/sndboard.h \
	include/specialmonitors.h \
	include/statusline.h \
	include/sysdeps.h \
	include/tabletlibrary.h \
	include/tinyxml2.h \
	include/traps.h \
	include/uae.h \
	include/uae/ahi.h \
	include/uae/api.h \
	include/uae/assert.h \
	include/uae/atomic.h \
	include/uae/attributes.h \
	include/uae/byteswap.h \
	include/uae/cdrom.h \
	include/uae/compat/windows.h \
	include/uae/compat/windows2.h \
	include/uae/debuginfo.h \
	include/uae/declarations.h \
	include/uae/dlopen.h \
	include/uae/endian.h \
	include/uae/enum.h \
	include/uae/fs.h \
	include/uae/glib.h \
	include/uae/inline.h \
	include/uae/io.h \
	include/uae/jitconfig.h \
	include/uae/likely.h \
	include/uae/limits.h \
	include/uae/log.h \
	include/uae/maccess.h \
	include/uae/memory.h \
	include/uae/mman.h \
	include/uae/patch.h \
	include/uae/ppc.h \
	include/uae/qemu.h \
	include/uae/segtracker.h \
	include/uae/slirp.h \
	include/uae/socket.h \
	include/uae/string.h \
	include/uae/tchar.h \
	include/uae/time.h \
	include/uae/types.h \
	include/uae/vm.h \
	include/uaeexe.h \
	include/uaeipc.h \
	include/uaenative.h \
	include/uaenet_common.h \
	include/uaeresource.h \
	include/uaeserial.h \
	include/uni_common.h \
	include/unpacked.h \
	include/videograb.h \
	include/x86.h \
	include/xwin.h \
	include/zarchive.h \
	include/zfile.h \
	ini.cpp \
	inputdevice.cpp \
	$(srcdir)/inputrecord.cpp \
	isofs.cpp \
	kbmcu/8048/co8048.cpp \
	kbmcu/8048/co8048.h \
	kbmcu/keyboard_mcu_6500_1.cpp \
	kbmcu/keyboard_mcu_6805.cpp \
	kbmcu/keyboard_mcu_d8039hlc.cpp \
	kbmcu/m6805/m68_internal.h \
	kbmcu/m6805/m68_ops.cpp \
	kbmcu/m6805/m68_optab_hc05.h \
	kbmcu/m6805/m68emu.cpp \
	kbmcu/m6805/m68emu.h \
	keybuf.cpp \
	logging.cpp \
	main.cpp \
	mame/a2410.cpp \
	mame/mameglue.h \
	mame/tm34010/tms34010.cpp \
	mame/tm34010/tms34010.h \
	midiemu.cpp \
	memory.cpp \
	mos6502.cpp \
	native2amiga.cpp \
	ncr_scsi.cpp \
	ncr9x_scsi.cpp \
	newcpu_common.cpp \
	newcpu.cpp \
	od-fs/clipboard_fs.cpp \
	od-generic/bsdsocket_host.cpp \
	od-generic/bsdsocket_netdb.cpp \
	od-generic/bsdsocket_wait.cpp \
	od-generic/clipboard.cpp \
	od-generic/display_modes.cpp \
	od-generic/display_modes.h \
	od-generic/midi_parser.cpp \
	od-generic/mman.cpp \
	od-generic/mman_host.h \
	od-generic/prowizard_host.cpp \
	od-generic/rtg_scaler.cpp \
	od-generic/sampler_common.cpp \
	od-generic/scaler.cpp \
	od-generic/scaler.h \
	od-generic/sound_common.cpp \
	od-generic/sound_common.h \
	od-generic/target_defaults.cpp \
	od-generic/uaenet.cpp \
	od-fs/blkdev-linux.cpp \
	od-fs/bridge.cpp \
	od-fs/callbacks.h \
	od-fs/cdimage_stubs.cpp \
	od-fs/charset.cpp \
	od-fs/clock.cpp \
	od-fs/defines.h \
	od-fs/driveclick_fs.cpp \
	od-fs/filesys_host.cpp \
	od-fs/fsdb_host.cpp \
	od-fs/fsdb_host.h \
	od-fs/gui.cpp \
	od-fs/hardfile_host.cpp \
	od-fs/input_fs.cpp \
	od-fs/ioport.cpp \
	od-fs/ioport.h \
	od-fs/joystick_fs.cpp \
	od-fs/keyboard_fs.cpp \
	od-fs/libamiga.cpp \
	od-fs/libuae.cpp \
	od-fs/libuae.h \
	od-fs/machdep/m68k.h \
	od-fs/machdep/maccess.h \
	od-fs/midi.cpp \
	od-fs/midi.h \
	od-fs/mouse_fs.cpp \
	od-fs/mp3decoder_fs.cpp \
	od-fs/unix/tchar.h \
	od-fs/options_fs.cpp \
	od-fs/parser_fs.cpp \
	od-fs/paths.cpp \
	od-fs/random.cpp \
	od-fs/include/resource.h \
	od-fs/roms.cpp \
	od-fs/sleep.h \
	od-fs/sound_fs.cpp \
	od-fs/spin.cpp \
	od-fs/statusline_fs.cpp \
	od-fs/stubs.cpp \
	od-fs/support.cpp \
	od-fs/sysconfig-fs.h \
	od-fs/target.h \
	od-fs/threaddep/thread.h \
	od-fs/threading_fs.cpp \
	od-fs/time_fs.cpp \
	od-fs/uae_host.cpp \
	od-fs/uae-fs.h \
	od-fs/include/uae/uae_inputevents_def.h \
	od-fs/include/uae/seh.h \
	od-fs/include/uae/uae.h \
	od-fs/uaemisc.cpp \
	od-fs/video_fs.cpp \
	od-fs/videograb_fs.cpp \
	od-fs/vpar.cpp \
	od-fs/vpar.h \
	od-fs/winuae_compat.h \
	od-fs/writelog_fs.cpp \
	od-win32/ahidsound_new.h \
	od-win32/ahidsound.h \
	od-win32/avioutput.h \
	od-win32/caps/caps_win32.cpp \
	od-win32/caps/caps_win32.h \
	od-win32/caps/CapsAPI.h \
	od-win32/caps/Comtype.h \
	od-win32/darkmode.h \
	od-win32/debug_win32.h \
	od-win32/direct3d.h \
	od-win32/lcd.h \
	od-win32/machdep/rpt.h \
	od-win32/midi.h \
	od-win32/mp3decoder.h \
	od-win32/parser.h \
	od-win32/picasso96_win.cpp \
	od-win32/picasso96_win.h \
	od-win32/registry.h \
	od-win32/render.h \
	od-win32/sampler.cpp \
	od-win32/serial_win32.cpp \
	od-win32/sounddep/sound.h \
	od-unix/sysconfig.h \
	od-win32/sysconfig.h \
	od-win32/win32_uaenet.h \
	od-win32/win32.cpp \
	od-win32/win32.h \
	od-win32/win32gfx.h \
	od-win32/win32gui.cpp \
	od-win32/win32gui.h \
	patch.cpp \
	pci.cpp \
	ppc/ppc.cpp \
	qemuvga/cirrus_vga_rop.h \
	qemuvga/cirrus_vga_rop2.h \
	qemuvga/cirrus_vga_template.h \
	qemuvga/cirrus_vga.cpp \
	qemuvga/es1370.cpp \
	qemuvga/esp.cpp \
	qemuvga/lsi53c710.cpp \
	qemuvga/lsi53c895a.cpp \
	qemuvga/ne2000.cpp \
	qemuvga/ne2000.h \
	qemuvga/pixel_ops.h \
	qemuvga/qemu.cpp \
	qemuvga/qemuaudio.h \
	qemuvga/qemumemory.h \
	qemuvga/qemuuaeglue.cpp \
	qemuvga/qemuuaeglue.h \
	qemuvga/queue.h \
	qemuvga/scsi/esp.h \
	qemuvga/scsi/scsi.h \
	qemuvga/vga_int.h \
	qemuvga/vga_template.h \
	qemuvga/vga.cpp \
	qemuvga/vga.h \
	readcpu.cpp \
	rommgr.cpp \
	rtc.cpp \
	rtg_convert.cpp \
	sana2.cpp \
	savestate.cpp \
	scp.cpp \
	scsi.cpp \
	scsiemul.cpp \
	scsinet.cpp \
	scsitape.cpp \
	segtracker.cpp \
	serial.cpp \
	slirp_uae.cpp \
	specialmonitors.cpp \
	statusline.cpp \
	support/socket.cpp \
	test_card.cpp \
	tinyxml2.cpp \
	traps.cpp \
	uaeexe.cpp \
	uaelib.cpp \
	uaenative.cpp \
	uaeresource.cpp \
	uaeserial.cpp \
	vm.cpp \
	zfile_archive.cpp \
	zfile.cpp
# Headers in include/ are not all listed individually above
EXTRA_DIST += include
EXTRA_DIST += \
	aks.def \
	filesys_bootrom.cpp \
	inputevents.def \
	linetoscr_aga_fast.cpp \
	linetoscr_aga_fm0_genlock.cpp \
	linetoscr_aga_fm0.cpp \
	linetoscr_aga_fm1_genlock.cpp \
	linetoscr_aga_fm1.cpp \
	linetoscr_aga_fm2_genlock.cpp \
	linetoscr_aga_fm2.cpp \
	linetoscr_aga_genlock_fast.cpp \
	linetoscr_common.cpp \
	linetoscr_ecs_fast.cpp \
	linetoscr_ecs_genlock_fast.cpp \
	linetoscr_ecs_shres.cpp \
	linetoscr_ocs_ecs_genlock.cpp \
	linetoscr_ocs_ecs_ntsc_genlock.cpp \
	linetoscr_ocs_ecs_ntsc.cpp \
	linetoscr_ocs_ecs.cpp \
	mame/tm34010/34010fld.c \
	mame/tm34010/34010gfx.c \
	mame/tm34010/34010ops.c \
	mame/tm34010/34010ops.h \
	mame/tm34010/34010tbl.c \
	od-fs/fsuae-build.h.in \
	od-fs/windows/fs-uae.rc.in \
	od-win32/sounddep/sound.cpp \
	od-win32/win32gfx.cpp \
	p96_blit.cpp \
	sinctable.cpp \
	table68k

# Host parts of the natmem memory manager (od-generic/mman.cpp)
if WINDOWS
libuae_a_SOURCES += od-win32/mman_win32.cpp
else
libuae_a_SOURCES += od-unix/mman.cpp
endif

# Native library loaders (uae_dlopen and so on, used by dlopen.cpp). od-unix/dlopen.cpp includes
# its own od-unix/target_dlopen.h, not include/target_dlopen.h (whose inline stub would clash).
if WINDOWS
libuae_a_SOURCES += od-win32/dlopen_host.cpp
else
libuae_a_SOURCES += od-unix/dlopen.cpp od-unix/target_dlopen.h
endif

# CD drive discovery (blkdev.cpp)
if WINDOWS
libuae_a_SOURCES += od-win32/blkdev_host.cpp
else
libuae_a_SOURCES += od-unix/blkdev_host.cpp
endif

# Host sockets for bsdsocket.library (bsdsocket.cpp)
if WINDOWS
libuae_a_SOURCES += od-win32/bsdsock.cpp
else
libuae_a_SOURCES += od-unix/bsdsock_unix.cpp
endif

# Sound board audio capture (sndboard.cpp); without UAE_UNIX_WITH_SDL3 it has
# no capture on any host
libuae_a_SOURCES += od-unix/sndboard_host.cpp

# Host backends for the shared packet networking code (od-generic/uaenet.cpp)
if WITH_UAENET_PCAP
if WINDOWS
libuae_a_SOURCES += od-win32/win32_uaenet.cpp
else
libuae_a_SOURCES += od-unix/uaenet_unix.cpp
endif
endif

#nodist__libs_libuae_a_SOURCES = \
#	gen/blit.h \
#	gen/blitfunc.cpp \
#	gen/blitfunc.h \
#	gen/blittable.cpp \
#	gen/compemu.cpp \
#	gen/compstbl.cpp \
#	gen/comptbl.h \
#	gen/cpudefs.cpp \
#	gen/cpustbl.cpp \
#	gen/cputbl.h
BUILT_SOURCES += $(nodist__libs_libuae_a_SOURCES)

# archivers -------------------------------------------------------------------

noinst_LIBRARIES += libarchivers.a
fs_uae_LDADD +=  libarchivers.a
libarchivers_a_SOURCES = \
	archivers/dms/cdata.h \
	archivers/dms/crc_csum.cpp \
	archivers/dms/crc_csum.h \
	archivers/dms/getbits.cpp \
	archivers/dms/getbits.h \
	archivers/dms/maketbl.cpp \
	archivers/dms/maketbl.h \
	archivers/dms/pfile.cpp \
	archivers/dms/pfile.h \
	archivers/dms/tables.cpp \
	archivers/dms/tables.h \
	archivers/dms/u_deep.cpp \
	archivers/dms/u_deep.h \
	archivers/dms/u_heavy.cpp \
	archivers/dms/u_heavy.h \
	archivers/dms/u_init.cpp \
	archivers/dms/u_init.h \
	archivers/dms/u_medium.cpp \
	archivers/dms/u_medium.h \
	archivers/dms/u_quick.cpp \
	archivers/dms/u_quick.h \
	archivers/dms/u_rle.cpp \
	archivers/dms/u_rle.h \
	archivers/lha/crcio.cpp \
	archivers/lha/dhuf.cpp \
	archivers/lha/header.cpp \
	archivers/lha/huf.cpp \
	archivers/lha/larc.cpp \
	archivers/lha/lha_macro.h \
	archivers/lha/lha.h \
	archivers/lha/lhamaketbl.cpp \
	archivers/lha/lharc.cpp \
	archivers/lha/shuf.cpp \
	archivers/lha/shuf.cpp \
	archivers/lha/slide.cpp \
	archivers/lha/uae_lha.cpp \
	archivers/lha/util.cpp \
	archivers/lzx/unlzx.cpp \
	archivers/mp2/kjmp2.cpp \
	archivers/mp2/kjmp2.h \
	archivers/wrp/warp.cpp \
	archivers/wrp/warp.h \
	archivers/zip/unzip.cpp \
	archivers/zip/unzip.h
if WITH_CHD
# libarchivers_a_CXXFLAGS = 
libarchivers_a_SOURCES += \
	od-fs/3rdparty/lzma-sdk/7z/7zAlloc.c \
	od-fs/3rdparty/lzma-sdk/7z/7zAlloc.h \
	od-fs/3rdparty/lzma-sdk/7z/7zArcIn.c \
	od-fs/3rdparty/lzma-sdk/7z/7zBuf2.c \
	od-fs/3rdparty/lzma-sdk/7z/7zBuf.c \
	od-fs/3rdparty/lzma-sdk/7z/7zBuf.h \
	od-fs/3rdparty/lzma-sdk/7z/7zCrc.c \
	od-fs/3rdparty/lzma-sdk/7z/7zCrc.h \
	od-fs/3rdparty/lzma-sdk/7z/7zCrcOpt.c \
	od-fs/3rdparty/lzma-sdk/7z/7zDec.c \
	od-fs/3rdparty/lzma-sdk/7z/7zFile.c \
	od-fs/3rdparty/lzma-sdk/7z/7zFile.h \
	od-fs/3rdparty/lzma-sdk/7z/7z.h \
	od-fs/3rdparty/lzma-sdk/7z/7zStream.c \
	od-fs/3rdparty/lzma-sdk/7z/7zTypes.h \
	od-fs/3rdparty/lzma-sdk/7z/7zVersion.h \
	od-fs/3rdparty/lzma-sdk/7z/Aes.c \
	od-fs/3rdparty/lzma-sdk/7z/Aes.h \
	od-fs/3rdparty/lzma-sdk/7z/AesOpt.c \
	od-fs/3rdparty/lzma-sdk/7z/Alloc.c \
	od-fs/3rdparty/lzma-sdk/7z/Alloc.h \
	od-fs/3rdparty/lzma-sdk/7z/Bcj2.c \
	od-fs/3rdparty/lzma-sdk/7z/Bcj2.h \
	od-fs/3rdparty/lzma-sdk/7z/Bra86.c \
	od-fs/3rdparty/lzma-sdk/7z/Bra.c \
	od-fs/3rdparty/lzma-sdk/7z/Bra.h \
	od-fs/3rdparty/lzma-sdk/7z/BraIA64.c \
	od-fs/3rdparty/lzma-sdk/7z/Compiler.h \
	od-fs/3rdparty/lzma-sdk/7z/CpuArch.c \
	od-fs/3rdparty/lzma-sdk/7z/CpuArch.h \
	od-fs/3rdparty/lzma-sdk/7z/Delta.c \
	od-fs/3rdparty/lzma-sdk/7z/Delta.h \
	od-fs/3rdparty/lzma-sdk/7z/LzFind.c \
	od-fs/3rdparty/lzma-sdk/7z/LzFind.h \
	od-fs/3rdparty/lzma-sdk/7z/LzHash.h \
	od-fs/3rdparty/lzma-sdk/7z/Lzma2Dec.c \
	od-fs/3rdparty/lzma-sdk/7z/Lzma2Dec.h \
	od-fs/3rdparty/lzma-sdk/7z/Lzma2Enc.c \
	od-fs/3rdparty/lzma-sdk/7z/Lzma2Enc.h \
	od-fs/3rdparty/lzma-sdk/7z/Lzma86Dec.c \
	od-fs/3rdparty/lzma-sdk/7z/Lzma86Enc.c \
	od-fs/3rdparty/lzma-sdk/7z/Lzma86.h \
	od-fs/3rdparty/lzma-sdk/7z/LzmaDec.c \
	od-fs/3rdparty/lzma-sdk/7z/LzmaDec.h \
	od-fs/3rdparty/lzma-sdk/7z/LzmaEnc.c \
	od-fs/3rdparty/lzma-sdk/7z/LzmaEnc.h \
	od-fs/3rdparty/lzma-sdk/7z/LzmaLib.c \
	od-fs/3rdparty/lzma-sdk/7z/LzmaLib.h \
	od-fs/3rdparty/lzma-sdk/7z/Ppmd7.c \
	od-fs/3rdparty/lzma-sdk/7z/Ppmd7Dec.c \
	od-fs/3rdparty/lzma-sdk/7z/Ppmd7Enc.c \
	od-fs/3rdparty/lzma-sdk/7z/Ppmd7.h \
	od-fs/3rdparty/lzma-sdk/7z/Ppmd.h \
	od-fs/3rdparty/lzma-sdk/7z/Precomp.h \
	od-fs/3rdparty/lzma-sdk/7z/RotateDefs.h \
	od-fs/3rdparty/lzma-sdk/7z/Sha256.c \
	od-fs/3rdparty/lzma-sdk/7z/Sha256.h \
	od-fs/3rdparty/lzma-sdk/7z/Sort.c \
	od-fs/3rdparty/lzma-sdk/7z/Sort.h \
	od-fs/3rdparty/lzma-sdk/7z/Xz.c \
	od-fs/3rdparty/lzma-sdk/7z/XzCrc64.c \
	od-fs/3rdparty/lzma-sdk/7z/XzCrc64.h \
	od-fs/3rdparty/lzma-sdk/7z/XzCrc64Opt.c \
	od-fs/3rdparty/lzma-sdk/7z/XzDec.c \
	od-fs/3rdparty/lzma-sdk/7z/XzEnc.c \
	od-fs/3rdparty/lzma-sdk/7z/XzEnc.h \
	od-fs/3rdparty/lzma-sdk/7z/Xz.h \
	od-fs/3rdparty/lzma-sdk/7z/XzIn.c \
	mame/3rdparty/utf8proc/utf8proc.c \
	mame/3rdparty/utf8proc/utf8proc.h \
	mame/src/lib/util/avhuff.cpp \
	mame/src/lib/util/avhuff.h \
	mame/src/lib/util/bitmap.cpp \
	mame/src/lib/util/bitmap.h \
	mame/src/lib/util/cdrom.cpp \
	mame/src/lib/util/cdrom.h \
	mame/src/lib/util/chd.cpp \
	mame/src/lib/util/chd.h \
	mame/src/lib/util/chdcd.cpp \
	mame/src/lib/util/chdcd.h \
	mame/src/lib/util/chdcodec.cpp \
	mame/src/lib/util/chdcodec.h \
	mame/src/lib/util/corealloc.cpp \
	mame/src/lib/util/corealloc.h \
	mame/src/lib/util/corefile.cpp \
	mame/src/lib/util/corefile.h \
	mame/src/osd/osdfile.h \
	mame/src/lib/util/corestr.cpp \
	mame/src/lib/util/corestr.h \
	mame/src/lib/util/coretmpl.h \
	mame/src/lib/util/eminline.h \
	mame/src/lib/util/eigcc.h \
	mame/src/lib/util/eigccarm.h \
	mame/src/lib/util/eigccx86.h \
	mame/src/lib/util/flac.cpp \
	mame/src/lib/util/flac.h \
	mame/src/lib/util/unicode.h \
	mame/src/lib/util/path.h \
	mame/src/lib/util/harddisk.cpp \
	mame/src/lib/util/harddisk.h \
	mame/src/lib/util/hashing.cpp \
	mame/src/lib/util/hashing.h \
	mame/src/lib/util/huffman.cpp \
	mame/src/lib/util/huffman.h \
	mame/src/lib/util/bitstream.h \
	mame/src/lib/util/md5.cpp \
	mame/src/lib/util/md5.h \
	mame/src/lib/util/palette.cpp \
	mame/src/lib/util/palette.h \
	mame/src/lib/util/strformat.cpp \
	mame/src/lib/util/unicode.cpp \
	mame/src/lib/util/vecstream.cpp \
	mame/src/lib/util/utilfwd.h \
	mame/src/lib/util/ioprocs.h \
	mame/src/lib/util/strformat.h \
	mame/src/lib/util/vecstream.h \
	mame/src/osd/modules/file/posixdir.cpp \
	mame/src/osd/modules/file/posixfile.cpp \
	mame/src/osd/modules/file/posixfile.h \
	mame/src/osd/modules/lib/osdlib_unix.cpp \
	mame/src/osd/osdlib.h \
	mame/src/osd/osdcomm.h \
	mame/src/osd/osdcore.cpp \
	mame/src/osd/osdcore.h \
	mame/src/osd/osdsync.cpp \
	mame/src/osd/osdsync.h \
	mame/src/osd/strconv.cpp \
	mame/src/osd/strconv.h

#	mame/3rdparty/lzma/C/7zAlloc.c \
#	mame/3rdparty/lzma/C/7zArcIn.c \
#	mame/3rdparty/lzma/C/7zBuf.c \
#	mame/3rdparty/lzma/C/7zBuf2.c \
#	mame/3rdparty/lzma/C/7zCrc.c \
#	mame/3rdparty/lzma/C/7zCrcOpt.c \
#	mame/3rdparty/lzma/C/7zDec.c \
#	mame/3rdparty/lzma/C/7zFile.c \
#	mame/3rdparty/lzma/C/7zStream.c \
#	mame/3rdparty/lzma/C/Aes.c \
#	mame/3rdparty/lzma/C/AesOpt.c \
#	mame/3rdparty/lzma/C/Alloc.c \
#	mame/3rdparty/lzma/C/Bcj2.c \
#	mame/3rdparty/lzma/C/Bra.c \
#	mame/3rdparty/lzma/C/Bra86.c \
#	mame/3rdparty/lzma/C/BraIA64.c \
#	mame/3rdparty/lzma/C/CpuArch.c \
#	mame/3rdparty/lzma/C/Delta.c \
#	mame/3rdparty/lzma/C/LzFind.c \
#	mame/3rdparty/lzma/C/Lzma2Dec.c \
#	mame/3rdparty/lzma/C/Lzma2Enc.c \
#	mame/3rdparty/lzma/C/Lzma86Dec.c \
#	mame/3rdparty/lzma/C/Lzma86Enc.c \
#	mame/3rdparty/lzma/C/LzmaDec.c \
#	mame/3rdparty/lzma/C/LzmaEnc.c \
#	mame/3rdparty/lzma/C/LzmaLib.c \
#	mame/3rdparty/lzma/C/Ppmd7.c \
#	mame/3rdparty/lzma/C/Ppmd7Dec.c \
#	mame/3rdparty/lzma/C/Ppmd7Enc.c \
#	mame/3rdparty/lzma/C/Sha256.c \
#	mame/3rdparty/lzma/C/Sort.c \
#	mame/3rdparty/lzma/C/Xz.c \
#	mame/3rdparty/lzma/C/XzCrc64.c \
#	mame/3rdparty/lzma/C/XzCrc64Opt.c \
#	mame/3rdparty/lzma/C/XzDec.c \
#	mame/3rdparty/lzma/C/XzEnc.c \
#	mame/3rdparty/lzma/C/XzIn.c \
#
#	mame/src/osd/modules/file/posixptty.cpp \
#	mame/src/osd/modules/file/posixsocket.cpp \
#	mame/src/lib/util/osdcore.cpp \
#

#	archivers/chd/astring.cpp \
#	archivers/chd/astring.h \
#	archivers/chd/bitstream.h \
#	archivers/chd/chd.cpp \
#	archivers/chd/chd.h \
#	archivers/chd/chdcdrom.cpp \
#	archivers/chd/chdcdrom.h \
#	archivers/chd/chdcodec.cpp \
#	archivers/chd/chdcodec.h \
#	archivers/chd/chdglue.cpp \
#	archivers/chd/chdtypes.h \
#	archivers/chd/corealloc.cpp \
#	archivers/chd/corealloc.h \
#	archivers/chd/corefile.h \
#	archivers/chd/coretmpl.h \
#	archivers/chd/flac.cpp \
#	archivers/chd/flac.h \
#	archivers/chd/harddisk.cpp \
#	archivers/chd/harddisk.h \
#	archivers/chd/hashing.h \
#	archivers/chd/huffman.cpp \
#	archivers/chd/huffman.h \
#	archivers/chd/md5.h \
#	archivers/chd/osdcore.h \
#	archivers/chd/sha1.h
endif
EXTRA_DIST += \
	mame/3rdparty/utf8proc/utf8proc_data.c

# -----------------------------------------------------------------------------

noinst_LIBRARIES += libcpuemu.a
fs_uae_LDADD += libcpuemu.a
libcpuemu_a_SOURCES = \
	cpuemu_0.cpp \
	cpuemu_11.cpp \
	cpuemu_13.cpp \
	cpuemu_20.cpp \
	cpuemu_21.cpp \
	cpuemu_22.cpp \
	cpuemu_23.cpp \
	cpuemu_24.cpp \
	cpuemu_31.cpp \
	cpuemu_32.cpp \
	cpuemu_33.cpp \
	cpuemu_34.cpp \
	cpuemu_35.cpp \
	cpuemu_40.cpp \
	cpuemu_50.cpp
#nodist_src_libcpuemu_a_SOURCES = \
#	gen/cpuemu_0.cpp \
#	gen/cpuemu_11.cpp \
#	gen/cpuemu_13.cpp \
#	gen/cpuemu_20.cpp \
#	gen/cpuemu_21.cpp \
#	gen/cpuemu_22.cpp \
#	gen/cpuemu_23.cpp \
#	gen/cpuemu_24.cpp \
#	gen/cpuemu_31.cpp \
#	gen/cpuemu_32.cpp \
#	gen/cpuemu_33.cpp \
#	gen/cpuemu_34.cpp \
#	gen/cpuemu_35.cpp \
#	gen/cpuemu_40.cpp \
#	gen/cpuemu_50.cpp
#BUILT_SOURCES += $(nodist_src_libcpuemu_a_SOURCES)

# -----------------------------------------------------------------------------

if FLOPPYBRIDGE
libuae_a_SOURCES += \
	floppybridge/floppybridge_abstract.h \
	floppybridge/floppybridge_lib.cpp \
	floppybridge/floppybridge_lib.h
endif

# jit -------------------------------------------------------------------------

noinst_LIBRARIES += libjit.a
fs_uae_LDADD += libjit.a
libjit_a_SOURCES = \
	jit/compemu_fpp.cpp \
	jit/compemu_support.cpp \
	jit/compemu.cpp \
	jit/compemu.h \
	jit/compstbl.cpp \
	jit/comptbl.h
EXTRA_DIST += \
	od-win32/clipboard_win32.cpp \
	od-win32/clipboard_win32.h \
	jit/arm/aarch64.h \
	jit/arm/codegen_arm.cpp \
	jit/arm/codegen_arm.h \
	jit/arm/codegen_arm64.cpp \
	jit/arm/codegen_arm64.h \
	jit/arm/compemu_arm.cpp \
	jit/arm/compemu_arm.h \
	jit/arm/compemu_fpp_arm.cpp \
	jit/arm/compemu_midfunc_arm.cpp \
	jit/arm/compemu_midfunc_arm.h \
	jit/arm/compemu_midfunc_arm2.cpp \
	jit/arm/compemu_midfunc_arm2.h \
	jit/arm/compemu_midfunc_arm64.cpp \
	jit/arm/compemu_midfunc_arm64_2.cpp \
	jit/arm/compemu_support_arm.cpp \
	jit/arm/compstbl_arm.cpp \
	jit/arm/comptbl_arm.h \
	jit/arm/flags_arm.h \
	jit/arm/gencomp_arm.c \
	jit/codegen_udis86.h \
	jit/compemu_prefs.cpp \
	jit/x86/codegen_x86.cpp \
	jit/x86/codegen_x86.h \
	jit/x86/compemu_fpp_x86.cpp \
	jit/x86/compemu_midfunc_x86.cpp \
	jit/x86/compemu_midfunc_x86.h \
	jit/x86/compemu_support_x86.cpp \
	jit/x86/compemu_x86.cpp \
	jit/x86/compemu_x86.h \
	jit/x86/compstbl_x86.cpp \
	jit/x86/comptbl_x86.h \
	jit/x86/exception_handler.cpp \
	jit/x86/flags_x86.h \
	jit/x86/gencomp.cpp \
	jit/x86/memory-uae.h \
	jit/codegen_arm.cpp \
	jit/codegen_arm.h \
	jit/compemu_midfunc_arm.cpp \
	jit/compemu_midfunc_arm.h \
	jit/compemu_midfunc_arm2.cpp \
	jit/compemu_midfunc_arm2.h \
	jit/flags_arm.h

# fsemu -----------------------------------------------------------------------

if FSEMU

noinst_LIBRARIES += libfsemu.a
fs_uae_LDADD += libfsemu.a
libfsemu_a_SOURCES = \
	od-fs/fs/emu/action.cpp \
	od-fs/fs/emu/action.h \
	od-fs/fs/emu/actions.h \
	od-fs/fs/emu/alsaaudio.cpp \
	od-fs/fs/emu/alsaaudio.h \
	od-fs/fs/emu/application.cpp \
	od-fs/fs/emu/application.h \
	od-fs/fs/emu/audio.cpp \
	od-fs/fs/emu/audio.h \
	od-fs/fs/emu/audiobuffer.cpp \
	od-fs/fs/emu/audiobuffer.h \
	od-fs/fs/emu/audioring.cpp \
	od-fs/fs/emu/audioring.h \
	od-fs/fs/emu/audiorate.cpp \
	od-fs/fs/emu/audiorate.h \
	od-fs/fs/emu/audiostrip.cpp \
	od-fs/fs/emu/audiostrip.h \
	od-fs/fs/emu/automation.cpp \
	od-fs/fs/emu/automation.h \
	od-fs/fs/emu/axis.h \
	od-fs/fs/emu/button.h \
	od-fs/fs/emu/common.h \
	od-fs/fs/emu/config.cpp \
	od-fs/fs/emu/config.h \
	od-fs/fs/emu/constants.h \
	od-fs/fs/emu/control.cpp \
	od-fs/fs/emu/control.h \
	od-fs/fs/emu/controller.cpp \
	od-fs/fs/emu/controller.h \
	od-fs/fs/emu/emulatorplugin.cpp \
	od-fs/fs/emu/emulatorplugin.h \
	od-fs/fs/emu/emuthread.cpp \
	od-fs/fs/emu/emuthread.h \
	od-fs/fs/emu/events.cpp \
	od-fs/fs/emu/events.h \
	od-fs/fs/emu/fit.cpp \
	od-fs/fs/emu/fit.h \
	od-fs/fs/emu/follow.cpp \
	od-fs/fs/emu/follow.h \
	od-fs/fs/emu/frame.cpp \
	od-fs/fs/emu/frame.h \
	od-fs/fs/emu/frameinfo.cpp \
	od-fs/fs/emu/frameinfo.h \
	od-fs/fs/emu/graphrows.cpp \
	od-fs/fs/emu/graphrows.h \
	od-fs/fs/emu/freerun.cpp \
	od-fs/fs/emu/freerun.h \
	od-fs/fs/emu/gamemode.cpp \
	od-fs/fs/emu/gamemode.h \
	od-fs/fs/emu/glib.h \
	od-fs/fs/emu/inifile.cpp \
	od-fs/fs/emu/inifile.h \
	od-fs/fs/emu/input.cpp \
	od-fs/fs/emu/input.h \
	od-fs/fs/emu/inputdevice.cpp \
	od-fs/fs/emu/inputdevice.h \
	od-fs/fs/emu/inputmode.cpp \
	od-fs/fs/emu/inputmode.h \
	od-fs/fs/emu/inputport.cpp \
	od-fs/fs/emu/inputport.h \
	od-fs/fs/emu/internal.h \
	od-fs/fs/emu/key.h \
	od-fs/fs/emu/keyboard.cpp \
	od-fs/fs/emu/keyboard.h \
	od-fs/fs/emu/layout.cpp \
	od-fs/fs/emu/layout.h \
	od-fs/fs/emu/mainloop.cpp \
	od-fs/fs/emu/mainloop.h \
	od-fs/fs/emu/manymouse.cpp \
	od-fs/fs/emu/manymouse.h \
	od-fs/fs/emu/media.cpp \
	od-fs/fs/emu/media.h \
	od-fs/fs/emu/module.cpp \
	od-fs/fs/emu/module.h \
	od-fs/fs/emu/monitor.cpp \
	od-fs/fs/emu/monitor.h \
	od-fs/fs/emu/mouse.cpp \
	od-fs/fs/emu/mouse.h \
	od-fs/fs/emu/option.cpp \
	od-fs/fs/emu/option.h \
	od-fs/fs/emu/options.h \
	od-fs/fs/emu/perfgui.cpp \
	od-fs/fs/emu/perfgui.h \
	od-fs/fs/emu/plugins/cap32fs.h \
	od-fs/fs/emu/plugins/caprice32.cpp \
	od-fs/fs/emu/plugins/caprice32.h \
	od-fs/fs/emu/plugins/dosbox.cpp \
	od-fs/fs/emu/plugins/dosbox.h \
	od-fs/fs/emu/plugins/dosboxfs.h \
	od-fs/fs/emu/plugins/fuse.cpp \
	od-fs/fs/emu/plugins/fuse.h \
	od-fs/fs/emu/plugins/fusefs.h \
	od-fs/fs/emu/plugins/hatari.cpp \
	od-fs/fs/emu/plugins/hatari.h \
	od-fs/fs/emu/plugins/hatarifs.h \
	od-fs/fs/emu/plugins/mame.cpp \
	od-fs/fs/emu/plugins/mame.h \
	od-fs/fs/emu/plugins/mamefs.h \
	od-fs/fs/emu/plugins/mednafen.cpp \
	od-fs/fs/emu/plugins/mednafen.h \
	od-fs/fs/emu/plugins/mednafenfs.h \
	od-fs/fs/emu/plugins/vice.cpp \
	od-fs/fs/emu/plugins/vice.h \
	od-fs/fs/emu/plugins/vicefs.h \
	od-fs/fs/emu/python.cpp \
	od-fs/fs/emu/python.h \
	od-fs/fs/emu/quit.cpp \
	od-fs/fs/emu/quit.h \
	od-fs/fs/emu/recording.cpp \
	od-fs/fs/emu/recording.h \
	od-fs/fs/emu/render.cpp \
	od-fs/fs/emu/render.h \
	od-fs/fs/emu/savestate.cpp \
	od-fs/fs/emu/savestate.h \
	od-fs/fs/emu/screenshot.cpp \
	od-fs/fs/emu/screenshot.h \
	od-fs/fs/emu/sdl.h \
	od-fs/fs/emu/sdlaudio.cpp \
	od-fs/fs/emu/sdlaudio.h \
	od-fs/fs/emu/sdlgamecontrollerdb.cpp \
	od-fs/fs/emu/sdlgamecontrollerdb.h \
	od-fs/fs/emu/sdlinput.cpp \
	od-fs/fs/emu/sdlinput.h \
	od-fs/fs/emu/slotplanner.cpp \
	od-fs/fs/emu/slotplanner.h \
	od-fs/fs/emu/smoothness.cpp \
	od-fs/fs/emu/smoothness.h \
	od-fs/fs/emu/stripe.cpp \
	od-fs/fs/emu/stripe.h \
	od-fs/fs/emu/testactions.cpp \
	od-fs/fs/emu/testactions.h \
	od-fs/fs/emu/types.h \
	od-fs/fs/emu/verticalblank.cpp \
	od-fs/fs/emu/verticalblank.h \
	od-fs/fs/emu/video.cpp \
	od-fs/fs/emu/video.h \
	od-fs/fs/emu/emu.cpp \
	od-fs/fs/emu/emu.h \
	od-fs/3rdparty/gamemode/lib/gamemode_client.h

#	od-fs/manymouse/linux_evdev.c \
#	od-fs/manymouse/macosx_hidmanager.c \
#	od-fs/manymouse/macosx_hidutilities.c \
#	od-fs/manymouse/manymouse.c \
#	od-fs/manymouse/manymouse.h \
#	od-fs/manymouse/windows_wminput.c \
#	od-fs/manymouse/x11_xinput2.c

fsemu_data_files =

fsuae_data_files =

# FIXME: EXTRA_DIST ?
libfsemu_a_SOURCES += $(fsemu_data_files)

fsemu-data: 
# data/.fsemu

else

fsemu-data:

endif

# manymouse -------------------------------------------------------------------

if BUILTIN_MANYMOUSE
# noinst_LIBRARIES += libmanymouse.a
# AM_CPPFLAGS += -I$(srcdir)/manymouse
# fs_uae_LDADD += libmanymouse.a
# libmanymouse_a_SOURCES = \
# 	manymouse/linux_evdev.c \
# 	manymouse/macosx_hidmanager.c \
# 	manymouse/macosx_hidutilities.c \
# 	manymouse/manymouse.c \
# 	manymouse/manymouse.h \
# 	manymouse/windows_wminput.c \
# 	manymouse/x11_xinput2.c
endif

# 86box -----------------------------------------------------------------------

# The 86Box sources include many headers which are not listed individually;
# distribute the whole directory (also listed in DIST_SOURCE_DIRS).
EXTRA_DIST += 86box
#
# Imported 86Box code (replaces the old pcem library). It is third-party code,
# built as C++20 with 86Box's include layout and without WinUAE's headers
# (so these libraries do not use AM_CPPFLAGS). UAE= enables the few WinUAE
# hooks in the 86Box sources.

# WinUAE glue and the WinUAE files which include 86Box headers by their
# 86box/... path. These are built with the normal WinUAE flags.
lib86box_glue_a_CPPFLAGS = $(AM_CPPFLAGS) -I$(srcdir)/86box/winuae -I$(srcdir)/86box/winuae/include -I$(srcdir)/86box/include

# 86Box video cards for the RTG boards in gfxboard.cpp. Memory, I/O, timer
# and device calls are renamed to the RTG versions in 86box_video.cpp.
noinst_LIBRARIES += lib86box_video.a
fs_uae_LDADD += lib86box_video.a
lib86box_video_a_CPPFLAGS = -DUAE= -D_Static_assert=static_assert -I$(srcdir)/86box/winuae/include -I$(srcdir)/86box/include -I$(srcdir)/86box/cpu -I$(srcdir)/86box -include $(srcdir)/86box/winuae/86box_video_redirect.h
lib86box_video_a_CXXFLAGS = $(PTHREAD_CFLAGS) -std=gnu++20 -w
lib86box_video_a_SOURCES = \
	86box/device/i2c.cpp \
	86box/device/i2c_gpio.cpp \
	86box/mem/i2c_eeprom.cpp \
	86box/mem/nmc93cxx.cpp \
	86box/video/clockgen/vid_clockgen_av9194.cpp \
	86box/video/clockgen/vid_clockgen_ch9204.cpp \
	86box/video/clockgen/vid_clockgen_icd2061.cpp \
	86box/video/clockgen/vid_clockgen_ics2494.cpp \
	86box/video/ramdac/vid_ramdac_att20c49x.cpp \
	86box/video/ramdac/vid_ramdac_att2xc498.cpp \
	86box/video/ramdac/vid_ramdac_bt48x.cpp \
	86box/video/ramdac/vid_ramdac_ibm_rgb528.cpp \
	86box/video/ramdac/vid_ramdac_mu9c1880.cpp \
	86box/video/ramdac/vid_ramdac_sc1148x.cpp \
	86box/video/ramdac/vid_ramdac_sc1502x.cpp \
	86box/video/ramdac/vid_ramdac_sdac.cpp \
	86box/video/ramdac/vid_ramdac_stg1702.cpp \
	86box/video/ramdac/vid_ramdac_tvp3026.cpp \
	86box/video/vid_cl54xx.cpp \
	86box/video/vid_ddc.cpp \
	86box/video/vid_et4000.cpp \
	86box/video/vid_et4000w32.cpp \
	86box/video/vid_mga.cpp \
	86box/video/vid_s3.cpp \
	86box/video/vid_s3_virge.cpp \
	86box/video/vid_svga.cpp \
	86box/video/vid_svga_render.cpp \
	86box/video/vid_voodoo.cpp \
	86box/video/vid_voodoo_banshee.cpp \
	86box/video/vid_voodoo_banshee_blitter.cpp \
	86box/video/vid_voodoo_blitter.cpp \
	86box/video/vid_voodoo_display.cpp \
	86box/video/vid_voodoo_fb.cpp \
	86box/video/vid_voodoo_fifo.cpp \
	86box/video/vid_voodoo_reg.cpp \
	86box/video/vid_voodoo_render.cpp \
	86box/video/vid_voodoo_setup.cpp \
	86box/video/vid_voodoo_texture.cpp \
	86box/winuae/vid_inmos.cpp \
	86box/winuae/vid_ncr.cpp \
	86box/winuae/vid_permedia2.cpp \
	86box/winuae/vid_ramdac_bt482.cpp

noinst_LIBRARIES += lib86box_glue.a
fs_uae_LDADD += lib86box_glue.a
lib86box_glue_a_SOURCES = \
	86box/winuae/86box_video.cpp

if WITH_X86
# x86 CPU, PC chipset, keyboard, mouse, serial and ISA sound for the
# bridgeboards and ATonce.
noinst_LIBRARIES += lib86box.a
fs_uae_LDADD += lib86box.a
lib86box_a_CPPFLAGS = -DUAE= -D_Static_assert=static_assert -I$(srcdir)/86box/winuae/include -I$(srcdir)/86box/include -I$(srcdir)/86box/cpu -I$(srcdir)/86box -I$(srcdir)/86box/cpu/softfloat3e -I$(srcdir)/86box/codegen
lib86box_a_CXXFLAGS = $(PTHREAD_CFLAGS) -std=gnu++20 -w
lib86box_a_SOURCES = \
	86box/cpu/386_common.cpp \
	86box/cpu/386_dynarec.cpp \
	86box/cpu/386.cpp \
	86box/cpu/808x_common.cpp \
	86box/cpu/808x_marty_86box.cpp \
	86box/cpu/808x.cpp \
	86box/cpu/cache_as_ram.cpp \
	86box/cpu/cpu.cpp \
	86box/cpu/fpu.cpp \
	86box/cpu/i8080.cpp \
	86box/cpu/softfloat3e/consts.cpp \
	86box/cpu/softfloat3e/extF80_addsub.cpp \
	86box/cpu/softfloat3e/extF80_class.cpp \
	86box/cpu/softfloat3e/extF80_compare.cpp \
	86box/cpu/softfloat3e/extF80_div.cpp \
	86box/cpu/softfloat3e/extF80_extract.cpp \
	86box/cpu/softfloat3e/extF80_mul.cpp \
	86box/cpu/softfloat3e/extF80_rem.cpp \
	86box/cpu/softfloat3e/extF80_roundToInt.cpp \
	86box/cpu/softfloat3e/extF80_scale.cpp \
	86box/cpu/softfloat3e/extF80_sqrt.cpp \
	86box/cpu/softfloat3e/extF80_to_f128.cpp \
	86box/cpu/softfloat3e/extF80_to_f16.cpp \
	86box/cpu/softfloat3e/extF80_to_f32.cpp \
	86box/cpu/softfloat3e/extF80_to_f64.cpp \
	86box/cpu/softfloat3e/extF80_to_i32_r_minMag.cpp \
	86box/cpu/softfloat3e/extF80_to_i32.cpp \
	86box/cpu/softfloat3e/extF80_to_i64_r_minMag.cpp \
	86box/cpu/softfloat3e/extF80_to_i64.cpp \
	86box/cpu/softfloat3e/extF80_to_ui32_r_minMag.cpp \
	86box/cpu/softfloat3e/extF80_to_ui32.cpp \
	86box/cpu/softfloat3e/extF80_to_ui64_r_minMag.cpp \
	86box/cpu/softfloat3e/extF80_to_ui64.cpp \
	86box/cpu/softfloat3e/f128_addsub.cpp \
	86box/cpu/softfloat3e/f128_div.cpp \
	86box/cpu/softfloat3e/f128_mul.cpp \
	86box/cpu/softfloat3e/f128_mulAdd.cpp \
	86box/cpu/softfloat3e/f128_roundToInt.cpp \
	86box/cpu/softfloat3e/f128_to_extF80.cpp \
	86box/cpu/softfloat3e/f128_to_f32.cpp \
	86box/cpu/softfloat3e/f128_to_f64.cpp \
	86box/cpu/softfloat3e/f128_to_i32_r_minMag.cpp \
	86box/cpu/softfloat3e/f128_to_i32.cpp \
	86box/cpu/softfloat3e/f128_to_i64_r_minMag.cpp \
	86box/cpu/softfloat3e/f128_to_i64.cpp \
	86box/cpu/softfloat3e/f128_to_ui32_r_minMag.cpp \
	86box/cpu/softfloat3e/f128_to_ui32.cpp \
	86box/cpu/softfloat3e/f128_to_ui64_r_minMag.cpp \
	86box/cpu/softfloat3e/f128_to_ui64.cpp \
	86box/cpu/softfloat3e/f16_addsub.cpp \
	86box/cpu/softfloat3e/f16_class.cpp \
	86box/cpu/softfloat3e/f16_compare.cpp \
	86box/cpu/softfloat3e/f16_div.cpp \
	86box/cpu/softfloat3e/f16_getExp.cpp \
	86box/cpu/softfloat3e/f16_getMant.cpp \
	86box/cpu/softfloat3e/f16_minmax.cpp \
	86box/cpu/softfloat3e/f16_mul.cpp \
	86box/cpu/softfloat3e/f16_mulAdd.cpp \
	86box/cpu/softfloat3e/f16_range.cpp \
	86box/cpu/softfloat3e/f16_roundToInt.cpp \
	86box/cpu/softfloat3e/f16_sqrt.cpp \
	86box/cpu/softfloat3e/f16_to_extF80.cpp \
	86box/cpu/softfloat3e/f16_to_f32.cpp \
	86box/cpu/softfloat3e/f16_to_f64.cpp \
	86box/cpu/softfloat3e/f16_to_i32_r_minMag.cpp \
	86box/cpu/softfloat3e/f16_to_i32.cpp \
	86box/cpu/softfloat3e/f16_to_i64_r_minMag.cpp \
	86box/cpu/softfloat3e/f16_to_i64.cpp \
	86box/cpu/softfloat3e/f16_to_ui32_r_minMag.cpp \
	86box/cpu/softfloat3e/f16_to_ui32.cpp \
	86box/cpu/softfloat3e/f16_to_ui64_r_minMag.cpp \
	86box/cpu/softfloat3e/f16_to_ui64.cpp \
	86box/cpu/softfloat3e/f2xm1.cpp \
	86box/cpu/softfloat3e/f32_addsub.cpp \
	86box/cpu/softfloat3e/f32_class.cpp \
	86box/cpu/softfloat3e/f32_compare.cpp \
	86box/cpu/softfloat3e/f32_div.cpp \
	86box/cpu/softfloat3e/f32_frc.cpp \
	86box/cpu/softfloat3e/f32_getExp.cpp \
	86box/cpu/softfloat3e/f32_getMant.cpp \
	86box/cpu/softfloat3e/f32_minmax.cpp \
	86box/cpu/softfloat3e/f32_mul.cpp \
	86box/cpu/softfloat3e/f32_mulAdd.cpp \
	86box/cpu/softfloat3e/f32_range.cpp \
	86box/cpu/softfloat3e/f32_roundToInt.cpp \
	86box/cpu/softfloat3e/f32_scalef.cpp \
	86box/cpu/softfloat3e/f32_sqrt.cpp \
	86box/cpu/softfloat3e/f32_to_extF80.cpp \
	86box/cpu/softfloat3e/f32_to_f128.cpp \
	86box/cpu/softfloat3e/f32_to_f16.cpp \
	86box/cpu/softfloat3e/f32_to_f64.cpp \
	86box/cpu/softfloat3e/f32_to_i32_r_minMag.cpp \
	86box/cpu/softfloat3e/f32_to_i32.cpp \
	86box/cpu/softfloat3e/f32_to_i64_r_minMag.cpp \
	86box/cpu/softfloat3e/f32_to_i64.cpp \
	86box/cpu/softfloat3e/f32_to_ui32_r_minMag.cpp \
	86box/cpu/softfloat3e/f32_to_ui32.cpp \
	86box/cpu/softfloat3e/f32_to_ui64_r_minMag.cpp \
	86box/cpu/softfloat3e/f32_to_ui64.cpp \
	86box/cpu/softfloat3e/f64_addsub.cpp \
	86box/cpu/softfloat3e/f64_class.cpp \
	86box/cpu/softfloat3e/f64_compare.cpp \
	86box/cpu/softfloat3e/f64_div.cpp \
	86box/cpu/softfloat3e/f64_frc.cpp \
	86box/cpu/softfloat3e/f64_getExp.cpp \
	86box/cpu/softfloat3e/f64_getMant.cpp \
	86box/cpu/softfloat3e/f64_minmax.cpp \
	86box/cpu/softfloat3e/f64_mul.cpp \
	86box/cpu/softfloat3e/f64_mulAdd.cpp \
	86box/cpu/softfloat3e/f64_range.cpp \
	86box/cpu/softfloat3e/f64_roundToInt.cpp \
	86box/cpu/softfloat3e/f64_scalef.cpp \
	86box/cpu/softfloat3e/f64_sqrt.cpp \
	86box/cpu/softfloat3e/f64_to_extF80.cpp \
	86box/cpu/softfloat3e/f64_to_f128.cpp \
	86box/cpu/softfloat3e/f64_to_f16.cpp \
	86box/cpu/softfloat3e/f64_to_f32.cpp \
	86box/cpu/softfloat3e/f64_to_i32_r_minMag.cpp \
	86box/cpu/softfloat3e/f64_to_i32.cpp \
	86box/cpu/softfloat3e/f64_to_i64_r_minMag.cpp \
	86box/cpu/softfloat3e/f64_to_i64.cpp \
	86box/cpu/softfloat3e/f64_to_ui32_r_minMag.cpp \
	86box/cpu/softfloat3e/f64_to_ui32.cpp \
	86box/cpu/softfloat3e/f64_to_ui64_r_minMag.cpp \
	86box/cpu/softfloat3e/f64_to_ui64.cpp \
	86box/cpu/softfloat3e/fpatan.cpp \
	86box/cpu/softfloat3e/fprem.cpp \
	86box/cpu/softfloat3e/fsincos.cpp \
	86box/cpu/softfloat3e/fyl2x.cpp \
	86box/cpu/softfloat3e/i32_to_extF80.cpp \
	86box/cpu/softfloat3e/i32_to_f128.cpp \
	86box/cpu/softfloat3e/i32_to_f16.cpp \
	86box/cpu/softfloat3e/i32_to_f32.cpp \
	86box/cpu/softfloat3e/i32_to_f64.cpp \
	86box/cpu/softfloat3e/i64_to_extF80.cpp \
	86box/cpu/softfloat3e/i64_to_f128.cpp \
	86box/cpu/softfloat3e/i64_to_f16.cpp \
	86box/cpu/softfloat3e/i64_to_f32.cpp \
	86box/cpu/softfloat3e/i64_to_f64.cpp \
	86box/cpu/softfloat3e/isNaN.cpp \
	86box/cpu/softfloat3e/isSignalingNaN.cpp \
	86box/cpu/softfloat3e/poly.cpp \
	86box/cpu/softfloat3e/primitives.cpp \
	86box/cpu/softfloat3e/s_add128.cpp \
	86box/cpu/softfloat3e/s_add256M.cpp \
	86box/cpu/softfloat3e/s_addMagsExtF80.cpp \
	86box/cpu/softfloat3e/s_addMagsF128.cpp \
	86box/cpu/softfloat3e/s_addMagsF16.cpp \
	86box/cpu/softfloat3e/s_addMagsF32.cpp \
	86box/cpu/softfloat3e/s_addMagsF64.cpp \
	86box/cpu/softfloat3e/s_approxRecip_1Ks.cpp \
	86box/cpu/softfloat3e/s_approxRecipSqrt_1Ks.cpp \
	86box/cpu/softfloat3e/s_approxRecipSqrt32_1.cpp \
	86box/cpu/softfloat3e/s_commonNaNToExtF80UI.cpp \
	86box/cpu/softfloat3e/s_commonNaNToF128UI.cpp \
	86box/cpu/softfloat3e/s_commonNaNToF16UI.cpp \
	86box/cpu/softfloat3e/s_commonNaNToF32UI.cpp \
	86box/cpu/softfloat3e/s_commonNaNToF64UI.cpp \
	86box/cpu/softfloat3e/s_countLeadingZeros16.cpp \
	86box/cpu/softfloat3e/s_countLeadingZeros32.cpp \
	86box/cpu/softfloat3e/s_countLeadingZeros64.cpp \
	86box/cpu/softfloat3e/s_countLeadingZeros8.cpp \
	86box/cpu/softfloat3e/s_eq128.cpp \
	86box/cpu/softfloat3e/s_le128.cpp \
	86box/cpu/softfloat3e/s_lt128.cpp \
	86box/cpu/softfloat3e/s_mul128By32.cpp \
	86box/cpu/softfloat3e/s_mul128To256M.cpp \
	86box/cpu/softfloat3e/s_mul64ByShifted32To128.cpp \
	86box/cpu/softfloat3e/s_mul64To128.cpp \
	86box/cpu/softfloat3e/s_normRoundPackToExtF80.cpp \
	86box/cpu/softfloat3e/s_normRoundPackToF128.cpp \
	86box/cpu/softfloat3e/s_normRoundPackToF16.cpp \
	86box/cpu/softfloat3e/s_normRoundPackToF32.cpp \
	86box/cpu/softfloat3e/s_normRoundPackToF64.cpp \
	86box/cpu/softfloat3e/s_normSubnormalExtF80Sig.cpp \
	86box/cpu/softfloat3e/s_normSubnormalF128Sig.cpp \
	86box/cpu/softfloat3e/s_normSubnormalF16Sig.cpp \
	86box/cpu/softfloat3e/s_normSubnormalF32Sig.cpp \
	86box/cpu/softfloat3e/s_normSubnormalF64Sig.cpp \
	86box/cpu/softfloat3e/s_packToExtF80.cpp \
	86box/cpu/softfloat3e/s_propagateNaNExtF80UI.cpp \
	86box/cpu/softfloat3e/s_propagateNaNF128UI.cpp \
	86box/cpu/softfloat3e/s_propagateNaNF16UI.cpp \
	86box/cpu/softfloat3e/s_propagateNaNF32UI.cpp \
	86box/cpu/softfloat3e/s_propagateNaNF64UI.cpp \
	86box/cpu/softfloat3e/s_roundPackToExtF80.cpp \
	86box/cpu/softfloat3e/s_roundPackToF128.cpp \
	86box/cpu/softfloat3e/s_roundPackToF16.cpp \
	86box/cpu/softfloat3e/s_roundPackToF32.cpp \
	86box/cpu/softfloat3e/s_roundPackToF64.cpp \
	86box/cpu/softfloat3e/s_roundToI32.cpp \
	86box/cpu/softfloat3e/s_roundToI64.cpp \
	86box/cpu/softfloat3e/s_roundToUI32.cpp \
	86box/cpu/softfloat3e/s_roundToUI64.cpp \
	86box/cpu/softfloat3e/s_shiftRightJam128.cpp \
	86box/cpu/softfloat3e/s_shiftRightJam128Extra.cpp \
	86box/cpu/softfloat3e/s_shiftRightJam256M.cpp \
	86box/cpu/softfloat3e/s_shiftRightJam32.cpp \
	86box/cpu/softfloat3e/s_shiftRightJam64.cpp \
	86box/cpu/softfloat3e/s_shiftRightJam64Extra.cpp \
	86box/cpu/softfloat3e/s_shortShiftLeft128.cpp \
	86box/cpu/softfloat3e/s_shortShiftRight128.cpp \
	86box/cpu/softfloat3e/s_shortShiftRightJam64.cpp \
	86box/cpu/softfloat3e/s_shortShiftRightJam64Extra.cpp \
	86box/cpu/softfloat3e/s_sub128.cpp \
	86box/cpu/softfloat3e/s_sub256M.cpp \
	86box/cpu/softfloat3e/s_subMagsExtF80.cpp \
	86box/cpu/softfloat3e/s_subMagsF128.cpp \
	86box/cpu/softfloat3e/s_subMagsF16.cpp \
	86box/cpu/softfloat3e/s_subMagsF32.cpp \
	86box/cpu/softfloat3e/s_subMagsF64.cpp \
	86box/cpu/softfloat3e/softfloat-specialize.cpp \
	86box/cpu/softfloat3e/ui32_to_extF80.cpp \
	86box/cpu/softfloat3e/ui32_to_f128.cpp \
	86box/cpu/softfloat3e/ui32_to_f16.cpp \
	86box/cpu/softfloat3e/ui32_to_f32.cpp \
	86box/cpu/softfloat3e/ui32_to_f64.cpp \
	86box/cpu/softfloat3e/ui64_to_extF80.cpp \
	86box/cpu/softfloat3e/ui64_to_f128.cpp \
	86box/cpu/softfloat3e/ui64_to_f16.cpp \
	86box/cpu/softfloat3e/ui64_to_f32.cpp \
	86box/cpu/softfloat3e/ui64_to_f64.cpp \
	86box/cpu/vx0_biu.cpp \
	86box/cpu/vx0.cpp \
	86box/cpu/x86_ops_mmx.cpp \
	86box/cpu/x86.cpp \
	86box/cpu/x86seg_2386.cpp \
	86box/cpu/x86seg_common.cpp \
	86box/cpu/x86seg.cpp \
	86box/cpu/x87_ferr.cpp \
	86box/cpu/x87_timings.cpp \
	86box/cpu/x87.cpp \
	86box/device/kbc_at_dev.cpp \
	86box/device/kbc_at.cpp \
	86box/device/keyboard_at.cpp \
	86box/device/keyboard.cpp \
	86box/device/mouse_ps2.cpp \
	86box/device/mouse_serial.cpp \
	86box/device/serial.cpp \
	86box/dma.cpp \
	86box/mem/mem.cpp \
	86box/mem/mmu_2386.cpp \
	86box/mem/smram.cpp \
	86box/nmi.cpp \
	86box/nvr_at.cpp \
	86box/nvr.cpp \
	86box/pic.cpp \
	86box/pit_fast.cpp \
	86box/pit.cpp \
	86box/port_6x.cpp \
	86box/ppi.cpp \
	86box/sound/snd_cms.cpp \
	86box/sound/snd_mpu401.cpp \
	86box/sound/snd_opl2_nuked.cpp \
	86box/sound/snd_opl3_nuked.cpp \
	86box/sound/snd_sb_dsp.cpp \
	86box/sound/snd_sb.cpp \
	86box/sound/snd_speaker.cpp \
	86box/timer.cpp \
	86box/utils/fifo.cpp
lib86box_glue_a_SOURCES += \
	atonce.cpp \
	x86.cpp \
	86box/winuae/86box_glue.cpp \
	86box/winuae/86box_machine.cpp
# USE_DYNAREC changes 86Box's CPU state, so it applies to every file that
# includes 86Box's cpu.h.
if X86_DYNAREC
lib86box_a_CPPFLAGS += -DUSE_DYNAREC
lib86box_glue_a_CPPFLAGS += -DUSE_DYNAREC
lib86box_video_a_CPPFLAGS += -DUSE_DYNAREC
lib86box_a_SOURCES += \
	86box/codegen/codegen.cpp \
	86box/codegen/codegen_accumulate.cpp \
	86box/codegen/codegen_allocator.cpp \
	86box/codegen/codegen_block.cpp \
	86box/codegen/codegen_ir.cpp \
	86box/codegen/codegen_ops.cpp \
	86box/codegen/codegen_ops_3dnow.cpp \
	86box/codegen/codegen_ops_arith.cpp \
	86box/codegen/codegen_ops_branch.cpp \
	86box/codegen/codegen_ops_fpu_arith.cpp \
	86box/codegen/codegen_ops_fpu_constant.cpp \
	86box/codegen/codegen_ops_fpu_loadstore.cpp \
	86box/codegen/codegen_ops_fpu_misc.cpp \
	86box/codegen/codegen_ops_helpers.cpp \
	86box/codegen/codegen_ops_jump.cpp \
	86box/codegen/codegen_ops_logic.cpp \
	86box/codegen/codegen_ops_misc.cpp \
	86box/codegen/codegen_ops_mmx_arith.cpp \
	86box/codegen/codegen_ops_mmx_cmp.cpp \
	86box/codegen/codegen_ops_mmx_loadstore.cpp \
	86box/codegen/codegen_ops_mmx_logic.cpp \
	86box/codegen/codegen_ops_mmx_pack.cpp \
	86box/codegen/codegen_ops_mmx_shift.cpp \
	86box/codegen/codegen_ops_mov.cpp \
	86box/codegen/codegen_ops_rep.cpp \
	86box/codegen/codegen_ops_shift.cpp \
	86box/codegen/codegen_ops_stack.cpp \
	86box/codegen/codegen_reg.cpp \
	86box/cpu/386_dynarec_ops.cpp \
	86box/cpu/codegen_timing_486.cpp \
	86box/cpu/codegen_timing_686.cpp \
	86box/cpu/codegen_timing_common.cpp \
	86box/cpu/codegen_timing_k6.cpp \
	86box/cpu/codegen_timing_p6.cpp \
	86box/cpu/codegen_timing_pentium.cpp \
	86box/cpu/codegen_timing_winchip.cpp \
	86box/cpu/codegen_timing_winchip2.cpp
if X86_DYNAREC_X86_64
lib86box_a_SOURCES += \
	86box/codegen/codegen_backend_x86-64.cpp \
	86box/codegen/codegen_backend_x86-64_ops.cpp \
	86box/codegen/codegen_backend_x86-64_ops_sse.cpp \
	86box/codegen/codegen_backend_x86-64_uops.cpp
endif
if X86_DYNAREC_ARM64
lib86box_a_SOURCES += \
	86box/codegen/codegen_backend_arm64.cpp \
	86box/codegen/codegen_backend_arm64_imm.cpp \
	86box/codegen/codegen_backend_arm64_ops.cpp \
	86box/codegen/codegen_backend_arm64_uops.cpp
endif
endif
endif

# ppc -------------------------------------------------------------------------

if WITH_PPC
fs_uae_SOURCES += \
	ppc/ppcd.cpp \
	ppc/ppcd.h
endif

# -----------------------------------------------------------------------------

if PROWIZARD
noinst_LIBRARIES += libprowizard.a
AM_CPPFLAGS += -I$(srcdir)/prowizard/include
fs_uae_LDADD += libprowizard.a
fs_uae_SOURCES += moduleripper.cpp
libprowizard_a_CFLAGS = $(AM_CFLAGS)
libprowizard_a_CFLAGS += -Wno-unused-variable
libprowizard_a_CFLAGS += -Wno-unused-but-set-variable
libprowizard_a_SOURCES = \
	prowizard/include/extern.h \
	prowizard/include/globals.h \
	prowizard/include/ptktable.h \
	prowizard/include/tuning.h \
	prowizard/include/vars.h \
	prowizard/misc/misc.c \
	prowizard/misc/testbag.c \
	prowizard/prowiz.c \
	prowizard/rippers/AC1D_packer.c \
	prowizard/rippers/AMOS-MusicBank.c \
	prowizard/rippers/BP-Soundmonitor.c \
	prowizard/rippers/BSI-FutureComposer.c \
	prowizard/rippers/ChipTracker.c \
	prowizard/rippers/DigiBooster17.c \
	prowizard/rippers/DigitalIllusion.c \
	prowizard/rippers/EurekaPacker.c \
	prowizard/rippers/FastTracker2.c \
	prowizard/rippers/FC-M-Packer.c \
	prowizard/rippers/FuchsTracker.c \
	prowizard/rippers/FutureComposer13.c \
	prowizard/rippers/FutureComposer14.c \
	prowizard/rippers/FuzzacPacker.c \
	prowizard/rippers/GMC.c \
	prowizard/rippers/GnuPlayer.c \
	prowizard/rippers/GPMO.c \
	prowizard/rippers/HeatseekerMC10.c \
	prowizard/rippers/HornetPacker.c \
	prowizard/rippers/JamCracker.c \
	prowizard/rippers/KefrensSoundMachine.c \
	prowizard/rippers/MED-Octamed.c \
	prowizard/rippers/MOD-compatible.c \
	prowizard/rippers/ModuleProtector.c \
	prowizard/rippers/Mugician.c \
	prowizard/rippers/Newtron.c \
	prowizard/rippers/NewtronOld.c \
	prowizard/rippers/NoiseFromHeaven.c \
	prowizard/rippers/NoisePacker1.c \
	prowizard/rippers/NoisePacker2.c \
	prowizard/rippers/NoiseRunner.c \
	prowizard/rippers/NP3.c \
	prowizard/rippers/PhaPacker.c \
	prowizard/rippers/PolkaPacker.c \
	prowizard/rippers/PowerMusic.c \
	prowizard/rippers/Promizer01.c \
	prowizard/rippers/Promizer10c.c \
	prowizard/rippers/Promizer18a.c \
	prowizard/rippers/Promizer20.c \
	prowizard/rippers/Promizer40.c \
	prowizard/rippers/ProPacker10.c \
	prowizard/rippers/ProPacker21.c \
	prowizard/rippers/ProPacker30.c \
	prowizard/rippers/Prorunner10.c \
	prowizard/rippers/Prorunner20.c \
	prowizard/rippers/QuadraComposer.c \
	prowizard/rippers/SGT-Packer.c \
	prowizard/rippers/skizzo.c \
	prowizard/rippers/SkytPacker.c \
	prowizard/rippers/SoundFX.c \
	prowizard/rippers/SoundTracker.c \
	prowizard/rippers/SoundTracker26.c \
	prowizard/rippers/StartrekkerPack.c \
	prowizard/rippers/StimPacker.c \
	prowizard/rippers/StoneArtsPlayer.c \
	prowizard/rippers/TheDarkDemon.c \
	prowizard/rippers/ThePlayer22a.c \
	prowizard/rippers/ThePlayer30a.c \
	prowizard/rippers/ThePlayer40.c \
	prowizard/rippers/ThePlayer41a.c \
	prowizard/rippers/ThePlayer50a.c \
	prowizard/rippers/ThePlayer60a.c \
	prowizard/rippers/ThePlayer61a.c \
	prowizard/rippers/TitanicsPlayer.c \
	prowizard/rippers/TMK.c \
	prowizard/rippers/TrackerPacker1.c \
	prowizard/rippers/TrackerPacker2.c \
	prowizard/rippers/TrackerPacker3.c \
	prowizard/rippers/UnicTracker.c \
	prowizard/rippers/UnicTracker2.c \
	prowizard/rippers/WantonPacker.c \
	prowizard/rippers/XannPlayer.c \
	prowizard/rippers/ZenPacker.c \
	prowizard/rippers/AMF.c \
	prowizard/rippers/AMOS-PowerPackerBank.c \
	prowizard/rippers/Bytekiller.c \
	prowizard/rippers/Crunchmania-Address.c \
	prowizard/rippers/Crunchmania-Simple.c \
	prowizard/rippers/DM1.c \
	prowizard/rippers/DefjamCruncher32-pro.c \
	prowizard/rippers/DoubleAction.c \
	prowizard/rippers/Dragpack100.c \
	prowizard/rippers/Dragpack252.c \
	prowizard/rippers/GNUPacker12.c \
	prowizard/rippers/HCD.c \
	prowizard/rippers/HQC2.c \
	prowizard/rippers/HighPresCr.c \
	prowizard/rippers/IFF.c \
	prowizard/rippers/IT.c \
	prowizard/rippers/MasterCruncher30-Address.c \
	prowizard/rippers/MaxPacker12.c \
	prowizard/rippers/MegaCruncher-Object.c \
	prowizard/rippers/MegaCruncher.c \
	prowizard/rippers/NovoTrade.c \
	prowizard/rippers/Perfsong.c \
	prowizard/rippers/PowerPacker23.c \
	prowizard/rippers/PowerPacker30.c \
	prowizard/rippers/PowerPacker40-library.c \
	prowizard/rippers/PowerPacker40.c \
	prowizard/rippers/RelokIt10.c \
	prowizard/rippers/S3M.c \
	prowizard/rippers/SA.c \
	prowizard/rippers/SlamPacker.c \
	prowizard/rippers/SpikeCruncher.c \
	prowizard/rippers/StoneCracker270.c \
	prowizard/rippers/StoneCracker299.c \
	prowizard/rippers/StoneCracker299b.c \
	prowizard/rippers/StoneCracker299d.c \
	prowizard/rippers/StoneCracker300.c \
	prowizard/rippers/StoneCracker310.c \
	prowizard/rippers/SuperCruncher27.c \
	prowizard/rippers/SyncroPacker46.c \
	prowizard/rippers/THX.c \
	prowizard/rippers/TNMCruncher.c \
	prowizard/rippers/TetraPack102.c \
	prowizard/rippers/TetraPack21.c \
	prowizard/rippers/TetraPack22.c \
	prowizard/rippers/TimeCruncher17.c \
	prowizard/rippers/TryItCruncher101.c \
	prowizard/rippers/TurboSqueezer61.c \
	prowizard/rippers/bnr.c \
	prowizard/rippers/datacrunchers.c \
	prowizard/rippers/mosh.c \
	prowizard/rippers/okta.c \
	prowizard/rippers/pmd3.c \
	prowizard/rippers/sidmon1.c \
	prowizard/rippers/sidmon2.c \
	prowizard/rippers/struggle.c
endif

# slirp -----------------------------------------------------------------------

# libslirp: builtin (od-fs/3rdparty/libslirp) or system, see --with-libslirp in configure.ac.
if WITH_SLIRP
AM_CPPFLAGS += @LIBSLIRP_CFLAGS@
fs_uae_LDADD += @LIBSLIRP_LIBS@
if WITH_BUILTIN_LIBSLIRP
noinst_LIBRARIES += libslirp.a
fs_uae_LDADD += libslirp.a
fs_uae_LDADD += @SLIRP_LIBS@
libslirp_a_SOURCES = \
	od-fs/3rdparty/libslirp/src/arp_table.c \
	od-fs/3rdparty/libslirp/src/bootp.c \
	od-fs/3rdparty/libslirp/src/bootp.h \
	od-fs/3rdparty/libslirp/src/cksum.c \
	od-fs/3rdparty/libslirp/src/debug.h \
	od-fs/3rdparty/libslirp/src/dhcpv6.c \
	od-fs/3rdparty/libslirp/src/dhcpv6.h \
	od-fs/3rdparty/libslirp/src/dnssearch.c \
	od-fs/3rdparty/libslirp/src/if.c \
	od-fs/3rdparty/libslirp/src/if.h \
	od-fs/3rdparty/libslirp/src/ip_icmp.c \
	od-fs/3rdparty/libslirp/src/ip_icmp.h \
	od-fs/3rdparty/libslirp/src/ip_input.c \
	od-fs/3rdparty/libslirp/src/ip_output.c \
	od-fs/3rdparty/libslirp/src/ip.h \
	od-fs/3rdparty/libslirp/src/ip6_icmp.c \
	od-fs/3rdparty/libslirp/src/ip6_icmp.h \
	od-fs/3rdparty/libslirp/src/ip6_input.c \
	od-fs/3rdparty/libslirp/src/ip6_output.c \
	od-fs/3rdparty/libslirp/src/ip6.h \
	od-fs/3rdparty/libslirp/src/libslirp-version.h \
	od-fs/3rdparty/libslirp/src/libslirp.h \
	od-fs/3rdparty/libslirp/src/main.h \
	od-fs/3rdparty/libslirp/src/mbuf.c \
	od-fs/3rdparty/libslirp/src/mbuf.h \
	od-fs/3rdparty/libslirp/src/misc.c \
	od-fs/3rdparty/libslirp/src/misc.h \
	od-fs/3rdparty/libslirp/src/ncsi-pkt.h \
	od-fs/3rdparty/libslirp/src/ncsi.c \
	od-fs/3rdparty/libslirp/src/ndp_table.c \
	od-fs/3rdparty/libslirp/src/sbuf.c \
	od-fs/3rdparty/libslirp/src/sbuf.h \
	od-fs/3rdparty/libslirp/src/slirp.c \
	od-fs/3rdparty/libslirp/src/slirp.h \
	od-fs/3rdparty/libslirp/src/socket.c \
	od-fs/3rdparty/libslirp/src/socket.h \
	od-fs/3rdparty/libslirp/src/state.c \
	od-fs/3rdparty/libslirp/src/stream.c \
	od-fs/3rdparty/libslirp/src/stream.h \
	od-fs/3rdparty/libslirp/src/tcp_input.c \
	od-fs/3rdparty/libslirp/src/tcp_output.c \
	od-fs/3rdparty/libslirp/src/tcp_subr.c \
	od-fs/3rdparty/libslirp/src/tcp_timer.c \
	od-fs/3rdparty/libslirp/src/tcp_timer.h \
	od-fs/3rdparty/libslirp/src/tcp_var.h \
	od-fs/3rdparty/libslirp/src/tcp.h \
	od-fs/3rdparty/libslirp/src/tcpip.h \
	od-fs/3rdparty/libslirp/src/tftp.c \
	od-fs/3rdparty/libslirp/src/tftp.h \
	od-fs/3rdparty/libslirp/src/udp.c \
	od-fs/3rdparty/libslirp/src/udp.h \
	od-fs/3rdparty/libslirp/src/udp6.c \
	od-fs/3rdparty/libslirp/src/util.c \
	od-fs/3rdparty/libslirp/src/util.h \
	od-fs/3rdparty/libslirp/src/version.c \
	od-fs/3rdparty/libslirp/src/vmstate.c \
	od-fs/3rdparty/libslirp/src/vmstate.h
endif
endif
EXTRA_DIST += \
	od-fs/3rdparty/libslirp/CHANGELOG.md \
	od-fs/3rdparty/libslirp/COPYRIGHT \
	od-fs/3rdparty/libslirp/include/libslirp.h \
	od-fs/3rdparty/libslirp/README.md

# -----------------------------------------------------------------------------

if WITH_SOFTFLOAT
noinst_LIBRARIES += libsoftfloat.a
fs_uae_LDADD += libsoftfloat.a
libsoftfloat_a_SOURCES = \
	softfloat/softfloat_decimal.cpp \
	softfloat/softfloat_decimal.cpp \
	softfloat/softfloat_fpsp_tables.h \
	softfloat/softfloat_fpsp.cpp \
	softfloat/softfloat_fpsp.cpp \
	softfloat/softfloat-macros.h \
	softfloat/softfloat-specialize.h \
	softfloat/softfloat.cpp \
	softfloat/softfloat.cpp \
	softfloat/softfloat.h
endif

# -----------------------------------------------------------------------------

if WITH_TOCCATA
fs_uae_SOURCES += \
	sndboard.cpp
endif

# -----------------------------------------------------------------------------

noinst_LIBRARIES += libmt32emu.a
# For <mt32emu.h> (od-fs/3rdparty/mt32emu/include/mt32emu.h)
AM_CPPFLAGS += -I$(srcdir)/od-fs/3rdparty/mt32emu/include
libmt32emu_a_CXXFLAGS = -DMT32EMU_WITH_INTERNAL_RESAMPLER
fs_uae_LDADD += libmt32emu.a
libmt32emu_a_SOURCES = \
	od-fs/3rdparty/mt32emu/src/Analog.cpp \
	od-fs/3rdparty/mt32emu/src/BReverbModel.cpp \
	od-fs/3rdparty/mt32emu/src/c_interface/c_interface.cpp \
	od-fs/3rdparty/mt32emu/src/Display.cpp \
	od-fs/3rdparty/mt32emu/src/File.cpp \
	od-fs/3rdparty/mt32emu/src/FileStream.cpp \
	od-fs/3rdparty/mt32emu/src/LA32FloatWaveGenerator.cpp \
	od-fs/3rdparty/mt32emu/src/LA32Ramp.cpp \
	od-fs/3rdparty/mt32emu/src/LA32WaveGenerator.cpp \
	od-fs/3rdparty/mt32emu/src/MidiStreamParser.cpp \
	od-fs/3rdparty/mt32emu/src/Part.cpp \
	od-fs/3rdparty/mt32emu/src/Partial.cpp \
	od-fs/3rdparty/mt32emu/src/PartialManager.cpp \
	od-fs/3rdparty/mt32emu/src/Poly.cpp \
	od-fs/3rdparty/mt32emu/src/ROMInfo.cpp \
	od-fs/3rdparty/mt32emu/src/SampleRateConverter.cpp \
	od-fs/3rdparty/mt32emu/src/sha1/sha1.cpp \
	od-fs/3rdparty/mt32emu/src/srchelper/InternalResampler.cpp \
	od-fs/3rdparty/mt32emu/src/srchelper/srctools/src/FIRResampler.cpp \
	od-fs/3rdparty/mt32emu/src/srchelper/srctools/src/IIR2xResampler.cpp \
	od-fs/3rdparty/mt32emu/src/srchelper/srctools/src/LinearResampler.cpp \
	od-fs/3rdparty/mt32emu/src/srchelper/srctools/src/ResamplerModel.cpp \
	od-fs/3rdparty/mt32emu/src/srchelper/srctools/src/SincResampler.cpp \
	od-fs/3rdparty/mt32emu/src/Synth.cpp \
	od-fs/3rdparty/mt32emu/src/Tables.cpp \
	od-fs/3rdparty/mt32emu/src/TVA.cpp \
	od-fs/3rdparty/mt32emu/src/TVF.cpp \
	od-fs/3rdparty/mt32emu/src/TVP.cpp \
	od-fs/3rdparty/mt32emu/src/VersionTagging.cpp
# Headers are not listed individually above (the directory is also in DIST_SOURCE_DIRS)
EXTRA_DIST += od-fs/3rdparty/mt32emu

#	od-fs/3rdparty/mt32emu/src/srchelper/SamplerateAdapter.cpp
#	od-fs/3rdparty/mt32emu/src/srchelper/SoxrAdapter.cpp

# --------------------------------------------------------------------------------------------------

# cJSON: JSON requests and replies of the automation channel (od-fs/fs/app/automation*.cpp),
# built as a static library. CJSON_HIDE_SYMBOLS keeps it from exporting its functions on Windows.
noinst_LIBRARIES += libcjson.a
# For <cjson/cJSON.h> (od-fs/3rdparty/cjson/include/cjson/cJSON.h)
AM_CPPFLAGS += -I$(srcdir)/od-fs/3rdparty/cjson/include -DCJSON_HIDE_SYMBOLS
# cJSON.c includes "cJSON.h", which is in include/cjson/ (the directory holds only that header)
libcjson_a_CPPFLAGS = -I$(srcdir)/od-fs/3rdparty/cjson/include/cjson -DCJSON_HIDE_SYMBOLS
libcjson_a_CFLAGS = -std=gnu11
fs_uae_LDADD += libcjson.a
libcjson_a_SOURCES = od-fs/3rdparty/cjson/source/cJSON.c
# The header and license are in the directory (also in DIST_SOURCE_DIRS)
EXTRA_DIST += od-fs/3rdparty/cjson

# --------------------------------------------------------------------------------------------------

# plutosvg: SVG images (od-fs/fs/app/image.cpp), drawn with plutovg, built as a static library
# with only its own and plutovg's include directories. Linked before libplutovg.a, which it uses.
noinst_LIBRARIES += libplutosvg.a
# For <plutosvg.h> (od-fs/3rdparty/plutosvg/include/plutosvg.h)
AM_CPPFLAGS += -I$(srcdir)/od-fs/3rdparty/plutosvg/include -DPLUTOSVG_BUILD_STATIC
libplutosvg_a_CPPFLAGS = -I$(srcdir)/od-fs/3rdparty/plutosvg/include \
	-I$(srcdir)/od-fs/3rdparty/plutovg/include -DPLUTOSVG_BUILD -DPLUTOSVG_BUILD_STATIC \
	-DPLUTOVG_BUILD_STATIC
libplutosvg_a_CFLAGS = -std=gnu11
fs_uae_LDADD += libplutosvg.a
libplutosvg_a_SOURCES = od-fs/3rdparty/plutosvg/source/plutosvg.c
# The header and license are in the directory (also in DIST_SOURCE_DIRS)
EXTRA_DIST += od-fs/3rdparty/plutosvg

# --------------------------------------------------------------------------------------------------

# plutovg: antialiased paths (od-fs/fs/app/path.cpp), built as a static library with only its
# own include directory.
noinst_LIBRARIES += libplutovg.a
# For <plutovg.h> (od-fs/3rdparty/plutovg/include/plutovg.h)
AM_CPPFLAGS += -I$(srcdir)/od-fs/3rdparty/plutovg/include -DPLUTOVG_BUILD_STATIC
libplutovg_a_CPPFLAGS = -I$(srcdir)/od-fs/3rdparty/plutovg/include -DPLUTOVG_BUILD \
	-DPLUTOVG_BUILD_STATIC
libplutovg_a_CFLAGS = -std=gnu11
fs_uae_LDADD += libplutovg.a
libplutovg_a_SOURCES = \
	od-fs/3rdparty/plutovg/source/plutovg-blend.c \
	od-fs/3rdparty/plutovg/source/plutovg-canvas.c \
	od-fs/3rdparty/plutovg/source/plutovg-font.c \
	od-fs/3rdparty/plutovg/source/plutovg-ft-math.c \
	od-fs/3rdparty/plutovg/source/plutovg-ft-raster.c \
	od-fs/3rdparty/plutovg/source/plutovg-ft-stroker.c \
	od-fs/3rdparty/plutovg/source/plutovg-matrix.c \
	od-fs/3rdparty/plutovg/source/plutovg-paint.c \
	od-fs/3rdparty/plutovg/source/plutovg-path.c \
	od-fs/3rdparty/plutovg/source/plutovg-rasterize.c \
	od-fs/3rdparty/plutovg/source/plutovg-surface.c
# Headers and licenses are not listed individually above (the directory is also in
# DIST_SOURCE_DIRS)
EXTRA_DIST += od-fs/3rdparty/plutovg

# --------------------------------------------------------------------------------------------------

# LHA decompression used by the lhafile Python package (od-fs/Python/lhafile), compiled into the
# executable and registered as the embedded Python module lzhlib
fs_uae_SOURCES += \
	od-fs/3rdparty/lhafile/lzhlib.c
# License, readme and tests (the directory is also in DIST_SOURCE_DIRS)
EXTRA_DIST += od-fs/3rdparty/lhafile

# --------------------------------------------------------------------------------------------------

# The amitools Python package (od-fs/Python/amitools, its files listed with the other Python files
# below): its readme, license and update script (the directory is also in DIST_SOURCE_DIRS)
EXTRA_DIST += od-fs/3rdparty/amitools

# --------------------------------------------------------------------------------------------------

fs_uae_LDADD += @ALSA_LIBS@
fs_uae_LDADD += @CARBON_LIBS@
fs_uae_LDADD += @FLAC_LIBS@
fs_uae_LDADD += @FREETYPE_LIBS@
fs_uae_LDADD += @HARFBUZZ_LIBS@
fs_uae_LDADD += @GLIB_LIBS@
fs_uae_LDADD += @IOKIT_LIBS@
fs_uae_LDADD += @MIDI_LIBS@
fs_uae_LDADD += @MPG123_LIBS@
fs_uae_LDADD += @OPENGL_LIBS@
fs_uae_LDADD += @PCAP_LIBS@
fs_uae_LDADD += @PNG_LIBS@
fs_uae_LDADD += @PYTHON3_LIBS@
fs_uae_LDADD += @SDL3_IMAGE_LIBS@
fs_uae_LDADD += @SDL3_LIBS@
fs_uae_LDADD += @SENTRY_LIBS@
fs_uae_LDADD += @X11_LIBS@
fs_uae_LDADD += @ZLIB_LIBS@
fs_uae_LDADD += @ZSTD_LIBS@

fs_uae_LDADD += $(PTHREAD_LIBS)

if WITH_LIBMPEG2
CM_CFLAGS += @LIBMPEG2_CFLAGS@
fs_uae_LDADD += @LIBMPEG2_LIBS@
endif

if WINDOWS
fs_uae_LDADD += -lwininet
endif

# fs_uae_LDADD += @MIR_LIBS@
# fs_uae_LDADD += @OS_LIBS@

# --------------------------------------------------------------------------------------------------

# if BUILTIN_LIBMPEG2
# SUBDIRS += slirp
# fs_uae_LDADD += slirp/libslirp.a
# endif

#noinst_LIBRARIES += libdummy.a
#nodist_libdummy_a_SOURCES = \
#	gen/cdummy.c \
#	gen/cppdummy.cpp
#BUILT_SOURCES += $(nodist_libdummy_a_SOURCES)
#
#gen/cdummy.c:
#	echo "int cdummy;" > $(builddir)/gen/cdummy.c
#
#gen/cppdummy.cpp:
#	echo "int cppdummy;" > $(builddir)/gen/cppdummy.cpp

#gen_build68k_SOURCES = \
#	src/build68k.cpp \
#	src/writelog.cpp

#gen_genblitter_SOURCES = \
#	src/blitops.cpp \
#	src/genblitter.cpp \
#	src/writelog.cpp

#gen_gencomp_SOURCES = \
#	src/jit/gencomp.cpp \
#	src/missing.cpp \
#	src/readcpu.cpp

#nodist_gen_gencomp_SOURCES = \
#	gen/cpudefs.cpp

#gen_gencpu_SOURCES = \
#	src/gencpu.cpp \
#	src/missing.cpp \
#	src/readcpu.cpp

#nodist_gen_gencpu_SOURCES = \
#	gen/cpudefs.cpp

#gen_genlinetoscr_SOURCES = \
#	src/genlinetoscr.cpp

#TESTS = \
#	tests/dummy-test

#EXTRA_TESTS = \
#	tests/cppcheck-fs-uae \
#	tests/cppcheck-libfsemu \
#	tests/cppcheck-libmpeg2 \
#	tests/cppcheck-manymouse \
#	tests/cppcheck-od-fs \
#	tests/cppcheck-pearpc \
#	tests/cppcheck-ppc \
#	tests/cppcheck-slirp \
#	tests/cppcheck-uae

#	licenses/fs-uae.txt \
#	licenses/glib.txt \
#	licenses/ipflib.txt \
#	licenses/libgcc.txt \
#	licenses/libintl.txt \
#	licenses/libpng.txt \
#	licenses/libstdc++.txt \
#	licenses/zlib.txt \
#	po

EXTRA_DIST += $(TESTS) $(EXTRA_TESTS) \
	$(fsuae_data_files) \
	od-fs/CHANGELOG.md \
	od-fs/3rdparty/README.md \
	od-fs/3rdparty/gamemode/LICENSE.txt \
	od-fs/3rdparty/inih/ini.c \
	od-fs/3rdparty/inih/ini.h \
	od-fs/3rdparty/inih/LICENSE.txt \
	od-fs/README.md \
	od-fs/build/macos/app-icon.sh \
	od-fs/build/dist/debian/compat \
	od-fs/build/dist/debian/control \
	od-fs/build/dist/debian/copyright \
	od-fs/build/dist/debian/rules \
	od-fs/build/dist/debian/source/format \
	od-fs/build/dist/obs/obs-files.sh \
	od-fs/build/dist/obs/obs-origin.sh \
	od-fs/build/dist/rpm/fs-uae.spec \
	od-fs/fs/emu/plugins/README.md \
	od-fs/icon/fs-uae-mark.svg \
	od-fs/icon/fs-uae-square.svg \
	od-fs/icon/icon.json \
	od-fs/icon/make_icons.py \
	od-fs/mingw-cross-include \
	od-fs/windows/fs-uae.ico

#	share/applications \
#	share/fs-uae \
#	share/icons \
#	share/mime

CLEANFILES = $(BUILT_SOURCES)

# With --with-sentry, sentry-native's helper next to the executable, where FS-UAE runs it from
# (od-fs/fs/uae/crashreporter.cpp).
if WITH_SENTRY
SENTRY_HELPER = sentry-crash$(EXEEXT)
endif
all-local: $(SENTRY_HELPER) $(MACOS_ICONS)
sentry-crash$(EXEEXT): @SENTRY_CRASH@
	cp "@SENTRY_CRASH@" $@
CLEANFILES += $(SENTRY_HELPER)

# On macOS, the app icon (od-fs/build/macos/app-icon.sh): Assets.car and FS-UAE.icns, compiled
# with Xcode 26's actool from the icon masters in od-fs/icon, in od-fs/build/macos, where the thin
# app and the dists copy them from. Made again when the masters or the scripts change.
if MACOS
MACOS_ICONS = od-fs/build/macos/Assets.car
endif
od-fs/build/macos/Assets.car: \
		$(srcdir)/od-fs/icon/fs-uae-mark.svg \
		$(srcdir)/od-fs/icon/fs-uae-square.svg \
		$(srcdir)/od-fs/icon/icon.json \
		$(srcdir)/od-fs/icon/make_icons.py \
		$(srcdir)/od-fs/build/macos/app-icon.sh
	PYTHON="$(PYTHON)" $(SHELL) $(srcdir)/od-fs/build/macos/app-icon.sh $(srcdir) od-fs/build/macos
CLEANFILES += $(MACOS_ICONS) od-fs/build/macos/FS-UAE.icns

if CODEGEN

#gen/blit.h: gen/genblitter$(EXEEXT)
#	$(builddir)/gen/genblitter$(EXEEXT) i > $(builddir)/gen/blit.h

#gen/blitfunc.cpp: gen/genblitter$(EXEEXT) gen/blitfunc.h
#	$(builddir)/gen/genblitter$(EXEEXT) f > $(builddir)/gen/blitfunc.cpp

#gen/blitfunc.h: gen/genblitter$(EXEEXT)
#	$(builddir)/gen/genblitter$(EXEEXT) h > $(builddir)/gen/blitfunc.h

#gen/blittable.cpp: gen/genblitter$(EXEEXT) gen/blitfunc.h
#	$(builddir)/gen/genblitter$(EXEEXT) t > $(builddir)/gen/blittable.cpp

#gen/compemu.cpp: gen/gencomp$(EXEEXT)
#	$(builddir)/gen/gencomp$(EXEEXT)

#gen/compstbl.cpp: gen/compemu.cpp

#gen/comptbl.h: gen/compemu.cpp

#gen/cpudefs.cpp: gen/build68k$(EXEEXT) src/table68k
#	$(builddir)/gen/build68k$(EXEEXT) < $(srcdir)/src/table68k > $(builddir)/gen/cpudefs.cpp

#gen/cpuemu_0.cpp: gen/gencpu$(EXEEXT)
#	cd $(builddir)/gen && ./gencpu$(EXEEXT) --optimized-flags

#gen/cpuemu_11.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_13.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_20.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_21.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_22.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_23.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_24.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_31.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_32.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_33.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_34.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_35.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_40.cpp: gen/cpuemu_0.cpp

#gen/cpuemu_50.cpp: gen/cpuemu_0.cpp

#gen/cpustbl.cpp: gen/cpuemu_0.cpp

#gen/cputbl.h: gen/cpuemu_0.cpp

#gen/linetoscr.cpp: gen/genlinetoscr$(EXEEXT)
#	$(builddir)/gen/genlinetoscr$(EXEEXT) > $(builddir)/gen/linetoscr.cpp

endif

#catalogs =
#
#share/locale/cs/LC_MESSAGES/fs-uae.mo: po/cs.po
#	mkdir -p share/locale/cs/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/cs.po -o $@
#
#share/locale/da/LC_MESSAGES/fs-uae.mo: po/da.po
#	mkdir -p share/locale/da/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/da.po -o $@
#
#share/locale/de/LC_MESSAGES/fs-uae.mo: po/de.po
#	mkdir -p share/locale/de/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/de.po -o $@
#
#share/locale/eo/LC_MESSAGES/fs-uae.mo: po/eo.po
#	mkdir -p share/locale/eo/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/eo.po -o $@
#
#share/locale/es/LC_MESSAGES/fs-uae.mo: po/es.po
#	mkdir -p share/locale/es/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/es.po -o $@
#
#share/locale/fi/LC_MESSAGES/fs-uae.mo: po/fi.po
#	mkdir -p share/locale/fi/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/fi.po -o $@
#
#share/locale/fr/LC_MESSAGES/fs-uae.mo: po/fr.po
#	mkdir -p share/locale/fr/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/fr.po -o $@
#
#share/locale/hu/LC_MESSAGES/fs-uae.mo: po/hu.po
#	mkdir -p share/locale/hu/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/hu.po -o $@
#
#share/locale/it/LC_MESSAGES/fs-uae.mo: po/it.po
#	mkdir -p share/locale/it/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/it.po -o $@
#
#share/locale/nb/LC_MESSAGES/fs-uae.mo: po/nb.po
#	mkdir -p share/locale/nb/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/nb.po -o $@
#
#share/locale/nl/LC_MESSAGES/fs-uae.mo: po/nl.po
#	mkdir -p share/locale/nl/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/nl.po -o $@
#
#share/locale/pl/LC_MESSAGES/fs-uae.mo: po/pl.po
#	mkdir -p share/locale/pl/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/pl.po -o $@
#
#share/locale/pt/LC_MESSAGES/fs-uae.mo: po/pt.po
#	mkdir -p share/locale/pt/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/pt.po -o $@
#
#share/locale/pt_BR/LC_MESSAGES/fs-uae.mo: po/pt_BR.po
#	mkdir -p share/locale/pt_BR/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/pt_BR.po -o $@
#
#share/locale/sr/LC_MESSAGES/fs-uae.mo: po/sr.po
#	mkdir -p share/locale/sr/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/sr.po -o $@
#
#share/locale/sv/LC_MESSAGES/fs-uae.mo: po/sv.po
#	mkdir -p share/locale/sv/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/sv.po -o $@
#
#share/locale/tr/LC_MESSAGES/fs-uae.mo: po/tr.po
#	mkdir -p share/locale/tr/LC_MESSAGES
#	$(MSGFMT) --verbose $(srcdir)/po/tr.po -o $@

#mo: $(catalogs)

#fs-uae.dat: $(catalogs)
#	rm -f fs-uae.dat
#	for d in $(srcdir) $(builddir) ; do \
#	  ( cd $$d && $(ZIP) -X $(abs_builddir)/fs-uae.dat $$(find share | LC_ALL=C sort ) ) ; \
#	done

#all-local: mo fs-uae.dat fsemu-data

#install-data-hook: mo fs-uae.dat
#	chmod -R u+w $(srcdir)/share  	# FIXME: Why?
#
#	mkdir -p $(DESTDIR)$(datadir)/applications
#	cp -R $(srcdir)/share/applications/* $(DESTDIR)$(datadir)/applications/
#	mkdir -p $(DESTDIR)$(datadir)/fs-uae
#	touch $(DESTDIR)$(datadir)/fs-uae/share-dir
#	cp fs-uae.dat $(DESTDIR)$(datadir)/fs-uae/
#	cp -R data/* $(DESTDIR)$(datadir)/fs-uae/
#	mkdir -p $(DESTDIR)$(datadir)/icons
#	cp -R $(srcdir)/share/icons/* $(DESTDIR)$(datadir)/icons/
#	mkdir -p $(DESTDIR)$(datadir)/locale
#	cp -R $(builddir)/share/locale/* $(DESTDIR)$(datadir)/locale/
#	mkdir -p $(DESTDIR)$(datadir)/mime
#	cp -R $(srcdir)/share/mime/* $(DESTDIR)$(datadir)/mime/

#uninstall-local:
#	rm -f $(DESTDIR)$(datadir)/applications/net.fs_uae.FS-UAE.desktop
#	rm -Rf $(DESTDIR)$(datadir)/fs-uae
#	find $(DESTDIR)$(datadir)/icons/hicolor -name net.fs_uae.FS-UAE.png -delete
#	find $(DESTDIR)$(datadir)/locale -name fs-uae.mo -delete
#	rm -f $(DESTDIR)$(datadir)/mime/packages/net.fs_uae.FS-UAE.xml

#clean-local:
#	rm -f fs-uae.dat
#	rm -f data/*.ttf
#	rm -f data/*.png
#	rm -f data/.fsemu
#	find share -name fs-uae.mo -delete

# --------------------------------------------------------------------------------------------------

if WINDOWS

noinst_PROGRAMS += proxy

proxy_SOURCES = od-fs/windows/proxy.c
proxy_CFLAGS = -DUNICODE -D_UNICODE
proxy_LDFLAGS = -mwindows -static
proxy_LDADD = -lshlwapi
nodist_proxy_SOURCES = od-fs/windows/fs-uae.rc

endif

# --------------------------------------------------------------------------------------------------

EXTRA_DIST += \
	od-fs/Python/amitools/__init__.py \
	od-fs/Python/amitools/binfmt/BinImage.py \
	od-fs/Python/amitools/binfmt/Relocate.py \
	od-fs/Python/amitools/binfmt/__init__.py \
	od-fs/Python/amitools/binfmt/hunk/BinFmtHunk.py \
	od-fs/Python/amitools/binfmt/hunk/Hunk.py \
	od-fs/Python/amitools/binfmt/hunk/HunkBlockFile.py \
	od-fs/Python/amitools/binfmt/hunk/HunkDebug.py \
	od-fs/Python/amitools/binfmt/hunk/HunkLoadSegFile.py \
	od-fs/Python/amitools/binfmt/hunk/HunkReader.py \
	od-fs/Python/amitools/binfmt/hunk/HunkRelocate.py \
	od-fs/Python/amitools/binfmt/hunk/__init__.py \
	od-fs/Python/amitools/fs/ADFSBitmap.py \
	od-fs/Python/amitools/fs/ADFSDir.py \
	od-fs/Python/amitools/fs/ADFSFile.py \
	od-fs/Python/amitools/fs/ADFSHardLink.py \
	od-fs/Python/amitools/fs/ADFSHardLinkDir.py \
	od-fs/Python/amitools/fs/ADFSNode.py \
	od-fs/Python/amitools/fs/ADFSSoftLink.py \
	od-fs/Python/amitools/fs/ADFSVolDir.py \
	od-fs/Python/amitools/fs/ADFSVolume.py \
	od-fs/Python/amitools/fs/DosType.py \
	od-fs/Python/amitools/fs/FSError.py \
	od-fs/Python/amitools/fs/FSString.py \
	od-fs/Python/amitools/fs/FileName.py \
	od-fs/Python/amitools/fs/Imager.py \
	od-fs/Python/amitools/fs/MetaDB.py \
	od-fs/Python/amitools/fs/MetaInfo.py \
	od-fs/Python/amitools/fs/MetaInfoFSUAE.py \
	od-fs/Python/amitools/fs/ProtectFlags.py \
	od-fs/Python/amitools/fs/Repacker.py \
	od-fs/Python/amitools/fs/RootMetaInfo.py \
	od-fs/Python/amitools/fs/TimeStamp.py \
	od-fs/Python/amitools/fs/VolumeFactory.py \
	od-fs/Python/amitools/fs/__init__.py \
	od-fs/Python/amitools/fs/blkdev/ADFBlockDevice.py \
	od-fs/Python/amitools/fs/blkdev/BlkDevFactory.py \
	od-fs/Python/amitools/fs/blkdev/BlockDevice.py \
	od-fs/Python/amitools/fs/blkdev/DiskGeometry.py \
	od-fs/Python/amitools/fs/blkdev/HDFBlockDevice.py \
	od-fs/Python/amitools/fs/blkdev/ImageFile.py \
	od-fs/Python/amitools/fs/blkdev/PartBlockDevice.py \
	od-fs/Python/amitools/fs/blkdev/RawBlockDevice.py \
	od-fs/Python/amitools/fs/blkdev/__init__.py \
	od-fs/Python/amitools/fs/block/BitmapBlock.py \
	od-fs/Python/amitools/fs/block/BitmapExtBlock.py \
	od-fs/Python/amitools/fs/block/Block.py \
	od-fs/Python/amitools/fs/block/BlockFactory.py \
	od-fs/Python/amitools/fs/block/BootBlock.py \
	od-fs/Python/amitools/fs/block/CommentBlock.py \
	od-fs/Python/amitools/fs/block/DirCacheBlock.py \
	od-fs/Python/amitools/fs/block/EntryBlock.py \
	od-fs/Python/amitools/fs/block/FileDataBlock.py \
	od-fs/Python/amitools/fs/block/FileHeaderBlock.py \
	od-fs/Python/amitools/fs/block/FileListBlock.py \
	od-fs/Python/amitools/fs/block/RootBlock.py \
	od-fs/Python/amitools/fs/block/UserDirBlock.py \
	od-fs/Python/amitools/fs/block/__init__.py \
	od-fs/Python/amitools/fs/block/rdb/BadBlocksBlock.py \
	od-fs/Python/amitools/fs/block/rdb/FSHeaderBlock.py \
	od-fs/Python/amitools/fs/block/rdb/LoadSegBlock.py \
	od-fs/Python/amitools/fs/block/rdb/PartitionBlock.py \
	od-fs/Python/amitools/fs/block/rdb/RDBlock.py \
	od-fs/Python/amitools/fs/block/rdb/__init__.py \
	od-fs/Python/amitools/fs/fsck/Fsck.py \
	od-fs/Python/amitools/fs/fsck/FsckConfig.py \
	od-fs/Python/amitools/fs/fsck/FsckResult.py \
	od-fs/Python/amitools/fs/fsck/OrphanRecovery.py \
	od-fs/Python/amitools/fs/fsck/Repairer.py \
	od-fs/Python/amitools/fs/fsck/__init__.py \
	od-fs/Python/amitools/fs/pfs3/BlockIO.py \
	od-fs/Python/amitools/fs/pfs3/Check.py \
	od-fs/Python/amitools/fs/pfs3/Const.py \
	od-fs/Python/amitools/fs/pfs3/DirEntry.py \
	od-fs/Python/amitools/fs/pfs3/Disk.py \
	od-fs/Python/amitools/fs/pfs3/PFS3Node.py \
	od-fs/Python/amitools/fs/pfs3/PFS3Volume.py \
	od-fs/Python/amitools/fs/pfs3/__init__.py \
	od-fs/Python/amitools/fs/rdb/FileSystem.py \
	od-fs/Python/amitools/fs/rdb/Partition.py \
	od-fs/Python/amitools/fs/rdb/RDisk.py \
	od-fs/Python/amitools/fs/rdb/__init__.py \
	od-fs/Python/amitools/fs/validate/BitmapScan.py \
	od-fs/Python/amitools/fs/validate/BlockScan.py \
	od-fs/Python/amitools/fs/validate/DirScan.py \
	od-fs/Python/amitools/fs/validate/FileScan.py \
	od-fs/Python/amitools/fs/validate/Log.py \
	od-fs/Python/amitools/fs/validate/Progress.py \
	od-fs/Python/amitools/fs/validate/Validator.py \
	od-fs/Python/amitools/fs/validate/__init__.py \
	od-fs/Python/amitools/icon/__init__.py \
	od-fs/Python/amitools/icon/_format.py \
	od-fs/Python/amitools/icon/errors.py \
	od-fs/Python/amitools/icon/iconfile.py \
	od-fs/Python/amitools/state/__init__.py \
	od-fs/Python/amitools/state/asffile.py \
	od-fs/Python/amitools/state/asfparser.py \
	od-fs/Python/amitools/util/BlkDevTools.py \
	od-fs/Python/amitools/util/ByteSize.py \
	od-fs/Python/amitools/util/HexDump.py \
	od-fs/Python/amitools/util/KeyValue.py \
	od-fs/Python/amitools/util/Win32Disk.py \
	od-fs/Python/amitools/util/__init__.py \
	od-fs/Python/amitools/util/slotarray.py \
	od-fs/Python/app/__init__.py \
	od-fs/Python/app/alphapill.py \
	od-fs/Python/app/app_init.py \
	od-fs/Python/app/commandline.py \
	od-fs/Python/app/dock.py \
	od-fs/Python/app/dropfiles.py \
	od-fs/Python/app/droppanel.py \
	od-fs/Python/app/filedialog.py \
	od-fs/Python/app/kickstarthint.py \
	od-fs/Python/app/launch.py \
	od-fs/Python/app/maindock.py \
	od-fs/Python/app/mainwindow.py \
	od-fs/Python/app/mainwindowborder.py \
	od-fs/Python/app/mainwindowtitlebar.py \
	od-fs/Python/app/map_ports.py \
	od-fs/Python/app/menus.py \
	od-fs/Python/app/pluginbackend.py \
	od-fs/Python/app/preparingpanel.py \
	od-fs/Python/app/sessionwindow.py \
	od-fs/Python/app/startzoom.py \
	od-fs/Python/app/startzoomplan.py \
	od-fs/Python/app/testedits.py \
	od-fs/Python/app/testlaunches.py \
	od-fs/Python/app/uiwindows.py \
	od-fs/Python/fsapp/__init__.py \
	od-fs/Python/fsapp/_automation.py \
	od-fs/Python/fsapp/_frame.py \
	od-fs/Python/fsapp/_uitree.py \
	od-fs/Python/fsapp/api/__init__.py \
	od-fs/Python/fsapp/api/surface/__init__.py \
	od-fs/Python/fsapp/api/surface/_capsule.py \
	od-fs/Python/fsapp/api/surface/_enums_v1.py \
	od-fs/Python/fsapp/api/surface/_events_v1.py \
	od-fs/Python/fsapp/api/surface/_handover.py \
	od-fs/Python/fsapp/api/surface/_impl_v1.py \
	od-fs/Python/fsapp/api/surface/_uiframe.py \
	od-fs/Python/fsapp/api/surface/automation.py \
	od-fs/Python/fsapp/api/surface/v1.py \
	od-fs/Python/fsapp/constants.py \
	od-fs/Python/fsapp/event.py \
	od-fs/Python/fsapp/eventname.py \
	od-fs/Python/fsapp/eventservice.py \
	od-fs/Python/fsapp/log.py \
	od-fs/Python/fsapp/main.py \
	od-fs/Python/fsapp/surfaceevent.py \
	od-fs/Python/fsapp/systemtheme.py \
	od-fs/Python/fsapp/timerservice.py \
	od-fs/Python/fsemu/__init__.py \
	od-fs/Python/fsemu/actions.py \
	od-fs/Python/fsemu/cdimages.py \
	od-fs/Python/fsemu/constants.py \
	od-fs/Python/fsemu/emulatorplugins.py \
	od-fs/Python/fsemu/inputdevice.py \
	od-fs/Python/fsemu/inputdeviceservice.py \
	od-fs/Python/fsemu/inputport.py \
	od-fs/Python/fsemu/inputportmode.py \
	od-fs/Python/fsemu/inputportservice.py \
	od-fs/Python/fsemu/mameromsets.py \
	od-fs/Python/fsemu/mednafenfiles.py \
	od-fs/Python/fsemu/pause.py \
	od-fs/Python/fsemu/shaders/__init__.py \
	od-fs/Python/fsemu/shaders/chain.py \
	od-fs/Python/fsemu/shaders/description.py \
	od-fs/Python/fsemu/shaders/glslp.py \
	od-fs/Python/fsemu/shaders/images.py \
	od-fs/Python/fsgameutil/__init__.py \
	od-fs/Python/fsgameutil/amigaicon.py \
	od-fs/Python/fsgameutil/lzx.py \
	od-fs/Python/fsgameutil/resources.py \
	od-fs/Python/fsgameutil/variant.py \
	od-fs/Python/fsgameutil/whdload.py \
	od-fs/Python/fsgameutil/whdloadsupport.py \
	od-fs/Python/fsgui/__init__.py \
	od-fs/Python/fsgui/_frame.py \
	od-fs/Python/fsgui/_stale.py \
	od-fs/Python/fsgui/_uitree.py \
	od-fs/Python/fsgui/borderlesswindow.py \
	od-fs/Python/fsgui/button.py \
	od-fs/Python/fsgui/checkbox.py \
	od-fs/Python/fsgui/choice.py \
	od-fs/Python/fsgui/container.py \
	od-fs/Python/fsgui/dataimage.py \
	od-fs/Python/fsgui/decorationwindow.py \
	od-fs/Python/fsgui/drawingcontext.py \
	od-fs/Python/fsgui/easing.py \
	od-fs/Python/fsgui/font.py \
	od-fs/Python/fsgui/fontmanager.py \
	od-fs/Python/fsgui/heading.py \
	od-fs/Python/fsgui/iconbutton.py \
	od-fs/Python/fsgui/image.py \
	od-fs/Python/fsgui/imagelabel.py \
	od-fs/Python/fsgui/internal/__init__.py \
	od-fs/Python/fsgui/internal/api.py \
	od-fs/Python/fsgui/internal/id.py \
	od-fs/Python/fsgui/internal/surface.py \
	od-fs/Python/fsgui/item.py \
	od-fs/Python/fsgui/keys.py \
	od-fs/Python/fsgui/label.py \
	od-fs/Python/fsgui/layout.py \
	od-fs/Python/fsgui/lineheightwidget.py \
	od-fs/Python/fsgui/listview.py \
	od-fs/Python/fsgui/menubutton.py \
	od-fs/Python/fsgui/menustrip.py \
	od-fs/Python/fsgui/parentstack.py \
	od-fs/Python/fsgui/path.py \
	od-fs/Python/fsgui/progressbar.py \
	od-fs/Python/fsgui/reactive.py \
	od-fs/Python/fsgui/resources.py \
	od-fs/Python/fsgui/scale.py \
	od-fs/Python/fsgui/scrollarea.py \
	od-fs/Python/fsgui/segmentedchoice.py \
	od-fs/Python/fsgui/signal.py \
	od-fs/Python/fsgui/slider.py \
	od-fs/Python/fsgui/spacer.py \
	od-fs/Python/fsgui/style.py \
	od-fs/Python/fsgui/surfacewindow.py \
	od-fs/Python/fsgui/test/__init__.py \
	od-fs/Python/fsgui/test/widgettestwindow.py \
	od-fs/Python/fsgui/textfield.py \
	od-fs/Python/fsgui/theme.py \
	od-fs/Python/fsgui/types.py \
	od-fs/Python/fsgui/widget.py \
	od-fs/Python/fsgui/widgetorlayout.py \
	od-fs/Python/fsgui/window.py \
	od-fs/Python/fsgui/windowmanager.py \
	od-fs/Python/fsgui/windowtitlebar.py \
	od-fs/Python/fsuae/__init__.py \
	od-fs/Python/fsuae/aboutwindow.py \
	od-fs/Python/fsuae/actions.py \
	od-fs/Python/fsuae/adfviewer/__init__.py \
	od-fs/Python/fsuae/adfviewer/adfviewerwindow.py \
	od-fs/Python/fsuae/adfviewer/blockmap.py \
	od-fs/Python/fsuae/adfviewer/bootblock.py \
	od-fs/Python/fsuae/adfviewer/disk.py \
	od-fs/Python/fsuae/adfviewer/filelist.py \
	od-fs/Python/fsuae/adfviewer/filesystem.py \
	od-fs/Python/fsuae/adfviewer/hexview.py \
	od-fs/Python/fsuae/adfviewer/problemlist.py \
	od-fs/Python/fsuae/adfviewer/scrolling.py \
	od-fs/Python/fsuae/alertservice.py \
	od-fs/Python/fsuae/amigacontext.py \
	od-fs/Python/fsuae/api/__init__.py \
	od-fs/Python/fsuae/api/emulation/__init__.py \
	od-fs/Python/fsuae/api/emulation/v1.py \
	od-fs/Python/fsuae/api/picture/__init__.py \
	od-fs/Python/fsuae/api/picture/v1.py \
	od-fs/Python/fsuae/api/plugin/__init__.py \
	od-fs/Python/fsuae/api/plugin/_discovery.py \
	od-fs/Python/fsuae/api/plugin/_host.py \
	od-fs/Python/fsuae/api/plugin/_loading.py \
	od-fs/Python/fsuae/api/plugin/_uihost.py \
	od-fs/Python/fsuae/api/plugin/_uiparts.py \
	od-fs/Python/fsuae/api/session/__init__.py \
	od-fs/Python/fsuae/api/session/v1.py \
	od-fs/Python/fsuae/api/window/__init__.py \
	od-fs/Python/fsuae/api/window/v1.py \
	od-fs/Python/fsuae/backgroundcontrollers.py \
	od-fs/Python/fsuae/capsimgwarning.py \
	od-fs/Python/fsuae/checkpoints.py \
	od-fs/Python/fsuae/cleanpath.py \
	od-fs/Python/fsuae/clock/__init__.py \
	od-fs/Python/fsuae/clock/clockwindow.py \
	od-fs/Python/fsuae/clock/face.py \
	od-fs/Python/fsuae/clock/model.py \
	od-fs/Python/fsuae/clock/setalarmwindow.py \
	od-fs/Python/fsuae/config/__init__.py \
	od-fs/Python/fsuae/configbottombar.py \
	od-fs/Python/fsuae/configrows.py \
	od-fs/Python/fsuae/configsidebar.py \
	od-fs/Python/fsuae/configwindow.py \
	od-fs/Python/fsuae/crashes.py \
	od-fs/Python/fsuae/crashreporter.py \
	od-fs/Python/fsuae/crashreportsettings.py \
	od-fs/Python/fsuae/crashupload.py \
	od-fs/Python/fsuae/crashwindow.py \
	od-fs/Python/fsuae/emulatorwindow.py \
	od-fs/Python/fsuae/envelopes.py \
	od-fs/Python/fsuae/filemanager.py \
	od-fs/Python/fsuae/files.py \
	od-fs/Python/fsuae/fsuaemainwindow.py \
	od-fs/Python/fsuae/gui/alertcards.py \
	od-fs/Python/fsuae/gui/alertoverlay.py \
	od-fs/Python/fsuae/gui/alertspanel.py \
	od-fs/Python/fsuae/gui/alertswindow.py \
	od-fs/Python/fsuae/gui/brandedstyle.py \
	od-fs/Python/fsuae/gui/description.py \
	od-fs/Python/fsuae/gui/errorrequester.py \
	od-fs/Python/fsuae/gui/fullkeyboardnotification.py \
	od-fs/Python/fsuae/gui/groupheading.py \
	od-fs/Python/fsuae/gui/hintpill.py \
	od-fs/Python/fsuae/gui/inputgrabnotification.py \
	od-fs/Python/fsuae/gui/insessionalert.py \
	od-fs/Python/fsuae/gui/notificationservice.py \
	od-fs/Python/fsuae/gui/notificationtype.py \
	od-fs/Python/fsuae/gui/picturenotification.py \
	od-fs/Python/fsuae/gui/settingsbox.py \
	od-fs/Python/fsuae/gui/slider.py \
	od-fs/Python/fsuae/gui/switches.py \
	od-fs/Python/fsuae/gui/tail.py \
	od-fs/Python/fsuae/gui/theme.py \
	od-fs/Python/fsuae/gui/themecards.py \
	od-fs/Python/fsuae/gui/workspacetitlebar.py \
	od-fs/Python/fsuae/gui/workspacewindow.py \
	od-fs/Python/fsuae/hardware.py \
	od-fs/Python/fsuae/https.py \
	od-fs/Python/fsuae/init.py \
	od-fs/Python/fsuae/input/__init__.py \
	od-fs/Python/fsuae/input/autodevices.py \
	od-fs/Python/fsuae/input/devicerobotservice.py \
	od-fs/Python/fsuae/input/inputdevicewindow.py \
	od-fs/Python/fsuae/installedplugins.py \
	od-fs/Python/fsuae/launches.py \
	od-fs/Python/fsuae/machinebar.py \
	od-fs/Python/fsuae/messages.py \
	od-fs/Python/fsuae/misc/__init__.py \
	od-fs/Python/fsuae/monitorknobs.py \
	od-fs/Python/fsuae/mt32warning.py \
	od-fs/Python/fsuae/multiview/__init__.py \
	od-fs/Python/fsuae/multiview/cycler.py \
	od-fs/Python/fsuae/multiview/glowicons.py \
	od-fs/Python/fsuae/multiview/icon.py \
	od-fs/Python/fsuae/multiview/iconmodel.py \
	od-fs/Python/fsuae/multiview/iconview.py \
	od-fs/Python/fsuae/multiview/iff.py \
	od-fs/Python/fsuae/multiview/ilbm.py \
	od-fs/Python/fsuae/multiview/multiviewwindow.py \
	od-fs/Python/fsuae/multiview/newicons.py \
	od-fs/Python/fsuae/multiview/pixels.py \
	od-fs/Python/fsuae/multiview/planar.py \
	od-fs/Python/fsuae/multiview/pngicon.py \
	od-fs/Python/fsuae/openconfigurations.py \
	od-fs/Python/fsuae/pathsini.py \
	od-fs/Python/fsuae/performanceoverlay.py \
	od-fs/Python/fsuae/playable.py \
	od-fs/Python/fsuae/portdevices.py \
	od-fs/Python/fsuae/roms/__init__.py \
	od-fs/Python/fsuae/roms/mt32roms.py \
	od-fs/Python/fsuae/roms/rom.py \
	od-fs/Python/fsuae/roms/romfolders.py \
	od-fs/Python/fsuae/roms/romfile.py \
	od-fs/Python/fsuae/roms/romimport.py \
	od-fs/Python/fsuae/roms/rommanagerwindow.py \
	od-fs/Python/fsuae/roms/romscanner.py \
	od-fs/Python/fsuae/roms/romservice.py \
	od-fs/Python/fsuae/rosettawarning.py \
	od-fs/Python/fsuae/rp9/__init__.py \
	od-fs/Python/fsuae/rp9/configuration.py \
	od-fs/Python/fsuae/rp9/media.py \
	od-fs/Python/fsuae/rp9/opening.py \
	od-fs/Python/fsuae/rp9/package.py \
	od-fs/Python/fsuae/rp9/paths.py \
	od-fs/Python/fsuae/rp9/saves.py \
	od-fs/Python/fsuae/rundirectory.py \
	od-fs/Python/fsuae/screenshots.py \
	od-fs/Python/fsuae/servicecontainer.py \
	od-fs/Python/fsuae/services/__init__.py \
	od-fs/Python/fsuae/services/amigaforeverservice.py \
	od-fs/Python/fsuae/services/pathservice.py \
	od-fs/Python/fsuae/services/reportservice.py \
	od-fs/Python/fsuae/services/settingsservice.py \
	od-fs/Python/fsuae/services/windowsservice.py \
	od-fs/Python/fsuae/settingswindow.py \
	od-fs/Python/fsuae/shader.py \
	od-fs/Python/fsuae/startconfig.py \
	od-fs/Python/fsuae/startfolders.py \
	od-fs/Python/fsuae/summarypage.py \
	od-fs/Python/fsuae/svgicon.py \
	od-fs/Python/fsuae/testoptions.py \
	od-fs/Python/fsuae/uaeconfigservice.py \
	od-fs/Python/fsuae/unplayable.py \
	od-fs/Python/fsuae/whdload/__init__.py \
	od-fs/Python/fsuae/whdload/amigaicon.py \
	od-fs/Python/fsuae/whdload/downloads.py \
	od-fs/Python/fsuae/whdload/runpreparation.py \
	od-fs/Python/fsuae/windowdecorations.py \
	od-fs/Python/fsuae/windowsize.py \
	od-fs/Python/fsuae/workspace/__init__.py \
	od-fs/Python/fsuae/workspace/backdropicon.py \
	od-fs/Python/fsuae/workspace/drawerwindow.py \
	od-fs/Python/fsuae/workspace/folders.py \
	od-fs/Python/fsuae/workspace/icon.py \
	od-fs/Python/fsuae/workspace/items.py \
	od-fs/Python/fsuae/workspace/menus.py \
	od-fs/Python/lhafile/__init__.py \
	od-fs/Python/lhafile/lhafile.py \
	od-fs/Python/sdl3/SDL.py \
	od-fs/Python/sdl3/SDL_assert.py \
	od-fs/Python/sdl3/SDL_asyncio.py \
	od-fs/Python/sdl3/SDL_atomic.py \
	od-fs/Python/sdl3/SDL_audio.py \
	od-fs/Python/sdl3/SDL_bits.py \
	od-fs/Python/sdl3/SDL_blendmode.py \
	od-fs/Python/sdl3/SDL_camera.py \
	od-fs/Python/sdl3/SDL_clipboard.py \
	od-fs/Python/sdl3/SDL_cpuinfo.py \
	od-fs/Python/sdl3/SDL_dialog.py \
	od-fs/Python/sdl3/SDL_endian.py \
	od-fs/Python/sdl3/SDL_error.py \
	od-fs/Python/sdl3/SDL_events.py \
	od-fs/Python/sdl3/SDL_filesystem.py \
	od-fs/Python/sdl3/SDL_gamepad.py \
	od-fs/Python/sdl3/SDL_gpu.py \
	od-fs/Python/sdl3/SDL_guid.py \
	od-fs/Python/sdl3/SDL_haptic.py \
	od-fs/Python/sdl3/SDL_hidapi.py \
	od-fs/Python/sdl3/SDL_hints.py \
	od-fs/Python/sdl3/SDL_image.py \
	od-fs/Python/sdl3/SDL_init.py \
	od-fs/Python/sdl3/SDL_iostream.py \
	od-fs/Python/sdl3/SDL_joystick.py \
	od-fs/Python/sdl3/SDL_keyboard.py \
	od-fs/Python/sdl3/SDL_keycode.py \
	od-fs/Python/sdl3/SDL_loadso.py \
	od-fs/Python/sdl3/SDL_locale.py \
	od-fs/Python/sdl3/SDL_log.py \
	od-fs/Python/sdl3/SDL_main.py \
	od-fs/Python/sdl3/SDL_main_impl.py \
	od-fs/Python/sdl3/SDL_messagebox.py \
	od-fs/Python/sdl3/SDL_metal.py \
	od-fs/Python/sdl3/SDL_misc.py \
	od-fs/Python/sdl3/SDL_mixer.py \
	od-fs/Python/sdl3/SDL_mouse.py \
	od-fs/Python/sdl3/SDL_mutex.py \
	od-fs/Python/sdl3/SDL_net.py \
	od-fs/Python/sdl3/SDL_pen.py \
	od-fs/Python/sdl3/SDL_pixels.py \
	od-fs/Python/sdl3/SDL_platform.py \
	od-fs/Python/sdl3/SDL_power.py \
	od-fs/Python/sdl3/SDL_process.py \
	od-fs/Python/sdl3/SDL_properties.py \
	od-fs/Python/sdl3/SDL_rect.py \
	od-fs/Python/sdl3/SDL_render.py \
	od-fs/Python/sdl3/SDL_rtf.py \
	od-fs/Python/sdl3/SDL_scancode.py \
	od-fs/Python/sdl3/SDL_sensor.py \
	od-fs/Python/sdl3/SDL_shadercross.py \
	od-fs/Python/sdl3/SDL_stdinc.py \
	od-fs/Python/sdl3/SDL_storage.py \
	od-fs/Python/sdl3/SDL_surface.py \
	od-fs/Python/sdl3/SDL_system.py \
	od-fs/Python/sdl3/SDL_textengine.py \
	od-fs/Python/sdl3/SDL_thread.py \
	od-fs/Python/sdl3/SDL_time.py \
	od-fs/Python/sdl3/SDL_timer.py \
	od-fs/Python/sdl3/SDL_touch.py \
	od-fs/Python/sdl3/SDL_tray.py \
	od-fs/Python/sdl3/SDL_ttf.py \
	od-fs/Python/sdl3/SDL_version.py \
	od-fs/Python/sdl3/SDL_video.py \
	od-fs/Python/sdl3/SDL_vulkan.py \
	od-fs/Python/sdl3/__doc__.py \
	od-fs/Python/sdl3/__init__.py \
	od-fs/Python/uae/__init__.py \
	od-fs/Python/uae/config/__init__.py \
	od-fs/Python/uae/config/basemodels.py \
	od-fs/Python/uae/config/configuration.py \
	od-fs/Python/uae/config/configurationview.py \
	od-fs/Python/uae/config/files.py \
	od-fs/Python/uae/config/liveoperations.py \
	od-fs/Python/uae/config/livestate.py \
	od-fs/Python/uae/config/mediamap.py \
	od-fs/Python/uae/config/pathoptions.py \
	od-fs/Python/uae/config/problems.py \
	od-fs/Python/uae/config/roms.py \
	od-fs/Python/uae/config/root.py \
	od-fs/Python/uae/config/session.py \
	od-fs/Python/uae/config/settings.py \
	od-fs/Python/uae/config/variants.py \
	od-fs/Python/uae/config/volumes.py \
	od-fs/Python/uae/configkey.py \
	od-fs/Python/uae/configurations/a1000.py \
	od-fs/Python/uae/configurations/a1200.py \
	od-fs/Python/uae/configurations/a3000.py \
	od-fs/Python/uae/configurations/a4000.py \
	od-fs/Python/uae/configurations/a4000t.py \
	od-fs/Python/uae/configurations/a500.py \
	od-fs/Python/uae/configurations/a500p.py \
	od-fs/Python/uae/configurations/a600.py \
	od-fs/Python/uae/configurations/cd32.py \
	od-fs/Python/uae/configurations/cdtv.py \
	od-fs/Python/uae/configurations/default.py \
	od-fs/Python/uae/inputevent.py \
	od-fs/Python/uae/options/__init__.py \
	od-fs/Python/uae/options/blacklisted.py \
	od-fs/Python/uae/options/known.py \
	od-fs/Python/uae/options/ordered.py \
	od-fs/Python/uae/xconfig.py

# --------------------------------------------------------------------------------------------------

# The directories in od-fs/Resources that FS-UAE uses at run time, the same as in the dists
# (RESOURCE_DIRS in od-fs/build/dist/check.py, checked by od-fs/tests/build/test_install.py).
# install-data-local installs them in <datadir>/<share dir name>/resources, where an installed
# FS-UAE (the system install layout, without --enable-dist-layout) looks for them
# (od-fs/fs/uae/path.cpp). The fonts and images are listed file by file below, the others
# (and the font families in a directory of their own, with their licences) as directories.
FSUAE_RESOURCE_DIRS = Fonts Icons Images WHDLoad UAE src/svg svg-custom

EXTRA_DIST += \
	od-fs/Resources/Fonts/Inter \
	od-fs/Resources/Fonts/JetBrainsMono \
	od-fs/Resources/Fonts/Orbitron \
	od-fs/Resources/Icons \
	od-fs/Resources/Images/Alerts \
	od-fs/Resources/Images/Config \
	od-fs/Resources/Images/Dock \
	od-fs/Resources/Images/ROMs \
	od-fs/Resources/Images/Summary \
	od-fs/Resources/Images/Workspace \
	od-fs/Resources/UAE \
	od-fs/Resources/WHDLoad \
	od-fs/Resources/src/svg \
	od-fs/Resources/svg-custom

EXTRA_DIST += \
	od-fs/Resources/Fonts/other/AdwaitaSans-Regular.ttf \
	od-fs/Resources/Fonts/other/SairaCondensed-Bold.ttf \
	od-fs/Resources/Fonts/other/SairaCondensed-Medium.ttf \
	od-fs/Resources/Fonts/other/SairaCondensed-Regular.ttf \
	od-fs/Resources/Fonts/other/SairaCondensed-SemiBold.ttf \
	od-fs/Resources/Images/Widgets/button_disabled.9p.png \
	od-fs/Resources/Images/Widgets/check.svg \
	od-fs/Resources/Images/Widgets/button-pressed.9p.png \
	od-fs/Resources/Images/Widgets/button.9p.png \
	od-fs/Resources/Images/Widgets/choice-arrow-disabled.png \
	od-fs/Resources/Images/Widgets/choice-arrow.png \
	od-fs/Resources/Images/Widgets/eject.svg \
	od-fs/Resources/Images/Widgets/inspect.svg \
	od-fs/Resources/Images/Widgets/reset.svg \
	od-fs/Resources/Images/Window/close.png \
	od-fs/Resources/Images/Window/maximize.png \
	od-fs/Resources/Images/Window/menu.png \
	od-fs/Resources/Images/Window/minimize.png \
	od-fs/Resources/Images/Window/titlebar-close.svg \
	od-fs/Resources/Images/Window/titlebar-maximize.svg \
	od-fs/Resources/Images/Window/titlebar-minimize.svg

# --------------------------------------------------------------------------------------------------

#EXTRA_DIST += \
#	debian/changelog \
#	debian/compat \
#	debian/control \
#	debian/copyright \
#	debian/rules \
#	debian/source \
#	debian/source/format

# --------------------------------------------------------------------------------------------------

install-data-local:
#	mkdir -p $(DESTDIR)$(datadir)/applications

	mkdir -p $(DESTDIR)$(datadir)/@SHARE_DIR_NAME@

	mkdir -p $(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/python
	cp -r $(srcdir)/od-fs/Python/* $(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/python
#	Not a development build's third-party packages (od-fs/Makefile): an installed FS-UAE uses the
#	system's.
	rm -rf $(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/python/Packages
#	The copies get the modes of the source files, which are read-only in a read-only source
#	directory (as in make distcheck); give them the usual modes for installed data (as with
#	$(INSTALL_DATA)), so that compileall can write __pycache__ and uninstall can remove them.
	chmod -R u=rwX,go=rX $(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/python
#	python3 -m compileall $(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/python
	$(PYTHON) -m compileall $(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/python
#	FIXME: compileall

	for dir in $(FSUAE_RESOURCE_DIRS); do \
	  $(MKDIR_P) "$(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/resources/$$dir" && \
	  cp -R "$(srcdir)/od-fs/Resources/$$dir/." \
	    "$(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/resources/$$dir" || exit 1; \
	done
	chmod -R u=rwX,go=rX $(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/resources

# Removes what install-data-local installed. The default share directory (share/fs-uae) is also
# where FS-UAE 3 is installed, so other files there are left alone.
uninstall-local:
	rm -rf "$(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/python"
	for dir in $(FSUAE_RESOURCE_DIRS); do \
	  rm -rf "$(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/resources/$$dir" || exit 1; \
	done
	rmdir "$(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/resources/src" \
	  "$(DESTDIR)$(datadir)/@SHARE_DIR_NAME@/resources" \
	  "$(DESTDIR)$(datadir)/@SHARE_DIR_NAME@" 2>/dev/null || :

# --------------------------------------------------------------------------------------------------

.PHONY: fsemu-data
