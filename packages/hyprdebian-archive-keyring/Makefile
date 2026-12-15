# Builds the package hyprdebian-archive-keyring, the public keyrings of the
# HyprDebian repositories of the estate, with which apt checks them
# (BLD-2, BLD-3).
#
#   make deb    build build/hyprdebian-archive-keyring_$(DEB_VERSION)_all.deb,
#               with the version from version.json. It installs:
#                 /usr/share/keyrings/hyprdebian-archive-keyring.pgp
#                                             the keyring of repo
#                 /usr/share/keyrings/hyprdebian-dev-archive-keyring.pgp
#                                             the keyring of repo-dev
#               from the files of the same names in KEYS, keys/ by default,
#               which hd-ca vault anchors writes in a session of the offline
#               vault. Each must hold one public primary key and no secret
#               key; the build prints their fingerprints. Without them it
#               builds nothing and says so, and deb-path prints nothing, so
#               make all goes on: the keys of an estate come from its own
#               vault, and the live ISO never holds them (ADR 0009).
#               Raise the version in version.json for every new keyring: a
#               new subkey or a revocation.
#   make deb-path
#               print the path of the package that make deb builds,
#               relative to this directory, for the Makefile in the root
#   make clean  remove build/
#
# The test estate builds it from the keyrings of its test vault, into a
# folder of its own, so it never lands in build/ of the repository:
#
#   make deb KEYS=<folder of the keyrings> BUILD=<folder of the package>

BUILD := build
PYTHON := python3
KEYS := keys

DEB_NAME := hyprdebian-archive-keyring
DEB_VERSION := $(shell $(PYTHON) -c 'import json; v = json.load(open("version.json")); print("%d.%d" % (v["major"], v["minor"]))')
DEB := $(BUILD)/$(DEB_NAME)_$(DEB_VERSION)_all.deb
STAGE := $(BUILD)/deb
KEYRING_DIR := /usr/share/keyrings
KEYRINGS := hyprdebian-archive-keyring.pgp hyprdebian-dev-archive-keyring.pgp
KEY_FILES := $(addprefix $(KEYS)/,$(KEYRINGS))
HAVE_KEYS := $(if $(strip $(foreach file,$(KEY_FILES),$(if $(wildcard $(file)),,missing))),,yes)
MANPAGES := man/hyprdebian-archive-keyring.7

.PHONY: deb deb-path clean

ifeq ($(HAVE_KEYS),yes)

deb: $(DEB)

deb-path:
	@echo $(DEB)

else

deb:
	@echo "hyprdebian-archive-keyring: no $(KEYRINGS) in $(KEYS)/, so no package: copy them from hd-ca vault anchors."

deb-path:
	@true

endif

$(BUILD):
	mkdir -p $@

# Each keyring is checked with gpg in a home of its own: one public primary
# key, and no secret key.
$(DEB): version.json deb/control $(KEY_FILES) $(MANPAGES) | $(BUILD)
	rm -rf $(STAGE)
	install -d $(STAGE)/DEBIAN $(STAGE)$(KEYRING_DIR)
	home=$$(mktemp -d); \
	trap 'gpgconf --homedir "$$home" --kill all 2>/dev/null; rm -rf "$$home"' EXIT; \
	for file in $(KEY_FILES); do \
		records=$$(gpg --homedir "$$home" --batch --with-colons --fixed-list-mode --show-keys "$$file") || exit 1; \
		if [ "$$(echo "$$records" | grep -c '^pub:')" != 1 ] || echo "$$records" | grep -q '^sec:'; then \
			echo "Error: $$file does not hold one public primary key alone." >&2; exit 1; \
		fi; \
		echo "$$(basename $$file): primary key $$(echo "$$records" | awk -F: '/^fpr:/ {print $$10; exit}')"; \
	done
	install -m 0644 $(KEY_FILES) $(STAGE)$(KEYRING_DIR)/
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

clean:
	rm -rf $(BUILD)
