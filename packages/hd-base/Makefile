# Builds the package hd-base, which depends on the packages that every
# hyprdebian system has, and holds the configuration database, the network
# configuration and the Secure Boot keys of every system.
#
#   make deb    build build/<suite>/hd-base_$(DEB_VERSION)_$(ARCH).deb for
#               each suite in SUITES, trixie and unstable, with the version
#               from ../../version.json, the version of HyprDebian. It is
#               compiled, so it is built for each suite, in the build image
#               of that suite, and for the architecture of this machine. It
#               installs:
#                 /etc/hyprdebian/version.json
#                                             ../../version.json, which the
#                                             banners show, a conffile
#                 /usr/bin/hd-up              upgrades the system after a
#                                             ZFS snapshot, by hand and
#                                             every week
#                 /usr/bin/hd-reboot-check    tells whether a reboot is
#                                             needed, and writes
#                                             /run/reboot-required
#                 /usr/bin/hd-reboot
#                 /usr/bin/hd-poweroff        reboot or power off, with
#                                             hd-shutdown of hd-desktop in
#                                             a Hyprland session,
#                                             otherwise with systemctl
#                 /usr/bin/hd-sync-skel       brings the files of /etc/skel
#                                             into the home directory
#                 /usr/bin/hd-config-update   adds a key to the
#                                             configuration or replaces its
#                                             value: of the system for root,
#                                             of the user for other users
#                 /usr/bin/hd-config-remove   removes keys from that
#                                             configuration
#                 /usr/bin/hd-mdview          renders a markdown file for
#                                             the terminal, compiled from
#                                             mdview/src/ with md4c by
#                                             build-programs.sh, in a
#                                             container of the build image
#                                             of the suite,
#                                             hd-build:<suite> of
#                                             buildenv/Dockerfile, which
#                                             make deb builds first, into
#                                             build/<suite>/programs; later
#                                             builds reuse it until a source
#                                             changes or make clean removes
#                                             it
#                 /usr/sbin/hd-issue          writes the login banner in
#                                             /etc/issue
#                 /usr/sbin/hd-link-repo      switches the HyprDebian
#                                             repository and suite of apt
#                 /usr/sbin/hd-network-render renders the files in
#                                             /etc/systemd/network
#                 /usr/sbin/hd-network-iface  adds, changes and removes
#                                             interfaces in the settings
#                 /usr/sbin/hd-network-bridge adds, changes and removes
#                                             bridges in the settings
#                 /usr/sbin/hd-network-domain sets, shows and clears the
#                                             estate domain in the settings
#                 /usr/sbin/hd-secboot        generates the Secure Boot keys,
#                                             writes them in the firmware and
#                                             turns Secure Boot on and off
#                 /usr/sbin/hd-firmware       finds and installs the
#                                             firmware packages that the
#                                             hardware needs
#                 /usr/sbin/hd-harden         hardens the SSH server, the
#                                             kernel, the home directories
#                                             and the firewall
#                 /usr/sbin/hd-zfs-passphrase changes the passphrase of an
#                                             encrypted ZFS pool
#                 /usr/sbin/hd-revocation-fetch
#                                             fetches the revocation lists
#                                             of the Estate CA, every 15
#                                             minutes in an estate
#                 /usr/sbin/hd-cert-renew     renews the certificates of
#                                             the Estate CA the system
#                                             holds, at two thirds of
#                                             their lifetime
#                 /usr/lib/hd-base/hd-rollback
#                                             rolls the root back to a
#                                             snapshot and writes the ESPs,
#                                             in the shell of the initrd
#                 /usr/lib/hd-base/hd-recovery-check
#                                             checks the recovery password
#                                             against its hash with
#                                             crypt(3) of libxcrypt, in the
#                                             initrd, compiled from
#                                             recovery-check/src/ with
#                                             hd-mdview
#                 /usr/lib/hd-base/hd-enrol-system
#                                             the system's half of an
#                                             enrolment, which hd-manager
#                                             enrol copies to the system
#                                             and runs there with sudo
#                 /usr/lib/hd-base/hd-estate-ssh
#                                             writes the ssh config of
#                                             the estate: the host
#                                             certificate of sshd, and
#                                             the client config and the
#                                             host CA of ssh
#                 /usr/lib/hd-base/hd-zfs-load-keys
#                                             loads the pool keys of the
#                                             data pools from
#                                             /etc/hyprdebian/hd-base/
#                                             pool-keys at boot, run by
#                                             hd-zfs-load-keys.service
#                 /usr/share/initramfs-tools/hooks/hd-base
#                                             initramfs/hd-base, which
#                                             puts it, and the hash of the
#                                             recovery password and
#                                             hd-recovery-check when there
#                                             is one, in every initrd
#                 /usr/share/initramfs-tools/scripts/init-top/hd-recovery
#                                             initramfs/hd-recovery, which
#                                             asks for the recovery
#                                             password before the shell of
#                                             the recovery rows
#                 /usr/share/initramfs-tools/conf-hooks.d/hd-base
#                                             initramfs/hd-base-umask,
#                                             which writes the initrds
#                                             with mode 0600
#                 /usr/share/hd-base/templates/*
#                                             the jinja2 templates in
#                                             templates/, rendered by
#                                             hd-link-repo, hd-harden,
#                                             hd-enrol-system and
#                                             hd-estate-ssh
#                 /usr/share/hd-network/templates/*
#                                             the jinja2 templates in
#                                             templates/hd-network/,
#                                             rendered by hd-network-render
#                 /usr/lib/hd-network/hd_network.py
#                                             lib/hd_network.py, the code
#                                             the hd-network commands share
#                 /usr/lib/python3/dist-packages/hyprdebian/*.py
#                                             lib/hyprdebian/, the Python
#                                             package hyprdebian that other
#                                             hd-* packages import: job.py,
#                                             the format of the jobs and
#                                             their signatures, work.py,
#                                             the work lock, issuance.py,
#                                             the format of the issuance
#                                             log of hd-ca and the check
#                                             of its chain,
#                                             ca_request.py, the format of
#                                             the manager requests to
#                                             hd-ca and their signatures,
#                                             session_request.py, the
#                                             format of the session
#                                             requests to hd-ca and the
#                                             check of their signatures,
#                                             estate.py, the anchors of
#                                             the estate, its lists and
#                                             the issuer, and sources.py,
#                                             the apt sources and the
#                                             suite of HyprDebian
#                 /etc/...                    the files in etc/, at the
#                                             same path, 0755 when they are
#                                             executable, 0440 for the
#                                             sudoers rules
#                                             and 0644 for the others,
#                                             conffiles: the files
#                                             new users get in /etc/skel,
#                                             the PATH of /etc/profile.d,
#                                             the apt preferences, the apt
#                                             config without translations
#                                             and without recommends,
#                                             the files dpkg leaves out,
#                                             the message after a login in
#                                             /etc/update-motd.d and the
#                                             kernel hook that writes
#                                             /run/reboot-required
#                 /usr/...                    the files in usr/, at the
#                                             same path: the Num Lock
#                                             drop-in of getty, the one
#                                             that writes the login
#                                             banner before each login
#                                             prompt, the timers
#                                             that scrub and trim the ZFS
#                                             pools and upgrade the
#                                             system, those that fetch
#                                             the revocation lists and
#                                             renew the certificates of
#                                             the Estate CA, the path unit
#                                             that runs hd-estate-ssh when
#                                             its anchors change, the unit
#                                             that loads the pool keys at
#                                             boot, the zram
#                                             swap, the sysctls for it,
#                                             the resolved config, and the
#                                             .link files that name network
#                                             interfaces by their path, and
#                                             the tmpfiles.d file that
#                                             makes the work lock and
#                                             /etc/hyprdebian/hd-base/
#                                             pool-keys
#                 /usr/share/man/man*/*.gz    the man pages in man/
#               with the control file deb/control, whose Depends are the
#               packages of the base system and the libraries of hd-mdview
#               and hd-recovery-check that dpkg-shlibdeps finds in the
#               container, the maintainer
#               scripts
#               deb/postinst, which masks the units HyprDebian does not use,
#               points /etc/resolv.conf at the name servers, empties
#               /etc/motd, diverts 10-uname and /etc/issue of base-files,
#               writes the login banner with hd-issue, generates the
#               Secure Boot keys in /etc/hyprdebian/secboot when they are not
#               there yet, makes the work lock, removes the files that dpkg leaves out from the
#               packages installed before it, takes the group write
#               permission off the conffiles on an upgrade from before 1.88 and
#               enables the timers, hd-estate-ssh.path and
#               hd-zfs-load-keys.service and runs hd-estate-ssh,
#               deb/prerm, which stops the timers and the path unit on a
#               removal, deb/postrm,
#               which undoes the diversions and masks them on a
#               removal and unmasks the units on a purge, and deb/triggers,
#               which has initramfs-tools rebuild the initramfs, so the .link
#               files name the interfaces from the start of the boot, and
#               has the trigger hd-base-initrds, with which the postinst
#               rebuilds the initrds of all kernels. Add a
#               package to deb/control, to the man page and to
#               docs/packages/hd-base.md when every system must have it.
#               Raise the version in ../../version.json for every change to a
#               package or the installer.
#   make deb-path
#               print the packages that make deb builds, as
#               <suite>:build/<suite>/<package>.deb, relative to this
#               directory, for the Makefile in the root, which puts each
#               only in the repository of its suite
#   make test   compile the programs of each suite into build/<suite>/programs
#               as make deb does, then run the unittest tests in tests/, which
#               need Python, ssh-keygen and openssl; those of hd-recovery, the
#               check of the recovery password in the initrd, also need
#               busybox and are skipped without it, and run with the
#               hd-recovery-check of unstable; those of
#               hd-revocation-fetch, hd-cert-renew and hd-enrol-system run the
#               issuer of ../hd-ca/lib on a free port of localhost, those of
#               hd-enrol-system and hd-estate-ssh on a fake root; then run
#               tests/test_recovery_check.py in a container of hd-build:trixie
#               and of hd-build:unstable, each with the hd-recovery-check of
#               its own suite, which the tests skip when HD_RECOVERY_CHECK does
#               not name it; then compile each tests/test_*.cpp with
#               TEST_SOURCES into build/tests/, with make test-binaries in a
#               container of hd-build:unstable, which it builds first, and
#               run them on this computer, which needs libmd4c0 and the
#               libstdc++ of unstable; the C++ tests render the fixtures in
#               tests/mdview/
#   make test-binaries
#               compile the C++ tests without running them, without a
#               container; make test runs it in the container
#   make clean  remove build/

BUILD := build
PYTHON := python3

DEB_NAME := hd-base
# The version of HyprDebian, in the root of the repository, is the version of hd-base.
VERSION_FILE := ../../version.json
DEB_VERSION := $(shell $(PYTHON) -c 'import json; v = json.load(open("$(VERSION_FILE)")); print("%d.%d" % (v["major"], v["minor"]))')
# hd-mdview is compiled, so the package is for the architecture of this machine, on which the
# container runs, and for each suite, in the build image of that suite, as the binary needs the
# libraries of the release it is compiled on.
ARCH := $(shell dpkg --print-architecture)
SUITES := trixie unstable
DEBS := $(foreach suite,$(SUITES),$(BUILD)/$(suite)/$(DEB_NAME)_$(DEB_VERSION)_$(ARCH).deb)
# The staged root of the package of a suite, next to it, in the recipe of the package.
STAGE = $(@D)/deb
# hd-mdview and hd-recovery-check, compiled by build-programs.sh into build/<suite>/programs, with
# the file depends, their Depends from dpkg-shlibdeps.
PROGRAMS := $(foreach suite,$(SUITES),$(BUILD)/$(suite)/programs)
PROGRAM_SOURCES := build-programs.sh $(wildcard mdview/src/*.cpp) $(wildcard mdview/src/*.hpp) \
	$(wildcard recovery-check/src/*.cpp)
# The files of the system, by their path below etc/ and usr/.
ETC := $(shell find etc -type f)
USR := $(shell find usr -type f)
# sudo only reads the files in /etc/sudoers.d with this mode.
SUDOERS := etc/sudoers.d/hd-base
# The commands, installed in /usr/bin.
COMMANDS := hd-up hd-reboot-check hd-reboot hd-poweroff hd-sync-skel hd-config-update hd-config-remove
# The compiled commands, installed in /usr/bin from build/<suite>/programs.
BINARIES := hd-mdview
# The commands for root, installed in /usr/sbin.
SBIN_COMMANDS := hd-issue hd-link-repo hd-network-render \
	hd-network-iface hd-network-bridge hd-network-domain hd-secboot hd-firmware hd-harden \
	hd-zfs-passphrase hd-revocation-fetch hd-cert-renew
# The command of the initrd, the checker of the recovery password in the initrd, the script of enrolment, the writer of the ssh config of the estate, the loader of the pool keys, the initramfs-tools hook that puts it there, the script of init-top
# that checks the recovery password, and the conf-hook that sets the umask of the initrds.
LIB_DIR := /usr/lib/$(DEB_NAME)
INITRAMFS_HOOK_DIR := /usr/share/initramfs-tools/hooks
INITRAMFS_SCRIPT_DIR := /usr/share/initramfs-tools/scripts/init-top
INITRAMFS_CONF_DIR := /usr/share/initramfs-tools/conf-hooks.d
INITRAMFS := initramfs/hd-base initramfs/hd-recovery initramfs/hd-base-umask
# The jinja2 templates of hd-link-repo and hd-harden.
TEMPLATE_DIR := /usr/share/$(DEB_NAME)/templates
TEMPLATES := $(wildcard templates/*.j2)
# The jinja2 templates of hd-network-render, and the code the hd-network commands share.
NETWORK_TEMPLATE_DIR := /usr/share/hd-network/templates
NETWORK_TEMPLATES := $(wildcard templates/hd-network/*.j2)
NETWORK_LIB_DIR := /usr/lib/hd-network
# The Python package hyprdebian, which other hd-* packages import.
PYTHON_LIB_DIR := /usr/lib/python3/dist-packages/hyprdebian
PYTHON_LIB := $(wildcard lib/hyprdebian/*.py)
# The man pages, named <page>.<section>. hd-poweroff.1 includes hd-reboot.1.
MANPAGES := man/hd-base.7 man/hd-up.1 man/hd-reboot-check.1 man/hd-reboot.1 man/hd-poweroff.1 man/hd-sync-skel.1 \
	man/hd-mdview.1 \
	man/hd-issue.8 man/hd-link-repo.8 man/hd-firmware.8 man/hd-harden.8 man/hd-zfs-passphrase.8 man/hd-rollback.8 \
	man/hd-config.7 man/hd-config-update.1 man/hd-config-remove.1 \
	man/hd-network.7 man/hd-network-render.8 man/hd-network-iface.8 man/hd-network-bridge.8 \
	man/hd-network-domain.8 \
	man/hd-secboot.7 man/hd-secboot.8 \
	man/hd-revocation-fetch.8 man/hd-cert-renew.8 man/hd-enrol-system.8 man/hd-estate-ssh.8 \
	man/hd-zfs-load-keys.8

# The C++ tests: each tests/test_<name>.cpp is a binary of its own, linked with TEST_SOURCES, the
# sources of hd-mdview but main.cpp. They are compiled in the build image of unstable.
TEST_SUITE := unstable
TESTS := $(wildcard tests/test_*.cpp)
TEST_SOURCES := $(filter-out mdview/src/main.cpp,$(wildcard mdview/src/*.cpp))
TEST_BINARIES := $(TESTS:tests/%.cpp=$(BUILD)/tests/%)
TEST_CXXFLAGS := -std=c++23 -O2 -g -Wall -Wextra -Wno-missing-field-initializers -Imdview/src

include ../../buildenv/buildenv.mk

.PHONY: deb deb-path test test-binaries clean

deb: $(DEBS)

deb-path:
	@for suite in $(SUITES); do \
		echo "$$suite:$(BUILD)/$$suite/$(DEB_NAME)_$(DEB_VERSION)_$(ARCH).deb"; \
	done

$(BUILD) $(BUILD)/tests:
	mkdir -p $@

# The programs of each suite, compiled by build-programs.sh in a container of the build image of the
# suite, as the user who runs make, into a temporary directory, so a build that fails leaves no
# programs directory behind.
$(PROGRAMS): $(BUILD)/%/programs: $(PROGRAM_SOURCES)
	rm -rf $@ $@.tmp
	mkdir -p $@.tmp
	$(call build-image,$*)
	$(call in-build,$*, \
		--user $$(id -u):$$(id -g) \
		-v $(CURDIR):$(CURDIR) \
		-w $(CURDIR), \
		bash build-programs.sh $@.tmp)
	mv $@.tmp $@

# The package of each suite is built from a staged root in build/<suite>/deb. dpkg-deb makes all
# files owned by root.
$(DEBS): $(BUILD)/%/$(DEB_NAME)_$(DEB_VERSION)_$(ARCH).deb: $(BUILD)/%/programs $(VERSION_FILE) $(COMMANDS) $(SBIN_COMMANDS) hd-rollback hd-enrol-system hd-estate-ssh hd-zfs-load-keys $(INITRAMFS) $(TEMPLATES) $(NETWORK_TEMPLATES) \
		lib/hd_network.py $(PYTHON_LIB) $(ETC) $(USR) deb/control deb/postinst deb/prerm deb/postrm deb/triggers \
		$(MANPAGES)
	rm -rf $(STAGE)
	install -d $(STAGE)/DEBIAN $(STAGE)/usr/bin $(STAGE)/usr/sbin $(STAGE)$(TEMPLATE_DIR) \
		$(STAGE)$(NETWORK_TEMPLATE_DIR) $(STAGE)$(NETWORK_LIB_DIR) $(STAGE)$(PYTHON_LIB_DIR) \
		$(STAGE)$(LIB_DIR) $(STAGE)$(INITRAMFS_HOOK_DIR) $(STAGE)$(INITRAMFS_SCRIPT_DIR) \
		$(STAGE)$(INITRAMFS_CONF_DIR)
	install -m 0755 $(COMMANDS) $(STAGE)/usr/bin/
	install -m 0755 $(addprefix $(BUILD)/$*/programs/,$(BINARIES)) $(STAGE)/usr/bin/
	install -m 0755 $(SBIN_COMMANDS) $(STAGE)/usr/sbin/
	install -m 0755 hd-rollback hd-enrol-system hd-estate-ssh hd-zfs-load-keys $(STAGE)$(LIB_DIR)/
	install -m 0755 $(BUILD)/$*/programs/hd-recovery-check $(STAGE)$(LIB_DIR)/
	install -m 0755 initramfs/hd-base $(STAGE)$(INITRAMFS_HOOK_DIR)/hd-base
	install -m 0755 initramfs/hd-recovery $(STAGE)$(INITRAMFS_SCRIPT_DIR)/hd-recovery
	install -m 0644 initramfs/hd-base-umask $(STAGE)$(INITRAMFS_CONF_DIR)/hd-base
	install -m 0644 $(TEMPLATES) $(STAGE)$(TEMPLATE_DIR)/
	install -m 0644 $(NETWORK_TEMPLATES) $(STAGE)$(NETWORK_TEMPLATE_DIR)/
	install -m 0644 lib/hd_network.py $(STAGE)$(NETWORK_LIB_DIR)/
	install -m 0644 $(PYTHON_LIB) $(STAGE)$(PYTHON_LIB_DIR)/
	for file in $(ETC); do \
		if [ "$$file" = "$(SUDOERS)" ]; then mode=0440; \
		elif [ -x $$file ]; then mode=0755; else mode=0644; fi; \
		install -D -m $$mode $$file $(STAGE)/$$file; \
		echo /$$file >> $(STAGE)/DEBIAN/conffiles; \
	done
	for file in $(USR); do \
		install -D -m 0644 $$file $(STAGE)/$$file; \
	done
	install -D -m 0644 $(VERSION_FILE) $(STAGE)/etc/hyprdebian/version.json
	echo /etc/hyprdebian/version.json >> $(STAGE)/DEBIAN/conffiles
	for page in $(MANPAGES); do \
		dir=$(STAGE)/usr/share/man/man$${page##*.}; \
		install -d $$dir; \
		gzip -9n < $$page > $$dir/$$(basename $$page).gz; \
		chmod 0644 $$dir/$$(basename $$page).gz; \
	done
	sed -e 's/@VERSION@/$(DEB_VERSION)/' \
		-e 's/@ARCH@/$(ARCH)/' \
		-e "s/@PROGRAM_DEPENDS@/$$(cat $(BUILD)/$*/programs/depends)/" \
		-e "s/@INSTALLED_SIZE@/$$(du -sk --apparent-size --exclude=DEBIAN $(STAGE) | cut -f1)/" \
		deb/control > $(STAGE)/DEBIAN/control
	install -m 0755 deb/postinst deb/prerm deb/postrm $(STAGE)/DEBIAN/
	install -m 0644 deb/triggers $(STAGE)/DEBIAN/
	dpkg-deb --root-owner-group --build $(STAGE) $@

$(BUILD)/tests/%: tests/%.cpp $(TEST_SOURCES) $(wildcard mdview/src/*.hpp) | $(BUILD)/tests
	$(CXX) $(TEST_CXXFLAGS) -o $@ $< $(TEST_SOURCES) -lmd4c

test-binaries: $(TEST_BINARIES)

# The Python tests write no bytecode, so they leave nothing behind in tests/. Those of hd-recovery
# on this computer take the hd-recovery-check of unstable from build/unstable/programs; those of
# hd-recovery-check itself run in a container of the build image of each suite, with the
# hd-recovery-check of that suite, as the user who runs make. The container of the C++ tests has this directory at the same path, buildenv/ for the include above and the version
# file, and compiles as the user who runs make, so the binaries in build/tests/ are theirs. They
# run in this directory, where they find their fixtures.
test: $(PROGRAMS)
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) -m unittest discover -s tests -p 'test_*.py'
	for suite in $(SUITES); do \
		$(call in-build,$$suite, \
			--user $$(id -u):$$(id -g) \
			-v $(CURDIR):$(CURDIR) \
			-w $(CURDIR) \
			-e PYTHONDONTWRITEBYTECODE=1 \
			-e HD_RECOVERY_CHECK=$(CURDIR)/$(BUILD)/$$suite/programs/hd-recovery-check, \
			python3 -m unittest discover -s tests -p test_recovery_check.py) || exit 1; \
	done
	$(call build-image,$(TEST_SUITE))
	$(call in-build,$(TEST_SUITE), \
		--user $$(id -u):$$(id -g) \
		-v $(CURDIR):$(CURDIR) \
		-v $(BUILDENV_SRC):$(BUILDENV_SRC):ro \
		-v $(abspath $(VERSION_FILE)):$(abspath $(VERSION_FILE)):ro \
		-w $(CURDIR), \
		make -j$$(nproc) test-binaries)
	for test in $(TEST_BINARIES); do \
		$$test || exit 1; \
	done

clean:
	rm -rf $(BUILD)
