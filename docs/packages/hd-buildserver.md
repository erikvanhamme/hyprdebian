## Introduction
The package `hd-buildserver` turns a HyprDebian system into the build server of HyprDebian. Every night it checks the git repository and the kernel and ZFS of Debian, and when the branch has moved since the last build, or Debian has a new kernel or ZFS for [hd-kernel](hd-kernel.md), it builds every package and the live ISO in a clean build environment and updates a package repository of [hd-repo](hd-repo.md) with them. Only the packages that are not in the repository yet are uploaded. It only builds a head that is signed by an ssh key of the owner, see [Signed commits](#signed-commits).

Installing the package sets everything up:
- the default settings, in the key `hd-buildserver` of `/etc/hyprdebian/config.json`, when there are none yet: the git repository on GitHub, the branch `main` and the package repository `repo`;
- the user `hd-buildserver`, in the group `docker`, with its home directory `/var/lib/hd-buildserver`;
- its ssh key, `/var/lib/hd-buildserver/.ssh/id_ed25519`, when there is none yet, for a repository of 1.x; the enrolment of the build server replaces it with the upload key and its certificate, see [Uploads](#uploads);
- the directory `/etc/hyprdebian/hd-buildserver` for the allowed signers file, which the owner writes;
- `hd-buildserver.timer`, which is enabled and started.

The package comes with the man page `man hd-buildserver`.

## Building the package
The package is built from `packages/hd-buildserver` in this repository:
```
cd packages/hd-buildserver
make deb
```

This builds `build/hd-buildserver_<version>_all.deb`, with the version from `version.json`. Raise the version there for every package that is handed out. It depends on `python3`, `git`, `make`, `openssh-client`, `passwd`, `systemd`, `hd-docker` and `hd-base`. Install it with:
```
sudo apt install ./build/hd-buildserver_<version>_all.deb
```

`make test` runs the tests in `tests/`, which need Python, git and `ssh-keygen` only. They build local git repositories with throwaway ssh keys and check the signature and the descent of the head, also with a `.git/config` in the checkout that names another program or allowed signers file, and that `--force` and a night on which only the kernel sources moved skip no check. They also check the ssh config that a run writes, with `ssh -G` together with the ssh config of the estate: a host of the estate domain is never taken on first use, any other host is.

The files involved are:
```
packages/hd-buildserver/Makefile
packages/hd-buildserver/version.json
packages/hd-buildserver/hd-buildserver
packages/hd-buildserver/defaults.json
packages/hd-buildserver/hd-buildserver.service
packages/hd-buildserver/hd-buildserver.timer
packages/hd-buildserver/deb/control
packages/hd-buildserver/deb/postinst
packages/hd-buildserver/deb/prerm
packages/hd-buildserver/deb/postrm
packages/hd-buildserver/man/hd-buildserver.8
packages/hd-buildserver/tests/test_verify.py
buildenv/Dockerfile
buildenv/buildenv.mk
```

## Setting up
Enrol the build server from a manager, see [hd-manager](hd-manager.md#enrolment):
```
hd-manager enrol build
```

With hd-buildserver installed, the system has the role `buildserver`, and its enrolment makes a new upload key for `hd-buildserver` with a certificate for the uploads, see [Uploads](#uploads); nothing goes into an `authorized_keys`. A repository of 1.x, which is not enrolled, takes the key that the installation made and printed instead: add it to the `authorized_keys` of the user `repo` there, see [hd-repo](hd-repo.md#setting-up):
```
sudo cat /var/lib/hd-buildserver/.ssh/id_ed25519.pub
```

Write the allowed signers file, see [Signed commits](#signed-commits). Then set the host name of the package repository, when it is not `repo`, and try a build:
```
sudo hd-config-update hd-buildserver '{"repo": "repo.example"}'
sudo systemctl start hd-buildserver.service
journalctl -fu hd-buildserver.service
```

The first build takes long: it pulls the images and compiles every package from its sources.

## Signed commits
Everything the build server builds is signed with the signing subkey of the repository and installed as root on every system of the estate, by `hd-up` or an upgrade job. So it only builds a head that the owner signed: whoever can push to the branch on GitHub, with a stolen token or a taken-over account, cannot get code onto the systems without the signing key of the owner.

Before it checks anything out, `hd-buildserver` checks the head of the branch:
- It must be signed with an ssh key of the allowed signers file, `/etc/hyprdebian/hd-buildserver/allowed_signers` unless the setting `allowed_signers` names another, checked with `git verify-commit`. The signature of the head covers its tree and all commits before it, so the commits before it need no signature of their own. The settings of the check are given to git on its command line, `-c gpg.format=ssh -c gpg.ssh.allowedSignersFile=<file> -c gpg.ssh.program=ssh-keygen`, and never read from the checkout, whose `.git/config` the build container can write.
- It must be the commit of the last build, in `/var/lib/hd-buildserver/last-built`, or descend from it (`git merge-base --is-ancestor`), so an older signed commit pushed in its place with a force-push is not built again. Without a last build, any signed head passes.

The checks fail closed: when the allowed signers file is missing, has no signers, is not owned by root or can be written by others, when the head has no signature or one of a key that is not in the file, or when it does not descend from the last build, `hd-buildserver` stops with an error, builds and uploads nothing and leaves the last build as it was. `--force` skips neither check, and a night on which only the kernel sources moved runs them too.

An upgrade to this version without the allowed signers file stops the nightly builds until the file is there.

### Commit signing keys
The owner signs every commit with a commit signing key of the machine the commit is made on (BLD-8): one Ed25519 key per machine the owner commits from, made there, with a passphrase, used for nothing but commits. It is not the key the owner logs in or uploads with: those are the FIDO2 keys with their certificates, and the old ssh key of the owner (K15) neither signs commits nor uploads any more (BLD-9). On each such machine:
```
ssh-keygen -t ed25519 -C "commits@$(hostname)" -f ~/.ssh/commit-signing
git config --global gpg.format ssh
git config --global user.signingkey ~/.ssh/commit-signing.pub
git config --global commit.gpgsign true
```

Unlock it once per session in ssh-agent, so the commits do not ask for the passphrase each time:
```
ssh-add ~/.ssh/commit-signing
```

`git log --show-signature -1` shows the signature of the last commit.

`main` only moves by fast-forwards pushed from the dev machine. A merge in the web UI of GitHub, a pull request merged there or a commit made there is signed by GitHub, not by the owner, and fails the check, so the build server stops until a signed commit of the owner is the head again.

### The allowed signers file
The build server takes the keys it trusts from the allowed signers file, in the format of `gpg.ssh.allowedSignersFile` of git (see `ALLOWED SIGNERS` in `ssh-keygen(1)`): a line per key, with the email address of the committer, then the public key. Write it as root, with the commit signing key of each machine, one line each:
```
echo "owner@example.org $(cat commit-signing.pub)" | sudo tee -a /etc/hyprdebian/hd-buildserver/allowed_signers
sudo chmod 0644 /etc/hyprdebian/hd-buildserver/allowed_signers
```

The email address is the `user.email` of the commits. Lines that are empty or start with `#` are skipped; a file with no other line counts as empty. It is kept by hand and trusts no CA: one line for the commit signing key of each machine the owner commits from, added when that machine gets its key.

When a machine is lost or stolen, remove its line. The build server checks the head alone, so that invalidates nothing that was built: the packages in the repository stay, and only a head signed with that key is no longer built; the next head signed on another machine is.

## A build
`hd-buildserver` runs these steps:
1. It updates the checkout in `/var/lib/hd-buildserver/checkout` from the git repository with `git fetch`, and clones it the first time. It checks the head of the branch, see [Signed commits](#signed-commits), and stops when it does not pass. Then it checks out the head and removes everything git does not track with `git clean -fdx`, also the downloads and the compiled releases that earlier builds left in `build/`, so every build starts from the sources alone.
2. It asks `make sources` of `packages/hd-kernel` for the versions of the source packages `linux` and `zfs-linux` in each suite, which the kernels of [hd-kernel](hd-kernel.md) are built of. This starts a container of each suite, which looks them up in its apt sources.
3. When the commit and those versions are those of the last build, in `/var/lib/hd-buildserver/last-built`, it stops there. A night on which only Debian has a new kernel or ZFS builds too, so their security updates reach the repository the next morning.
4. Otherwise it builds the build image `hd-build:trixie` of `buildenv/Dockerfile` of the checkout, pulling `debian:trixie` first, removes the build images that the new one replaced, and runs `make iso kernel` in a container of it, which builds every package, the kernels of hd-kernel, which `make all` leaves out, and the live ISO, with the kernels in it. The kernels come from the cache in `/var/lib/hd-buildserver/hd-kernel` when they were built of the same versions before, and are built in `/var/lib/hd-buildserver/kernel-work` otherwise, see [The kernel cache](#the-kernel-cache).
5. It runs `update-repo/update-repo.py` of the checkout with `--host <repo> --yes --only-new --iso livecd/out/hyprdebian-live-amd64.iso`, which uploads the packages that are not in the repository yet and the ISO, see [hd-repo](hd-repo.md#the-hyprdebian-packages). Then it stores the commit and the versions as the last build.

A build that fails leaves the last build as it was, so the next night tries the same commit again. Only one build runs at a time.

A kernel that Debian has before its ZFS supports it does not fail the build: the kernel of that suite is built of the newest `linux` of the suite that ZFS supports, from snapshot.debian.org, and `make sources` gives that version, so a new upload of that series, and the end of the fallback, build too. When there is no such `linux`, the kernel of that suite is not built, the repository keeps its last one, and everything else is built and uploaded, see [A kernel newer than ZFS](hd-kernel.md#a-kernel-newer-than-zfs). The versions of `linux` and `zfs-linux` are stored as built all the same, so the suite is built once Debian has a new `zfs-linux` or `linux` for it.

Packages of a version that is already in the repository are never uploaded again: a commit that changes a package without raising its version only reaches the repository with the next raise. The ISO is uploaded with every build.

### The kernel cache
Building the kernels of [hd-kernel](hd-kernel.md) takes long, about half an hour per suite on a recent machine and more on an older one, and every build signs them with a key of its own. So a build passes `HD_KERNEL_CACHE=/var/lib/hd-buildserver/hd-kernel` to `make kernel`: `make deb` of hd-kernel copies the packages of a suite from there when they were built of the same versions of `linux`, `zfs-linux` and hd-kernel, and stores every new build there, in place of the one before. A commit that does not touch the kernel then does not build it again. The cache is outside the checkout, so `git clean` leaves it; removing it makes the next build compile the kernels again.

A build passes `HD_KERNEL_WORK=/var/lib/hd-buildserver/kernel-work` too, outside the checkout, so `git clean` leaves the sources, the kernel trees and the ccache, and the next build only compiles what changed. That takes about 30 GB of disk per suite, plus the ccache. The compilers need memory: the container of each suite gets 5/8 GB per core.

### The build environment
The build server builds as a computer you develop on does, with the build images of `buildenv/Dockerfile`, one per suite: `hd-build:trixie` and `hd-build:unstable`, see [One build image per suite](../adr/0002-one-build-image-per-suite.md). The Dockerfile is in the git repository, not in the package, so a new package brings its build dependencies along: add them to the Dockerfile in the same change, see [Build requirements](../HyprDebian/Build%20requirements.md).

`make iso kernel` runs in a container of `hd-build:trixie`, which has the docker client. Every build that compiles starts a container of the build image of its suite through `buildenv/buildenv.mk`, with the docker socket of the host, so those containers run next to the build container, not in it. The checkout, the kernel cache and the kernel work are at the same paths in the build container as on the host, so the paths those builds hand to docker are right. With the docker socket, the build can do anything on the build server that root can: code in the checkout is root on the build server. The check of the signature of the head is what keeps code the owner did not sign out of it, see [Signed commits](#signed-commits).

Every image build pulls the image of its suite and then removes the build images that the new one replaced, by the label `org.hyprdebian.image=hd-build`. docker keeps the layers, so a build only installs packages again when the image of the suite or the Dockerfile has changed.

## The timer
`hd-buildserver.timer` runs `hd-buildserver.service` every night at 5:00, after the backups of the virtual machines of `hd-backup-vms.timer` at 3:30 and the upgrade of `hd-up.timer` on Tuesday at 4:30, and catches up on a night the system was off. The service runs `hd-buildserver` as the user `hd-buildserver`, and stops a build after 12 hours. The timer is enabled on the first installation, by its preset, see [hd-base](hd-base.md#services); after that, it stays as the admin left it. To stop the nightly builds:
```
sudo systemctl disable --now hd-buildserver.timer
```

When a build fails, `hd-buildserver.service` fails, and the output of the build is in the journal:
```
journalctl -u hd-buildserver.service
```

## Settings
The settings are the key `hd-buildserver` of `/etc/hyprdebian/config.json`. The installation stores the defaults there, from `/usr/share/hd-buildserver/defaults.json`, when the key is missing; a setting that is missing from the key has its default value. The next build uses a change.

| Key | Default | |
| --- | --- | --- |
| `git` | `"https://github.com/erikvanhamme/hyprdebian.git"` | The URL of the git repository. |
| `branch` | `"main"` | The branch to build. |
| `repo` | `"repo"` | The host name of the package repository. |
| `allowed_signers` | `"/etc/hyprdebian/hd-buildserver/allowed_signers"` | The allowed signers file with the ssh keys whose signed commits are built, an absolute path. |

```
sudo hd-config-update hd-buildserver '{"repo": "repo.example"}'
```

## Uploads
The uploads log in as `repo` on the package repository with the upload key `/var/lib/hd-buildserver/.ssh/id_ed25519`, which has no passphrase, and its certificate `id_ed25519-cert.pub`, which ssh takes by itself (BLD-6). The enrolment of the build server makes them, with the role `buildserver`: an ssh user certificate of the user CA of the estate whose only principal is `hd-repo-upload`, valid for 12 weeks, which `hd-cert-renew` of [hd-base](hd-base.md) renews at 8 weeks, keeping the key. A cut-off of the build server revokes it. On the repository, `repo` takes only such certificates, and every login runs the forced command `hd-repo-upload`, which allows the steps of `update-repo.py` alone, see [hd-repo](hd-repo.md#uploads).

When the certificate has expired, as after a long time without a renewal, the upload fails and the build does not count as the last build, so the next night builds and uploads again, with the certificate that `hd-cert-renew` renewed in the meantime.

Before each run, `hd-buildserver` writes the ssh config `/var/lib/hd-buildserver/.ssh/config`, from the estate domain of the key `hd-network` of `/etc/hyprdebian/config.json`; changes to it by hand do not last. Nobody answers ssh at night, so it has `BatchMode yes`: a build that cannot log in fails instead of waiting for a password. A host outside the estate, such as GitHub for a git repository over ssh, is taken on first use with `StrictHostKeyChecking accept-new`. A host of the estate, `*.<domain>`, is not (SSH-3): ssh reads this file first and takes the first value it finds, so it sets `StrictHostKeyChecking` only for the other hosts, in a `Match final` block, and a host of the estate gets the `StrictHostKeyChecking yes` of the ssh config of the estate in hd-base, which trusts its host key only through the host CA. Without a domain, every host is taken on first use, as in 1.x. A git repository that needs a login over ssh takes the same key.

## hd-buildserver
```
hd-buildserver [--force]
```

Run it as `hd-buildserver`, easiest by starting the service. With `--force`, it builds and uploads also when neither the branch nor the kernel sources have moved; the head is still checked, see [Signed commits](#signed-commits):
```
sudo runuser -u hd-buildserver -- hd-buildserver --force
```

It exits with 0 when the build was uploaded or there was nothing to build, 1 on an error and 2 on wrong arguments.

## Removing the package
Removing the package stops the timer and keeps the settings, the user, the checkout and the ssh key. Purging it also removes the key `hd-buildserver` of `/etc/hyprdebian/config.json`, `/etc/hyprdebian/hd-buildserver` with the allowed signers file, the user `hd-buildserver` and `/var/lib/hd-buildserver`, with the checkout, the kernel cache and the ssh key. The docker images stay; `docker image prune -a` removes them.

## Files
| Path | Purpose |
| --- | --- |
| `/usr/bin/hd-buildserver` | Builds and uploads. |
| `/usr/lib/systemd/system/hd-buildserver.service` | Runs `hd-buildserver` as `hd-buildserver`. |
| `/usr/lib/systemd/system/hd-buildserver.timer` | Runs the service every night. |
| `/usr/share/hd-buildserver/defaults.json` | The default settings. |
| `/etc/hyprdebian/config.json` | The settings, in the key `hd-buildserver`. |
| `/etc/hyprdebian/hd-buildserver/allowed_signers` | The ssh keys whose signed commits are built. |
| `/var/lib/hd-buildserver/checkout` | The checkout of the git repository. |
| `/var/lib/hd-buildserver/last-built` | The commit and the kernel sources of the last build that was uploaded, as JSON. |
| `/var/lib/hd-buildserver/hd-kernel` | The packages of hd-kernel of the last build of each suite. |
| `/var/lib/hd-buildserver/kernel-work` | The work of the kernel builds: the sources of each suite, the kernel trees and the ccache. |
| `/var/lib/hd-buildserver/build.lock` | Keeps two builds from running at the same time. |
| `/var/lib/hd-buildserver/.ssh` | The upload key, its certificate and the ssh config that every run writes. |
