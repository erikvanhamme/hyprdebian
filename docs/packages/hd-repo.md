## Introduction
The package `hd-repo` turns a Debian or hyprdebian system into the hyprdebian package repository. It holds packages that are not in Debian, for the suites `trixie` and `unstable`, signs them, and serves them over HTTPS on port 443 with nginx, with the live ISO under `/iso/`. It only hosts packages; they are built elsewhere.

Installing the package sets everything up:
- the user `repo`, which uploads packages and maintains the repository;
- an inbox per suite in `/var/lib/hd-repo/inbox`;
- the repository in `/srv/hd-repo`;
- the signing key in `/etc/hyprdebian/hd-repo/gnupg`, generated on the first installation when there is none;
- the nginx site `/etc/nginx/sites-available/hd-repo`, which serves `/srv/hd-repo` on port 443 alone, with TLS 1.3 alone, once the server certificate of the role is there, see [HTTPS](#https); the default site of nginx, on port 80, is disabled;
- `hd-repo-update.timer`, which signs the repository again every day at 23:00, see [Signing again every day](#signing-again-every-day);
- `hd-repo-site.path`, which enables the nginx site as soon as enrolment installs the server certificate.

The first, empty indices of both suites are made and signed during the installation, so the repository works as soon as the installation is done. An upgrade from a version before 0.5 removes the public key `/srv/hd-repo/hyprdebian-archive-keyring.pgp` from the web root: the key is now in `/var/lib/hd-repo`, where systems copy it over ssh.

The package comes with two man pages: `man hd-repo` describes the repository and how to use it, `man hd-repo-update` the command that updates it.

## Building the package
The package is built from `packages/hd-repo` in this repository:
```
cd packages/hd-repo
make deb
```

This builds `build/hd-repo_<version>_all.deb`, with the version from `version.json`. Raise the version there for every package that is handed out. It depends on `nginx`, `gnupg`, `apt-utils` and `passwd`, and recommends `openssh-server`. Install it with:
```
sudo apt install ./build/hd-repo_<version>_all.deb
```

The files involved are:
```
packages/hd-repo/Makefile
packages/hd-repo/version.json
packages/hd-repo/hd-repo-update
packages/hd-repo/hd-repo-update.service
packages/hd-repo/hd-repo-update.timer
packages/hd-repo/hd-repo-site
packages/hd-repo/hd-repo-site.path
packages/hd-repo/hd-repo-site.service
packages/hd-repo/deb/control
packages/hd-repo/deb/postinst
packages/hd-repo/deb/prerm
packages/hd-repo/deb/postrm
packages/hd-repo/deb/etc/nginx/sites-available/hd-repo
packages/hd-repo/man/hd-repo.7
packages/hd-repo/man/hd-repo-update.1
packages/hd-repo/tests/test_repo.py
```

`make test` runs the tests in `tests/`: the signature of `iso/SHA256SUMS` by `hd-repo-update`, checked with `sqv` as a download checks it, on a copy of `hd-repo-update` whose paths lie in a temporary folder, with a key made there; the nginx site, on 443 alone with TLS 1.3 alone and without client certificates; and the order of the steps of `update-repo.py`. They need `gpg`, `sqv` and `apt-ftparchive` (apt-utils), and skip the signature without them.

## Setting up
`repo` logs in with ssh using a key; it has no password. Add the public keys of the people who may upload packages to `/var/lib/hd-repo/.ssh/authorized_keys`, owned by `repo` with mode 0600:
```
sudo install -o repo -g repo -m 0600 id_ed25519.pub \
    /var/lib/hd-repo/.ssh/authorized_keys
```

The SSH server is recommended, not required, by `hd-repo`; install `openssh-server` when it is missing. Systems also need it to link to the repository: they copy the public key over ssh, see [Using the repository](#using-the-repository).

## Adding packages
Copy the packages to the inbox of their suite, then run `hd-repo-update` as `repo`:
```
scp foo_1.0_amd64.deb repo@repo.example:inbox/unstable/
ssh repo@repo.example hd-repo-update
```

The inboxes are `inbox/trixie` and `inbox/unstable` in the home directory of `repo`. A package built for trixie goes in the first, one built for unstable in the second; a package that fits both is copied to both.

`hd-repo-update` checks every package in the inboxes, moves them into the pool of their suite, replacing older versions of the same package, and makes and signs the indices. A package that is not valid, or not for amd64 or all, stops the update before anything changes.

### The HyprDebian packages
From the root of this repository:
```
make update-repo
```

This builds every package into `build/`, then runs `update-repo/update-repo.py` with every package there, also the kernels that `make kernel` built, see [hd-kernel](hd-kernel.md). Each package goes to the suites of its folder: `build/both` to trixie and unstable, `build/trixie` and `build/unstable` to one. update-repo.py asks for the host name of the repository, `repo` by default, shows the packages of each suite and asks for a go-ahead. It then copies each package to the inboxes of its suites, `inbox/trixie`, `inbox/unstable` or both, and runs `hd-repo-update` for the suites that got packages there, all as `repo` over ssh, so your ssh key must be in the `authorized_keys` of `repo`.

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
- `--iso <path>` also uploads the live ISO to `/srv/hd-repo/iso`, where it can be downloaded from `https://repo.<domain>/iso/`. It is copied under a temporary name, checked against its sha256 on the repository and only then renamed into place, with a `SHA256SUMS` next to it. `hd-repo-update` runs after it, with `--sign-only` when there are no packages, and signs `SHA256SUMS` into `SHA256SUMS.gpg`, see [The live ISO](#the-live-iso).

### Emptying the repository
From the root of this repository:
```
make clean-repo
```

This runs `update-repo.py --clean`, which asks for the host name of the repository, shows how many packages each suite has and asks to type the host name again. Then it removes every package from the pools and the inboxes and everything in `/srv/hd-repo/iso`, and runs `hd-repo-update`, which signs the empty indices. The signing key stays, so the clients stay linked and only find no packages; nothing is removed from them. Use it to start a repository over, such as the dev repository before you fill it again with `make update-repo`.

`hd-repo-update` only takes a ZFS snapshot when it adds packages, so emptying takes none. To be able to undo it, take one first:
```
ssh repo@repo.example /usr/sbin/zfs snapshot rpool/hd-repo@before-clean
```

`--clean` takes no packages, `--iso` or `--only-new`. With `--host` it does not ask for the host name, but it always asks to type it again, also with `--yes`.

## hd-repo-update
```
hd-repo-update [suite...]
hd-repo-update --sign-only
```

`hd-repo-update` adds the packages in the inboxes to the repository in `/srv/hd-repo`, then makes the indices of every suite and signs them.

Without arguments, it takes the packages from the inboxes of all suites, `/var/lib/hd-repo/inbox/trixie` and `/var/lib/hd-repo/inbox/unstable`. With arguments, only from the inboxes of the suites named, `trixie` or `unstable`. The indices of all suites are made and signed again either way. With `--sign-only`, which takes no suites, it leaves the inboxes and the pool alone, takes no snapshot, and only makes and signs the indices of all suites again; `hd-repo-update.timer` runs it every day.

Run it as the user `repo`, without sudo: the repository and the key belong to that user.

An update goes through these steps:
1. Every package in the inboxes is checked first. A file that is not a package, or a package that is not for amd64 or all, stops the update, and the repository and the inboxes stay as they were.
2. When there are packages and `/srv/hd-repo` is a ZFS dataset of its own, a snapshot `<dataset>@hd-repo-update-<date>-<time>` is taken, so the update can be undone with `zfs rollback`. When the snapshot fails, the update stops before it changes anything.
3. Each package is moved from its inbox to the pool of its suite, `/srv/hd-repo/pool/<suite>/main`. Older versions of the same package in that pool are removed.
4. For every suite, the `Packages` index is made with `apt-ftparchive`, then the `Release` file with its hashes and a `Valid-Until` 7 days after its `Date`, the time it is signed, which is signed into `InRelease` and `Release.gpg`. They are made in a temporary directory and moved into place together, so clients never see indices without the signed Release that matches them.
5. When `/srv/hd-repo/iso/SHA256SUMS` is there, it is signed with the same key into the detached signature `SHA256SUMS.gpg` next to it, made in the temporary directory and moved into place. Without `SHA256SUMS` an old `SHA256SUMS.gpg` is removed.
6. The public key is exported to `/var/lib/hd-repo/hyprdebian-archive-keyring.pgp`, mode 0644, outside the web root, where systems copy it with scp.

Without new packages, nothing is snapshotted or moved; the repository is only signed again. Only one `hd-repo-update` runs at a time; a second one stops with an error, kept apart by the lock file `/var/lib/hd-repo/update.lock`.

It exits with 0 when the repository was updated and signed, and with 1 when the update stopped on an error.

## Signing again every day
Each `Release` file is valid for 7 days after it is signed. After that, apt refuses it, so someone who sits between a client and the repository cannot keep serving an old, validly signed index to hold back updates without apt noticing.

The repository is signed again every day by `hd-repo-update.timer`, which runs `hd-repo-update.service` at 23:00, away from the nightly build of [hd-buildserver](hd-buildserver.md) at 5:00. The service runs `hd-repo-update --sign-only` as `repo`. With `Persistent=true`, a day the repository host was off is caught up at the next boot. When an `hd-repo-update` of an upload holds the lock at that moment, the run of the timer fails, which is harmless: that run signs too. The installation enables and starts the timer; a removal masks it, so a reinstall keeps the state the admin gave it.

When the repository is not signed again in time, as when the host is off for more than 7 days, `apt-get update` fails on every client for the HyprDebian source, with an error that its Release file is expired, so `hd-up` and the upgrade jobs fail until the repository is signed again. Sign it by hand, or start the service:
```
ssh repo@repo.example hd-repo-update --sign-only
sudo systemctl start hd-repo-update.service
```

## Using the repository
A system in an estate is linked to `https://repo.<domain>/`, or `https://repo-dev.<domain>/`, by its enrolment from a manager, see [hd-manager](hd-manager.md#enrolment): the manager pushes the keyring, and `hd-enrol-system` writes the apt source and `/etc/apt/apt.conf.d/60hyprdebian-estate`, with which apt trusts only the estate root for both names and checks the CRL file of the Estate CA. `hd-link-repo --dev`, `--no-dev` and `--suite` switch between them afterwards without copying anything, see [hd-base](hd-base.md#hd-link-repo).

Without the anchors of an estate, as on 1.x, a client needs the public key and an apt source. Copy the key from the repository host with scp, from `/var/lib/hd-repo`, where `hd-repo-update` exports it; nginx does not serve it:
```
scp you@repo.example:/var/lib/hd-repo/hyprdebian-archive-keyring.pgp .
sudo install -m 0644 hyprdebian-archive-keyring.pgp \
    /usr/share/keyrings/hyprdebian-archive-keyring.pgp
```

and add `/etc/apt/sources.list.d/hyprdebian.sources`:
```
Types: deb
URIs: https://repo.example/
Suites: unstable
Components: main
Signed-By: /usr/share/keyrings/hyprdebian-archive-keyring.pgp
Architectures: amd64
```

For trixie, set `Suites` to `trixie`. On a HyprDebian system, `hd-link-repo` of `hd-base` does both: `sudo hd-link-repo http://repo.example/ --suite unstable` copies the key with scp as the user who ran sudo, logging in under the same name on the host of the URL, so that user needs an ssh login there; see [hd-base](hd-base.md#hd-link-repo).

The trust in the key rests on that ssh login and on the host key of the repository in the `known_hosts` of the user, not on the network: someone who can change the traffic cannot hand a client a key of their own. Systems linked before hd-base 1.136 downloaded the key over HTTP and keep that key until `sudo hd-link-repo <url>` is run on them once; nothing migrates them.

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

The public key is not in it: it is `/var/lib/hd-repo/hyprdebian-archive-keyring.pgp`. Each directory in `dists` holds `Release`, its signatures `InRelease` and `Release.gpg`, and `main/binary-amd64/Packages(.gz)`.

The suites have their own pools, so a package built for one suite never replaces the one built for the other. Clients may ask for trixie by its codename or as `stable`, and for unstable by its name or as `sid`.

## ZFS
When `/srv/hd-repo` is a ZFS dataset of its own, `hd-repo-update` takes a snapshot of it before it adds packages, so an update can be undone with `zfs rollback`. The installation lets `repo` take those snapshots when the dataset already exists. When the dataset is made later, allow it by hand:
```
sudo zfs allow -u repo snapshot,mount rpool/hd-repo
```

Those snapshots also keep every live ISO that `update-repo.py --iso` replaced. To keep the ISOs out of them, make `/srv/hd-repo/iso` a dataset of its own, owned by `repo`:
```
sudo zfs create rpool/hd-repo/iso
sudo chown repo:repo /srv/hd-repo/iso
```

## The signing key
Every client trusts the key in `/etc/hyprdebian/hd-repo/gnupg`. It has no passphrase, so updates can sign without asking for one. Back it up: there is no rollover to another key. A new key means a new repository: `apt update` fails on every client until it is linked again with `sudo hd-link-repo <url>`, which copies the new public key, as in [Using the repository](#using-the-repository).

Removing the package keeps everything, but masks the timer and `hd-repo-site.path`. Purging it removes the user `repo`, its home directory with the inboxes and the exported public key, and the nginx site, but keeps `/srv/hd-repo` and the key, so a new installation takes them over and exports the public key again.

## HTTPS
nginx serves the repository on port 443 alone, with TLS 1.3 alone, with the server certificate of the role `repo` or `repo-dev`, `/etc/hyprdebian/ca/server/certificate.pem` with its intermediate and `key.pem`, root 0600. Enrolment from a manager installs it and reloads nginx; `hd-cert-renew` of hd-base renews it at 8 weeks of 12 and reloads nginx. Nothing listens on port 80: HTTP is refused at once, not redirected. The repository asks for no client certificate: the installer and the download of the ISO work before enrolment, and a system that is cut off can still download packages, which hold no secrets.

`/usr/lib/hd-repo/hd-repo-site` enables the site while the certificate is there and disables it while it is not, so a repository that is not enrolled yet, as right after the upgrade from 1.x, serves nothing; it also disables the default site of nginx, which listens on port 80, and checks and reloads nginx. The postinst runs it, and `hd-repo-site.path` runs it through `hd-repo-site.service` as soon as enrolment installs the certificate. `hd-harden --ufw` opens port 443 from the local networks and deletes the rules that let port 80 in from anywhere, as the `ufw allow 80/tcp` of a repository of 1.x, see [hd-base](hd-base.md).

## The live ISO
The build server uploads the live ISO with `update-repo.py --iso` to `/srv/hd-repo/iso`, with its `SHA256SUMS`, and `hd-repo-update` signs `SHA256SUMS` into `SHA256SUMS.gpg` with the repository key at every run. Download both and check them against the keyring of the repository, see [Live cd](../Livecd/Overview.md#downloading):
```
sqv --keyring /usr/share/keyrings/hyprdebian-archive-keyring.pgp --signature-file SHA256SUMS.gpg SHA256SUMS
sha256sum -c SHA256SUMS
```

## Files
| Path | Purpose |
| --- | --- |
| `/srv/hd-repo` | The repository, served by nginx. |
| `/srv/hd-repo/iso` | The live ISO and its `SHA256SUMS`, uploaded by `update-repo.py --iso`, and `SHA256SUMS.gpg`, signed by `hd-repo-update`. |
| `/etc/hyprdebian/ca/server` | The server key and certificate that nginx serves with. |
| `/usr/lib/hd-repo/hd-repo-site` | Enables the nginx site while the certificate is there. |
| `/usr/lib/systemd/system/hd-repo-site.path`, `hd-repo-site.service` | Run `hd-repo-site` once the certificate is there. |
| `/var/lib/hd-repo` | The home directory of `repo`. |
| `/var/lib/hd-repo/hyprdebian-archive-keyring.pgp` | The public key, which systems copy with scp. |
| `/var/lib/hd-repo/inbox/trixie`, `/var/lib/hd-repo/inbox/unstable` | The inboxes, emptied by a successful update. |
| `/var/lib/hd-repo/update.lock` | Keeps two updates from running at the same time. |
| `/etc/hyprdebian/hd-repo/gnupg` | The signing key. |
| `/etc/nginx/sites-available/hd-repo` | The nginx site, a conffile. |
| `/usr/bin/hd-repo-update` | Updates the repository. |
| `/usr/lib/systemd/system/hd-repo-update.service` | Runs `hd-repo-update --sign-only` as `repo`. |
| `/usr/lib/systemd/system/hd-repo-update.timer` | Runs `hd-repo-update.service` every day at 23:00. |
