# Builds the package hd-ca, the issuer of the Estate CA, which runs on the
# system ca of the estate. This version holds its library only, without a
# network service or a command.
#
#   make deb    build build/hd-ca_$(DEB_VERSION)_all.deb, with the version
#               from version.json. It installs:
#                 /usr/lib/hd-ca/hd_ca.py     lib/hd_ca.py, the library of
#                                             the issuer: certificates,
#                                             revocations, the CRL file, the
#                                             KRLs and the issuance log
#                 /var/lib/hd-ca              the state folder, 0700, empty
#                 /usr/share/man/man7/hd-ca.7.gz
#                                             the man page in man/
#               with the control file deb/control. It has no maintainer
#               scripts: nothing is set up on an installation, and nothing
#               of the state folder is ever removed, not even on a purge.
#               The module of the issuance log, hyprdebian.issuance, is in
#               hd-base. Raise the version in version.json for every package
#               that is handed out.
#   make deb-path
#               print the path of the package that make deb builds,
#               relative to this directory, for the Makefile in the root
#   make test   run the unittest tests in tests/test_ca.py, which need
#               Python, ssh-keygen, openssl and curl; they make a test root,
#               intermediates and ssh CA keys in a temporary directory, and
#               take hyprdebian.issuance from ../hd-base/lib
#   make clean  remove build/

BUILD := build
PYTHON := python3

DEB_NAME := hd-ca
DEB_VERSION := $(shell $(PYTHON) -c 'import json; v = json.load(open("version.json")); print("%d.%d" % (v["major"], v["minor"]))')
DEB := $(BUILD)/$(DEB_NAME)_$(DEB_VERSION)_all.deb
STAGE := $(BUILD)/deb
LIB_DIR := /usr/lib/$(DEB_NAME)
STATE_DIR := /var/lib/$(DEB_NAME)
# The man pages, named <page>.<section>.
MANPAGES := man/hd-ca.7

.PHONY: deb deb-path test clean

deb: $(DEB)

deb-path:
	@echo $(DEB)

$(BUILD):
	mkdir -p $@

# The package is built from a staged root in build/deb. dpkg-deb makes all
# files owned by root.
$(DEB): version.json lib/hd_ca.py deb/control $(MANPAGES) | $(BUILD)
	rm -rf $(STAGE)
	install -d $(STAGE)/DEBIAN $(STAGE)$(LIB_DIR)
	install -d -m 0700 $(STAGE)$(STATE_DIR)
	install -m 0644 lib/hd_ca.py $(STAGE)$(LIB_DIR)/hd_ca.py
	for page in $(MANPAGES); do \
		dir=$(STAGE)/usr/share/man/man$${page##*.}; \
		install -d $$dir; \
		gzip -9n < $$page > $$dir/$$(basename $$page).gz; \
		chmod 0644 $$dir/$$(basename $$page).gz; \
	done
	sed -e 's/@VERSION@/$(DEB_VERSION)/' \
		-e "s/@INSTALLED_SIZE@/$$(du -sk --apparent-size --exclude=DEBIAN $(STAGE) | cut -f1)/" \
		deb/control > $(STAGE)/DEBIAN/control
	dpkg-deb --root-owner-group --build $(STAGE) $@

# The tests write no bytecode, so they leave nothing behind in tests/.
test:
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) -m unittest discover -s tests -p 'test_*.py'

clean:
	rm -rf $(BUILD)
