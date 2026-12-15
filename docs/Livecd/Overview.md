## Introduction
HyprDebian has its own live ISO. It is a small Debian trixie live system to install HyprDebian from, on the console or over ssh.

The live cd contains:
- A text console, no desktop. The live user `user` is logged in on the console automatically, and has sudo.
- The package `hd-installer`, built from this repository, and the tools it runs on the live system: debootstrap, dosfstools, gdisk, mdadm, parted, and openssl, with which `hd-installer` takes the clock from `deb.debian.org` over https.
- ca-certificates, the public CAs that the https connections to the Debian mirrors are checked against.
- The tools of a session of the offline vault of the Estate CA, see [Offline vault](../HyprDebian/Offline%20vault.md): the command `hd-ca`, whose files `build.sh` unpacks from the package hd-ca without installing it, as it depends on hd-base, which has no place on the live system; cryptsetup (`cryptsetup-bin`) and e2fsprogs for the LUKS2 sticks; openssl and ssh-keygen (`openssh-client`) for the keys of the Estate CA; gpg and gpg-agent for the OpenPGP keys of the repositories; age for the exports for `ca` and the repository hosts and for the paper copy, qrencode and zbarimg (`zbar-tools`) for the paper copy. The ISO holds no key: the keys are on the sticks.
- A local repository in `/srv/hyprdebian/repo` with every package built from this repository, in the suites of the `deploy.json` of its package directory. The kernels of [hd-kernel](../packages/hd-kernel.md), [hd-kernel-vm](../packages/hd-kernel-vm.md), [hd-kernel-server](../packages/hd-kernel-server.md) and [hd-kernel-desktop](../packages/hd-kernel-desktop.md) are in it too, each in the suite it is built for, without their headers. `hd-installer` installs the hd-* packages and the kernel from it, so an installation needs no HyprDebian repository. The Debian packages still come from the Debian mirrors, over https.
- ZFS support. The ZFS kernel module is built with DKMS while the ISO is built and is loaded at boot. DKMS signs it with a key pair of its own, its MOK, which it makes on the first build; the private key `/var/lib/dkms/mok.key` is removed after the build, so it is not in every copy of the ISO. An installed system builds its modules itself and keeps its own MOK.
- An ssh server, started at boot, which allows logging in with a password, so the installation can also be done from another machine.
- NetworkManager. Wired networks come up by themselves, `nmtui` sets up wifi.
- gpm, so the mouse works on the console for copy and paste.
- The firmware of Debian's non-free-firmware area, for wifi and other hardware.

Recommended packages are left out to keep the ISO small, so the package lists name everything the live system needs.

## Building
The ISO is built with live-build, in a container of `hd-build:trixie`, the build image of trixie from `buildenv/Dockerfile`, so live-build and its dependencies stay off the desktop system, see [ADR 0002](../adr/0002-one-build-image-per-suite.md). From the root of the repository:
```
make iso
```

live-build fetches Debian from `https://deb.debian.org/debian/` and `https://security.debian.org/debian-security/` only, with every `--mirror-*` option of `lb config` set to them, so the build and the apt sources of the live system use no plain http. debootstrap includes `ca-certificates`, so apt in the chroot can check the mirrors before its first fetch.

This builds every package and the kernels into `build/` first, as `make all` and `make kernel` do, then hands them to `livecd/Makefile` in `DEBS`, each with the suites of its folder there: `build/both` for trixie and unstable, `build/trixie` or `build/unstable` for one. The headers of the kernels are left out. `make -C livecd iso` alone stops with an error, as it has no packages.

The finished ISO is written to:
```
livecd/out/hyprdebian-live-amd64.iso
```

`make -C livecd clean` removes `livecd/out`.

### Downloading
The build server builds the ISO of `main` every night it has moved and puts it on the package repository, see [hd-buildserver](../packages/hd-buildserver.md). Every `hd-repo-update` signs its checksums with the signing subkey of the repository, see [hd-repo](../packages/hd-repo.md#the-live-iso). Download the ISO from there over https with `curl`, which hd-base brings along, with its checksums and their signature:
```
curl --tlsv1.3 --cacert /etc/hyprdebian/ca/estate-root.pem --crlfile /etc/hyprdebian/ca/crl.pem \
    --fail --remote-name-all https://repo.<domain>/iso/{hyprdebian-live-amd64.iso,SHA256SUMS,SHA256SUMS.gpg}
```

`--cacert` and `--crlfile` check the server as apt does, against the estate root alone and the CRL file of the Estate CA, on a system in the estate. Check the signature with `sqv` against the keyring of the repository that enrolment pushed and [hyprdebian-archive-keyring](../packages/hyprdebian-archive-keyring.md) keeps up to date, `hyprdebian-dev-archive-keyring.pgp` for `repo-dev`, then the ISO against the checksums:
```
sqv --keyring /usr/share/keyrings/hyprdebian-archive-keyring.pgp --signature-file SHA256SUMS.gpg SHA256SUMS
sha256sum -c SHA256SUMS
```

`sqv` prints the fingerprint of the primary key of the repository and ends with exit code 0; any other answer means the checksums were not signed by the repository, and the ISO is not used. `sqv` is the tool apt checks its sources with, so every HyprDebian and Debian trixie or later system has it.

The files involved are:
```
livecd/Makefile
livecd/build.sh
livecd/config/package-lists/*.list.chroot
livecd/config/hooks/live/*.hook.chroot
livecd/config/includes.chroot/
```

| File | Purpose |
| --- | --- |
| `Makefile` | Builds `hd-build:trixie` with `buildenv/buildenv.mk`, pulling `debian:trixie` first, then runs `build.sh` in a container of it with the repository read-only at `/src`, `livecd/out` at `/out` and the packages of `DEBS` in its environment. docker only installs the packages of the image again when `debian:trixie` or `buildenv/Dockerfile` has changed. The image has live-build, debootstrap, the boot loaders and apt-utils for `apt-ftparchive`, in the layer of trixie. |
| `build.sh` | Runs `lb config`, puts `config/` on top, makes the boot menus start the live system after 5 seconds, puts `hd-installer` from `build/` in `packages.chroot`, unpacks the files of `hd-ca` into `includes.chroot`, puts every package of `DEBS` in the local repository, runs `lb build` and copies the ISO to `/out`. It stops when `DEBS` has no `hd-installer` or no `hd-ca`. |
| `config/package-lists/` | The packages of the live system: `hyprdebian.list.chroot` for the installer and its tools, `zfs.list.chroot` for ZFS, `console.list.chroot` for the console, the network and ssh, and `vault.list.chroot` for the sessions of the offline vault. |
| `config/hooks/live/0100-zfs-dkms.hook.chroot` | Builds the ZFS module for the kernel of the image and removes the private key of the MOK of DKMS, `/var/lib/dkms/mok.key`, after it; the build fails when the key is still there. |
| `config/hooks/live/0200-enable-services.hook.chroot` | Enables gpm and the ssh server. |
| `config/includes.chroot/` | Files copied into the live system: `/etc/motd`, `/etc/modules-load.d/zfs.conf`, which loads ZFS at boot, and `/etc/ssh/sshd_config.d/hyprdebian-live.conf`, which allows ssh logins with a password. |

Notes:
1. The container needs `--privileged` because live-build mounts filesystems and creates device nodes in its chroot.
2. The whole build happens inside the container. Only the ISO is copied out, owned by the user that runs make. The container is removed afterwards.
3. Every build starts from scratch and downloads all packages again. A build takes a while, mainly because of the ZFS module.
4. `livecd/out` is in .gitignore.
5. The local repository has a `pool/<suite>` and a `dists/<suite>` for each suite, indexed with `apt-ftparchive`. Its `Release` files are not signed; the installer trusts the repository, as it comes with the installer. A package in two suites is stored once in the squashfs of the live system.

### Following the build
The container is named `hyprdebian-livecd-build`. A shell inside the running build can be opened with:
```
docker exec -it hyprdebian-livecd-build bash
```

The live-build working folder is `/build/live` inside the container.

### Expected warnings
mdadm shows "failed to load MD subsystem" and "failed to auto-generate mdadm.conf" during a successful build. There are no arrays to scan inside the build chroot.

## Using the live cd
Write the ISO to a USB stick, for example with:
```
sudo dd if=livecd/out/hyprdebian-live-amd64.iso of=/dev/sdX bs=4M status=progress oflag=sync
```

Replace /dev/sdX with the USB stick. Everything on it will be lost.

Boot from the USB stick. The live cd boots on both UEFI and BIOS machines. The boot menu starts the live system after 5 seconds, to a text console, logged in as the live user `user`. Its password is `live`.

### Installing
Run:
```
sudo hd-installer
```

See `man hd-installer` and [hd-installer](../packages/hd-installer.md).

The installer asks for no HyprDebian repository: it installs the hd-* packages from the local repository of the live cd. The installed system has no HyprDebian repository; it gets one, `https://repo.<domain>/`, with the keyring and the anchors of the estate, when it is enrolled from a manager after the first boot with `hd-manager enrol <host>`, see [hd-manager](../packages/hd-manager.md#enrolment).

### Copy and paste on the console
gpm runs on the console, so the mouse works there:
- Select text with the left button. Double click selects a word, triple click a line.
- Paste with the middle button.

This is handy for disk wwn's: list them with `ls -l /dev/disk/by-id/`, select one and paste it where the installer asks for it.

### Installing over ssh
The ssh server is started at boot. Find the address of the live system with:
```
ip -br addr
```

Then log in from another machine with:
```
ssh user@<address>
```

The password is `live`. Wifi can be set up with `sudo nmtui`.

The ssh host keys of the live cd can change between boots and between ISO builds. ssh then warns about a changed host key. Remove the old key with `ssh-keygen -R <address>`.

## Notes
The admin tools such as mdadm, gdisk and zpool are in /usr/sbin. That folder is not in the PATH of the live user, so running them without sudo gives "command not found". Run them with sudo:
```
sudo mdadm --version
```
