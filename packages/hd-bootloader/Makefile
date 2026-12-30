# Builds the hyprdebian EFI bootloader, its packages hd-bootloader-gfx and
# hd-bootloader-txt, and a FAT32 disk image to boot it in QEMU.
#
#   make        build build/bootx64-<frontend>.efi for every frontend in
#               FRONTENDS, the core (bootloader.cpp, bytes.cpp and the inflate
#               of tinf, tinf/tinflate.c) linked with that frontend
#               (<frontend>.cpp), and build/assets.efi, the stub that
#               update-bootloader.py adds the assets to
#   make esp    run update-bootloader.py into build/esp/ with the defaults of
#               the package ESP_PACKAGE, deb/$(ESP_PACKAGE)/defaults.json:
#               EFI/BOOT/BOOTX64.EFI, the bootloader of its frontend;
#               EFI/BOOT/assets.efi, the stub with the config, the menu rows,
#               the DKMS MOK (/var/lib/dkms/mok.pub) when there is one and the
#               assets of that frontend added as sections; and the UKIs of the
#               4 most recent kernels in /boot with a ZFS module, keeping the
#               listings of their initrds in build/cache. make esp
#               ESP_PACKAGE=txt tries the text frontend.
#   make image  build build/esp.img (1GB FAT32) with build/esp/
#   make deb    build build/hd-bootloader-<package>_$(DEB_VERSION)_amd64.deb
#               for every package in PACKAGES, with the version from
#               version.json. Only one of them can be installed: each
#               provides, conflicts with and replaces hd-bootloader. Each
#               installs:
#                 /usr/lib/hd-bootloader/           bootx64-<frontend>.efi,
#                                                   assets.efi,
#                                                   update-bootloader.py,
#                                                   mkuki.py, the Python
#                                                   scripts of the frontend
#                                                   and update-esps, which
#                                                   runs the one below for
#                                                   every ESP, and
#                                                   update-initrds, which
#                                                   rebuilds an initrd older
#                                                   than the ZFS module of
#                                                   its kernel
#                 /usr/sbin/hd-bootloader-update    a link to
#                                                   update-bootloader.py
#                 /usr/share/hd-bootloader/defaults.json
#                                                   deb/<package>/defaults.json,
#                                                   the default settings
#                 /etc/kernel/postinst.d/zz-hd-bootloader
#                 /etc/kernel/postrm.d/zz-hd-bootloader
#                 /etc/initramfs/post-update.d/zz-hd-bootloader
#                                                   hooks from deb/etc that
#                                                   run update-esps when a
#                                                   kernel or initrd changes,
#                                                   conffiles
#                 /etc/apt/apt.conf.d/90hd-bootloader
#                                                   deb/etc/apt/apt.conf.d/
#                                                   90hd-bootloader, which
#                                                   runs update-initrds after
#                                                   every dpkg run of apt, a
#                                                   conffile
#                 /usr/share/doc/hd-bootloader-<package>/copyright
#                                                   deb/copyright, with the
#                                                   licence of tinf
#                 /usr/share/man/man7/hd-bootloader.7.gz
#                 /usr/share/man/man8/hd-bootloader-update.8.gz
#                 /usr/share/man/man8/update-initrds.8.gz
#                                                   the man pages in man/
#               with the control file deb/<package>/control, the postinst
#               deb/postinst, which stores the default settings in the key
#               hd-bootloader of /etc/hyprdebian/config.json with
#               hd-config-update, and the postrm deb/postrm, which removes
#               the listings of the initrds in /var/cache/hd-bootloader on
#               purge. It does not update the ESPs, but for a
#               switch of frontend, when it activates the trigger
#               update-initramfs, whose hook updates them. The gfx
#               package depends on hd-desktop for the theme of the system,
#               its backgrounds and its font; the txt package needs none of
#               them. Raise the
#               version in version.json for every package that is handed
#               out.
#   make deb-path
#               print the paths of the packages that make deb builds,
#               relative to this directory, for the Makefile in the root;
#               a package with REPOS_<package> as <repos>:<path>, as it only
#               goes to those repos, not to the repos of deploy.json
#   make test   compile tests/test_table.cpp and tests/test_inflate.cpp with
#               bytes.cpp, the reader of the tables and the compressed
#               entries of assets.efi, and tinf/tinflate.c into build/tests/,
#               with make test-binaries in a container of hd-build:trixie,
#               which it builds first, and run them on this computer:
#               test_table also on a table that tests/pack_table.py writes
#               with table.py, test_inflate on an image that
#               tests/pack_image.py writes with png2bin.py, as the graphical
#               frontend does; then the unittest tests in tests/test_*.py: of
#               update-bootloader.py the names of the UKIs, the check of the
#               keys of the ZFS modules, which needs openssl and modinfo, the
#               check of the initrds for the ZFS module and for pool keys, and
#               in tests/test_passes.py, with the fake ukify, sbsign, sbverify
#               and lsinitramfs of tests/fakes.py, which files a run builds,
#               signs and writes by the manifests of the ESPs, the listings of
#               the initrds it keeps, and that update-esps passes every ESP in
#               one call; in tests/test_mkuki.py the .uname of a UKI and the
#               extra profiles built once, with the ukify of this computer; in
#               tests/test_graphical.py the images of the graphical frontend
#               and its fingerprint, with python3-pil; and in
#               tests/test_update_initrds.py which initrds update-initrds
#               rebuilds
#   make test-binaries
#               compile the tests without running them, without a
#               container; make test runs it in the container
#   make clean  remove build/
#
# make all compiles in one container of hd-build:trixie, the build image of trixie from
# buildenv/Dockerfile, which it builds first, as the user who runs make, so that the bootloader of
# a package that goes to trixie and unstable is built with the tools of trixie. make all
# IN_BUILD=1 compiles without a container, as the container does, with clang, lld and gnu-efi,
# which hd-build:trixie has.

BUILD := build
PYTHON := python3
# A frontend shows the menu; see bootloader.hpp. Each has a <frontend>.cpp
# here, a <frontend>.py that builds its assets, which with its helpers is in
# SCRIPTS_<frontend>, and a package in PACKAGES, whose FRONTEND_<package> it
# is, with deb/<package>/ holding its control file and default settings.
FRONTENDS := graphical text
PACKAGES := gfx txt
FRONTEND_gfx := graphical
FRONTEND_txt := text
# The repos of a package that does not go to every repo of deploy.json: the gfx
# package depends on hd-desktop, which only unstable has.
REPOS_gfx := unstable
TARGETS := $(FRONTENDS:%=$(BUILD)/bootx64-%.efi)
ASSETS_STUB := $(BUILD)/assets.efi
ESP := $(BUILD)/esp
# The package whose frontend make esp writes to build/esp/, with its defaults.
ESP_PACKAGE := gfx
ESP_FRONTEND := $(FRONTEND_$(ESP_PACKAGE))
ESP_CONFIG := deb/$(ESP_PACKAGE)/defaults.json
# A stamp per package, so that make esp runs again when ESP_PACKAGE changes.
ESP_STAMP := $(BUILD)/esp-$(ESP_PACKAGE).stamp
IMAGE := $(BUILD)/esp.img
# Each UKI holds a whole initrd, which can be over 100MB.
IMAGE_SIZE := 1G

# The Python scripts of every package, and those of each frontend.
CORE_SCRIPTS := update-bootloader.py mkuki.py table.py
SCRIPTS_graphical := graphical.py text2png.py png2bin.py menubox.py
SCRIPTS_text := text.py
SCRIPTS := $(CORE_SCRIPTS) $(foreach frontend,$(FRONTENDS),$(SCRIPTS_$(frontend)))
# The configuration with the theme of the system, the key hd-theme, which the
# graphical frontend takes its look from, with the backgrounds of hd-desktop.
THEME_CONFIG := /etc/hyprdebian/config.json
# What update-bootloader.py reads for a frontend, besides its config.
ESP_INPUTS_graphical := $(wildcard $(THEME_CONFIG))
ESP_INPUTS_text :=

# What update-bootloader.py reads.
ESP_SOURCES := $(SCRIPTS) $(ESP_CONFIG) $(ESP_INPUTS_$(ESP_FRONTEND)) \
	$(wildcard /boot/vmlinuz-* /boot/initrd.img-* /var/lib/dkms/mok.pub)

DEB_NAME := hd-bootloader
DEB_VERSION := $(shell $(PYTHON) -c 'import json; v = json.load(open("version.json")); print("%d.%d" % (v["major"], v["minor"]))')
DEBS := $(PACKAGES:%=$(BUILD)/$(DEB_NAME)-%_$(DEB_VERSION)_amd64.deb)
DEB_LIB := /usr/lib/$(DEB_NAME)
DEB_SHARE := /usr/share/$(DEB_NAME)
# The kernel and initramfs hooks, below deb/ at the path they are installed to.
DEB_HOOKS := /etc/kernel/postinst.d/zz-hd-bootloader \
	/etc/kernel/postrm.d/zz-hd-bootloader \
	/etc/initramfs/post-update.d/zz-hd-bootloader
# The apt hook, below deb/ at the path it is installed to.
DEB_APT_CONF := /etc/apt/apt.conf.d/90hd-bootloader
# The man pages, named <page>.<section>.
MANPAGES := man/hd-bootloader.7 man/hd-bootloader-update.8 man/update-initrds.8

MKFS_FAT := /usr/sbin/mkfs.fat
# The sources of the bootloaders and the stub, which make all compiles. tinf/ holds tinflate.c
# and tinf.h of tinf 1.2.1 by Joergen Ibsen (https://github.com/jibsen/tinf), unchanged, with
# its licence; freestanding/ the headers of the C library that it includes.
TINF_SOURCES := tinf/tinflate.c tinf/tinf.h freestanding/assert.h
SOURCES := bootloader.cpp bootloader.hpp bytes.cpp bytes.hpp assets.cpp $(FRONTENDS:%=%.cpp) $(TINF_SOURCES)
SUITE := trixie

# The tests: each tests/test_<name>.cpp is a binary of its own for this computer, linked with
# TEST_SOURCES, the sources they test, and tinflate.c, which use nothing of UEFI. They use only
# the C library, so they run with the libc6 of trixie or later.
TESTS := $(wildcard tests/test_*.cpp)
TEST_SOURCES := bytes.cpp
TEST_TINFLATE := $(BUILD)/tests/tinflate.o
TEST_BINARIES := $(TESTS:tests/%.cpp=$(BUILD)/tests/%)
TEST_CXXFLAGS := -std=c++23 -O2 -g -Wall -Wextra -I.
TEST_CFLAGS := -std=c11 -O2 -g -Wall -Wextra
# The table that tests/pack_table.py writes with table.py, which test_table checks, and the
# image that tests/pack_image.py writes with png2bin.py, which test_inflate checks.
TEST_TABLE := $(BUILD)/tests/table.bin
TEST_IMAGE := $(BUILD)/tests/image.bin

.PHONY: all esp image deb deb-path test test-binaries clean

all: $(TARGETS) $(ASSETS_STUB)

$(BUILD) $(BUILD)/tests:
	mkdir -p $@

$(TEST_TINFLATE): tinf/tinflate.c tinf/tinf.h | $(BUILD)/tests
	gcc $(TEST_CFLAGS) -c -o $@ $<

$(BUILD)/tests/%: tests/%.cpp $(TEST_SOURCES) $(TEST_TINFLATE) bytes.hpp tinf/tinf.h | $(BUILD)/tests
	g++ $(TEST_CXXFLAGS) -o $@ $< $(TEST_SOURCES) $(TEST_TINFLATE)

test-binaries: $(TEST_BINARIES)

ifeq ($(IN_BUILD),)

include ../../buildenv/buildenv.mk

# The container has this directory at the same path, so the bootloaders and the stub in build/
# are of the user who runs make.
$(TARGETS) $(ASSETS_STUB) &: $(SOURCES) | $(BUILD)
	$(call build-image,$(SUITE))
	$(call in-build,$(SUITE), \
		--user $$(id -u):$$(id -g) \
		-v $(CURDIR):$(CURDIR) \
		-w $(CURDIR), \
		make -j$$(nproc) all IN_BUILD=1)

# Like the bootloaders, the test binaries are compiled in the container, for this computer.
test: | $(BUILD)/tests
	$(call build-image,$(SUITE))
	$(call in-build,$(SUITE), \
		--user $$(id -u):$$(id -g) \
		-v $(CURDIR):$(CURDIR) \
		-w $(CURDIR), \
		make -j$$(nproc) test-binaries IN_BUILD=1)
	$(PYTHON) tests/pack_table.py $(TEST_TABLE)
	$(PYTHON) tests/pack_image.py $(TEST_IMAGE)
	$(BUILD)/tests/test_table $(TEST_TABLE)
	$(BUILD)/tests/test_inflate $(TEST_IMAGE)
	$(PYTHON) -m unittest discover -s tests -p 'test_*.py'

else

CXX := clang++
CC := clang
LD := lld-link
GNU_EFI_INC := /usr/include/efi

# UEFI binaries are PE32+ images with the Microsoft x64 calling convention,
# so compile for the Windows target and link with lld-link. The UEFI types
# come from the headers of the Debian package gnu-efi; nothing of gnu-efi is
# linked in. There is no C or C++ runtime; the only other headers used are
# the <stdint.h> and <stddef.h> that come with clang.
#
# The efibind.h of gnu-efi 3.0 (trixie) only leaves the int types to
# <stdint.h> when __STDC_VERSION__ is C99 or later. C++ does not define it, so
# efibind.h defines them again, int8_t as char, which clashes with the
# signed char of <stdint.h>. Defining it as C17 skips those typedefs and
# changes nothing else; gnu-efi 4.0 does not need it, but takes it as well.
CXXFLAGS := \
	-D__STDC_VERSION__=201710L \
	--target=x86_64-unknown-windows \
	-std=c++23 \
	-ffreestanding \
	-fshort-wchar \
	-fno-exceptions \
	-fno-rtti \
	-fno-stack-protector \
	-fno-stack-check \
	-mno-stack-arg-probe \
	-mno-red-zone \
	-mgeneral-regs-only \
	-O2 \
	-Wall \
	-Wextra \
	-Wpedantic \
	-isystem $(GNU_EFI_INC) \
	-isystem $(GNU_EFI_INC)/x86_64

# tinflate.c is C, compiled for the same target with the same restrictions. freestanding/
# stands in for the headers of the C library it includes; clang has the others.
CFLAGS := \
	--target=x86_64-unknown-windows \
	-std=c11 \
	-ffreestanding \
	-fno-stack-protector \
	-fno-stack-check \
	-mno-stack-arg-probe \
	-mno-red-zone \
	-mgeneral-regs-only \
	-O2 \
	-Wall \
	-Wextra \
	-I freestanding

LDFLAGS := \
	-subsystem:efi_application \
	-entry:efi_main \
	-nodefaultlib

$(BUILD)/%.obj: %.cpp bootloader.hpp bytes.hpp tinf/tinf.h | $(BUILD)
	$(CXX) $(CXXFLAGS) -c $< -o $@

$(BUILD)/tinflate.obj: $(TINF_SOURCES) | $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/bootx64-%.efi: $(BUILD)/bootloader.obj $(BUILD)/bytes.obj $(BUILD)/tinflate.obj $(BUILD)/%.obj
	$(LD) $(LDFLAGS) -out:$@ $^

# Made by chained pattern rules, so make would delete them as intermediate
# files and rebuild them every time.
.SECONDARY: $(BUILD)/bootloader.obj $(BUILD)/bytes.obj $(BUILD)/tinflate.obj $(FRONTENDS:%=$(BUILD)/%.obj)

# ukify adds the sections to the headers of the stub, but lld-link leaves
# only room for the stub's own one in the headers it pads to the file
# alignment of 512 bytes. With a file alignment of 4096 there is room for
# dozens.
$(ASSETS_STUB): $(BUILD)/assets.obj
	$(LD) $(LDFLAGS) -filealign:4096 -out:$@ $^

endif

esp: $(ESP_STAMP)

# update-bootloader.py picks the bootx64-<frontend>.efi in build/.
$(ESP_STAMP): $(BUILD)/bootx64-$(ESP_FRONTEND).efi $(ASSETS_STUB) $(ESP_SOURCES) | $(BUILD)
	rm -f $(BUILD)/esp-*.stamp
	$(PYTHON) update-bootloader.py --esp $(ESP) --config $(ESP_CONFIG) \
		--bootloader-dir $(BUILD) --assets-stub $(ASSETS_STUB) --cache-dir $(BUILD)/cache
	touch $@

image: $(IMAGE)

$(IMAGE): $(ESP_STAMP)
	rm -f $@
	truncate -s $(IMAGE_SIZE) $@
	$(MKFS_FAT) -F 32 -n HYPRDEBIAN $@
	mcopy -s -m -i $@ $(ESP)/EFI ::/

deb: $(DEBS)

deb-path:
	@echo $(foreach package,$(PACKAGES),$(if $(REPOS_$(package)),$(REPOS_$(package)):)$(BUILD)/$(DEB_NAME)-$(package)_$(DEB_VERSION)_amd64.deb)

# Each package is built from a staged root in build/deb-<package>.
# update-bootloader.py finds its helpers, bootx64-<frontend>.efi and
# assets.efi next to itself, also through the link. dpkg-deb makes all files
# owned by root. The bootloader and the scripts of the frontend are
# prerequisites through secondary expansion, which expands $$* to the
# package.
.SECONDEXPANSION:
$(BUILD)/$(DEB_NAME)-%_$(DEB_VERSION)_amd64.deb: version.json \
		$(BUILD)/bootx64-$$(FRONTEND_$$*).efi $(ASSETS_STUB) $(CORE_SCRIPTS) \
		$$(SCRIPTS_$$(FRONTEND_$$*)) update-esps update-initrds deb/%/control deb/%/defaults.json \
		deb/postinst deb/postrm deb/copyright $(addprefix deb,$(DEB_HOOKS) $(DEB_APT_CONF)) $(MANPAGES) | $(BUILD)
	rm -rf $(BUILD)/deb-$*
	install -d $(BUILD)/deb-$*/DEBIAN $(BUILD)/deb-$*$(DEB_LIB) $(BUILD)/deb-$*/usr/sbin \
		$(BUILD)/deb-$*$(DEB_SHARE)
	install -m 0644 $(BUILD)/bootx64-$(FRONTEND_$*).efi $(ASSETS_STUB) $(BUILD)/deb-$*$(DEB_LIB)/
	install -m 0755 $(CORE_SCRIPTS) $(SCRIPTS_$(FRONTEND_$*)) update-esps update-initrds $(BUILD)/deb-$*$(DEB_LIB)/
	ln -s ../lib/$(DEB_NAME)/update-bootloader.py $(BUILD)/deb-$*/usr/sbin/hd-bootloader-update
	install -m 0644 deb/$*/defaults.json $(BUILD)/deb-$*$(DEB_SHARE)/defaults.json
	install -D -m 0644 deb/copyright $(BUILD)/deb-$*/usr/share/doc/$(DEB_NAME)-$*/copyright
	for hook in $(DEB_HOOKS); do install -D -m 0755 deb$$hook $(BUILD)/deb-$*$$hook; done
	install -D -m 0644 deb$(DEB_APT_CONF) $(BUILD)/deb-$*$(DEB_APT_CONF)
	printf '%s\n' $(DEB_HOOKS) $(DEB_APT_CONF) > $(BUILD)/deb-$*/DEBIAN/conffiles
	for page in $(MANPAGES); do \
		dir=$(BUILD)/deb-$*/usr/share/man/man$${page##*.}; \
		install -d $$dir; \
		gzip -9n < $$page > $$dir/$$(basename $$page).gz; \
		chmod 0644 $$dir/$$(basename $$page).gz; \
	done
	sed -e 's/@VERSION@/$(DEB_VERSION)/' \
		-e "s/@INSTALLED_SIZE@/$$(du -sk --apparent-size --exclude=DEBIAN $(BUILD)/deb-$* | cut -f1)/" \
		deb/$*/control > $(BUILD)/deb-$*/DEBIAN/control
	install -m 0755 deb/postinst deb/postrm $(BUILD)/deb-$*/DEBIAN/
	dpkg-deb --root-owner-group --build $(BUILD)/deb-$* $@

clean:
	rm -rf $(BUILD)
