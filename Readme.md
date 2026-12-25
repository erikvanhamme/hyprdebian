# HyprDebian
This repo holds the HyprDebian packages and the installer.

HyprDebian is a Debian unstable based custom distro focussing on Hyprland.

It is intended to be lightweight.

This is my personal daily driver OS. I target this to have exactly one user, who will be extremely happy.

Feel free to experiment with it.

## Highlights

1.  Clean installation of Hyprland.
2.  No animations, eye candy or other unneeded crap.
3.  Support for wired networks and (optional) wifi networks.
4.  Uses yazi as file manager.
5.  No pointy-clicky GUI's for any configuration. Nano is your configuration tool.
6.  Automatic login to graphical session. See [hd-desktop](docs/packages/hd-desktop.md).
7.  Keyboard shortcuts for the commonly used tools.
8.  An application launcher for the other tools, with hd-menu.
9.  Basic notification system using mako.
10. Optional printing support through cups, configured via the cups web interface. See [hd-cups](docs/packages/hd-cups.md).
11. Optional laptop support: notifications of the battery level and of the charger. See [hd-laptop](docs/packages/hd-laptop.md).
12. Optional docker support. See [hd-docker](docs/packages/hd-docker.md).
13. Optional QEMU/KVM support. See [hd-qemu-kvm](docs/packages/hd-qemu-kvm.md).
14. Optional backup tool for offline hard drives and LTO tape. See [Backup tool](docs/HyprDebian/Backup%20tool.md).
15. Optional status reports to a dashboard that shows all hyprdebian systems on one page. See [hd-dashboard](docs/packages/hd-dashboard.md) and [hd-agent](docs/packages/hd-agent.md), and upgrades of the systems scheduled with signed jobs, see [hd-manager](docs/packages/hd-manager.md).

## System overview

- **Base:** Debian unstable (sid), with extra packages from the HyprDebian repository. A system without the desktop can also run on trixie.
- **Storage:** ZFS on root, encrypted by default, on a single drive or mirrored over two drives. There is no boot pool. The installer takes the snapshot `rpool/hyprdebian@install`, and `hd-up` takes one before every upgrade.
- **Boot:** hd-bootloader, a small UEFI bootloader that boots UKIs from the EFI system partitions, signed with the Secure Boot keys of the owner.
- **Session:** systemd, with uwsm managing the Hyprland session and greetd for the login.
- **Desktop:** Hyprland, with kitty as terminal, hd-menu as launcher and menus, and mako for notifications.
- **Audio:** PipeWire, with wiremix as mixer.
- **Network:** systemd-networkd, with iwd for wifi.

See [About](docs/HyprDebian/About.md) for more.

## Installation

Please note: the installer will not do any handholding. If it asks questions, you better have the right answers.

### From the HyprDebian live ISO

The HyprDebian live ISO is a small Debian trixie live system with a text console, ZFS support, an ssh server that allows logging in with a password, the package `hd-installer` installed, and every hd-* package in a local repository, which the installer installs them from. The Debian packages still come from the Debian mirrors, so the installation needs internet access, but no HyprDebian repository.

Build every package, then the ISO in a container of `hd-build:trixie`, the build image of trixie, with:

```
make iso
```

The ISO is written to livecd/out/hyprdebian-live-amd64.iso. Write it to a USB stick, for example with:

```
sudo dd if=livecd/out/hyprdebian-live-amd64.iso of=/dev/sdX bs=4M status=progress oflag=sync
```

Replace /dev/sdX with the USB stick. Everything on it will be lost. The live cd boots on both UEFI and BIOS machines.

The live cd boots to a text console, logged in as the user `user`. You can also log in over ssh as `user` with the password `live`. Then run:

```
sudo hd-installer
```

The installed system has no HyprDebian repository. To get updates of the hd-* packages, enrol it in the estate from a manager after the first boot, which links it to `https://repo.<domain>/` of the estate domain, see [hd-manager](docs/packages/hd-manager.md#enrolment):

```
hd-manager enrol <host>
```

The banner on the console of the new system shows the fingerprint of its host key, which `enrol` asks to compare. See [Estate security](docs/HyprDebian/Estate%20security.md) for the estate as a whole.

See [Live cd](docs/Livecd/Overview.md) for more on building and using it.

### Questions and defaults

The installer first asks all its questions. Nothing is changed on the disks until all questions are answered.

The installer installs the base system, the same on every computer. For a desktop, install `hd-desktop` on it afterwards.

See [hd-installer](docs/packages/hd-installer.md#questions) for all the questions and their default answers.

For an installation without questions, such as that of a virtual machine, give the answers in a JSON file named after the host, with `sudo hd-installer --answers <host>.json`. See [Answers file](docs/packages/hd-installer.md#answers-file).

### When the installer fails

The installer can be started again after a failure. Tasks that completed before are skipped, and the installation continues with the task that failed. Fix the cause and run `sudo hd-installer` again.

The answers and progress are kept in `/tmp/hd-installer`. To start a completely fresh installation, remove it:

```
sudo rm -rf /tmp/hd-installer
```

Because it is in `/tmp`, it is also gone after a reboot of the live system.

## First boot

When the installer is done, it has exported the pool, and the new system can be booted. With encryption, the initramfs asks for the passphrase of the pool, the password of the user, before it imports the pool; with `hd-desktop`, the boot splash asks for it.

The system boots to the console. For a desktop, install it and reboot:

```
sudo apt install hd-desktop
```

This needs a HyprDebian repository with the suite `unstable`, see the enrolment above.

## Keyboard shortcuts

`SUPER + RETURN` opens a terminal and `SUPER + SPACE` opens the application launcher. See [Key Bindings](docs/HyprDebian/Key%20Bindings.md) for all the shortcuts.

## Documentation

The `docs` folder has more documentation:
- [HyprDebian](docs/HyprDebian/About.md): what HyprDebian is, and its [key bindings](docs/HyprDebian/Key%20Bindings.md).
- [Glossary](docs/HyprDebian/Glossary.md): the words of HyprDebian and its estate, as the docs and the code use them.
- [Build requirements](docs/HyprDebian/Build%20requirements.md): what a computer needs to build the packages, run the tests and build the live ISO.
- [Installer](docs/packages/hd-installer.md): how the installer works, its questions and how it is built.
- [Live cd](docs/Livecd/Overview.md): building and using the hyprdebian live ISO.
- [Installing and enrolling a new system](docs/Procedures/Installing%20and%20enrolling%20a%20new%20system.md): the procedure from an empty disk to a system enrolled in a 2.x estate.
- [New Estate](docs/Procedures/New%20Estate.md): the procedure that starts a new estate on a new server, with the VM host, `ca`, `repo`, `dash` and the first manager.
- [VM provisioning](docs/VM/Provisioning.md): provisioning a vm on the local computer to install with the live cd.
- [Backup tool](docs/HyprDebian/Backup%20tool.md): the HyprDebian backup tool.
- [Estate security](docs/HyprDebian/Estate%20security.md): the Estate CA of HyprDebian 2.0 for the owner, what runs where, its timers, what to do when `ca` is down, and the sessions of the [offline vault](docs/HyprDebian/Offline%20vault.md).
- [Requirements](docs/Requirements/Security.md): the requirements of HyprDebian with the IDs the code and the docs refer to: [Security](docs/Requirements/Security.md), from the threat model to the Estate CA, and [Estate management](docs/Requirements/Estate%20management.md), the agents, the dashboard and the managers; with the [Key inventory of 1.x](docs/Requirements/Key%20inventory%20of%201.x.md) the security work of 2.0 started from.
- [Desktop](docs/packages/hd-desktop.md): the Hyprland desktop and the login with greetd.
- [Boot splash](docs/packages/hd-plymouth.md): the boot splash, which looks like the lock screen and asks for the ZFS password.
- [Dashboard](docs/packages/hd-dashboard.md): the dashboard that shows the systems, [hd-agent](docs/packages/hd-agent.md), which sends their status reports and runs their jobs, and [hd-manager](docs/packages/hd-manager.md), which schedules their jobs.
- [Build server](docs/packages/hd-buildserver.md): the build server that builds HyprDebian every night and updates the package repository with it.
- [Kernel](docs/packages/hd-kernel.md): the HyprDebian kernel, the kernel of Debian with a prebuilt ZFS module, which a system switches to by installing `hd-kernel`, or one with only the modules of its kind of system: [hd-kernel-vm](docs/packages/hd-kernel-vm.md) for virtual machines, [hd-kernel-server](docs/packages/hd-kernel-server.md) for servers and [hd-kernel-desktop](docs/packages/hd-kernel-desktop.md) for desktops and laptops.
