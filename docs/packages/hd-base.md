## Introduction
The package `hd-base` depends on the packages that every hyprdebian system has, so that they are installed with it and stay installed. Besides the settings below, a package it pulls in is set up the way that package does it.

It installs `hd-up`, which upgrades the system after a ZFS snapshot, by hand and every week, `hd-rollback`, which undoes an upgrade from the recovery rows of the boot menu, `hd-reboot-check`, which tells whether a reboot is needed, as after a new kernel, `hd-reboot` and `hd-poweroff`, which reboot and power off the system on a desktop and without one, `hd-issue`, which writes the login banner, `hd-link-repo`, which shows the HyprDebian repository and suite of apt and switches them in an estate, `hd-firmware`, which finds and installs the firmware packages that the hardware needs, `hd-harden`, which hardens the SSH server and the `~/.ssh` of the users, the kernel, the home directories and the firewall and sets the recovery password, `hd-zfs-passphrase`, which changes the passphrase of an encrypted ZFS pool, `hd-zfs-load-keys`, which loads the pool keys of the data pools at boot, see [Pool keys](#pool-keys), `hd-revocation-fetch` and `hd-cert-renew`, which fetch the revocation lists and renew the certificates of the Estate CA on a system in an estate, see [Estate anchors and timers](#estate-anchors-and-timers), `hd-enrol-system`, the system's half of an enrolment, which `hd-manager enrol` copies to the system and runs there, see [Enrolment](#enrolment), the files that new users get in their home directory, from `/etc/skel`, with `hd-sync-skel`, which brings them into an existing home directory, and a few settings of the system. The files of the package are in `etc/` and `usr/` in this repository, at the path they are installed to; those in `etc/` are conffiles.

It also holds the parts that every hyprdebian system shares, each with a page of its own:
- [hd-config](hd-config.md): the hyprdebian configuration in `/etc/hyprdebian/config.json`, where hyprdebian packages keep their settings, and that of each user in `~/.config/hyprdebian/config.json`, with `hd-config-update` and `hd-config-remove`;
- [hd-network](hd-network.md): the network configuration, rendered into the systemd-networkd files by `hd-network-render` and changed with `hd-network-iface`, `hd-network-bridge` and `hd-network-domain`, and the `.link` files that name the network interfaces by their path;
- [hd-secboot](hd-secboot.md): the Secure Boot keys of the owner, which the postinst generates in `/etc/hyprdebian/secboot` with `hd-secboot` when they are not there yet; `hd-secboot` also writes them in the firmware and turns Secure Boot on and off;
- [hd-mdview](hd-mdview.md): `hd-mdview`, which shows a markdown file readably in the terminal, compiled with md4c.

These were the packages `hd-config`, `hd-network` and `hd-secboot` before. `hd-base` conflicts with them, replaces and provides them, so an upgrade removes them; the configuration and the keys stay.

When a package becomes part of every hyprdebian system, it is added to the `Depends` of `hd-base`, to its man page and to this page.

The package comes with man pages: `man hd-base` describes the package, `man hd-up`, `man hd-reboot-check`, `man hd-reboot` (also `man hd-poweroff`), `man hd-sync-skel`, `man hd-mdview`, `man hd-issue`, `man hd-link-repo`, `man hd-firmware`, `man hd-harden`, `man hd-zfs-passphrase`, `man hd-rollback`, `man hd-revocation-fetch`, `man hd-cert-renew`, `man hd-enrol-system` and `man hd-zfs-load-keys` the commands. The man pages of the shared parts are listed on their pages.

## Building the package
The package is built from `packages/hd-base` in this repository:
```
cd packages/hd-base
make deb
```

This builds `build/trixie/hd-base_<version>_amd64.deb` and `build/unstable/hd-base_<version>_amd64.deb`. As [hd-mdview](hd-mdview.md) and `hd-recovery-check`, the checker of [the recovery password](#the-recovery-password), are compiled, the package is built for each suite, in a container of the build image of that suite, so it needs docker; `build-programs.sh` compiles both into `build/<suite>/programs`, with the hardening flags of Debian, and strips them; the binaries of each link to the libraries of its suite, and the Depends get them from `dpkg-shlibdeps`. `make` in the root puts each package in the folder of its suite only. Its version is the version of HyprDebian, from `version.json` in the root of this repository, which is raised for every change to a package or the installer; hd-base has no version of its own. Install the package of the suite of the system with:
```
sudo apt install ./build/<suite>/hd-base_<version>_amd64.deb
```

The files involved are:
```
packages/hd-base/Makefile
version.json
packages/hd-base/hd-up
packages/hd-base/hd-reboot-check
packages/hd-base/hd-reboot
packages/hd-base/hd-poweroff
packages/hd-base/hd-sync-skel
packages/hd-base/hd-issue
packages/hd-base/hd-link-repo
packages/hd-base/hd-firmware
packages/hd-base/hd-harden
packages/hd-base/hd-zfs-passphrase
packages/hd-base/hd-zfs-load-keys
packages/hd-base/hd-rollback
packages/hd-base/hd-enrol-system
packages/hd-base/initramfs/hd-rollback
packages/hd-base/initramfs/hd-base
packages/hd-base/initramfs/hd-recovery
packages/hd-base/initramfs/hd-base-umask
packages/hd-base/recovery-check/src/main.cpp
packages/hd-base/build-programs.sh
packages/hd-base/templates/hyprdebian.sources.j2
packages/hd-base/templates/hyprdebian-estate.apt.conf.j2
packages/hd-base/templates/hd-harden-sshd.conf.j2
packages/hd-base/templates/hd-harden-sysctl.conf.j2
packages/hd-base/templates/hd-harden-modprobe.conf.j2
packages/hd-base/lib/hyprdebian/__init__.py
packages/hd-base/lib/hyprdebian/job.py
packages/hd-base/lib/hyprdebian/work.py
packages/hd-base/lib/hyprdebian/issuance.py
packages/hd-base/lib/hyprdebian/ca_request.py
packages/hd-base/lib/hyprdebian/session_request.py
packages/hd-base/lib/hyprdebian/sources.py
packages/hd-base/etc/skel/.bash_aliases
packages/hd-base/etc/skel/.config/nano/nanorc
packages/hd-base/etc/profile.d/local-bin-path.sh
packages/hd-base/etc/apt/preferences.d/00-block-unwanted
packages/hd-base/etc/apt/apt.conf.d/50hyprdebian-languages
packages/hd-base/etc/apt/apt.conf.d/50hyprdebian-no-recommends
packages/hd-base/etc/dpkg/dpkg.cfg.d/hyprdebian-excludes
packages/hd-base/etc/update-motd.d/00-hyprdebian
packages/hd-base/etc/kernel/postinst.d/zz-hd-reboot-check
packages/hd-base/usr/lib/systemd/system/getty@.service.d/numlock.conf
packages/hd-base/usr/lib/systemd/system/getty@.service.d/issue.conf
packages/hd-base/usr/lib/systemd/system/hd-zfs-scrub.service
packages/hd-base/usr/lib/systemd/system/hd-zfs-scrub.timer
packages/hd-base/usr/lib/systemd/system/hd-zfs-trim.service
packages/hd-base/usr/lib/systemd/system/hd-zfs-trim.timer
packages/hd-base/usr/lib/systemd/system/hd-zfs-load-keys.service
packages/hd-base/usr/lib/systemd/system/hd-up.service
packages/hd-base/usr/lib/systemd/system/hd-up.timer
packages/hd-base/usr/lib/systemd/zram-generator.conf.d/hyprdebian.conf
packages/hd-base/usr/lib/sysctl.d/50-zram.conf
packages/hd-base/usr/lib/tmpfiles.d/hd-base.conf
packages/hd-base/usr/lib/systemd/resolved.conf.d/00-direct-uplink.conf
packages/hd-base/deb/postinst
packages/hd-base/deb/prerm
packages/hd-base/deb/postrm
packages/hd-base/deb/triggers
packages/hd-base/deb/control
packages/hd-base/man/hd-base.7
packages/hd-base/man/hd-up.1
packages/hd-base/man/hd-rollback.8
packages/hd-base/man/hd-enrol-system.8
packages/hd-base/man/hd-reboot-check.1
packages/hd-base/man/hd-reboot.1
packages/hd-base/man/hd-poweroff.1
packages/hd-base/man/hd-sync-skel.1
packages/hd-base/man/hd-issue.8
packages/hd-base/man/hd-link-repo.8
packages/hd-base/man/hd-firmware.8
packages/hd-base/man/hd-zfs-passphrase.8
packages/hd-base/man/hd-zfs-load-keys.8
packages/hd-base/tests/test_firmware.py
packages/hd-base/tests/test_issue.py
packages/hd-base/tests/test_link_repo.py
packages/hd-base/tests/test_reboot_check.py
packages/hd-base/tests/test_up.py
packages/hd-base/tests/test_rollback.py
packages/hd-base/tests/test_recovery.py
packages/hd-base/tests/test_recovery_check.py
packages/hd-base/tests/test_job.py
packages/hd-base/tests/test_work.py
packages/hd-base/tests/test_issuance.py
packages/hd-base/tests/test_ca_request.py
packages/hd-base/tests/test_session_request.py
packages/hd-base/tests/test_enrol_system.py
packages/hd-base/tests/test_zfs_passphrase.py
packages/hd-base/tests/test_zfs_load_keys.py
```

The files of the shared parts are listed on their pages: [hd-config](hd-config.md#building-the-package), [hd-network](hd-network.md#building-the-package), [hd-secboot](hd-secboot.md#building-the-package) and [hd-mdview](hd-mdview.md#building-the-package).

`make test` runs the tests in `packages/hd-base/tests`, see [Firmware](#firmware), [hd-up](#hd-up), [hd-rollback](#hd-rollback), [hd-reboot-check](#hd-reboot-check), [hd-issue](#hd-issue), [hd-harden](#hd-harden), [hd-zfs-passphrase](#hd-zfs-passphrase), [Pool keys](#pool-keys), [Jobs](#jobs), [Work lock](#work-lock), [Enrolment](#enrolment) and [hd-secboot](hd-secboot.md#tests): first it compiles the programs of each suite, as `make deb` does, then runs the Python tests, then `tests/test_recovery_check.py` in a container of `hd-build:trixie` and of `hd-build:unstable`, each with the `hd-recovery-check` of its own suite, then the C++ tests of [hd-mdview](hd-mdview.md#building-the-package), which it compiles in a container of `hd-build:unstable`.

## Packages
The installer starts from the minimal base of Debian, the `minbase` variant of debootstrap, so these are all the packages besides the required ones of Debian.

| Group | Packages |
| --- | --- |
| hyprdebian | `python3` and `sudo`, for `hd-up`; `python3-jinja2`, for `hd-link-repo`, `hd-harden` and `hd-network-render`; `kbd`, for Num Lock on the console; `kmod`, for `hd-firmware`; `libmd4c0`, `libstdc++6`, `libgcc-s1` and `libc6`, for `hd-mdview`, and `libcrypt1`, for `hd-recovery-check`, which `dpkg-shlibdeps` finds. |
| Init | `systemd`, also for the network, `systemd-sysv` and `udev`. |
| Secure Boot | `openssl`, `efitools` and `sbsigntool`, which make the keys, enroll them and sign EFI files with them; see [hd-secboot](hd-secboot.md). |
| Remote access and firewall | `openssh-server` and `openssh-client`, the ssh server and client, which `openssh-server` no longer pulls in; `kitty-terminfo` so that the kitty terminal works over ssh; `ufw`, the firewall; `curl`, the one download tool of HyprDebian, as for the live ISO from the repository, chosen over wget, see [ADR 0013](../adr/0013-curl-not-wget.md). |
| Network | `iproute2` and `iputils-ping`, with `linux-sysctl-defaults`, which lets every user ping; `netbase`. |
| ZFS | `zfs-dkms` or the prebuilt ZFS module in the kernel package of a HyprDebian kernel, whose meta package provides `zfs-modules`, see [hd-kernel](hd-kernel.md); `zfsutils-linux` and `zfs-initramfs`; `zfs-zed`, the event daemon that reports pool errors, resilvers and scrubs; `initramfs-tools` for the initrd, and `zstd` to compress it. DKMS builds the ZFS module with the compiler that the kernel headers bring along; there is no `build-essential`. |
| Boot | `efibootmgr` for the boot entries of the firmware. |
| Console | `locales`, `keyboard-configuration`, `console-setup` and `ca-certificates`; `whiptail`, which shows the debconf questions in dialogs. |
| System services | `systemd-resolved`, name resolution; `libpam-systemd` and `libnss-systemd`, which register every login as a session of systemd-logind, with its runtime directory and the user instance of systemd. The logs stay in the journal of systemd-journald; there is no syslog daemon. |
| Command line tools | `nano`, `less`, `procps`, `eza`, `fzf`, `psmisc`, `bash-completion`, `command-not-found`, `man-db`, `apt-file` and `systemd-zram-generator`. `command-not-found` names the package of a command that is not installed, from the Contents indexes that `apt-file` downloads, so both stay. It conflicts with `zram-tools`, which would set up a second zram swap. |

The firmware is not among them: each system needs other firmware, which `hd-firmware` finds from its hardware and installs, see [Firmware](#firmware).

Versions before 1.26 also depended on `build-essential`, `git`, `git-delta`, `nfs-common`, `net-tools`, `pciutils`, `usbutils`, `acpi` and `ack`. After an upgrade `apt autoremove` removes them, and the postinst says so; mark the ones that are still used as installed by hand first, such as `sudo apt-mark manual nfs-common` on a system that mounts NFS shares.

## Firmware
`hd-firmware` lists the firmware packages that the hardware needs; `hd-firmware -v` also lists the drivers or the CPU that need each one, and `hd-firmware --install` installs them and marks them as installed by hand, so `apt autoremove` keeps them. The installer runs `hd-firmware --install` in the new system, which sees the devices of the live system through `/sys`, so a new system only gets the firmware of its own hardware. Run it again after adding hardware, such as a graphics card or a wifi adapter.

It finds the firmware in three steps:
1. The drivers: the kernel modules that match the `modalias` of each device in `/sys/bus`, with the modules they depend on (`modprobe --show-depends`), and the modules that are loaded.
2. The firmware files that those modules declare (`modinfo -F firmware`).
3. The packages that ship those files, from the Contents indexes of apt, which `apt-file update` downloads. They are read with `apt-get indextargets` and `apt-helper cat-file`.

The microcode comes from the vendor of the CPU, `intel-microcode` or `amd64-microcode`. A virtual machine gets neither, as the host loads the microcode, also not when a driver declares firmware in them: `kvm_amd`, which matches a CPU with AMD-V, depends on `ccp`, whose SEV firmware is in `amd64-microcode` but only works on the security processor of a real host. By default it looks at the modules of the running kernel, or of the newest installed kernel when those of the running one are not installed, as in the installer; `--kernel` picks another.

A module declares all the firmware it can load, not only that of the device at hand, so some packages are listed that the hardware does not use: `btusb` brings the firmware of the Intel, MediaTek and Realtek Bluetooth adapters, for instance. Firmware that a device keeps in its own flash, as many server network cards do, needs no package. Most firmware is in the `non-free-firmware` component of Debian, which the apt sources must include.

Versions of `hd-base` before 1.23 depended on `firmware-linux` and `firmware-qlogic`. After an upgrade those are left for `apt autoremove`, and the postinst says so. Keep the firmware that the hardware needs first:
```
sudo apt-file update
sudo hd-firmware --install
sudo apt autoremove
```

The tests in `packages/hd-base/tests/test_firmware.py` cover the parts that read the output of `modprobe`, the Contents indexes and `/proc/cpuinfo`, and the microcode packages, which a virtual machine never gets.

## hd-up
```
hd-up [--unattended]
```

`hd-up` upgrades the system with apt, after a snapshot of the root dataset, so an upgrade that went wrong can be undone with [hd-rollback](#hd-rollback):
1. It updates the package lists.
2. It shows the packages that can be upgraded and those that the upgrade removes, and stops when there are none.
3. It asks whether to go on; anything but `y` stops it.
4. It downloads the packages, so a download that fails leaves no snapshot behind.
5. It takes the snapshot `rpool/hyprdebian@hd-up-<date>_<time>`, with the property `org.hyprdebian:hd-up` set to `manual` or `unattended`, and stops when that fails.
6. It runs `apt full-upgrade`, so upgrades that need new packages or remove old ones are not held back.
7. After an upgrade that succeeded, it purges the old kernels, see [Old kernels](#old-kernels).
8. It destroys the oldest `hd-up-` snapshots, so only the newest 8 are kept. Other snapshots, such as `@install`, are left alone.
9. It runs `hd-reboot-check --write`, which writes `/run/reboot-required` when the new kernel or ZFS module needs a reboot, and says why; also when everything was current.

Run it as a user who may use sudo, or as root; as a user it runs itself again with sudo. Only one `hd-up` runs at a time. It holds the [work lock](#work-lock) while it runs, and upgrades nothing when the system is about to reboot. To undo an upgrade, reboot into a recovery row of the boot menu and run `hd-rollback`, see [below](#hd-rollback).

To keep another number of snapshots, set `keep` under the key `hd-up` of `/etc/hyprdebian/config.json`:
```
sudo hd-config-update hd-up '{"keep": 12}'
```

### Old kernels
After an upgrade that succeeded, `hd-up` purges the packages `linux-image-<release>`, `linux-headers-<release>` and `zfs-modules-<release>` that `apt-get -s autoremove` lists, and no other package: those are the kernels that apt would autoremove. apt keeps the kernel that runs and the newest ones, two in all (`APT::NeverAutoRemove::KernelCount` of `apt.conf`), so after an upgrade with a new kernel the system has the kernel that runs and the new one, and after the reboot into it, the new one and the one before. A kernel installed by hand is never autoremoved, and so never purged. The other packages that `apt autoremove` would remove, such as the libraries that an upgrade left behind, stay for the admin to remove. A run in which there was nothing to upgrade purges nothing either.

This works for the kernels of [hd-kernel](hd-kernel.md), as their meta package depends on the newest kernel only, and provides `zfs-modules`, which `hd-base` depends on, see [Old kernels](hd-kernel.md#old-kernels) there. The purge removes the UKIs of the kernels from the ESPs, through the hook of [hd-bootloader](hd-bootloader.md), and runs after the snapshot, so a rollback to it brings the kernels back.

When the purge would remove other packages too, as one that depends on a kernel, it purges nothing, says which, and `hd-up` exits with 1. When the purge fails, as with a missing ESP, `hd-up` exits with its exit status. In both cases the upgrade itself succeeded, the old snapshots are still pruned, and an unattended run fails, so it shows after a login and on the dashboard.

### Unattended upgrades
`hd-up.timer` runs `hd-up.service` every Tuesday at 04:30, or after the next boot when the system was off then. The service runs `hd-up --unattended`, which does not ask and keeps the configuration files that were changed, with the same snapshot as a run by hand. It upgrades nothing when the system runs on battery power, when the pool `rpool` is not `ONLINE`, such as with a missing drive, when `dpkg --audit` shows packages that are not fully installed, or when the upgrade removes packages; run `hd-up` by hand for such an upgrade, which shows them first. In all but the first case the service fails, so the failed unit shows after a login and on the dashboard. It never reboots; see [hd-reboot-check](#hd-reboot-check).

```
journalctl -u hd-up
sudo systemctl disable --now hd-up.timer
sudo systemctl edit hd-up.timer
```

The tests in `packages/hd-base/tests/test_up.py` cover the parts that read the simulations of `apt-get`, the purge of the old kernels with `apt-get` replaced, the setting `keep` and the list of snapshots, and how it holds the [work lock](#work-lock).

## hd-rollback
`hd-rollback` undoes an upgrade: it rolls the root, `rpool/hyprdebian`, back to a snapshot and writes the EFI system partitions (ESPs) to match it. It is a command of the initrd, not of the running system. Reboot, choose a `(recovery)` row of the boot menu, give the recovery password when one is set, see [The recovery password](#the-recovery-password), and in the BusyBox shell that it then opens run:
```
hd-rollback
```

1. It imports the pool without mounting anything and, when the pool is encrypted, asks for the passphrase of the pool, also after the recovery password.
2. It mounts the root read-only, and then each of its ESPs, the `What=` of `boot-efi.mount` and, when the root has it, `boot-efi2.mount`, also read-only, and unmounts them all again. An ESP that cannot be found or mounted stops it: it names that ESP, so the rollback never leaves one out of date.
3. It lists the snapshots of `rpool/hyprdebian`, newest first, with the time in UTC, and `hd-up, manual` or `hd-up, unattended` for those of `hd-up`, and asks for the number of one.
4. It names the newer snapshots, which the rollback destroys, and asks to confirm; anything but `y` stops it.
5. It rolls back with `zfs rollback -r`.
6. It mounts the rolled-back root and its ESPs, and runs `/usr/lib/hd-bootloader/update-esps` in a chroot of it. The ESPs then have the kernels, the settings and the theme of that root.
7. It unmounts everything, exports the pool and reboots, into the default row of the rolled-back system.

Nothing changes before the `y`: an ESP that cannot be mounted, an empty or wrong answer and Ctrl-C export the pool and return to the shell. After it, Ctrl-C does nothing. When the ESPs cannot be written, it says why, unmounts everything, exports the pool and returns to the shell without rebooting; the root is rolled back then. Run `hd-rollback` again once the cause is fixed, with the same snapshot, to write the ESPs.

Only `rpool/hyprdebian` is rolled back; `/home` and the other datasets are left alone. The ESPs can only be mounted by a kernel with the support for them built in, see [hd-kernel](hd-kernel.md).

A plain `zfs rollback` leaves the ESPs as they are: their default row can then boot a kernel whose modules the rollback removed.

The initramfs-tools hook of the package puts `hd-rollback` in every initrd. An upgrade of hd-base that changes it rebuilds the initrds of all kernels, which also writes the ESPs.

The tests in `packages/hd-base/tests/test_rollback.py` run it with stubs of the commands that it calls, and check which of them it runs, in which order, and what it shows.

## hd-reboot-check
```
hd-reboot-check [--write]
```

`hd-reboot-check` prints why the system needs a reboot, one reason per line, or nothing: the newest kernel in `/boot` is not the one running, or the ZFS module for the running kernel is not the one loaded, as after an upgrade of `zfs-dkms`. The newest kernel is the one installed last, whose `vmlinuz` has the latest change time, as [hd-bootloader](hd-bootloader.md) picks it: its modification time is that of the build, which dpkg keeps, and an older kernel can be built after a newer one; the releases of [hd-kernel](hd-kernel.md) end in a hash, by which their order cannot be told. When neither is the case but `/run/reboot-required` exists, where Debian packages ask for a reboot, the packages in `/run/reboot-required.pkgs` are the reason. With `--write`, as root, it also writes those two files when a reboot is needed; they are in `/run`, so they are gone after the reboot.

`hd-up` runs it with `--write` after every run, and so does the kernel hook `/etc/kernel/postinst.d/zz-hd-reboot-check` after a kernel is installed, outside a chroot. Nothing reboots the system on its own; until the reboot:
- the message after a login has a line `Reboot needed:` with the reasons;
- `hd-agent` sends that a reboot is due to the dashboard;
- hd-desktop shows a notification in the desktop session, see [hd-desktop](hd-desktop.md).

The tests in `packages/hd-base/tests/test_reboot_check.py` cover the parts that compare the kernels and the ZFS modules and read `/run/reboot-required.pkgs`.

## hd-reboot and hd-poweroff
```
hd-reboot
hd-poweroff
```

`hd-reboot` reboots the system and `hd-poweroff` powers it off. In a Hyprland session, when [hd-desktop](hd-desktop.md#reboot-and-power-off) is installed, they let its `/usr/libexec/hd-desktop/hd-shutdown` close the applications first, which asks with `hd-message` what to do about those that do not close, then runs `systemctl reboot` or `systemctl poweroff`. A session is recognized by `HYPRLAND_INSTANCE_SIGNATURE` in the environment, which Hyprland sets for the programs it starts.

Otherwise, as on the console, over ssh, or on a system without a desktop, they run `systemctl reboot` or `systemctl poweroff` right away. Whether the user may do that is up to polkit, as for `systemctl` itself: a user who is logged in on the console of the system may, a user over ssh is asked for the password of an administrator.

## hd-sync-skel
```
hd-sync-skel
```

`hd-sync-skel` compares the files in `/etc/skel` with those in the home directory of the user who runs it. A file of `/etc/skel` that is missing in the home directory is copied, with the folders it is in. For a file that differs, the user chooses: `k` keeps the own file, `t` takes the new version from `/etc/skel`, and `m` merges the two; a file that is not a text file cannot be merged. Files in the home directory that are not in `/etc/skel` are left alone.

The merge runs in meld in a graphical session, recognized by `WAYLAND_DISPLAY` or `DISPLAY`, when meld is installed: the new version is on the left and the own file on the right, save the right side to keep the merge. Otherwise it runs with `sdiff`, the new version on the left: `l` takes the new lines, `r` keeps the own lines, `e` edits them in `$EDITOR` (nano when it is not set), and `q` quits and leaves the file as it was.

Run it as the user whose home directory is to be updated; with `sudo` it updates the home directory of root.

## hd-issue
```
hd-issue
```

`hd-issue` writes the banner in `/etc/issue`, which the console shows above the login prompt:
```
HyprDebian <version> · <suite> · <console>
Host key SHA256:<fingerprint> (ED25519)
```

with the version of HyprDebian from `/etc/hyprdebian/version.json`, the suite of the HyprDebian packages from `/etc/apt/sources.list.d/hyprdebian.sources`, and the name of the console. A system that is not linked to a HyprDebian repository, as after an installation, has no such source; then the suite is the first one of `/etc/apt/sources.list.d/debian.sources`. The message after a login finds the suite in the same way. `HyprDebian` is shown in brown. The banner also shows the cursor of the console, with the escape sequence `\e[?25h`, which agetty prints: the kernel command line of [hd-bootloader](hd-bootloader.md) hides it for the boot splash with `vt.global_cursor_default=0`, and getty resets the console before agetty runs, which hides it again, so only agetty can show it. A value that cannot be found shows as `unknown`.

The second line is the fingerprint of the Ed25519 host key of sshd, `/etc/ssh/ssh_host_ed25519_key.pub`, as `ssh-keygen -lf` shows it: `SHA256:` and 43 characters, on one line, without the randomart. It is there to be read on the console and compared with the fingerprint of the key that `ssh-keyscan` gets over the network, before the first ssh connection to the system is trusted. Without such a key it shows `unknown`.

The tests in `packages/hd-base/tests/test_issue.py` cover how the suite is found, the fingerprint, which must equal that of `ssh-keygen -l`, and the banner with and without a host key.

The postinst runs it on every installation and upgrade, and the drop-in `issue.conf` of `getty@.service` before every login prompt of a console, so the banner has the host key that sshd has then, also after a new one. Run it as root after changing the suite yourself:
```
sudo hd-issue
```

## hd-link-repo
```
hd-link-repo [--dev | --no-dev] [--suite trixie|unstable]
```

`hd-link-repo` links the system to a HyprDebian repository of its estate, the one apt gets the hd-* packages from, and to a suite of it. Without arguments it shows the current repository, from `/etc/apt/sources.list.d/hyprdebian.sources`, and the suite as `hd-issue` finds it: that of that source, or else the first suite of `/etc/apt/sources.list.d/debian.sources`; both use `suite()` of `lib/hyprdebian/sources.py`, so the two commands agree. A system without a HyprDebian source shows `Repository: none`. Showing needs no root.

### In an estate
On a system with the estate root in `/etc/hyprdebian/ca`, `hd-link-repo` copies nothing and takes no URL (BLD-4): it switches locally between `https://repo.<domain>/` and `https://repo-dev.<domain>/` of the estate domain, the key `hd-network` of `/etc/hyprdebian/config.json`, and the suite. `--dev` switches to `repo-dev`, `--no-dev` to `repo`, and without either it keeps the one the source has; a source of another URL, as one left from 1.x, becomes `repo`. The keyring is the one that enrolment pushed or that [hd-archive-keyring](hd-archive-keyring.md) installed, `/usr/share/keyrings/hd-archive-keyring.pgp` for `repo` and `hd-dev-archive-keyring.pgp` for `repo-dev`, which `Signed-By` of the source names; without it it stops. A URL is refused. A switch:
1. writes `/etc/apt/apt.conf.d/60hyprdebian-estate` from the template `hyprdebian-estate.apt.conf.j2`, with `Acquire::https::<host>::CAInfo` set to the estate root and `CRLFile` to `/etc/hyprdebian/ca/crl.pem` for both names, so apt trusts only the estate root for them and refuses a revoked server certificate; a public certificate for those names is worthless to apt;
2. writes the apt source from the jinja2 template `/usr/share/hd-base/templates/hyprdebian.sources.j2`;
3. updates the package lists of that source alone, and puts the old files back when that fails;
4. updates all package lists, and writes the login banner again with `hd-issue`, which shows the suite.

It does not upgrade the packages; run `hd-up` for that. Run it with sudo to switch.
```
hd-link-repo
sudo hd-link-repo --dev
sudo hd-link-repo --no-dev --suite trixie
```

Enrolment writes the same files with `hd-enrol-system install`, see [Enrolment](#enrolment).

### Without the anchors
On a system without the estate root, a [standalone system](../HyprDebian/Glossary.md) or one that is not enrolled yet, `hd-link-repo` only shows the source (ENR-11). A URL, `--suite`, `--dev` and `--no-dev` are refused before anything changes, also without root:
```
Error: There is no estate root in /etc/hyprdebian/ca: the system is not in an estate, and hd-link-repo switches only between the repositories of an estate.
```

A system gets its repository and its keyring with its enrolment; a standalone system has neither, and gets its hd-\* packages from a live ISO.

The repository signs its indices again every day, and each `Release` file is valid for 7 days. When it is not signed again in time, `apt-get update` fails for the HyprDebian source, so `hd-up` and the upgrade jobs fail until it is; see [hd-repo](hd-repo.md#signing-again-every-day). The tests in `packages/hd-base/tests/test_link_repo.py` cover, without the anchors, what it shows, with a source, without one and without any, the same suite as `hd-issue`, and that every switch is refused and changes no file; in an estate, the switch between `repo` and `repo-dev`, the apt settings for both names, a refused URL, and the files put back after a failed check.

## hd-harden
```
hd-harden [--ssh] [--sysctl] [--modules] [--zfs] [--ufw] [--recpwd] [--all] [--json] [--network <cidr>]...
```

`hd-harden` hardens the parts of the system that each option names; they can be combined, and `--all` takes all of them but `--recpwd`, which asks for input. Running it again changes nothing, but for `--recpwd`, which replaces the recovery password. Run it as root. Without options it shows for each part whether it is hardened: `on` or `off`, or `changed` when the file it writes has other content, as after an edit by hand or from an older `hd-harden`. The state of ssh is `off` as long as an `~/.ssh` below `/home` is not 0700, is a symlink, is not a directory or is not owned by its user, and the detail names each of them with the reason, such as `/home/rsq/.ssh has mode 0775`; it is also `off` while the user CA of the estate, `/etc/hyprdebian/ca/user-ca.pub`, is there without a key in it or without the user KRL `/etc/hyprdebian/ca/user.krl`, and the detail says which; otherwise it is the state of the file of sshd, which in an estate must be the one with the user CA: a file written before the user CA came, as on a system hardened under 1.x, is `changed` until `--ssh` runs again. A home that cannot be opened is named in the detail without making it `off`; for other users than root that is each home of another user at 0700. The state of ufw shows only for root, who can read its rules:
```
ssh      on       /etc/ssh/sshd_config.d/10-hd-harden.conf
sysctl   on       /etc/sysctl.d/90-hd-harden.conf
modules  changed  /etc/modprobe.d/hd-harden.conf
zfs      off      rpool/home
ufw      on       ssh, dashboard
recpwd   on       /etc/hyprdebian/hd-base/recovery-password
```

With `--json`, without the options that harden, it prints the same as a JSON object with the state of each part, which [hd-agent](hd-agent.md) sends to the dashboard; for other users than root the state of ufw is `unknown`:
```
{"ssh": "on", "sysctl": "on", "modules": "changed", "zfs": "off", "ufw": "on", "recpwd": "on"}
```

- `--ssh` first sets the `~/.ssh` of each user whose home lies under `/home`, as `/etc/passwd` has it, to 0700, so only the user can read it; a plain `mkdir ~/.ssh` with the umask 0002 of a user group makes it 0775. It opens the home and then `~/.ssh` in it without following a symlink, checks what it opened with `fstat` and sets the mode with `fchmod` through that file descriptor, so a symlink never leads it to change something else. A `~/.ssh` that is a symlink, not a directory or not owned by the user of the home, and a home that cannot be opened so, as one that is a symlink, is skipped with a warning, and the rest of `--ssh` goes ahead; a home without `~/.ssh` is skipped without a message. Then it turns off password logins, root logins and X11 forwarding of the SSH server, with `PasswordAuthentication no`, `KbdInteractiveAuthentication no`, `PermitRootLogin no` and `X11Forwarding no` in `/etc/ssh/sshd_config.d/10-hd-harden.conf`, from the jinja2 template `/usr/share/hd-base/templates/hd-harden-sshd.conf.j2`. sshd takes the first value it reads, and the file comes before `sshd_config` and the later files of `sshd_config.d`. It checks the config with `sshd -t`, puts the old file back when that fails, and reloads the SSH server.
  - Without the user CA of the estate, on a system outside an estate, as on 1.x and the test vm, that is all, and the keys of an `authorized_keys` log in. It stops before writing when no user of the group `sudo`, as a member or by their own group, has a `~/.ssh/authorized_keys` that is not empty, as nobody could get root over ssh then.
  - With the user CA installed, `/etc/hyprdebian/ca/user-ca.pub`, which enrolment brings, the file also has `TrustedUserCAKeys /etc/hyprdebian/ca/user-ca.pub`, the online and the standby user CA key, `RevokedKeys /etc/hyprdebian/ca/user.krl` and `AuthorizedKeysFile none` (SSH-13): a login takes only a certificate of the user CA whose principal is the login name and whose key, certificate and CA are not in the user KRL, never a key of an `authorized_keys`, which stay on disk, unused. The check of `authorized_keys` makes no sense then; it stops before writing when `user-ca.pub` holds no key, or when the user KRL is not there, as sshd refuses every key while `RevokedKeys` names a missing file (SSH-14). [hd-manager enrol](hd-manager.md#enrolment) runs `--ssh` only after a login with the owner's certificate worked, so a system is never hardened before a certificate gets in.
  - There is no `authorized_keys` in an estate, not even for the second FIDO2 key (SSH-15). When the owner's certificates ran out during a long outage of the issuer, the way back in is a login on the console of the host plus a [break-glass certificate](../HyprDebian/Offline%20vault.md#break-glass-certificate) of 1 week, signed in the offline vault with the standby user CA key, which every system trusts next to the online one: enough to restore `ca`.
- `--sysctl` writes `/etc/sysctl.d/90-hd-harden.conf` from `hd-harden-sysctl.conf.j2` and loads it: `kernel.yama.ptrace_scope` 1, so a process can only ptrace its children, `kernel.kptr_restrict` 1, which hides the kernel addresses in `/proc` from users without `CAP_SYSLOG`, and `dev.tty.ldisc_autoload` 0, so only root can load the module of a line discipline.
- `--modules` writes `/etc/modprobe.d/hd-harden.conf` from `hd-harden-modprobe.conf.j2`, with `install <module> /bin/false` for each module that is never loaded, also not with `modprobe`: the network protocols `dccp`, `sctp`, `rds` and `tipc`, and the modules of AF_VSOCK, `vsock`, `vsock_loopback`, `vmw_vsock_vmci_transport`, `vmw_vsock_virtio_transport`, `hv_sock` and `vhost_vsock`, which the kernel loads when any user opens a socket of them, the line discipline `n_hdlc`, which any user can attach to a tty, and the rarely used file systems `cramfs`, `freevxfs`, `jffs2` and `hfs`. Each has had holes that let a user become root. `hfsplus` and `udf` stay, for disks of macOS and for DVDs. Without the modules of AF_VSOCK a virtual machine with a `<vsock>` device does not start on the host, and a guest has no vsock; `systemd-ssh-generator` then sets up no ssh listener on AF_VSOCK, which systemd 257 of trixie tried in every VM, and logged as an error in one without a `<vsock>` device. A module that is loaded already stays loaded until a reboot; `hd-harden` names it.
- `--zfs` sets `setuid=off` and `devices=off` on the ZFS dataset mounted at `/home`, `rpool/home` after an installation, so no program below `/home` runs with the rights of its owner and no device file there opens a device. The datasets of the users below it inherit that; `/tmp` and `/dev/shm` already have `nosuid` and `nodev`. ZFS mounts only the dataset it set them on again with `nosuid` and `nodev`, so `hd-harden` mounts again those below it that are mounted without them. The state of `--zfs` is `off` as long as one of them is mounted without them, and names it; it reads the mounts of PID 1, so it is the same in the sandbox of `hd-agent.service`, which has its own mounts without `/home`. `exec` stays on, for `~/.local/bin`.
- `--ufw` lets ssh in from the local IPv4 networks alone, and the dashboard too on a system with [hd-dashboard](hd-dashboard.md). It adds a rule `allow from <network> to any port 22 proto tcp` for each IPv4 network of the global addresses of the interfaces that systemd-networkd configures, as `networkctl list` shows them, or for each network given with `--network`. Then it deletes the rules of `ufw show added` that let ssh in from anywhere, by the name `SSH`, `OpenSSH`, `22` or `22/tcp`, such as the `ufw allow SSH` of the installer; that covers IPv4 and IPv6, so ssh no longer comes in over IPv6. The bridges of Docker are not configured by systemd-networkd, so their networks get no rule, and the route rules of ufw, which open the ports of the containers of hd-docker, stay as they are. The new rules come first, so a connection from a local network is never refused, and connections that are open stay open, as ufw lets established connections through. When hd-dashboard is installed, which `hd-harden` knows by its `/usr/share/hd-dashboard/defaults.json`, it does the same for the port of the dashboard, the `port` of the key `hd-dashboard` of `/etc/hyprdebian/config.json` or else that of the defaults, 443: a rule `allow from <network> to any port 443 proto tcp` for each network, after which the rules that let it in from anywhere go, by the port, the port with `/tcp` or its service of `/etc/services`, such as `443`, `443/tcp` or `https`. When hd-ca is installed, the issuer of the Estate CA on `ca`, which `hd-harden` knows by its `/usr/share/hd-ca/defaults.json`, it does the same for the port of the issuer, the `port` of the key `hd-ca` or else that of its defaults, 443 (§18.7 of the 2.0 spec): `443`, `443/tcp` or `https`. When hd-repo is installed, the repository on `repo` and `repo-dev`, which `hd-harden` knows by its `/usr/bin/hd-repo-update`, it does the same for 443, on which its nginx serves (TLS-2). A port is let in once, also when the dashboard, the issuer and the repository share it, and port 80 is never opened, also not for a dashboard whose `port` is still 80 (TLS-1, §18.7 of the 2.0 spec). On a repository or dashboard host it also deletes every rule that lets port 80 in: from anywhere, by `80`, `80/tcp` or `http`, such as the `ufw allow 80/tcp` of a repository of 1.x, and from a network, such as the `allow from 10.29.0.0/24 to any port 80 proto tcp` that `--ufw` of 1.x added for a dashboard on 80. Nothing serves on 80 any more, so no rule takes their place. The state of `--ufw` is `off` as long as a rule lets ssh, the dashboard, the issuer or the repository in from anywhere, or port 80 in at all on a repository or dashboard host, and names them, such as `http from a network`; when it is `on`, it names the services it covers.
- `--recpwd` sets the recovery password, which the `(recovery)` rows of the boot menu ask for before they open their BusyBox shell, see [The recovery password](#the-recovery-password). It asks for the password twice and refuses one of fewer than 16 characters, writes its yescrypt hash, from `crypt(3)` of libxcrypt with cost 11, the highest it takes, in place of its default 5, to `/etc/hyprdebian/hd-base/recovery-password`, owned by root with mode 0600, and runs `update-initramfs -u -k all`, which puts it in the initrds of all kernels and writes the ESPs. Running it again replaces the password. The hash lies on the ESPs, which are not encrypted, so whoever has the drive can try passwords against it: cost 11 takes 1 GiB of memory for each try, about half a second in libxcrypt on a desktop, also in the initrd, where `hd-recovery-check` checks it with the same libxcrypt. A hash written by an older `hd-harden` keeps the default cost until the password is set again. The state of `--recpwd` is `on` when the file is there, `off` when not.

```
sudo hd-harden
sudo hd-harden --all
sudo hd-harden --ufw --network 192.168.1.0/24
sudo hd-harden --recpwd
```

The tests in `packages/hd-base/tests/test_harden.py` cover the users of `sudo` who can log in with a key, the file of sshd with and without the user CA, without the user KRL and with a `user-ca.pub` without a key, and the state of ssh it gives, also in `--json`, the file in a real `sshd` of the user on a free port (a certificate of the online or the standby CA logs in; with the user CA, a key of the `authorized_keys`, a certificate for another login name and a key in the user KRL do not; without it, the `authorized_keys` does), the `~/.ssh` that `--ssh` sets to 0700 and the ones it skips with a warning, a symlink to a directory or a file, whose target keeps its mode, a file, a fifo, another owner and a home that is a symlink, and the state of ssh they give, the state of a file it writes, the modules that are loaded already, among them those of AF_VSOCK, the ZFS dataset of `/home` and its mounts without `nosuid` or `nodev`, the networks from `networkctl`, without those of Docker, the services that `--ufw` limits, with the port of the dashboard from the settings of hd-dashboard that of the issuer from those of hd-ca and 443 of an installed hd-repo, port 80 deleted on a repository host, and the rules of ufw that let them in from anywhere, which are not the route rules of hd-docker, that `--all` leaves out `--recpwd`, and the password of `--recpwd`, refused with 15 characters and taken with 16, the mode of the file it writes and its hash with cost 11, which `hd-recovery-check` must accept.

### The recovery password
The `(recovery)` rows of the boot menu open a BusyBox shell in the initrd, as root, before the root is mounted, for [hd-rollback](#hd-rollback). With the pool, that shell can destroy datasets and snapshots and change the properties of the datasets, also on an encrypted pool, whose key it does not need for that: ZFS native encryption does not authenticate properties such as the `setuid=off` and `devices=off` of `--zfs`. The recovery password keeps that shell closed to whoever does not know it. It is a password of its own, not the passphrase of the pool and not the password of a user, and it is optional:

- With a recovery password, a recovery row asks for it before the shell. The right one opens the shell; after 3 wrong ones it says so and reboots, without a shell.
- Without one, the recovery row opens the shell without a question.

It works the same on encrypted and unencrypted pools, and with Secure Boot on or off. On an encrypted pool, `hd-rollback` still asks for the passphrase of the pool when it loads the key. The rows that are not recovery rows never open a shell: their boot shows why it failed and waits, as after 3 wrong passphrases of the pool, see [hd-bootloader](hd-bootloader.md#the-recovery-rows).

The initramfs-tools hook of hd-base copies the hash in `/etc/hyprdebian/hd-base/recovery-password` into every initrd, with `/usr/lib/hd-base/hd-recovery-check` and the `libcrypt.so.1` it links to, and the script `hd-recovery` of init-top asks for the password when the kernel command line has `hd.recovery`, which only the recovery rows have. `hd-recovery-check` reads the password on its standard input, hashes it with `crypt(3)` of libxcrypt, the library `hd-harden` makes the hash with, with the hash as the setting, and compares the two in constant time; `hd-recovery` hands it the password with the builtin `printf`, so the password is on no command line. When the checker cannot check the password, as when it exits 2 or is missing, the row says `The recovery password cannot be checked.` and counts the try as a wrong one.

A file that holds no yescrypt hash makes the hook, and with it `update-initramfs`, fail. So does a checker in the initrd that cannot check: the hook runs it against a yescrypt hash at cost 5 of a fixed password, both in the hook, and the build fails unless that password matches and a wrong one does not. Without a recovery password the initrd gets neither the hash nor the checker, and the hook checks nothing. The initrds are written with mode 0600, from the `UMASK=0077` of the conf-hook of hd-base, so only root can read them and the hash in them; the UKIs on the ESPs, which hold the initrds, are only readable by root as well, as the ESPs are mounted with `umask=0077`.

There is no option to remove the password. Remove the file and rebuild the initrds:
```
sudo rm /etc/hyprdebian/hd-base/recovery-password
sudo update-initramfs -u -k all
```

The installer does not ask for a recovery password. It protects the pool only on a system with Secure Boot on, a password on the setup menu of the firmware and drives that cannot be taken out: whoever can turn Secure Boot off, or put the drive in another computer, can change the pool without it.

The tests in `packages/hd-base/tests/test_recovery.py` run `hd-recovery` with the `sh` of BusyBox, the `hd-recovery-check` of unstable and a hash of `hd-harden`, with the right password, wrong ones, 3 wrong ones, no input, no hash, a checker that exits 2 and none at all, and run the hook with a hash, which copies the checker too, without one, which copies neither, and with a file that holds none; those of `hd-recovery` are skipped without `busybox`. The tests in `packages/hd-base/tests/test_recovery_check.py` run in the build images of trixie and of unstable, with the `hd-recovery-check` of each, against hashes that the libxcrypt of the suite makes at costs 5 and 11: the right password, wrong ones, spaces and other characters, the longest password libxcrypt takes and a longer one, a NUL byte, hash files that hold no yescrypt hash or are missing, and a bad call; and they run the check at build time of the hook with the real checker, which passes, and with checkers that always match or always fail, which fail the build.

## hd-zfs-passphrase
```
sudo hd-zfs-passphrase [pool]
```

`hd-zfs-passphrase` changes the passphrase of the ZFS pool `pool`, `rpool` when none is given. The installer makes `rpool` with the password of the user as its passphrase; a later change of that password leaves the passphrase as it was. The passphrase belongs to the encryption root of the pool, its root dataset, and every dataset that inherits its encryption has it too; datasets that are encryption roots of their own keep theirs, and the command names them.

It asks for the current passphrase and checks it with `zfs load-key -n`, which loads nothing, then asks for the new one twice, at least 8 characters and at most 512 bytes, and sets it with `zfs change-key`. The key stays loaded and the data is not encrypted again: the passphrase only wraps the key that encrypts it. The new passphrase is asked for at the next boot; a rollback to an older snapshot does not bring back the old one. Nothing is changed when the pool is not encrypted, when its key is not a passphrase that is asked for, when its key is not loaded, or when the current passphrase is wrong.

The tests in `packages/hd-base/tests/test_zfs_passphrase.py` run it with a fake `zfs` and check which properties it accepts, which datasets it names, the checks of the new passphrase and the commands it runs with which input.

## Pool keys
Every data pool of a system, a ZFS pool besides its rpool and bpool that stays attached, such as one with the disks of the VMs, is encrypted at its root, with a pool key on the rpool ([ADR 0015](../adr/0015-data-pools-encrypted-at-the-root.md), STOR-1 to STOR-6 of [Security](../Requirements/Security.md#21-data-pools)): the pool is created with `encryption=aes-256-gcm`, `keyformat=hex` and `keylocation=file:///etc/hyprdebian/hd-base/pool-keys/<pool>.key`, and every dataset in it inherits that. The pool key is 64 hex characters, so it can be printed; the file is `0440 root:sudo`, in the folder `/etc/hyprdebian/hd-base/pool-keys`, `0750 root:sudo`, so the owner's `hd-backup` backs it up without `sudo`. The folder is not in `/etc/zfs`: the `zdev` hook of Debian's `zfs-initramfs` copies all of `/etc/zfs` into every initrd, and so into the UKIs on the ESPs, which are not encrypted. `hd-bootloader-update` refuses an initrd that holds a pool key, see [hd-bootloader](hd-bootloader.md). A backup drive of [hd-backup-prep](hd-backup.md#backup-drives) is not a data pool: its passphrase is typed. The tasks [Make a pool key](../Procedures/Tasks/Make%20a%20pool%20key.md) and [Create a data pool](../Procedures/Tasks/Create%20a%20data%20pool.md) make one, and the procedure [Encrypt a data pool](../Procedures/Encrypt%20a%20data%20pool.md) encrypts a pool that is not.

Debian masks `zfs-load-key.service`, and `zfs-mount.service` runs `zfs mount -a` without `-l`, so it loads no keys. `hd-zfs-load-keys.service` runs `/usr/lib/hd-base/hd-zfs-load-keys` at boot, after `zfs-import.target` and before `zfs-mount.service` and `zfs-volume-wait.service`, so the datasets of the data pools are mounted and their zvols are there with the others; only the passphrase of the rpool is typed. It loads, with `zfs load-key`, the key of every encryption root whose `keylocation` is a file in `/etc/hyprdebian/hd-base/pool-keys` and whose key is not loaded yet, and leaves the others alone, those whose key is asked for, such as the rpool, among them. A key that cannot be loaded, as its file is missing or holds another key, is reported with its encryption root in the journal of the unit, and the others are still loaded; the unit fails, so the host has a failed unit, and the boot goes on. A VM host starts libvirt after it, see [hd-qemu-kvm](hd-qemu-kvm.md#zvols-at-boot). `man hd-zfs-load-keys` describes it.

`/usr/lib/tmpfiles.d/hd-base.conf` makes `/etc/hyprdebian/hd-base/pool-keys` and sets its mode and owner at boot, and the postinst on an installation or upgrade; it does not touch the keys in it. The postinst enables the unit on the installation that brings it, and does not start it.

From 2.36 to 2.39 the folder was `/etc/zfs/keys`. On every installation and upgrade the postinst removes `/etc/zfs/keys` when it is an empty folder. When it holds anything, the postinst fails and names what is in it, and leaves it as it is: whatever is there goes into every initrd, and `hd-bootloader-update` catches only a file that a keylocation names. Once a key has moved out and its keylocation with it, the initrds built before still hold it at the old path, which that check no longer looks for, so `sudo update-initramfs -u -k all` builds them again.

The tests in `packages/hd-base/tests/test_zfs_load_keys.py` run it with a fake `zfs` and the key folder in a temporary directory, and check which encryption roots it loads, that a missing key file and a wrong key name the pool and leave the other pools to load, the exit status, the order of the unit, the folder in the tmpfiles.d file, that the postinst enables the unit without starting it, and that it removes an empty `/etc/zfs/keys` and fails on one with a file or a folder in it, which stays as it is.

## Skel files
New users get these files in their home directory, from `/etc/skel`. They are conffiles, so local changes are kept on upgrades. Versions before 1.26 also had `.gitconfig`, with delta for git.

| File | Content |
| --- | --- |
| `.bash_aliases` | A colored prompt in every terminal with colors, kitty included, which Debian's `.bashrc` leaves plain; `ls` and `ll` with eza, `y` for yazi, `wav2flac`, which converts the `.wav` files below the current folder to `.flac` with ffmpeg and deletes them, and a history search on Ctrl-R with fzf. |
| `.config/nano/nanorc` | Indents with four spaces, remembers the search history, and colors the interface and the syntax. |

## System settings
| File | What it does |
| --- | --- |
| `/etc/sudoers.d/hd-base` | Names the user and the system in the password prompt of sudo, `[sudo] password for rsq@metabunker:`, so a password asked over ssh shows which system it is for, also in a loop over the estate such as `hd-manager push-keys all`. It also lets the users in the group `sudo` run `ufw status`, `ufw status verbose` and `ufw status numbered` with sudo without a password, so they can see the state of the firewall. Only these command lines: sudo asks for the password for any other arguments of `ufw`. |
| `/etc/profile.d/local-bin-path.sh` | Adds `~/.local/bin` to the `PATH` of login shells, when that folder exists. |
| `/etc/apt/preferences.d/00-block-unwanted` | Keeps apt from installing `ifupdown`, as systemd-networkd runs the network, `os-prober` and `turnstile`. |
| `/etc/apt/apt.conf.d/50hyprdebian-languages` | Keeps apt from downloading the translations of the package descriptions, some 40 MB in `/var/lib/apt/lists`. That includes the English one, so `apt show` has no long descriptions. |
| `/etc/apt/apt.conf.d/50hyprdebian-no-recommends` | Keeps apt from installing the recommends of a package, so the system only gets what its packages depend on. The hd-* packages depend on everything they need. |
| `/etc/dpkg/dpkg.cfg.d/hyprdebian-excludes` | Has dpkg leave out of every package the documentation in `/usr/share/doc` but the copyright files, the translations in `/usr/share/locale`, the man pages in other languages than English, and the info pages. |
| `/usr/lib/systemd/system/hd-up.timer` | Runs `hd-up --unattended` with `hd-up.service` every Tuesday at 04:30, see [hd-up](#hd-up). |
| `/usr/lib/systemd/system/hd-zfs-scrub.timer`, `hd-zfs-trim.timer` | Scrub the ZFS pools on the second Sunday of the month and trim them on the first, with `/usr/lib/zfs-linux/scrub` and `trim` of zfsutils-linux, as its cron job does on a system with cron, which HyprDebian does not have. A pool is left out when its property `org.debian:periodic-scrub` or `org.debian:periodic-trim` is `disable`; at the default, `auto`, only a pool that is only on NVMe disks is trimmed. |
| `/usr/lib/systemd/system/getty@.service.d/numlock.conf` | Turns Num Lock on for a console before its login prompt shows, with `setleds`. When that fails, the login prompt still shows. |
| `/usr/lib/systemd/system/getty@.service.d/issue.conf` | Writes the login banner again with `hd-issue` before a console shows its login prompt, so it has the fingerprint of the Ed25519 host key that sshd has then, see [hd-issue](#hd-issue). When that fails, the login prompt still shows. |
| `/etc/update-motd.d/00-hyprdebian` | Shows the HyprDebian banner after a login on the console or over ssh, with the version of HyprDebian from `/etc/hyprdebian/version.json`, the suite of the HyprDebian packages and the Debian version, the kernel, the uptime, the load, the memory, the health of the ZFS pools and the RAID arrays, the failed units, and why a reboot is needed, as `hd-reboot-check` finds it. |
| `/etc/kernel/postinst.d/zz-hd-reboot-check` | Runs `hd-reboot-check --write` after a kernel is installed, so `/run/reboot-required` says that a reboot is due also when the kernel did not come with `hd-up`. Not in a chroot, such as that of the installer. |
| `/usr/lib/systemd/zram-generator.conf.d/hyprdebian.conf` | A swap in compressed RAM, `/dev/zram0`, of a quarter of the RAM, compressed with zstd, with priority 16384, so it is used before the swap on disk. |
| `/usr/lib/sysctl.d/50-zram.conf` | `vm.swappiness` 180, as swapping to zram is cheaper than dropping the page cache, and `vm.page-cluster` 0, as reading ahead does not help with zram. |
| `/usr/lib/systemd/resolved.conf.d/00-direct-uplink.conf` | systemd-resolved passes the queries straight to the name servers of the network: no stub resolver on 127.0.0.53, no cache, no LLMNR, no multicast DNS and no fallback servers. |

The files below `/usr/lib` are the defaults of the package: to change one, add a file of the same name, or a later one, in the same folder below `/etc`.

The postinst of the package:
- masks `systemd-firstboot.service`, the setup of the first boot, and `rpcbind.socket` and `rpcbind.service`, which `nfs-common` pulls in when it is installed, but which NFS version 4 does not need. It does this on the first installation, and on an upgrade from a version before 0.2, so a unit that the admin unmasks again stays unmasked on upgrades. A purge unmasks them. An upgrade from a version before 1.1 unmasks `systemd-preset-all.service` and `systemd-machine-id-commit.service`, which those versions masked as well;
- masks `systemd-sysupdate-reboot.timer` and `systemd-sysupdate-update.timer`, the timers of `systemd-sysupdate` of `systemd-container`, which `libvirt-daemon-driver-qemu` pulls in on the VM hosts. HyprDebian has no transfer definitions for them, so the reboot timer fails every night; `hd-up` upgrades the system and `hd-manager` schedules the reboots. It does this on the first installation, and on an upgrade from a version before 2.35, so a timer that the admin unmasks again stays unmasked on upgrades. On that upgrade, when systemd runs, it also stops the timers that are active, before it masks them, as a timer that is masked while it runs fails on the next reload of systemd, and clears the failed state of the timers and of `systemd-sysupdate-reboot.service`. A purge unmasks them;
- on an upgrade from a version before 1.11, renames the apt source `/etc/apt/sources.list.d/hyprdebian.local.sources`, the name of those versions, to `hyprdebian.sources`, unless that one already exists;
- removes `/etc/zfs/keys`, the folder of the pool keys from 2.36 to 2.39, when it is empty, and fails when it is not, naming what is in it, on every installation and upgrade, see [Pool keys](#pool-keys);
- makes the lock file of the [work lock](#work-lock) and the folder of the [pool keys](#pool-keys), `/etc/hyprdebian/hd-base/pool-keys`, with `systemd-tmpfiles`, on every installation and upgrade; a lock file that exists stays as it is;
- points `/etc/resolv.conf` at `/run/systemd/resolve/resolv.conf`, the name servers themselves, in place of `stub-resolv.conf`, as there is no stub resolver. It only replaces the link that systemd-resolved made. When that file is missing, because systemd-resolved does not run, as in the chroot of the installer, it is made with the name servers of the old link, so names keep resolving until systemd-resolved starts;
- diverts `/etc/issue` of base-files to `/etc/issue.debian` and runs `hd-issue`, see below, on every installation and upgrade. A removal of the package removes the banner of `hd-issue` and puts the one of base-files back;
- removes the files that `hyprdebian-excludes` leaves out from the packages that were installed before hd-base, on the first installation and on an upgrade from a version before 1.26: dpkg only applies the excludes to the packages it installs after. It reads the rules of that file, and the last rule that matches a path decides, as for dpkg. Directories that are left empty go too;
- on an upgrade from a version before 1.88, takes the write permission of the group and of others off the conffiles of hd-base. Versions before 1.85 installed the files of `etc/` with the mode of the checkout, which a umask of 002 left group-writable, and dpkg leaves a conffile whose content did not change as it is, mode and all, so a system upgraded from such a version kept them;
- on an upgrade from a version before 1.145, fills the estate domain, the field `domain` of the key `hd-network`, once from `hostname -d`, in lower case, with `hd-network-domain`, when the field is missing and `hostname -d` gives a name. A domain that `hd-network-domain` refuses is not set, and the upgrade goes on. Later upgrades leave the field alone, also when it was cleared; see [hd-network](hd-network.md#the-estate-domain);
- on an upgrade from a version before 1.146, moves the Debian mirrors in `/etc/apt/sources.list.d/debian.sources` from `http://` to `https://`, once: the URIs on `http://deb.debian.org/` and `http://security.debian.org/`, which the installer wrote. Other URIs and other sources, such as `hyprdebian.sources`, stay as they are, and so does a source the admin moves back to http later. apt checks the mirrors against the public CAs of `ca-certificates`;
- enables `hd-zfs-scrub.timer`, `hd-zfs-trim.timer`, `hd-up.timer`, `hd-revocation-fetch.timer` and `hd-cert-renew.timer` on their first installation, or the upgrade that brings them, by their preset, with the steps debhelper adds for a timer, and keeps the state the admin gave them over upgrades. The prerm stops them on a removal, but leaves a running `hd-up.service` alone, as the removal may be part of its upgrade, and the postrm masks them, so a reinstall keeps their state; a purge forgets it, and takes the estate root out of the store of the system. `hd-zfs-load-keys.service` gets the same steps, but is not started, as it runs at boot;
- empties `/etc/motd`, on the first installation like the masks, and diverts `/etc/update-motd.d/10-uname` of base-files to `10-uname.base-files`, which run-parts skips, as the banner already shows the kernel. A removal of the package puts it back. base-files only writes `/etc/motd` when it is missing.

An upgrade from a version before 1.121 also rebuilds the initrds of all kernels, with the trigger `hd-base-initrds`, once dpkg is done, so [hd-rollback](#hd-rollback) of this version is in each; the trigger `update-initramfs` only rebuilds that of the newest kernel.

## Services
Services are enabled on their installation as on Debian: a package that comes with a service enables it, unless a preset in `/usr/lib/systemd/system-preset` or `/etc/systemd/system-preset` says otherwise, see `man systemd.preset`. To keep a service from being enabled when its package is installed, add `disable <unit>` to a preset file below `/etc/systemd/system-preset`.

## Files
| Path | Purpose |
| --- | --- |
| `/usr/bin/hd-up` | Upgrades the system after a ZFS snapshot. |
| `/usr/bin/hd-reboot-check` | Tells whether a reboot is needed. |
| `/usr/bin/hd-reboot`, `/usr/bin/hd-poweroff` | Reboot and power off the system. |
| `/usr/bin/hd-sync-skel` | Brings the files of `/etc/skel` into the home directory. |
| `/usr/sbin/hd-issue` | Writes the login banner in `/etc/issue`. |
| `/usr/sbin/hd-link-repo` | Shows the HyprDebian repository and suite of apt, and switches them in an estate. |
| `/usr/sbin/hd-firmware` | Finds and installs the firmware packages that the hardware needs. |
| `/usr/sbin/hd-harden` | Hardens the SSH server, the kernel, the home directories and the firewall, and sets the recovery password. |
| `/usr/sbin/hd-zfs-passphrase` | Changes the passphrase of an encrypted ZFS pool. |
| `/usr/lib/hd-base/hd-rollback`, `/usr/share/initramfs-tools/hooks/hd-base` | Undoes an upgrade, see [hd-rollback](#hd-rollback), and the hook that puts it and the hash of the recovery password in every initrd. |
| `/usr/lib/hd-base/hd-enrol-system` | The system's half of an enrolment, which `hd-manager enrol`, `push-keys` and `push-keyring` copy to the system, and the checks of `hd-archive-keyring`, see [Enrolment](#enrolment). |
| `/usr/lib/hd-base/hd-estate-ssh`, `/usr/lib/systemd/system/hd-estate-ssh.*` | Writes the ssh config of the estate when its anchors change, see [The ssh config of the estate](#the-ssh-config-of-the-estate). |
| `/usr/lib/hd-base/hd-zfs-load-keys`, `/usr/lib/systemd/system/hd-zfs-load-keys.service` | Loads the pool keys of the data pools at boot, see [Pool keys](#pool-keys). |
| `/etc/hyprdebian/hd-base/pool-keys` | The pool keys of the data pools, `0750 root:sudo`, each key `0440 root:sudo`; the keys are not files of the package. |
| `/etc/ssh/sshd_config.d/05-hd-host-certificate.conf`, `/etc/ssh/sshd_config.d/06-hd-user-ca.conf`, `/etc/ssh/ssh_config.d/20-hd-estate.conf`, `/etc/ssh/ssh_config.d/21-hd-estate-hosts.conf`, `/etc/ssh/ssh_known_hosts` | The ssh config of the estate, written by `hd-estate-ssh`; not files of the package. |
| `/etc/hyprdebian/ca/hosts` | The list of hosts of the estate, written by `hd-revocation-fetch`, see [Estate anchors and timers](#estate-anchors-and-timers); not a file of the package. |
| `/usr/share/initramfs-tools/scripts/init-top/hd-recovery` | Asks for the recovery password before the shell of the recovery rows, see [The recovery password](#the-recovery-password). |
| `/usr/share/initramfs-tools/conf-hooks.d/hd-base` | Writes the initrds with mode 0600. |
| `/etc/hyprdebian/hd-base/recovery-password` | The yescrypt hash of the recovery password, written by `hd-harden --recpwd`, mode 0600, not a conffile. |
| `/usr/share/hd-base/templates/hyprdebian.sources.j2` | The template of the apt source of `hd-link-repo`. |
| `/usr/share/hd-base/templates/hyprdebian-estate.apt.conf.j2` | The template of `/etc/apt/apt.conf.d/60hyprdebian-estate`, the apt settings of the repositories of an estate, of `hd-link-repo` and `hd-enrol-system`. |
| `/usr/share/hd-base/templates/hd-estate-sshd.conf.j2`, `hd-estate-sshd-user-ca.conf.j2`, `hd-estate-ssh.conf.j2`, `hd-estate-ssh_known_hosts.j2`, `hd-estate-ssh-hosts.conf.j2` | The templates of the ssh config of the estate, which `hd-estate-ssh` writes. |
| `/usr/share/hd-base/templates/hd-harden-sshd.conf.j2`, `hd-harden-sysctl.conf.j2`, `hd-harden-modprobe.conf.j2` | The templates of `/etc/ssh/sshd_config.d/10-hd-harden.conf`, `/etc/sysctl.d/90-hd-harden.conf` and `/etc/modprobe.d/hd-harden.conf`, which `hd-harden` writes. |
| `/etc/hyprdebian/version.json` | The version of HyprDebian, `version.json` of the root of this repository, which is also the version of hd-base. The banners show it. A conffile. |
| `/etc/issue` | The login banner, written by `hd-issue`. The one of base-files is diverted to `/etc/issue.debian`. |
| `/etc/skel/.bash_aliases`, `/etc/skel/.config/nano/nanorc` | The files new users get, conffiles. |
| `/etc/sudoers.d/hd-base` | The password prompt of sudo with the user and the system, and lets the group `sudo` run `ufw status` without a password, a conffile with mode 0440. |
| `/etc/profile.d/local-bin-path.sh` | Adds `~/.local/bin` to the `PATH`, a conffile. |
| `/etc/apt/preferences.d/00-block-unwanted` | The packages apt never installs, a conffile. |
| `/etc/apt/apt.conf.d/50hyprdebian-languages` | No translations of the package descriptions, a conffile. |
| `/etc/apt/apt.conf.d/50hyprdebian-no-recommends` | No recommends, a conffile. |
| `/etc/dpkg/dpkg.cfg.d/hyprdebian-excludes` | The files dpkg leaves out, a conffile. |
| `/usr/lib/systemd/system/hd-zfs-scrub.*`, `hd-zfs-trim.*` | The monthly scrub and trim of the ZFS pools. |
| `/usr/lib/systemd/system/hd-up.*` | The weekly unattended upgrade. |
| `/usr/sbin/hd-revocation-fetch`, `/usr/lib/systemd/system/hd-revocation-fetch.*` | Fetches the revocation lists of the Estate CA every 15 minutes, see [Estate anchors and timers](#estate-anchors-and-timers). |
| `/usr/sbin/hd-cert-renew`, `/usr/lib/systemd/system/hd-cert-renew.*`, `/var/lib/hd-cert-renew/state.json` | Renews the certificates of the Estate CA the system holds, and the result of their last renewal. |
| `/etc/hyprdebian/ca` | The anchors, the lists and the machine key and certificate of a system in an estate; not files of the package. |
| `/usr/local/share/ca-certificates/hyprdebian-estate-root.crt` | The estate root in the store of the system, put there by `hd-revocation-fetch`. |
| `/etc/update-motd.d/00-hyprdebian` | The banner after a login, a conffile. |
| `/etc/kernel/postinst.d/zz-hd-reboot-check` | Writes `/run/reboot-required` after a kernel is installed, a conffile. |
| `/usr/lib/systemd/system/getty@.service.d/numlock.conf` | Num Lock on the console. |
| `/usr/lib/systemd/system/getty@.service.d/issue.conf` | The login banner before each login prompt. |
| `/usr/lib/systemd/zram-generator.conf.d/hyprdebian.conf` | The zram swap. |
| `/usr/lib/sysctl.d/50-zram.conf` | The sysctls for the zram swap. |
| `/usr/lib/tmpfiles.d/hd-base.conf`, `/run/hd-work.lock` | Makes the lock file of the [work lock](#work-lock), and that file, and the folder of the [pool keys](#pool-keys). |
| `/usr/lib/python3/dist-packages/hyprdebian` | The Python package `hyprdebian`, see [Jobs](#jobs) and [Work lock](#work-lock). |
| `/usr/lib/systemd/resolved.conf.d/00-direct-uplink.conf` | The config of systemd-resolved. |
| `/usr/bin/hd-config-*`, `/etc/hyprdebian/config.json` | The hyprdebian configuration, see [hd-config](hd-config.md#files). |
| `/usr/sbin/hd-network-*`, `/usr/lib/hd-network`, `/usr/share/hd-network`, `/usr/lib/systemd/network/*.link` | The network configuration, see [hd-network](hd-network.md#files). |
| `/usr/sbin/hd-secboot`, `/etc/hyprdebian/secboot` | The Secure Boot keys, see [hd-secboot](hd-secboot.md#files). |
| `/usr/share/man/man7/hd-base.7.gz`, `/usr/share/man/man1/hd-up.1.gz`, `/usr/share/man/man1/hd-reboot-check.1.gz`, `/usr/share/man/man1/hd-reboot.1.gz`, `/usr/share/man/man1/hd-poweroff.1.gz`, `/usr/share/man/man1/hd-sync-skel.1.gz`, `/usr/share/man/man8/hd-issue.8.gz`, `/usr/share/man/man8/hd-link-repo.8.gz`, `/usr/share/man/man8/hd-firmware.8.gz`, `/usr/share/man/man8/hd-harden.8.gz`, `/usr/share/man/man8/hd-zfs-passphrase.8.gz`, `/usr/share/man/man8/hd-rollback.8.gz`, `/usr/share/man/man8/hd-revocation-fetch.8.gz`, `/usr/share/man/man8/hd-cert-renew.8.gz`, `/usr/share/man/man8/hd-enrol-system.8.gz`, `/usr/share/man/man8/hd-estate-ssh.8.gz`, `/usr/share/man/man8/hd-zfs-load-keys.8.gz` | The man pages. |

## Jobs
`hd-base` installs the Python package `hyprdebian` in `/usr/lib/python3/dist-packages/hyprdebian`, with the code that other hd-* packages share. Its module `hyprdebian.job` holds the format of the jobs of the estate and their signatures, see [ADR 0001](../adr/0001-jobs-signed-by-manager.md); `hd-agent`, `hd-dashboard` and `hd-manager` import it and depend on `hd-base` 1.139 or later, which brings the limit on sequence numbers ahead of the clock. A job is one command for one host, to run once, not before `not_before` and not after `expires`, with a sequence number that is the time the manager signed it, in microseconds since the Unix epoch:
```json
{
    "job": {"sequence": 1795000000000000, "host": "desk", "command": "upgrade", "not_before": 1795000000, "expires": 1795086400},
    "signature": "-----BEGIN SSH SIGNATURE-----\n...\n-----END SSH SIGNATURE-----\n"
}
```

- `check` checks the fields: exactly these five, `sequence` a positive integer, `host` a host name, `command` one of the known commands, `upgrade` or `reboot`, and `not_before` and `expires` integers, `expires` after `not_before`.
- `sequence_at` gives the sequence number of a job signed at a time: that time in microseconds.
- `too_far_ahead` is true for a sequence number more than `AHEAD_LIMIT`, 5 minutes, ahead of a clock; `hd-agent` and `hd-dashboard` refuse such a job, so no job can push the sequence beyond the near future.
- `canonical` gives the canonical JSON of a job, which is what is signed: sorted keys, no spaces.
- `sign` signs a job with `ssh-keygen -Y sign -n hd-job` and a private key, which asks for its passphrase on the terminal.
- `sign_all` signs a list of jobs in one run of `ssh-keygen`, so the passphrase is asked for once, as `hd-manager` does, see [hd-manager](hd-manager.md).
- `verify` checks a signed job against a list of Ed25519 public keys, the `manager_keys`, with `ssh-keygen -Y verify` and an allowed-signers file in a temporary directory, which gives every key the principal `hd-manager` for the namespace `hd-job` only. It raises `SignatureError` when the signature does not verify against any of the keys, so for a job signed by another key, a changed field, another namespace or a malformed signature, and `JobError` when the job or a key is malformed.

The tests in `packages/hd-base/tests/test_job.py` sign jobs with test keys that they make in a temporary directory.

## Work lock
The module `hyprdebian.work` holds the work lock, `/run/hd-work.lock`, which keeps a reboot job from rebooting the system while it is being upgraded, backed up or restored:
- `hold` holds it shared. [hd-up](#hd-up) and `hd-backup write`, `hd-backup write-tape`, `hd-backup-vm`, `hd-backup-vms` and `hd-restore-vm` of [hd-backup](hd-backup.md) hold it from before they change anything until they end, so any number of them can run at the same time. When a reboot job has the lock, `hold` raises `WorkLockError`, and the command stops with the error that the system is about to reboot.
- `take` takes it exclusively, for a reboot job of [hd-agent](hd-agent.md#reboot), or gives `None` while any of these commands holds it.

Only a reboot job waits for the work lock; a reboot by hand ignores it. The kernel frees the lock when the process that holds it ends, however it ends, and the commands that the process runs do not inherit it. It is an open file description lock on a file that only root can write: every user can hold it shared, as `hd-backup` does not run as root, but only root can take it exclusively.

`/usr/lib/tmpfiles.d/hd-base.conf` makes the file at boot, and the postinst on an installation or upgrade. The tests in `packages/hd-base/tests/test_work.py` use a lock file in a temporary directory.

## Issuance log
The module `hyprdebian.issuance`, since 2.1, holds the format of the issuance log of the Estate CA and the check of its chain, see [ADR 0011](../adr/0011-issuance-log-is-the-source-of-truth.md). The issuer of [hd-ca](hd-ca.md#issuance-log) writes the log; `hd-dashboard` and `hd-manager` check the copy they fetch with it, so they share the check.

The log is a text file with one entry per line, each the canonical JSON of an object: sorted keys, no spaces, ASCII only. Every entry has `number`, its place in the log from 1, `time`, a Unix timestamp, `event`, such as `issue` or `revoke`, and `prev`, the hash of the entry before it, or 64 zeros for the first; the other fields are those of the issuer. The hash of an entry is the SHA-256 of its line, without the newline, in lower-case hex.

- `verify` checks a log and returns its `Chain`: the entries, their hashes and `last_hash`. It raises `LogError`, naming the first entry that is wrong, when a line is not the canonical JSON of an entry, a number is not one more than the one before, or a `prev` is not the hash of the entry before, so an edited or removed entry is found at the entry after it. An entry edited or removed at the end breaks no chain: given `known`, the number and hash of an entry seen before, `verify` also raises when the log is shorter than that number or has another hash there.
- `append_entry` makes the next entry after a chain, for the issuer.

The tests in `packages/hd-base/tests/test_issuance.py` make a log and check it whole, edited, with an entry removed, reformatted, and against an entry seen before.

## CA requests
The module `hyprdebian.ca_request`, since 2.2, holds the format of the requests of the managers to the issuer of the Estate CA and their signatures, see [ADR 0008](../adr/0008-always-on-issuer-with-offline-root.md). `hd-manager` signs them; the issuer of [hd-ca](hd-ca.md#manager-requests) checks them against its `manager_keys` and carries them out. A request has the form of a job, signed in a namespace of its own:
```json
{
    "request": {"kind": "cut-off", "time": 1795000000, "nonce": "5f0c6a2e9b7d41c3a8e2f6b0d4c19a77", "name": "client.example.net"},
    "signature": "-----BEGIN SSH SIGNATURE-----\n...\n-----END SSH SIGNATURE-----\n"
}
```

Every request has `kind`, `time`, when it was signed, a Unix timestamp, and `nonce`, 32 random lower-case hex digits, and the fields of its kind, no others:

| Kind | Fields |
| --- | --- |
| `enrol` | `name`, the full name of the system; `roles`, a list of `ca`, `dash`, `repo`, `repo-dev` and `buildserver`, each once; `replace`, true or false; `machine` and `server`, a certificate signing request in PEM or `null`; `host` and `upload`, an ssh public key or `null`. A `server` needs a role of `ca`, `dash`, `repo` or `repo-dev`, an `upload` the role `buildserver`, and one of the four must be there. |
| `enrol-key` | `key_id`, the Key ID of a FIDO2 key of the owner, `<user>@<key name>`; `public_key`, its public key. |
| `cut-off` | `name`, the full name of the system. |
| `revoke-key` | `key_id`. |

- `check` checks the fields; a value of text is at most 8192 characters.
- `new` makes a request of a kind with its fields, the time of the clock and a new nonce.
- `canonical` gives its canonical JSON, which is what is signed: sorted keys, no spaces, ASCII only.
- `sign` signs a request with `ssh-keygen -Y sign -n hd-ca` and a private key, which asks for its passphrase or a touch on the terminal.
- `verify` checks a signed request against the `manager_keys` with `ssh-keygen -Y verify` and an allowed-signers file that gives every key the principal `hd-manager` for the namespace `hd-ca` only, and returns the request and the `SHA256:` fingerprint of the key that signed it. A signed job, in the namespace `hd-job`, is no request, and a request is no job. It raises `SignatureError` when the signature does not verify against any of the keys, and `RequestError` when the request or a key is malformed.
- `off_the_clock` is true for a request more than `CLOCK_LIMIT`, 5 minutes, off a clock. The issuer refuses such a request, and one whose nonce it has seen.

The tests in `packages/hd-base/tests/test_ca_request.py` check the fields of every kind and sign requests with test keys that they make in a temporary directory, also one in the namespace of the jobs.

## Session requests
The module `hyprdebian.session_request`, since 2.43, holds the format of the session requests to the issuer of the Estate CA and the check of their signature, see [ADR 0016](../adr/0016-one-touch-opens-the-estate-for-2-minutes.md). A session request asks for a session certificate, a login certificate of 2 minutes for a key the desktop made in memory, on one touch of a FIDO2 key of the owner; the issuer of [hd-ca](hd-ca.md#session-certificates) checks it and signs the certificate. It is signed with the FIDO2 key in a namespace of its own, for the one estate:
```json
{
    "request": {"key_id": "rsq@fido-a", "public_key": "ssh-ed25519 AAAA...", "time": 1795000000},
    "signature": "-----BEGIN SSH SIGNATURE-----\n...\n-----END SSH SIGNATURE-----\n"
}
```

`key_id` is the Key ID of the FIDO2 key, `<user>@<key name>` as in its login certificate, `public_key` the session public key, an `ssh-ed25519` key, and `time` when it was signed, a Unix timestamp; no other field.

- `check` checks the fields, and `new` makes a request at the time of the clock.
- `canonical` gives its canonical JSON, which is what is signed: sorted keys, no spaces, ASCII only.
- `namespace` gives the namespace of an estate, `hd-session@<domain>`: no other namespace of the estate, `hd-ca` or `hd-job`, nor that of another estate, makes a signature that is taken.
- `split_signed` gives the request and the signature of a signed request, checked for form.
- `parse_signature` reads an SSHSIG signature without checking it: the public key that made it, its type, the namespace, the hash algorithm, and for a FIDO2 key, `sk-ssh-ed25519@openssh.com`, the flags of the authenticator and its signature counter. `ssh-keygen -Y verify` checks a signature with its flags and counter, but neither prints them nor refuses one without `FLAG_USER_PRESENCE`, the flag of a touch: the issuer reads them here.
- `verify` checks with `ssh-keygen -Y verify` that a signature was made with one key, in the namespace of the domain, over the canonical JSON of the request, and raises `SignatureError` when it was not.
- `off_the_clock` is true for a request more than `CLOCK_LIMIT`, 60 seconds, off a clock.

The tests in `packages/hd-base/tests/test_session_request.py` check the fields, the canonical JSON and the namespace, read the flags and the counter of signatures, and verify them, also over another request, in another namespace or domain, and of another key. No test has a FIDO2 key: `tests/sk_fixture.py` makes an `sk-ssh-ed25519@openssh.com` key whose Ed25519 key `openssl` makes, and signs with it as `ssh-keygen -Y sign` does with a FIDO2 key, with the flags and the counter of the test, which `ssh-keygen -Y verify` takes as it takes those of a real key; the tests of hd-ca use it too.

## Estate anchors and timers
A system is in the estate once the anchors are in `/etc/hyprdebian/ca`: enrolment from a manager installs them, and `hd-ca init` on `ca`. The X.509 root of the Estate CA, `estate-root.pem`, switches estate mode on, not the estate domain; without it the system behaves as a system outside an estate, also with a domain. Next to it are the combined CRL file `crl.pem`, the KRLs `host.krl` and `user.krl`, and `host-ca.pub` and `user-ca.pub`, each with the online and then the standby ssh CA key, all readable by everyone; the machine key and certificate are in `machine/`, root 0600. The server key and certificate of a role are in the folder of the service that uses them, readable by it alone: `/var/lib/hd-ca/server` of `hd-ca.service` on `ca`, `/etc/hyprdebian/ca/server`, root 0700, for the other roles.

Two timers of hd-base work with them. They are enabled on every system, but their services have a `ConditionPathExists` on the root, and the commands check it too, so they do nothing until the anchors are installed.

`hd-revocation-fetch.timer` runs `hd-revocation-fetch` every 15 minutes, with a random delay of up to 5 minutes, from 2 minutes after the boot. A run:
1. puts the root in the store of the system, as `/usr/local/share/ca-certificates/hyprdebian-estate-root.crt`, with `update-ca-certificates`, when it is not there yet or another one is;
2. fetches `crl.pem`, `host.krl` and `user.krl` from `https://ca.<domain>/`, the domain of the key `hd-network`, checking the server against the estate root alone, by its full name, over TLS 1.3, without a client certificate, so a system whose machine certificate expired still gets them. TLS authenticates the lists; the CRL of the root in the CRL file is also checked against the root;
3. keeps a list only when it is newer than the one it holds: a CRL file when the CRL Number of the issuer, which the CRLs of its intermediates carry, is higher and that of the CRL of the root is not lower, a KRL when its `krl_version` is higher. An older list, as a replayed one, is refused, and the journal says so. A list that is kept replaces the old one by an atomic rename;
4. after a new CRL file, reloads `hd-dashboard.service` and `hd-ca.service`, each where it runs and can reload, so they rebuild their TLS contexts. sshd reads the KRLs at every login, apt the CRL file at every fetch. The nginx of [hd-repo](hd-repo.md) is not reloaded: it asks for no client certificate, so it reads no CRL file;
5. after a new user KRL, ends the ssh connections to the system whose login it revokes now, as sshd checks the KRL only at a login (REV-10). sshd logs every login with a key in the journal, `Accepted publickey for <user> from <address> port <port> ssh2: <type> SHA256:<key>`, for a certificate followed by `ID <Key ID> (serial <n>) CA <type> SHA256:<CA key>`, from `sshd-session`, the process that holds the connection, as root, until it ends. For each such line of the current boot whose key, certificate (by serial or Key ID of its CA) or CA key the new KRL revokes, as `ssh-keygen -Q -l` lists it, the process of the line gets a `SIGTERM` when it still runs as root under the name `sshd-session` (or `sshd` of an older OpenSSH) and started no later than a minute after the line, so a PID that was used again is left alone; that ends the connection with every session and forwarding on it, and the journal names each one. So a revoked key is out of every system within one run after the issuer revoked it. Connections from the system to other hosts are left alone (ACC-9);
6. fetches the list of hosts, `https://ca.<domain>/hosts`, with the same checks: the short names of the hosts of the estate with a valid host certificate, one per line ([hd-ca](hd-ca.md#the-list-of-hosts), CA-16). Every line must be a host name of one label, `[a-z0-9]([a-z0-9-]*[a-z0-9])?`; when one is not, the whole answer is refused, the list held stays, the journal says so and the run fails. A list that differs from the one held replaces `/etc/hyprdebian/ca/hosts`, 0644, by an atomic rename, and the journal names the hosts added and removed; an empty answer is an empty list. `hd-estate-ssh.path` then points the tab completion of bash at it, see [The ssh config of the estate](#the-ssh-config-of-the-estate) (SSH-19). An issuer that answers 404, older than 2.46, leaves the list held as it is, without an error. A host enrolled or cut off is in the list, or gone from it, within a run; `sudo systemctl start hd-revocation-fetch.service` takes it at once.

When `ca` cannot be reached, it keeps the lists it has and says so in the journal, and ends without an error: a missing or stale list never rejects a valid certificate. `hd-revocation-fetch --status` shows the CRL Numbers and `krl_version`s the system holds, and the number of hosts in its list and when that last changed, for any user.

`hd-cert-renew.timer` runs `hd-cert-renew` every 6 hours, with a random delay of up to an hour, and after the boot when the system was off then; a renewal that fails is tried again at the next run. It renews each certificate of the system at two thirds of its lifetime, 8 weeks of 12: the machine certificate first, then the server certificate of the role, the ssh host certificate `/etc/ssh/ssh_host_ed25519_key-cert.pub` and the upload certificate of the build server, `/var/lib/hd-buildserver/.ssh/id_ed25519-cert.pub`. It asks `https://ca.<domain>/renew` over mTLS with the current machine certificate. X.509 certificates get a new EC P-256 key, made on the system, at every renewal; the host and upload certificates keep their key. Each answer is checked before it is written: an X.509 certificate for the new key that the root verifies, or an ssh certificate of the right kind for the same key by a CA key of `host-ca.pub` or `user-ca.pub`, with the same name and valid now. The new files replace the old ones by an atomic rename with the owner, group and mode of the old ones, and the service that uses the certificate is reloaded: the one of the server certificate (`hd-ca.service` for `/var/lib/hd-ca/server` on `ca`, `nginx.service` for `/etc/hyprdebian/ca/server` on `repo` and `repo-dev`), `ssh.service` for the host certificate. `hd-dashboard.service`, which uses `/etc/hyprdebian/ca/server` on `dash`, is restarted instead, as systemd hands it the server key at its start alone. Each is reloaded or restarted only where it runs.

A machine certificate that has expired renews nothing: the command says so and fails, and the system is enrolled again. Without a machine certificate, before enrolment has installed one, it does nothing. The serial, the end, the moment of renewal and the result of the last renewal of each certificate are kept in `/var/lib/hd-cert-renew/state.json`, mode 0644, for the report; `hd-cert-renew --status` shows them, for any user. A certificate that another one replaced without a renewal, as at an enrolment with `--replace` after a cut-off, loses the failed renewal of the one before at the next run, so the dashboard does not keep showing it.

The module `hyprdebian.estate`, since 2.3, holds what both share: the paths of the anchors, the domain, the versions of the lists, the atomic replace, the reload of units and the connection to the issuer. The tests in `packages/hd-base/tests/test_revocation_fetch.py` and `test_cert_renew.py` run the issuer of `packages/hd-ca/lib` on a free port of localhost, enrol a system there and run the commands on it, with its clock moved forward for the renewals; they cover doing nothing without the anchors, a cut-off that reaches the system in one run, a list replayed by a fake server, the atomic replace, the moment of renewal, an expired machine certificate and the lists that stay when the issuer cannot be reached; and the list of hosts: taken with the hosts added, the same list that changes nothing, a host cut off gone at the next run, the list held kept when the issuer cannot be reached, answers 404 or sends a line that is no host name (a space, `Host *`, an empty line, a last line without its newline, CRLF, a leading hyphen, a full name, a byte that is no ASCII), and an empty list. For REV-10 they cover what a KRL made by `ssh-keygen -k` revokes (a key, a CA key, serials, ranges and Key IDs of a CA), the login lines of sshd, also from a fake `journalctl`, the processes that are ended and those left alone (another key, a process gone, of a user, of another name or started later, as after a PID used again) on a fake `/proc`, and a connection with a certificate to a real `sshd` of the user, which is ended once its key is in the KRL.

## The ssh config of the estate
`hd-estate-ssh`, `/usr/lib/hd-base/hd-estate-ssh`, writes the ssh config of a system in the estate (SSH-1 to SSH-3). It is not run by hand: the postinst runs it on every installation and upgrade, so a system enrolled under 1.x gets it with the upgrade to 2.x, the enrolment script runs it once the host certificate is installed, and `hd-estate-ssh.path` runs it whenever `/etc/hyprdebian/ca/host-ca.pub`, `/etc/hyprdebian/ca/host.krl`, `/etc/hyprdebian/ca/user-ca.pub`, `/etc/hyprdebian/ca/user.krl`, `/etc/hyprdebian/ca/hosts` or `/etc/ssh/ssh_host_ed25519_key-cert.pub` changes, as `hd-ca init` on `ca`, enrolment, `hd-revocation-fetch` and `hd-cert-renew` make them. A run writes what the system has now, so a second one changes nothing; `man hd-estate-ssh` describes it.

| File | Written when | What it does |
| --- | --- | --- |
| `/etc/ssh/sshd_config.d/05-hd-host-certificate.conf` | the estate root is installed and `/etc/ssh/ssh_host_ed25519_key` and its certificate are there | `HostKey` and `HostCertificate` of that key: sshd offers only its Ed25519 host key, with the host certificate. With a `HostKey` set, sshd loads no other host key and the postinst of openssh-server makes no other one; enrolment deletes the old ones. |
| `/etc/ssh/sshd_config.d/06-hd-user-ca.conf` | the estate root is installed and `user-ca.pub` and `user.krl` are there | `TrustedUserCAKeys /etc/hyprdebian/ca/user-ca.pub` and `RevokedKeys /etc/hyprdebian/ca/user.krl`: sshd takes the certificates of the online and the standby user CA whose principal is the login name, next to the keys of an `authorized_keys`, so a login with the owner's certificate works on an enrolled system before [`hd-harden --ssh`](#hd-harden) turns the `authorized_keys` off, which [hd-manager enrol](hd-manager.md#enrolment) tries first (ENR-6, step 9). |
| `/etc/ssh/ssh_known_hosts` | the estate root is installed, the estate domain is set, and `host-ca.pub` and `host.krl` are there | `@cert-authority *.<domain>` for each key of `host-ca.pub`, the online and the standby host CA. |
| `/etc/ssh/ssh_config.d/20-hd-estate.conf` | as `ssh_known_hosts`, after it | `CanonicalizeHostname yes` with `CanonicalDomains <domain>` and `CanonicalizeMaxDots 0`, so `ssh client` connects to `client.<domain>`; `RevokedHostKeys /etc/hyprdebian/ca/host.krl`, so a host key or host certificate in the host KRL is refused; for `*.<domain>`, `StrictHostKeyChecking yes` and `UserKnownHostsFile none`, so a personal `known_hosts` entry does not count for a host of the estate and a host without a valid certificate is refused. After it come the client settings of other packages: each template `*.conf.j2` in `/usr/share/hd-estate-ssh/client.d`, in the order of their names, rendered with the same domain, such as those of [hd-desktop](hd-desktop.md#the-owners-ssh-certificates) for the owner's certificates and the ControlMaster. |
| `/etc/ssh/ssh_config.d/21-hd-estate-hosts.conf` | the estate root is installed, the estate domain is set, and `/etc/hyprdebian/ca/hosts`, the list of hosts of `hd-revocation-fetch`, holds at least one name and no line that is no host name | `GlobalKnownHostsFile /etc/hyprdebian/ca/hosts` in a block `Host !*`, which never matches a host (SSH-19). bash-completion reads the names of every file a `GlobalKnownHostsFile` line of the ssh config names, in whatever block, and offers them for `ssh`, `scp`, `sftp`, `rsync`, `ping`, `traceroute`, `dig` and the others, so `ssh meta<Tab>` and `ping meta<Tab>` complete `metabunker`. ssh itself never reads the file, so every connection is the same with it and without it. A `Host` line with the names would do for ssh, scp, sftp and rsync alone: bash-completion takes the aliases of the `Host` lines only for those. A file of its own, so nothing of `20-hd-estate.conf` is ever in that block. |

After a change of one of the two files of sshd, sshd checks its config with `sshd -t`; when it refuses it, both are put back, and otherwise `ssh.service` is reloaded. A host outside the domain, such as a live ISO or GitHub, keeps trust on first use (SSH-3). ssh refuses every host while `RevokedHostKeys` names a file that is not there, and sshd every key while `RevokedKeys` does, so the client config is written only once `host.krl` is installed and the user CA of sshd only once `user.krl` is, which are replaced only by a rename after that (SSH-14). ssh takes the first value it reads, and `~/.ssh/config` comes before `/etc/ssh/ssh_config.d`. A package that adds or removes a template in `/usr/share/hd-estate-ssh/client.d` runs `hd-estate-ssh` in its postinst and postrm. Without what a file needs, the file is removed, so a system outside an estate keeps the ssh config of Debian, as in 1.x. Each file starts with the line `# Written by hd-estate-ssh of hd-base`; an `ssh_known_hosts` without it is left alone outside the estate and replaced in it, and a purge of hd-base removes the files with it.

The tests in `packages/hd-base/tests/test_estate_ssh.py` run it on a temporary folder: nothing without the anchors, the domain, `host.krl`, `user.krl` or the host certificate, the files that go with the anchors, a second run that changes nothing, a drop-in that sshd refuses, a `host-ca.pub` that is no key, the client settings of other packages, and the file of the hosts with the list: written, unchanged when the list changes, not written without a list, with an empty one or one with a bad line, removed with the list, the domain and the anchors, and one of another left alone. With the real ssh they check the options of a host of the estate and of one outside it with `ssh -G`, the same options with the file of the hosts and without it for hosts in and out of the list, also of a file after it, and with bash-completion the names it offers from the list, for ssh and for ping; and connect to an sshd of the user on a free port: through the certificate, also with another key for the host in the user's `known_hosts`, refused for another name, refused once the host key is in the KRL, and refused for a host without a certificate; and a login with a certificate of the standby user CA next to a key of an `authorized_keys`, refused once the key is in the user KRL.

## Enrolment
`hd-manager enrol <host>` on a manager enrols a system, a new install or one of 1.x, see [hd-manager](hd-manager.md#enrolment). It copies `hd-enrol-system` of its own hd-base, `/usr/lib/hd-base/hd-enrol-system`, with what it pushes into a temporary folder in the home of the user it logs in as on the system, and runs that copy with sudo, so 1.x and 2.x run the same script. The script needs only `python3` with jinja2, `openssl`, `ssh-keygen` and `dpkg`. It is not run by hand; `man hd-enrol-system` describes it.

- `prepare <folder> --name <host> --domain <domain> [--replace]` refuses when the host name of the system is not `<host>`, its estate domain is another one, or the pushed package `hd-archive-keyring` does not pass the checks of `check-keyring`, finds the roles from the packages (`hd-repo` gives `repo`, or `repo-dev` on the host of that name, `hd-dashboard` gives `dash`, `hd-ca` gives `ca`, `hd-buildserver` gives `buildserver`), and makes the new keys in `/etc/hyprdebian/ca/pending`, root 0700: on a system without a valid machine certificate, or with `--replace`, a machine key, a new Ed25519 host key, a server key with a role that serves HTTPS and an upload key of the user `hd-buildserver` with the role `buildserver`; on an enrolled system only those of a role added later, and none when it holds every certificate of its roles (ENR-8). It writes the request into `<folder>/request.json` and changes nothing else, so an enrolment that stops here leaves the system as it was.
- `install <folder> [--dev]` checks every certificate of the answer of the issuer against its pending key, the full name and the pushed anchors before it changes anything; when `prepare` made no keys there is no answer, and it installs everything else alone, so `enrol` run again finishes the rest of an enrolment. Then it installs the anchors and lists in `/etc/hyprdebian/ca`, the machine key and certificate, the server key and certificate, reloading nginx on `repo` and `repo-dev` so it serves the new one and restarting `hd-dashboard.service` on `dash`, which starts it the first time, the new host key and its certificate with every other host key deleted and sshd reloaded, the upload key and certificate of `hd-buildserver`; writes `manager_keys` into the settings of hd-agent, hd-dashboard and hd-ca, those that are installed; sets the estate domain when it is missing; puts the root in the store of the system; installs the pushed package `hd-archive-keyring` as `install-keyring` does, with the keyrings of both repositories, `repo` and `repo-dev`; writes `/etc/apt/apt.conf.d/60hyprdebian-estate`, with which apt trusts only the estate root for `repo.<domain>` and `repo-dev.<domain>` and checks the CRL file (TLS-4), and writes `hyprdebian.sources` for `https://repo.<domain>/`, or `https://repo-dev.<domain>/` with `--dev`, with the suite the system has; copies the owner's FIDO2 key handles into the `~/.ssh` of the user; writes [the ssh config of the estate](#the-ssh-config-of-the-estate) with `hd-estate-ssh` of the system, where hd-base has it, as on 1.x it comes with the upgrade; enables `hd-cert-renew.timer` and `hd-revocation-fetch.timer` where hd-base has them, as on 1.x they come with the upgrade; and writes the login banner again, which shows the new host key.
- `push-keys <folder>` writes `manager_keys` into the same settings, for `hd-manager push-keys`.
- `check-keyring <deb> [--json]` checks a package `hd-archive-keyring` against the one installed on the system, if any, and changes nothing; any user may run it. It reads the package with `dpkg-deb` and the keyrings with a small reader of OpenPGP packets, and refuses a package that is not `hd-archive-keyring`, whose version is not a whole number from 1 up, that holds anything but the two keyrings and the man page or has a maintainer script, a keyring with other than one primary key, a secret key or a key of another version than 4, a primary key other than that of the same keyring of the installed package, or an older version than the installed one (BLD-2). The fingerprint of a primary key is the one of version 4, SHA-1 of `0x99`, the length of the key packet and the packet. It prints the version, the primary keys and the version installed, or with `--json` the same as JSON, for `hd-repo-key import` and `hd-manager`, which run `/usr/lib/hd-base/hd-enrol-system` itself.
- `install-keyring <deb>` runs the same checks, installs the package with `dpkg -i` unless that version is installed already, which is no error, and removes the keyrings of 1.x, `/usr/share/keyrings/hyprdebian-archive-keyring.pgp` and `hyprdebian-dev-archive-keyring.pgp`, when no package owns them, by the file lists of dpkg; for `hd-manager push-keyring`.

The tests in `packages/hd-base/tests/test_enrol_system.py` run the script on a fake root against the issuer of `packages/hd-ca/lib`: the roles from the packages, the refusal of another host name and domain, the keys `prepare` makes and that it changes nothing else, a whole enrolment with every file it installs, an answer for another key or name, a re-run with a role added later, a re-run without new keys whose `install` puts the source and settings back without an answer and leaves the same version of `hd-archive-keyring` as it is, the keyrings of 1.x removed when no package owns them and kept when one does, `--replace`, the key handles and `push-keys`; and the checks of `check-keyring` and `install-keyring` on packages built with `dpkg-deb` from made-up keyrings: another package, a version that is no whole number, an extra file, a missing keyring, a maintainer script, a second or no primary key, a secret key, a key of version 5 or 6, data that is no keyring or no package, another primary key than the installed one, an older version, the same version that installs nothing, a newer one with a new subkey, a package refused before the issuer is asked and one refused by `install`, old packet headers and long lengths; and the package of a test vault, whose fingerprints are those gpg gives.
