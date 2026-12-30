# Builds the package hd-ca, the issuer of the Estate CA, which runs on the
# system ca of the estate as hd-ca.service. The live ISO has its files too,
# unpacked without its dependencies, for the vault sessions.
#
#   make deb    build build/hd-ca_$(DEB_VERSION)_all.deb, with the version
#               from version.json. It installs:
#                 /usr/sbin/hd-ca             the command: hd-ca init,
#                                             hd-ca update, hd-ca serve and
#                                             the steps of a
#                                             vault session, hd-ca vault
#                 /usr/lib/hd-ca/hd_ca.py     lib/hd_ca.py, the library of
#                                             the issuer: certificates,
#                                             renewals, session
#                                             certificates, manager requests,
#                                             revocations, the CRL file, the
#                                             KRLs and the issuance log
#                 /usr/lib/hd-ca/hd_ca_service.py
#                                             lib/hd_ca_service.py, the
#                                             HTTPS service of hd-ca serve
#                 /usr/lib/hd-ca/hd_ca_init.py
#                                             lib/hd_ca_init.py, what
#                                             hd-ca init and hd-ca update
#                                             do with the export of the
#                                             vault
#                 /usr/lib/hd-ca/hd_ca_vault.py
#                                             lib/hd_ca_vault.py, what the
#                                             steps of a vault session do
#                 /usr/share/hd-ca/defaults.json
#                                             defaults.json, the default
#                                             settings of the service
#                 /usr/share/hd-ca/keyring/control
#                 /usr/share/hd-ca/keyring/hd-archive-keyring.7
#                                             keyring/, the control file
#                                             and the man page of the
#                                             package hd-archive-keyring,
#                                             which hd-ca vault builds;
#                                             data, not a man page of
#                                             hd-ca, as ca installs that
#                                             package too
#                 /usr/lib/systemd/system/hd-ca.service
#                                             runs hd-ca serve, once hd-ca
#                                             init made the server
#                                             certificate
#                 /var/lib/hd-ca              the state folder, 0700, empty
#                 /usr/share/man/man7/hd-ca.7.gz
#                 /usr/share/man/man8/hd-ca.8.gz
#                                             the man pages in man/
#               with the control file deb/control and the maintainer scripts
#               deb/postinst, deb/prerm and deb/postrm. The postinst enables
#               and (re)starts the service, the prerm stops it on a removal,
#               the postrm masks it on a removal and on a purge removes the
#               settings in /etc/hyprdebian/config.json. Nothing of the state
#               folder is ever removed, not even on a purge. The modules of
#               the issuance log, the manager requests and the session
#               requests, hyprdebian.issuance, hyprdebian.ca_request and
#               hyprdebian.session_request, are in hd-base. Raise the version in version.json for every package
#               that is handed out.
#   make deb-path
#               print the path of the package that make deb builds,
#               relative to this directory, for the Makefile in the root
#   make test   run the unittest tests in tests/, which need Python,
#               ssh-keygen, openssl, curl and dpkg-deb; they make a test vault in a
#               temporary directory, and take the hyprdebian modules from
#               ../hd-base/lib and the fake FIDO2 key from
#               ../hd-base/tests/sk_fixture.py. The service runs on a free port of
#               localhost. The test of a login with a break-glass
#               certificate runs sshd as the user and is skipped without
#               sshd; that of the paper copy is skipped without age,
#               qrencode or zbarimg
#   make clean  remove build/

BUILD := build
PYTHON := python3

DEB_NAME := hd-ca
DEB_VERSION := $(shell $(PYTHON) -c 'import json; v = json.load(open("version.json")); print("%d.%d" % (v["major"], v["minor"]))')
DEB := $(BUILD)/$(DEB_NAME)_$(DEB_VERSION)_all.deb
STAGE := $(BUILD)/deb
LIB_DIR := /usr/lib/$(DEB_NAME)
STATE_DIR := /var/lib/$(DEB_NAME)
SHARE_DIR := /usr/share/$(DEB_NAME)
UNIT_DIR := /usr/lib/systemd/system
# The maintainer scripts in deb/.
SCRIPTS := deb/postinst deb/prerm deb/postrm
# The man pages, named <page>.<section>.
MANPAGES := man/hd-ca.7 man/hd-ca.8
LIBS := lib/hd_ca.py lib/hd_ca_init.py lib/hd_ca_service.py lib/hd_ca_vault.py
# The data of the package hd-archive-keyring, which hd-ca vault builds.
KEYRING_DATA := keyring/control keyring/hd-archive-keyring.7

.PHONY: deb deb-path test clean

deb: $(DEB)

deb-path:
	@echo $(DEB)

$(BUILD):
	mkdir -p $@

# The package is built from a staged root in build/deb. dpkg-deb makes all
# files owned by root.
$(DEB): version.json hd-ca $(LIBS) defaults.json hd-ca.service deb/control $(SCRIPTS) \
		$(MANPAGES) $(KEYRING_DATA) | $(BUILD)
	rm -rf $(STAGE)
	install -d $(STAGE)/DEBIAN $(STAGE)/usr/sbin $(STAGE)$(LIB_DIR) $(STAGE)$(SHARE_DIR) \
		$(STAGE)$(SHARE_DIR)/keyring $(STAGE)$(UNIT_DIR)
	install -d -m 0700 $(STAGE)$(STATE_DIR)
	install -m 0755 hd-ca $(STAGE)/usr/sbin/hd-ca
	install -m 0644 $(LIBS) $(STAGE)$(LIB_DIR)/
	install -m 0644 defaults.json $(STAGE)$(SHARE_DIR)/defaults.json
	install -m 0644 $(KEYRING_DATA) $(STAGE)$(SHARE_DIR)/keyring/
	install -m 0644 hd-ca.service $(STAGE)$(UNIT_DIR)/hd-ca.service
	for page in $(MANPAGES); do \
		dir=$(STAGE)/usr/share/man/man$${page##*.}; \
		install -d $$dir; \
		gzip -9n < $$page > $$dir/$$(basename $$page).gz; \
		chmod 0644 $$dir/$$(basename $$page).gz; \
	done
	sed -e 's/@VERSION@/$(DEB_VERSION)/' \
		-e "s/@INSTALLED_SIZE@/$$(du -sk --apparent-size --exclude=DEBIAN $(STAGE) | cut -f1)/" \
		deb/control > $(STAGE)/DEBIAN/control
	install -m 0755 $(SCRIPTS) $(STAGE)/DEBIAN/
	dpkg-deb --root-owner-group --build $(STAGE) $@

# The tests write no bytecode, so they leave nothing behind in tests/.
test:
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) -m unittest discover -s tests -p 'test_*.py'

clean:
	rm -rf $(BUILD)
