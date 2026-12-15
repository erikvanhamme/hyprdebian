# Builds the package hd-repo, which hosts the hyprdebian package repository.
# It only hosts and serves packages; it builds none.
#
#   make deb    build build/hd-repo_$(DEB_VERSION)_all.deb, with the version
#               from version.json. It installs:
#                 /usr/lib/hd-repo/hd-repo-site
#                                             enables the nginx site while
#                                             the server certificate is
#                                             there
#                 /usr/lib/systemd/system/hd-repo-site.path, .service
#                                             run hd-repo-site once
#                                             enrolment installs the
#                                             certificate
#                 /usr/bin/hd-repo-update     adds the packages in the
#                                             inboxes to the repository and
#                                             signs it, run as the user repo
#                 /usr/lib/systemd/system/hd-repo-update.service
#                                             runs hd-repo-update
#                                             --sign-only as repo
#                 /usr/lib/systemd/system/hd-repo-update.timer
#                                             runs hd-repo-update.service
#                                             every day at 23:00
#                 /etc/nginx/sites-available/hd-repo
#                                             the nginx site that serves
#                                             /srv/hd-repo on 443 with
#                                             TLS 1.3, a conffile
#                 /usr/share/man/man7/hd-repo.7.gz
#                 /usr/share/man/man1/hd-repo-update.1.gz
#                                             the man pages in man/
#               with the control file deb/control and the maintainer scripts
#               deb/postinst, deb/prerm and deb/postrm. The postinst creates
#               the user repo, the inboxes /var/lib/hd-repo/inbox/<suite>,
#               the repository /srv/hd-repo and, when there is none yet, the
#               signing key in /etc/hyprdebian/hd-repo/gnupg; it makes and
#               signs the indices, removes the public key of versions before
#               0.5 from /srv/hd-repo, runs hd-repo-site, which enables the
#               nginx site while the server certificate is there and disables
#               the default one on port 80, and enables and starts the timer
#               and hd-repo-site.path. The prerm stops them on a removal; the
#               postrm masks them on a removal.
#               Raise the version in version.json for every package that is
#               handed out.
#   make test   run the unittest tests in tests/: the signature of
#               iso/SHA256SUMS by hd-repo-update, checked with sqv, which
#               needs gpg, sqv and apt-ftparchive; the nginx site; the order
#               of the steps of ../../update-repo/update-repo.py
#   make deb-path
#               print the path of the package that make deb builds,
#               relative to this directory, for the Makefile in the root
#   make clean  remove build/

BUILD := build
PYTHON := python3

DEB_NAME := hd-repo
DEB_VERSION := $(shell $(PYTHON) -c 'import json; v = json.load(open("version.json")); print("%d.%d" % (v["major"], v["minor"]))')
DEB := $(BUILD)/$(DEB_NAME)_$(DEB_VERSION)_all.deb
STAGE := $(BUILD)/deb
SITE := /etc/nginx/sites-available/hd-repo
UNIT_DIR := /usr/lib/systemd/system
UNITS := hd-repo-update.service hd-repo-update.timer hd-repo-site.service hd-repo-site.path
SCRIPTS := deb/postinst deb/prerm deb/postrm
# The man pages, named <page>.<section>.
MANPAGES := man/hd-repo.7 man/hd-repo-update.1

.PHONY: deb deb-path test clean

deb: $(DEB)

deb-path:
	@echo $(DEB)

$(BUILD):
	mkdir -p $@

# The package is built from a staged root in build/deb. dpkg-deb makes all
# files owned by root.
$(DEB): version.json hd-repo-update hd-repo-site $(UNITS) deb/control $(SCRIPTS) deb$(SITE) \
		$(MANPAGES) | $(BUILD)
	rm -rf $(STAGE)
	install -d $(STAGE)/DEBIAN $(STAGE)/usr/bin $(STAGE)$(UNIT_DIR)
	install -m 0755 hd-repo-update $(STAGE)/usr/bin/hd-repo-update
	install -D -m 0755 hd-repo-site $(STAGE)/usr/lib/hd-repo/hd-repo-site
	install -m 0644 $(UNITS) $(STAGE)$(UNIT_DIR)/
	install -D -m 0644 deb$(SITE) $(STAGE)$(SITE)
	printf '%s\n' $(SITE) > $(STAGE)/DEBIAN/conffiles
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
