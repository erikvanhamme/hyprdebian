## Introduction
The package `hd-kernel-desktop` switches a HyprDebian desktop or laptop to the HyprDebian kernel for desktops: the kernel of [hd-kernel](hd-kernel.md), with the patches and the config of Debian and the [patches of HyprDebian](hd-kernel.md#the-patches-of-hyprdebian) and the ZFS module built against it on the build server, but with only the modules that a desktop or laptop needs. It is built, signed and installed like the kernel of `hd-kernel`, which describes how.

## What it keeps
What the config of Debian builds into the kernel stays, and so does the support for the ESP that every HyprDebian kernel builds in, see [hd-kernel](hd-kernel.md), and so do the modules that are not drivers: the file systems, the network protocols and netfilter, with wireless and Bluetooth, crypto, and `kvm`, for virtual machines. Of the drivers only these stay:
- those of the hardware of desktops and laptops: the graphics of AMD, Intel and Nvidia; HDA sound; SATA and NVMe disks, SD cards and cd-roms; the network cards of Intel, Realtek, Aquantia, Atheros, Broadcom, Mellanox ConnectX and Brocade, with Fibre Channel; the Wi-Fi of Intel, Realtek, MediaTek and Qualcomm Atheros; the sensors, memory errors, watchdogs and SMBus of the chipsets of AMD and Intel; the platform drivers of Asus, Gigabyte and Dell; FireWire; printers on the parallel port;
- every driver of what people plug in: USB, HID and input, Bluetooth, webcams, USB sound and USB network adapters and tethering;
- those of software: loop, zram and nbd, device mapper and RAID, and the network devices of containers, virtual machines, VPNs and bonds, such as tun, veth, macvlan, vxlan, wireguard and vhost.

The network protocols SCTP and TIPC, which the kernel loads when any user opens a socket of them, and the rarely used file systems cramfs, freevxfs, jffs2 and hfs are left out, as they have had holes and HyprDebian does not use them; `hd-harden --modules` of [hd-base](hd-base.md#hd-harden) keeps them from being loaded with the other kernels. hfsplus and udf stay.

`keep-modules` in the package directory lists them, see [The keep list](hd-kernel.md#the-keep-list).

## The packages
`make deb` builds three packages for each suite, `trixie` and `unstable`, each only for the repository of its suite: `linux-image-<release>`, the kernel package, with the ZFS module in it, and `linux-headers-<release>`, as for [hd-kernel](hd-kernel.md#the-packages), and `hd-kernel-desktop`, the kernel meta package, which depends on the exact version of the kernel package, provides `zfs-modules` and installs the man page `man hd-kernel-desktop`.

The release is `<x.y.z>+debNN-hddesktop-<id>-<key>-amd64`, such as `6.12.122+deb13-hddesktop-6adb5f-7a6e-amd64`, as for [hd-kernel](hd-kernel.md#the-packages): the input id `<id>` comes from the versions of `linux`, `zfs-linux` and `hd-kernel-desktop`, the files that `hd-kernel` builds with, and `deb/`, `man/` and `keep-modules` of the package directory, and `<key>` from the module signing key of the build, so every build has a release of its own. The version of `hd-kernel-desktop` ends in the UTC time of the build, so the newest build wins.

## Switching
On a desktop or laptop with `hd-base`:
```
sudo apt install hd-kernel-desktop
```

This removes the other HyprDebian kernels, `hd-kernel`, `hd-kernel-vm` and `hd-kernel-server`, and `linux-image-amd64`, `linux-headers-amd64`, `linux-base-amd64` and `zfs-dkms`, as installing `hd-kernel` does, and writes `/etc/zfs/zpool.cache` again when the removal of `zfs-dkms` deleted it, so that every pool that was imported comes up at the next boot, see [Switching](hd-kernel.md#switching). The new kernel is at the top of the menu of the bootloader.

Before the system boots it, check that the kernel has the drivers of its graphics, disks and network: a driver that is not in `/lib/modules/<release>` is not in the kernel. Once it boots, the kernels of Debian can be purged, as [hd-kernel](hd-kernel.md#switching) describes; the other HyprDebian kernels go as [old kernels](hd-kernel.md#old-kernels).

To switch back to the kernel of `hd-kernel`, or to that of Debian:
```
sudo apt install hd-kernel
sudo apt install linux-image-amd64 linux-headers-amd64 zfs-dkms
```

Either removes `hd-kernel-desktop`; its kernels then go as [old kernels](hd-kernel.md#old-kernels), all but the one that runs and the newest. Nothing more is needed for the kernel of Debian to boot: the apt hook of hd-bootloader puts its ZFS module, which DKMS builds after its initrd, into that initrd at the end of the apt run, see [Switching](hd-kernel.md#switching).

## Building the packages
The packages are built from `packages/hd-kernel-desktop` in this repository, with `kernel.mk` and `build-kernel.sh` of `packages/hd-kernel`, which has the same targets:
```
cd packages/hd-kernel-desktop
make deb
```

In the root of the repository, `make kernel` builds them with the other kernels. See [Building the packages](hd-kernel.md#building-the-packages) of `hd-kernel`. Raise the version in `version.json` for every change of the packages.

The files involved are:
```
packages/hd-kernel-desktop/Makefile
packages/hd-kernel-desktop/version.json
packages/hd-kernel-desktop/deploy.json
packages/hd-kernel-desktop/keep-modules
packages/hd-kernel-desktop/deb/hd-kernel-desktop/control
packages/hd-kernel-desktop/man/hd-kernel-desktop.7
packages/hd-kernel/kernel.mk
packages/hd-kernel/build-kernel.sh
packages/hd-kernel/deb/meta/postinst
```

## Files
| Path | Purpose |
| --- | --- |
| `/boot/vmlinuz-<release>` | The kernel. |
| `/lib/modules/<release>` | Its modules. |
| `/lib/modules/<release>/extra/zfs` | The ZFS module, `zfs.ko` and `spl.ko`. |
| `/usr/share/man/man7/hd-kernel-desktop.7.gz` | The man page. |
