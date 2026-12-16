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
#                 /usr/lib/hd-repo/hd-repo-ssh
#                                             lets repo log in only with an
#                                             upload certificate once the
#                                             anchors are there
#                 /usr/lib/systemd/system/hd-repo-ssh.path, .service
#                                             run hd-repo-ssh once
#                                             enrolment installs the anchors
#                 /usr/share/hd-repo/sshd-upload.conf,
#                 upload-principals           the sshd drop-in that
#                                             hd-repo-ssh installs, and the
#                                             principal it takes
#                 /usr/bin/hd-repo-upload     the forced command of repo:
#                                             the steps of update-repo.py
#                 /usr/bin/hd-repo-update     asks for an update of the
#                                             repository: adds the packages
#                                             in the inboxes and signs it,
#                                             run by the upload account repo
#                 /usr/lib/hd-repo/update     the update itself, run as the
#                                             signing user repo-sign by the
#                                             units below
#                 /usr/sbin/hd-repo-key       the signing subkeys from the
#                                             offline vault: import, show
#                 /usr/lib/systemd/system/hd-repo-update.socket,
#                 hd-repo-update@.service     run an update of
#                                             hd-repo-update as repo-sign
#                 /usr/lib/systemd/system/hd-repo-update.service
#                                             runs the update with
#                                             --sign-only as repo-sign
#                 /usr/lib/systemd/system/hd-repo-update.timer
#                                             runs hd-repo-update.service
#                                             every day at 23:00
#                 /etc/nginx/sites-available/hd-repo
#                                             the nginx site that serves
#                                             /srv/hd-repo on 443 with
#                                             TLS 1.3, a conffile
#                 /usr/share/man/man7/hd-repo.7.gz
#                 /usr/share/man/man1/hd-repo-update.1.gz
#                 /usr/share/man/man8/hd-repo-key.8.gz
#                 /usr/share/man/man8/hd-repo-upload.8.gz
#                                             the man pages in man/
#               with the control file deb/control and the maintainer scripts
#               deb/postinst, deb/prerm and deb/postrm. The postinst creates
#               the upload account repo with the inboxes
#               /var/lib/hd-repo/inbox/<suite>, the signing user repo-sign
#               with the home of its subkeys /var/lib/hd-repo-sign/gnupg,
#               and the repository /srv/hd-repo; it signs the indices when
#               there is a subkey, puts the key of 1.x out of the reach of
#               repo, runs hd-repo-site, which enables the nginx site while
#               the server certificate is there and disables the default one
#               on port 80, and hd-repo-ssh, which installs the sshd drop-in
#               of repo while the anchors are there, and enables and starts
#               the timer, the socket, hd-repo-site.path and
#               hd-repo-ssh.path. The prerm stops them on a removal; the
#               postrm masks them and removes the sshd drop-in on a removal,
#               and on a purge removes both users with their homes.
#               Raise the version in version.json for every package that is
#               handed out.
#   make test   run the unittest tests in tests/: the update as the
#               signing user, run on a copy whose paths lie in a temporary
#               folder, with subkeys of a test primary key: which subkey
#               signs, the signature of iso/SHA256SUMS checked with sqv,
#               files in the inboxes that are not packages; the request over
#               a socket of hd-repo-update; the checks of hd-repo-key import;
#               the units; the nginx site; hd-repo-upload, which refuses
#               everything but the steps of update-repo.py, and the sshd
#               drop-in, checked with sshd -t when sshd is there;
#               ../../update-repo/update-repo.py, its steps against
#               hd-repo-upload and the upload certificates it picks. They
#               need gpg, sqv and apt-ftparchive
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
UNITS := hd-repo-update.service hd-repo-update.timer hd-repo-update.socket hd-repo-update@.service \
	hd-repo-site.service hd-repo-site.path hd-repo-ssh.service hd-repo-ssh.path
SCRIPTS := deb/postinst deb/prerm deb/postrm
# The man pages, named <page>.<section>.
MANPAGES := man/hd-repo.7 man/hd-repo-update.1 man/hd-repo-key.8 man/hd-repo-upload.8

.PHONY: deb deb-path test clean

deb: $(DEB)

deb-path:
	@echo $(DEB)

$(BUILD):
	mkdir -p $@

# The package is built from a staged root in build/deb. dpkg-deb makes all
# files owned by root.
$(DEB): version.json hd-repo-update hd-repo-upload update hd-repo-key hd-repo-site hd-repo-ssh \
		ssh/sshd-upload.conf ssh/upload-principals $(UNITS) deb/control $(SCRIPTS) deb$(SITE) \
		$(MANPAGES) | $(BUILD)
	rm -rf $(STAGE)
	install -d $(STAGE)/DEBIAN $(STAGE)/usr/bin $(STAGE)$(UNIT_DIR)
	install -m 0755 hd-repo-update hd-repo-upload $(STAGE)/usr/bin/
	install -D -m 0755 hd-repo-key $(STAGE)/usr/sbin/hd-repo-key
	install -D -m 0755 update $(STAGE)/usr/lib/hd-repo/update
	install -D -m 0755 hd-repo-site $(STAGE)/usr/lib/hd-repo/hd-repo-site
	install -m 0755 hd-repo-ssh $(STAGE)/usr/lib/hd-repo/hd-repo-ssh
	install -D -m 0644 ssh/sshd-upload.conf $(STAGE)/usr/share/hd-repo/sshd-upload.conf
	install -m 0644 ssh/upload-principals $(STAGE)/usr/share/hd-repo/upload-principals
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
