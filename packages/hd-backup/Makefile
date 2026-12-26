# Builds the package hd-backup, the backup tools: hd-backup for filesets on hard drives and tape,
# hd-backup-prep, hd-backup-load and hd-backup-unload for its hard drives, and hd-backup-vm, hd-backup-vms and hd-restore-vm for virtual machines on ZFS volumes. The
# package is for amd64, as it holds blockwrite, compiled from blockwrite.c.
#
#   make deb    build build/hd-backup_$(DEB_VERSION)_amd64.deb, with the
#               version from version.json. It installs:
#                 /usr/bin/hd-backup          backs up filesets to hard
#                                             drives and tape
#                 /usr/bin/blockwrite         writes the tape stream of
#                                             hd-backup in blocks of 4 MiB
#                 /usr/sbin/hd-backup-prep    turns a drive into an
#                                             encrypted ZFS pool for
#                                             hd-backup
#                 /usr/sbin/hd-backup-load    imports, unlocks and mounts
#                                             such a drive
#                 /usr/sbin/hd-backup-unload  exports it, so it can be
#                                             disconnected
#                 /usr/sbin/hd-backup-vm      backs up a VM
#                 /usr/sbin/hd-backup-vms     backs up the VMs in the key
#                                             hd-backup of
#                                             /etc/hyprdebian/config.json
#                 /usr/sbin/hd-restore-vm     restores a VM
#                 /usr/lib/hd-backup/hd_backup_size.py
#                                             lib/hd_backup_size.py, how
#                                             hd-backup, hd-backup-prep
#                                             and hd-restore-vm show a
#                                             size
#                 /usr/lib/systemd/system/hd-backup-vms.service
#                                             runs hd-backup-vms as root
#                 /usr/lib/systemd/system/hd-backup-vms.timer
#                                             runs hd-backup-vms.service
#                                             every night at 3:30
#                 /usr/share/man/man1/*.1.gz and
#                 /usr/share/man/man8/*.8.gz  the man pages in man/
#               with the control file deb/control, whose Depends start with
#               those of blockwrite from dpkg-shlibdeps, and the maintainer
#               scripts deb/postinst, deb/prerm and deb/postrm. The
#               postinst stores an empty list of VMs in the key hd-backup of
#               /etc/hyprdebian/config.json when there is none; it does not
#               enable the timer. The prerm stops the timer on a removal;
#               the postrm masks it on a removal, and on a purge removes
#               the key. Raise the version in version.json for every
#               package that is handed out.
#   make deb-path
#               print the path of the package that make deb builds,
#               relative to this directory, for the Makefile in the root
#   make test   build blockwrite and run the unittest tests in tests/ on
#               this computer; the system commands of the VM tools are
#               replaced by fakes
#   make clean  remove build/
#
# blockwrite is compiled in a container of hd-build:trixie, the build image of trixie from
# buildenv/Dockerfile, which make builds first, as the user who runs make: the package goes to
# trixie and unstable, and a binary compiled on unstable can need a newer glibc than trixie has.
# make build/blockwrite IN_BUILD=1 compiles it without a container, as the container does, with
# gcc and dpkg-dev, which hd-build:trixie has.

BUILD := build
PYTHON := python3

DEB_NAME := hd-backup
DEB_VERSION := $(shell $(PYTHON) -c 'import json; v = json.load(open("version.json")); print("%d.%d" % (v["major"], v["minor"]))')
DEB := $(BUILD)/$(DEB_NAME)_$(DEB_VERSION)_amd64.deb
STAGE := $(BUILD)/deb
UNIT_DIR := /usr/lib/systemd/system
# hd-backup keeps a database per user, so every user can run it; the drive and VM tools are for
# root.
USER_COMMANDS := hd-backup
ADMIN_COMMANDS := hd-backup-prep hd-backup-load hd-backup-unload hd-backup-vm hd-backup-vms \
	hd-restore-vm
UNITS := hd-backup-vms.service hd-backup-vms.timer
# The code the commands share.
LIB_DIR := /usr/lib/$(DEB_NAME)
LIB := lib/hd_backup_size.py
BLOCKWRITE := $(BUILD)/blockwrite
# The Depends of blockwrite, from dpkg-shlibdeps in the container.
BLOCKWRITE_DEPENDS := $(BUILD)/blockwrite.depends
SUITE := trixie
# The maintainer scripts in deb/.
SCRIPTS := deb/postinst deb/prerm deb/postrm
# The man pages, named <page>.<section>.
# hd-backup-unload.8 includes hd-backup-load.8.
MANPAGES := man/hd-backup.1 man/blockwrite.1 man/hd-backup-prep.8 man/hd-backup-load.8 \
	man/hd-backup-unload.8 man/hd-backup-vm.8 man/hd-backup-vms.8 man/hd-restore-vm.8

.PHONY: deb deb-path test clean

deb: $(DEB)

deb-path:
	@echo $(DEB)

$(BUILD):
	mkdir -p $@

ifeq ($(IN_BUILD),)

include ../../buildenv/buildenv.mk

# The container has this directory at the same path, so blockwrite and its Depends in build/ are
# of the user who runs make.
$(BLOCKWRITE): blockwrite.c | $(BUILD)
	$(call build-image,$(SUITE))
	$(call in-build,$(SUITE), \
		--user $$(id -u):$$(id -g) \
		-v $(CURDIR):$(CURDIR) \
		-w $(CURDIR), \
		make $(BLOCKWRITE) IN_BUILD=1)

else

# Compiled with the hardening flags Debian packages use.
CC := gcc
CFLAGS := $(shell dpkg-buildflags --get CFLAGS) -Wall -Werror
CPPFLAGS := $(shell dpkg-buildflags --get CPPFLAGS) -D_GNU_SOURCE
LDFLAGS := $(shell dpkg-buildflags --get LDFLAGS)

# dpkg-shlibdeps finds the packages of the libraries blockwrite links to. It wants a
# debian/control to run in, and the binary in the root of a package, with a DEBIAN directory, in
# debian/<package>. blockwrite is moved to build/ last, so a build that fails leaves no blockwrite
# without its Depends behind.
SHLIBDEPS := $(BUILD)/shlibdeps

$(BLOCKWRITE): blockwrite.c | $(BUILD)
	rm -rf $(SHLIBDEPS)
	mkdir -p $(SHLIBDEPS)/debian/$(DEB_NAME)/DEBIAN
	$(CC) $(CPPFLAGS) $(CFLAGS) $(LDFLAGS) -o $(SHLIBDEPS)/debian/$(DEB_NAME)/blockwrite $<
	printf 'Source: $(DEB_NAME)\n\nPackage: $(DEB_NAME)\nArchitecture: any\n' \
		> $(SHLIBDEPS)/debian/control
	cd $(SHLIBDEPS) && dpkg-shlibdeps -O debian/$(DEB_NAME)/blockwrite > substvars
	sed -n 's/^shlibs:Depends=//p' $(SHLIBDEPS)/substvars > $(BLOCKWRITE_DEPENDS)
	mv $(SHLIBDEPS)/debian/$(DEB_NAME)/blockwrite $@

endif

# The package is built from a staged root in build/deb. dpkg-deb makes all
# files owned by root.
$(DEB): version.json $(USER_COMMANDS) $(BLOCKWRITE) $(ADMIN_COMMANDS) $(LIB) $(UNITS) deb/control $(SCRIPTS) $(MANPAGES) | $(BUILD)
	rm -rf $(STAGE)
	install -d $(STAGE)/DEBIAN $(STAGE)/usr/bin $(STAGE)/usr/sbin $(STAGE)$(LIB_DIR) $(STAGE)$(UNIT_DIR)
	install -m 0755 $(USER_COMMANDS) $(STAGE)/usr/bin/
	install -s -m 0755 $(BLOCKWRITE) $(STAGE)/usr/bin/
	install -m 0755 $(ADMIN_COMMANDS) $(STAGE)/usr/sbin/
	install -m 0644 $(LIB) $(STAGE)$(LIB_DIR)/
	install -m 0644 $(UNITS) $(STAGE)$(UNIT_DIR)/
	for page in $(MANPAGES); do \
		dir=$(STAGE)/usr/share/man/man$${page##*.}; \
		install -d $$dir; \
		gzip -9n < $$page > $$dir/$$(basename $$page).gz; \
		chmod 0644 $$dir/$$(basename $$page).gz; \
	done
	sed -e 's/@VERSION@/$(DEB_VERSION)/' \
		-e "s/@BLOCKWRITE_DEPENDS@/$$(cat $(BLOCKWRITE_DEPENDS))/" \
		-e "s/@INSTALLED_SIZE@/$$(du -sk --apparent-size --exclude=DEBIAN $(STAGE) | cut -f1)/" \
		deb/control > $(STAGE)/DEBIAN/control
	install -m 0755 $(SCRIPTS) $(STAGE)/DEBIAN/
	dpkg-deb --root-owner-group --build $(STAGE) $@

# The tests write no bytecode, so they leave nothing behind in tests/. They test the blockwrite
# that make deb installs.
test: $(BLOCKWRITE)
	BLOCKWRITE=$(BLOCKWRITE) PYTHONDONTWRITEBYTECODE=1 $(PYTHON) -m unittest discover -s tests -p 'test_*.py'

clean:
	rm -rf $(BUILD)
