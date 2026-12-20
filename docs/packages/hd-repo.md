## Introduction
The package `hd-repo` turns a Debian or hyprdebian system into the hyprdebian package repository. It holds packages that are not in Debian, for the suites `trixie` and `unstable`, signs them, and serves them over HTTPS on port 443 with nginx, with the live ISO under `/iso/`. It only hosts packages; they are built elsewhere.

Installing the package sets everything up:
- the upload account `repo`, which uploads packages and asks for an update;
- an inbox per suite in `/var/lib/hd-repo/inbox`;
- the signing user `repo-sign`, which `repo` cannot reach, with the home of the signing subkeys `/var/lib/hd-repo-sign/gnupg`, 0700, see [The signing subkeys](#the-signing-subkeys);
- the repository in `/srv/hd-repo`, owned by `repo-sign`;
- the nginx site `/etc/nginx/sites-available/hd-repo`, which serves `/srv/hd-repo` on port 443 alone, with TLS 1.3 alone, once the server certificate of the role is there, see [HTTPS](#https); the default site of nginx, on port 80, is disabled;
- `hd-repo-update.socket`, through which `repo` asks for an update, which `hd-repo-update@.service` runs as `repo-sign`;
- `hd-repo-update.timer`, which signs the repository again every day at 23:00, see [Signing again every day](#signing-again-every-day);
- `hd-repo-site.path`, which enables the nginx site as soon as enrolment installs the server certificate;
- `hd-repo-upload`, the forced command of `repo`, and `hd-repo-ssh.path`, which lets `repo` log in only with an upload certificate of the estate as soon as enrolment installs the anchors, see [Uploads](#uploads).

The package makes no key: the signing subkey comes from the offline vault with `hd-repo-key import`, and the indices are made and signed during the installation only when there is one. An upgrade from a version before 0.8 hands the pool and the indices to `repo-sign`, removes the public key that 1.x exported for `hd-link-repo` from `/var/lib/hd-repo` (and before 0.5 from the web root), and puts the key of 1.x in `/etc/hyprdebian/hd-repo/gnupg` out of the reach of `repo`, root 0700: nothing signs with it any more, and the systems of the estate no longer trust it once they are enrolled. Delete it once every system is enrolled.

The package comes with four man pages: `man hd-repo` describes the repository and how to use it, `man hd-repo-update` the command that updates it, `man hd-repo-key` the signing subkeys, `man hd-repo-upload` the forced command of the uploads.

## Building the package
The package is built from `packages/hd-repo` in this repository:
```
cd packages/hd-repo
make deb
```

This builds `build/hd-repo_<version>_all.deb`, with the version from `version.json`. Raise the version there for every package that is handed out. It depends on `python3`, `nginx`, `gnupg`, `age`, `apt-utils` and `passwd`, and recommends `openssh-server`. Install it with:
```
sudo apt install ./build/hd-repo_<version>_all.deb
```

The files involved are:
```
packages/hd-repo/Makefile
packages/hd-repo/version.json
packages/hd-repo/hd-repo-update
packages/hd-repo/hd-repo-upload
packages/hd-repo/update
packages/hd-repo/hd-repo-key
packages/hd-repo/hd-repo-update.socket
packages/hd-repo/hd-repo-update@.service
packages/hd-repo/hd-repo-update.service
packages/hd-repo/hd-repo-update.timer
packages/hd-repo/hd-repo-site
packages/hd-repo/hd-repo-site.path
packages/hd-repo/hd-repo-site.service
packages/hd-repo/hd-repo-ssh
packages/hd-repo/hd-repo-ssh.path
packages/hd-repo/hd-repo-ssh.service
packages/hd-repo/ssh/sshd-upload.conf
packages/hd-repo/ssh/upload-principals
packages/hd-repo/deb/control
packages/hd-repo/deb/postinst
packages/hd-repo/deb/prerm
packages/hd-repo/deb/postrm
packages/hd-repo/deb/etc/nginx/sites-available/hd-repo
packages/hd-repo/man/hd-repo.7
packages/hd-repo/man/hd-repo-update.1
packages/hd-repo/man/hd-repo-key.8
packages/hd-repo/man/hd-repo-upload.8
packages/hd-repo/tests/test_repo.py
packages/hd-repo/tests/test_upload.py
```

`make test` runs the tests in `tests/`, with the keys of a test vault that `hd-ca vault` of `../hd-ca` makes in a temporary folder: the update as the signing user, on a copy of `update` whose paths lie in that folder, with the subkeys of the export of the vault; the indices and the signature of `iso/SHA256SUMS` checked with `sqv` against the keyring, as apt and a download check them; packages taken from the inboxes, and a symlink or a file that is not a package refused; the request over the socket; which subkey signs, a new subkey taking over 30 days before the old one expires, and a revoked one refused; the checks of `hd-repo-key import`, and the import of an export of the vault with its package, checked with `hd-enrol-system` of `../hd-base` on a fake root: the export of the old form, one without a package or with another file refused, a first import that asks and adds the package to both pools, a `no` that changes nothing, subkeys of another primary than the package's keyring, the installed package as the anchor and a package of another vault refused, an older package refused and the same one adding nothing, a revocation that signs with the new subkey at once, `--clean` keeping the package and an update putting it back, an inbox with `hd-archive-keyring` refused, and `show`; the client `hd-repo-update` against a socket; the units; the nginx site, on 443 alone with TLS 1.3 alone and without client certificates; `hd-repo-upload`, which refuses every command but the steps of `update-repo.py` and carries those out, on a copy with a fake `hd-repo-update`; `update-repo.py` against it over a fake ssh, which runs it as sshd runs a forced command, over one connection, and the upload certificates it picks; and the sshd drop-in of `repo`, as `sshd -T` reads it when sshd is there. They need `gpg`, `sqv`, `dpkg-deb` and `apt-ftparchive` (apt-utils), and skip the update without them.

## Setting up
Take the signing subkey from the offline vault first, see [The signing subkeys](#the-signing-subkeys), before the enrolment of the host, whose last step runs `apt-get update` against the repository.

After the enrolment, open port 443 in the firewall:
```
sudo hd-harden --ufw
```

A repository upgraded from 1.x lets only ports 22 and 80 in through ufw, so until then no system reaches the repository on 443, and the enrolment of every other system stops at `apt-get update`. `hd-harden --ufw` also deletes the rule of 1.x for port 80, see [HTTPS](#https).

`repo` logs in with ssh; it has no password. Once the host is enrolled, it takes only upload certificates of the estate, those of the build server and of the owner's FIDO2 keys, and every login runs `hd-repo-upload`, see [Uploads](#uploads); nothing has to be set up for them. Before that, as on a repository of 1.x, it takes the public keys in `/var/lib/hd-repo/.ssh/authorized_keys`, owned by `repo` with mode 0600:
```
sudo install -o repo -g repo -m 0600 id_ed25519.pub \
    /var/lib/hd-repo/.ssh/authorized_keys
```

The SSH server is recommended, not required, by `hd-repo`; install `openssh-server` when it is missing.

## Adding packages
Send the packages to the inbox of their suite, then ask for an update, with `hd-repo-upload` as `repo`, see [Uploads](#uploads):
```
ssh repo@repo.example hd-repo-upload put unstable foo_1.0_amd64.deb < foo_1.0_amd64.deb
ssh repo@repo.example hd-repo-upload update unstable
```

The inboxes are `inbox/trixie` and `inbox/unstable` in the home directory of `repo`. A package built for trixie goes in the first, one built for unstable in the second; a package that fits both is copied to both.

The update, run as `repo-sign`, checks every package in the inboxes, moves them into the pool of their suite, replacing older versions of the same package, and makes and signs the indices. A package that is not valid, or not for amd64 or all, stops the update before anything changes.

### The HyprDebian packages
From the root of this repository:
```
make update-repo
```

This builds every package into `build/`, then runs `update-repo/update-repo.py` with every package there, also the kernels that `make kernel` built, see [hd-kernel](hd-kernel.md). Each package goes to the suites of its folder: `build/both` to trixie and unstable, `build/trixie` and `build/unstable` to one. update-repo.py asks for the host name of the repository, `repo` by default, shows the packages of each suite and asks for a go-ahead. It then sends each package to the inboxes of its suites, `inbox/trixie`, `inbox/unstable` or both, and asks for an update of the suites that got packages there, all with `hd-repo-upload` as `repo` over one ssh connection, so a FIDO2 key is touched once per upload. It logs in with the upload certificates in `~/.ssh`, see [Uploads](#uploads); on a repository of 1.x with your key in the `authorized_keys` of `repo`.

A build server with [hd-buildserver](hd-buildserver.md) does the same every night, unattended, with the options below, and also uploads the live ISO.

The suites of a package come from the `deploy.json` in its package directory:
```
{
    "repos" : ["trixie", "unstable"]
}
```

Most HyprDebian packages go to both suites. `hd-desktop` and `hd-audacious` go to unstable only: the desktop needs Hyprland, which trixie does not have, and hd-audacious is built for the desktop.

`make update-repo` hands `update-repo.py` each package as `<suites>:<path>`, such as `trixie,unstable:build/both/hd-installer_<version>_all.deb`. `make list-debs` prints that list without building anything, for a build that runs the upload apart from `make all`. With `--dry-run` before the packages, it only prints the commands.

Some more options of `update-repo.py`, also given before the packages:
- `--host <host>` uploads to that host, without asking for the host name.
- `--yes` uploads without asking for a go-ahead. With `--host` as well, it asks nothing, so it can run unattended, as on a build server.
- `--only-new` leaves out every package whose file name is already in the pool of its suite, so a rebuild of a version that is already in the repository never replaces it.
- `--certificate <file>` logs in with this upload certificate instead of the ones in `~/.ssh`; it may be given more than once.
- `--iso <path>` also uploads the live ISO to `/srv/hd-repo/iso`, where it can be downloaded from `https://repo.<domain>/iso/`. It is sent under a temporary name, checked against its sha256 on the repository and only then renamed into place, with a `SHA256SUMS` next to it. `hd-repo-update` runs after it, with `--sign-only` when there are no packages, and signs `SHA256SUMS` into `SHA256SUMS.gpg`, see [The live ISO](#the-live-iso).

### Emptying the repository
From the root of this repository:
```
make clean-repo
```

This runs `update-repo.py --clean`, which asks for the host name of the repository, shows how many packages each suite has and asks to type the host name again. Then it removes every package from the inboxes and everything in `/srv/hd-repo/iso`, which belong to `repo`, with `hd-repo-upload clean`, and asks for `hd-repo-update --clean` with `hd-repo-upload update --clean`, which removes every package from the pools as `repo-sign`, but for `hd-archive-keyring`, and signs the indices. The signing subkey stays, so the clients stay linked and only find no packages; nothing is removed from them. Use it to start a repository over, such as the dev repository before you fill it again with `make update-repo`.

The update only takes a ZFS snapshot when it adds packages, so emptying takes none. To be able to undo it, take one first, on the repository host:
```
sudo zfs snapshot rpool/hd-repo@before-clean
```

`--clean` takes no packages, `--iso` or `--only-new`. With `--host` it does not ask for the host name, but it always asks to type it again, also with `--yes`.

## Uploads
The upload account `repo` runs one command, `hd-repo-upload`, which allows the steps of `update-repo.py` alone (BLD-5), see `man hd-repo-upload`:
```
hd-repo-upload list <suite>                the packages in the pool of a suite, for --only-new
hd-repo-upload put <suite> <name>          a package from stdin into the inbox of a suite
hd-repo-upload put-iso <name> <sha256>     the live ISO from stdin, checked against its sha256
hd-repo-upload update <suite>...           ask for an update; or --sign-only, or --clean
hd-repo-upload clean                       remove the packages of the inboxes and the ISO
```

A name must be the file name of a package, `<package>_<version>_<arch>.deb`, or of an ISO, without a folder; a package of more than 2 GiB or an ISO of more than 16 GiB is refused. A file comes in under a temporary name that starts with a dot, which the update does not take, and is renamed into place once it is complete, the ISO only once its sha256 matched. Everything else is refused, with exit status 2: a shell, `scp`, `sftp`, another command. Every request and refusal goes to the journal, next to the line of sshd with the Key ID and the serial of the certificate.

Once the host is enrolled, `repo` logs in only with an ssh certificate of the user CA of the estate whose only principal is `hd-repo-upload`, checked against the user KRL, never with a key of an `authorized_keys` or a password, and every login runs `hd-repo-upload` as its forced command, without a terminal, a `~/.ssh/rc` or forwarding. So no key has a shell as `repo`: `ssh -t repo@repo` is refused. A login certificate has the login name as its principal and cannot log in as `repo`. `/usr/lib/hd-repo/hd-repo-ssh` installs the drop-in `/etc/ssh/sshd_config.d/20-hd-repo-upload.conf` for `Match User repo` (`TrustedUserCAKeys`, `RevokedKeys`, `AuthorizedPrincipalsFile /usr/share/hd-repo/upload-principals`, root-owned, `AuthorizedKeysFile none`, `ForceCommand /usr/bin/hd-repo-upload`) while the user CA and the user KRL are in `/etc/hyprdebian/ca`, and removes it while they are not; it checks it with `sshd -t` and reloads sshd. The postinst runs it, and `hd-repo-ssh.path` runs it through `hd-repo-ssh.service` as soon as enrolment installs the user KRL. The `authorized_keys` of `repo` stays on disk, unused.

The certificates that upload:
- **The build server** (BLD-6): its enrolment, with the role `buildserver`, makes the upload key `/var/lib/hd-buildserver/.ssh/id_ed25519` with its certificate `id_ed25519-cert.pub`, which ssh takes by itself; `hd-cert-renew` renews it at 8 weeks of 12, and a cut-off of the build server revokes it. When it has expired, the upload fails and the build server tries again the next night, see [hd-buildserver](hd-buildserver.md#uploads).
- **The owner** (BLD-7): the upload certificate of each FIDO2 key, `~/.ssh/<key>-upload-cert.pub` next to its key handle, which the issuer signs at `hd-manager enrol-key`. `update-repo.py` gives each one to ssh with `-o CertificateFile=...` and `-i <key>`, or the ones of `--certificate`, and runs every step over one connection: one touch per upload.

Before its enrolment, `repo` has a shell and takes the keys of its `authorized_keys`, and `update-repo.py` runs the same `hd-repo-upload` as a command. A repository of 1.x has no `hd-repo-upload` at all: the first step, a `list`, gets 127 from the shell of `repo`, and `update-repo.py` says so and does every step as the shell command of 1.x that does the same, the packages into the inboxes with `cat` and `hd-repo-update` of 1.x, which signs with the key of 1.x. That is the first upload of 2.0 in the move to 2.0, from which `repo` and the first manager upgrade over the last HTTP (ENR-3). Do not install hd-repo 0.9 or later on the repository of 1.x by hand before that: from 0.6 on it serves nothing until its enrolment, so no system could upgrade from it.

## hd-repo-update
```
hd-repo-update [suite...]
hd-repo-update --sign-only
hd-repo-update --clean
```

`hd-repo-update` asks for an update of the repository in `/srv/hd-repo`: the packages in the inboxes are added, then the indices of every suite are made and signed. It does not sign anything itself: it sends the request to `hd-repo-update.socket`, `/run/hd-repo-update.sock` (root:repo, 0660), which starts `hd-repo-update@.service` for it, and that runs the update `/usr/lib/hd-repo/update` as the signing user `repo-sign`. It prints what the update says and exits with its status. `repo`, the upload account, and root may ask; `repo` can neither read the subkey nor run the update itself (BLD-1).

Without arguments, it takes the packages from the inboxes of all suites, `/var/lib/hd-repo/inbox/trixie` and `/var/lib/hd-repo/inbox/unstable`. With arguments, only from the inboxes of the suites named, `trixie` or `unstable`. The indices of all suites are made and signed again either way. With `--sign-only`, which takes no suites, it leaves the inboxes alone and only makes and signs the indices of all suites again; `hd-repo-update.timer` does that every day. `--clean` removes every package from the pools, then signs the indices. Every run also adds the package `hd-archive-keyring` that `hd-repo-key import` holds in `/var/lib/hd-repo-sign/keyring/` to the pool of each suite that lacks that file, in place of an older one, with a snapshot first as for other new packages; after `--clean` it is the one package left, so an empty repository still serves the keyring to an enrolment. An inbox may not bring `hd-archive-keyring`: the update refuses it before anything changes, as only a session of the offline vault makes it.

An update goes through these steps:
1. The subkey to sign with is the one `hd-repo-key current` names, see [The signing subkeys](#the-signing-subkeys). Without one, nothing is signed and the update stops.
2. Every package in the inboxes is copied into a folder of the run and checked there, so `repo` cannot swap it once it is checked. A symlink or anything but a plain file that `repo-sign` can read, a file that is not a package, a package with a name that is not one of Debian, or a package that is not for amd64 or all stops the update, and the repository and the inboxes stay as they were.
3. When there are packages, of the inboxes or the held `hd-archive-keyring`, and `/srv/hd-repo` is a ZFS dataset of its own, a snapshot `<dataset>@hd-repo-update-<date>-<time>` is taken, so the update can be undone with `zfs rollback`. When the snapshot fails, the update stops before it changes anything.
4. Each package goes from its copy to the pool of its suite, `/srv/hd-repo/pool/<suite>/main`, and is removed from the inbox. Older versions of the same package in that pool are removed. The package `hd-archive-keyring` that `repo-sign` holds goes into each pool that lacks that file, in place of an older one; an inbox with `hd-archive-keyring` stops the update at step 2.
5. For every suite, the `Packages` index is made with `apt-ftparchive`, then the `Release` file with its hashes and a `Valid-Until` 7 days after its `Date`, the time it is signed, which is signed into `InRelease` and `Release.gpg`. They are made in a temporary directory and moved into place together, so clients never see indices without the signed Release that matches them.
6. When `/srv/hd-repo/iso/SHA256SUMS` is there, it is signed with the same subkey into the detached signature `SHA256SUMS.gpg` next to it, written under a new name of `mktemp` in the folder and renamed into place. Without `SHA256SUMS` an old `SHA256SUMS.gpg` is removed.

Without new packages, nothing is snapshotted or moved; the repository is only signed again. Only one update runs at a time; a second one stops with an error, kept apart by the lock file `/var/lib/hd-repo-sign/update.lock`.

It exits with 0 when the repository was updated and signed, 1 when the update stopped on an error, and 2 for a request that is not one.

## Signing again every day
Each `Release` file is valid for 7 days after it is signed. After that, apt refuses it, so someone who sits between a client and the repository cannot keep serving an old, validly signed index to hold back updates without apt noticing.

The repository is signed again every day by `hd-repo-update.timer`, which runs `hd-repo-update.service` at 23:00, away from the nightly build of [hd-buildserver](hd-buildserver.md) at 5:00. The service runs `/usr/lib/hd-repo/update --sign-only` as `repo-sign`. With `Persistent=true`, a day the repository host was off is caught up at the next boot. When an `hd-repo-update` of an upload holds the lock at that moment, the run of the timer fails, which is harmless: that run signs too. The installation enables and starts the timer; a removal masks it, so a reinstall keeps the state the admin gave it.

When the repository is not signed again in time, as when the host is off for more than 7 days, `apt-get update` fails on every client for the HyprDebian source, with an error that its Release file is expired, so `hd-up` and the upgrade jobs fail until the repository is signed again. Sign it by hand, or start the service:
```
ssh repo@repo.example hd-repo-upload update --sign-only
sudo systemctl start hd-repo-update.service
```

## Using the repository
A system in an estate is linked to `https://repo.<domain>/`, or `https://repo-dev.<domain>/`, by its enrolment from a manager, see [hd-manager](hd-manager.md#enrolment): the manager pushes [hd-archive-keyring](hd-archive-keyring.md) with the keyrings of both repositories, and `hd-enrol-system` installs it and writes the apt source and `/etc/apt/apt.conf.d/60hyprdebian-estate`, with which apt trusts only the estate root for both names and checks the CRL file of the Estate CA. `hd-link-repo --dev`, `--no-dev` and `--suite` switch between them afterwards without copying anything, and `Signed-By` names the keyring of the repository the source points at, see [hd-base](hd-base.md#hd-link-repo).

The repository of 2.0 no longer exports a public key for the `hd-link-repo` of 1.x: a system of 1.x gets the keyrings with its enrolment.

## Layout
```
/srv/hd-repo/
  pool/trixie/main/                 the packages of trixie
  pool/unstable/main/               the packages of unstable
  dists/trixie/                     the indices of trixie
  dists/sid/                        the indices of unstable
  dists/stable -> trixie
  dists/unstable -> sid
  iso/                              the live ISO, its SHA256SUMS from update-repo.py --iso
                                    and SHA256SUMS.gpg from hd-repo-update
```

It holds no key. Each directory in `dists` holds `Release`, its signatures `InRelease` and `Release.gpg`, and `main/binary-amd64/Packages(.gz)`.

The suites have their own pools, so a package built for one suite never replaces the one built for the other. Clients may ask for trixie by its codename or as `stable`, and for unstable by its name or as `sid`.

## ZFS
When `/srv/hd-repo` is a ZFS dataset of its own, the update takes a snapshot of it before it adds packages, so an update can be undone with `zfs rollback`. The installation lets `repo-sign` take those snapshots when the dataset already exists, and takes that right from `repo`, which had it before 0.8. When the dataset is made later, allow it by hand:
```
sudo zfs allow -u repo-sign snapshot,mount rpool/hd-repo
```

Those snapshots also keep every live ISO that `update-repo.py --iso` replaced. To keep the ISOs out of them, make `/srv/hd-repo/iso` a dataset of its own, owned by `repo` with the group `repo-sign`, which writes the signature of the checksums there:
```
sudo zfs create rpool/hd-repo/iso
sudo chown repo:repo-sign /srv/hd-repo/iso
sudo chmod 0775 /srv/hd-repo/iso
```

## The signing subkeys
The repository is signed with a signing subkey of 1 year of the primary key of the repository; the primary key lives only in the offline vault and is trusted by the systems through `Signed-By` (BLD-1, [ADR 0007](../adr/0007-repository-key-in-the-vault-with-subkeys.md)). The dev repository has a primary key of its own (BLD-3). The subkeys are in `/var/lib/hd-repo-sign/gnupg`, the gpg home of the signing user `repo-sign`, 0700, without a passphrase so the updates sign without asking. Only `repo-sign` and root can read them: `repo`, the upload account, cannot, and runs no update itself, so a stolen upload account gives no key. An update runs as `repo-sign`, started by `hd-repo-update.socket` or the timer, never by `repo`.

`hd-repo-key` takes them from the offline vault and shows them, see `man hd-repo-key`:
```
sudo hd-repo-key import /mnt/transfer/repo-signing.age
sudo hd-repo-key show
```

`import` takes the export that `hd-ca vault repo-export` wrote on the plain stick, `repo-signing.age` (or `repo-dev-signing.age` on `repo-dev`); `age` asks for the passphrase of that transfer. The export is decrypted in memory: a tar.gz of `keys.pgp`, the public keyring of the repository with the secret signing subkeys, and the package [hd-archive-keyring](hd-archive-keyring.md) of the session; an export of another form, or without the package, is refused. In this order it checks:

1. the package, with `hd-enrol-system check-keyring` of hd-base, against the `hd-archive-keyring` installed on this host, if any: the installed package is the one thing it trusts, see [hd-base](hd-base.md#enrolment);
2. that the subkeys are of one primary key, without the secret of the primary, with a valid signing subkey, and that this primary key is the one of the keyring of this repository in the package;
3. on a host without `hd-archive-keyring`, before its enrolment: it prints the fingerprint of that primary key and asks to type `yes`, after comparing it with the one the vault printed.

It refuses a package older than the one `repo-sign` holds, and another file of the same version; the same file is nothing to add. Then it imports the subkeys, puts a newer package into `/var/lib/hd-repo-sign/keyring/` in place of the one there, and runs a normal `hd-repo-update`, which adds it to the pools of both suites and signs, with a new subkey at once when the subkey that signs changed: the first import on a repository of 1.x, whose indices are still signed with the key of 1.x, and the import of a new subkey after a revocation. A subkey that only waits to take over signs nothing yet. `import` never installs the package on this host: it gets it as every other system does, by a push of the manager or its own upgrade. `show` also prints the version of the package that `repo-sign` holds. See [Offline vault](../HyprDebian/Offline%20vault.md#the-keys-of-the-repositories).

Of the valid subkeys, the oldest that is valid for more than 30 more days signs; when none is, the one valid the longest. A new subkey from the yearly session, made at least 2 months before the old one expires, so takes over by itself 30 days before that, by when the new version of [hd-archive-keyring](hd-archive-keyring.md) with it has reached the systems. A revoked subkey never signs. `show` warns when the subkey that signs expires within 60 days and none takes over.

A rollover:
1. In the vault session, `hd-ca vault repo-subkey` and `hd-ca vault repo-export`, whose export holds the new version of hd-archive-keyring.
2. `sudo hd-repo-key import` of the new export on the repository host, which adds the package to the repository, still signed with the old subkey; the systems take it with their weekly `hd-up`, and the new subkey signs from 30 days before the old one expires.

A stolen subkey: `hd-ca vault repo-revoke` and a new subkey in the same session, and `repo-export`, which also writes the package unencrypted on the plain stick. First `hd-manager push-keyring <deb> all` on the manager installs that package on every system, see [hd-manager](hd-manager.md#push-keyring); then `sudo hd-repo-key import` on the repository host, which signs with the new subkey at once.

Removing the package keeps everything, but masks the timer, the socket, `hd-repo-site.path` and `hd-repo-ssh.path`, and removes the sshd drop-in of `repo`. Purging it removes the users `repo` and `repo-sign` with their homes, the inboxes and the subkeys, and the nginx site, but keeps `/srv/hd-repo`. The subkeys come back from the vault with `hd-repo-key import`.

## HTTPS
nginx serves the repository on port 443 alone, with TLS 1.3 alone, with the server certificate of the role `repo` or `repo-dev`, `/etc/hyprdebian/ca/server/certificate.pem` with its intermediate and `key.pem`, root 0600. Enrolment from a manager installs it and reloads nginx; `hd-cert-renew` of hd-base renews it at 8 weeks of 12 and reloads nginx. Nothing listens on port 80: HTTP is refused at once, not redirected. The repository asks for no client certificate: the installer and the download of the ISO work before enrolment, and a system that is cut off can still download packages, which hold no secrets.

`/usr/lib/hd-repo/hd-repo-site` enables the site while the certificate is there and disables it while it is not, so a repository that is not enrolled yet, as right after the upgrade from 1.x, serves nothing; it also disables the default site of nginx, which listens on port 80, and checks and reloads nginx. The postinst runs it, and `hd-repo-site.path` runs it through `hd-repo-site.service` as soon as enrolment installs the certificate. `hd-harden --ufw` opens port 443 from the local networks and deletes the rules that let port 80 in from anywhere, as the `ufw allow 80/tcp` of a repository of 1.x, see [hd-base](hd-base.md).

## The live ISO
The build server uploads the live ISO with `update-repo.py --iso` to `/srv/hd-repo/iso`, with its `SHA256SUMS`, and every update signs `SHA256SUMS` into `SHA256SUMS.gpg` with the signing subkey. Download both and check them against the keyring of the repository, see [Live cd](../Livecd/Overview.md#downloading):
```
sqv --keyring /usr/share/keyrings/hd-archive-keyring.pgp --signature-file SHA256SUMS.gpg SHA256SUMS
sha256sum -c SHA256SUMS
```

## Files
| Path | Purpose |
| --- | --- |
| `/srv/hd-repo` | The repository, served by nginx, owned by `repo-sign`. |
| `/srv/hd-repo/iso` | The live ISO and its `SHA256SUMS`, uploaded by `update-repo.py --iso`, and `SHA256SUMS.gpg`, signed by the update; owned by `repo`, group `repo-sign`. |
| `/etc/hyprdebian/ca/server` | The server key and certificate that nginx serves with. |
| `/usr/lib/hd-repo/hd-repo-site` | Enables the nginx site while the certificate is there. |
| `/usr/lib/systemd/system/hd-repo-site.path`, `hd-repo-site.service` | Run `hd-repo-site` once the certificate is there. |
| `/usr/bin/hd-repo-upload` | The forced command of `repo`: the steps of `update-repo.py` alone. |
| `/usr/lib/hd-repo/hd-repo-ssh` | Installs the sshd drop-in of `repo` while the anchors are there. |
| `/usr/lib/systemd/system/hd-repo-ssh.path`, `hd-repo-ssh.service` | Run `hd-repo-ssh` once enrolment installs the user KRL. |
| `/usr/share/hd-repo/sshd-upload.conf`, `/etc/ssh/sshd_config.d/20-hd-repo-upload.conf` | The sshd drop-in of `repo`, and where it is installed. |
| `/usr/share/hd-repo/upload-principals` | The one principal `repo` takes, `hd-repo-upload`. |
| `/var/lib/hd-repo` | The home directory of `repo`. |
| `/var/lib/hd-repo/inbox/trixie`, `/var/lib/hd-repo/inbox/unstable` | The inboxes, owned by `repo`, group `repo-sign`, emptied by a successful update. |
| `/var/lib/hd-repo-sign` | The home directory of `repo-sign`, 0700. |
| `/var/lib/hd-repo-sign/gnupg` | The signing subkeys. |
| `/var/lib/hd-repo-sign/keyring` | The package `hd-archive-keyring` of the last `hd-repo-key import`, which every update adds to the pools. |
| `/var/lib/hd-repo-sign/update.lock` | Keeps two updates from running at the same time. |
| `/etc/nginx/sites-available/hd-repo` | The nginx site, a conffile. |
| `/usr/bin/hd-repo-update` | Asks for an update. |
| `/usr/lib/hd-repo/update` | The update, run as `repo-sign`. |
| `/usr/sbin/hd-repo-key` | The signing subkeys: import, show. |
| `/usr/lib/systemd/system/hd-repo-update.socket`, `hd-repo-update@.service` | Run an update that `hd-repo-update` asks for, as `repo-sign`. |
| `/usr/lib/systemd/system/hd-repo-update.service` | Runs the update with `--sign-only` as `repo-sign`. |
| `/usr/lib/systemd/system/hd-repo-update.timer` | Runs `hd-repo-update.service` every day at 23:00. |
| `/etc/hyprdebian/hd-repo/gnupg` | The key of 1.x, root 0700 after the upgrade; delete it once every system is enrolled. |
