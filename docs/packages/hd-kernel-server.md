## Introduction
The package `hd-kernel-server` switches a HyprDebian server to the HyprDebian kernel for servers: the kernel of [hd-kernel](hd-kernel.md), with the patches and the config of Debian and the [patches of HyprDebian](hd-kernel.md#the-patches-of-hyprdebian) and the ZFS module built against it on the build server, but with only the modules that a server needs. It is built, signed and installed like the kernel of `hd-kernel`, which describes how.

## What it keeps
What the config of Debian builds into the kernel stays, and so does the support for the ESP that every HyprDebian kernel builds in, see [hd-kernel](hd-kernel.md), and so do the modules that are not drivers: the file systems, the network protocols and netfilter, crypto, and `kvm`, for virtual machines. Of the drivers only these stay:
- those of the hardware of servers: SATA and NVMe disks; the SAS and RAID cards of Intel, Broadcom, Adaptec and HPE, with their enclosures; SAS and SCSI tape drives, such as LTO; Fibre Channel of QLogic; the network cards of Intel, Broadcom, Realtek, Mellanox ConnectX and Brocade, with Fibre Channel; IPMI, the memory errors, temperatures, watchdog and SMBus of the Intel chipset; the graphics of the BMC; the platform drivers of Dell; USB with keyboards, mice and storage;
- those of storage targets: the SCSI target with iSCSI, Fibre Channel over Ethernet, loopback and the user space backends of tcmu, Fibre Channel with the target mode of QLogic cards, and NVMe over TCP, Fibre Channel and loopback;
- those of software: loop, zram and nbd, device mapper and RAID, and the network devices of containers, virtual machines, VPNs and bonds, such as tun, veth, macvlan, vxlan, wireguard and vhost.

The network protocols SCTP and TIPC, which the kernel loads when any user opens a socket of them, and the rarely used file systems cramfs, freevxfs, jffs2 and hfs are left out, as they have had holes and HyprDebian does not use them; `hd-harden --modules` of [hd-base](hd-base.md#hd-harden) keeps them from being loaded with the other kernels. hfsplus and udf stay.

`keep-modules` in the package directory lists them, see [The keep list](hd-kernel.md#the-keep-list).

## The packages
`make deb` builds three packages for each suite, `trixie` and `unstable`, each only for the repository of its suite: `linux-image-<release>`, the kernel package, with the ZFS module in it, and `linux-headers-<release>`, as for [hd-kernel](hd-kernel.md#the-packages), and `hd-kernel-server`, the kernel meta package, which depends on the exact version of the kernel package, provides `zfs-modules` and installs the man page `man hd-kernel-server`.

The release is `<x.y.z>+debNN-hdserver-<id>-<key>-amd64`, such as `6.12.122+deb13-hdserver-6adb5f-7a6e-amd64`, as for [hd-kernel](hd-kernel.md#the-packages): the input id `<id>` comes from the versions of `linux`, `zfs-linux` and `hd-kernel-server`, the files that `hd-kernel` builds with, and `deb/`, `man/` and `keep-modules` of the package directory, and `<key>` from the module signing key of the build, so every build has a release of its own. The version of `hd-kernel-server` ends in the UTC time of the build, so the newest build wins.

## Switching
On a server with `hd-base`:
```
sudo apt install hd-kernel-server
```

This removes the other HyprDebian kernels, `hd-kernel`, `hd-kernel-vm` and `hd-kernel-desktop`, and `linux-image-amd64`, `linux-headers-amd64`, `linux-base-amd64` and `zfs-dkms`, as installing `hd-kernel` does, and writes `/etc/zfs/zpool.cache` again when the removal of `zfs-dkms` deleted it, so that every pool that was imported comes up at the next boot, see [Switching](hd-kernel.md#switching). The new kernel is at the top of the menu of the bootloader.

Before the server boots it, check that the kernel has the drivers of its disks and network cards: a driver that is not in `/lib/modules/<release>` is not in the kernel. Once it boots, the kernels of Debian can be purged, as [hd-kernel](hd-kernel.md#switching) describes; the other HyprDebian kernels go as [old kernels](hd-kernel.md#old-kernels).

To switch back to the kernel of `hd-kernel`, or to that of Debian:
```
sudo apt install hd-kernel
sudo apt install linux-image-amd64 linux-headers-amd64 zfs-dkms
```

Either removes `hd-kernel-server`; its kernels then go as [old kernels](hd-kernel.md#old-kernels), all but the one that runs and the newest. Nothing more is needed for the kernel of Debian to boot: the apt hook of hd-bootloader puts its ZFS module, which DKMS builds after its initrd, into that initrd at the end of the apt run, see [Switching](hd-kernel.md#switching).

## Building the packages
The packages are built from `packages/hd-kernel-server` in this repository, with `kernel.mk` and `build-kernel.sh` of `packages/hd-kernel`, which has the same targets:
```
cd packages/hd-kernel-server
make deb
```

In the root of the repository, `make kernel` builds them with the other kernels. See [Building the packages](hd-kernel.md#building-the-packages) of `hd-kernel`. Raise the version in `version.json` for every change of the packages.

The files involved are:
```
packages/hd-kernel-server/Makefile
packages/hd-kernel-server/version.json
packages/hd-kernel-server/deploy.json
packages/hd-kernel-server/keep-modules
packages/hd-kernel-server/deb/hd-kernel-server/control
packages/hd-kernel-server/man/hd-kernel-server.7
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
| `/usr/share/man/man7/hd-kernel-server.7.gz` | The man page. |
