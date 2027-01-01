## Introduction
The package `hd-kernel` switches a HyprDebian system to the HyprDebian kernel: the kernel of Debian, with the patches and the config of Debian and the [patches of HyprDebian](#the-patches-of-hyprdebian), and the ZFS module of the `zfs-linux` of Debian built against it on the build server. A system with it needs neither DKMS nor a compiler for ZFS, and installs and upgrades its kernel without building anything.

Every build signs the modules of the kernel and the ZFS module with a key that it makes for the build and then throws away. The kernel trusts that key and no other for its modules, so under Secure Boot not even root can load a module that the build did not sign. With DKMS, the key the kernel trusts for the ZFS module lies on every system, readable by root.

The ZFS module is part of the kernel package, `linux-image-<release>`, built and signed in the same build and installed with it, but it stays a module of its own, not built into the kernel (`CONFIG_ZFS=y`): OpenZFS is under the CDDL, and the CDDL of ZFS in the image of the kernel would be the clearest form of its licence conflict with the GPL of the kernel. It also keeps the ZFS handling of hd-bootloader, which the way back to the kernel of Debian with `zfs-dkms` needs anyway. Ubuntu ships `zfs.ko` inside the module packages of its kernels the same way.

FAT and VFAT, with the code page 437 and ASCII tables that the mount of the ESP takes by default, are built into the kernel, where Debian has them as modules. So the kernel mounts the ESP without a module from the root, also when a rollback of the root removed the modules of the kernel that runs, and the ESPs can still be written.

Three more packages have the same kernel with only the modules of one kind of system, and are built and installed the same way: [hd-kernel-vm](hd-kernel-vm.md) for KVM virtual machines, [hd-kernel-server](hd-kernel-server.md) for servers and [hd-kernel-desktop](hd-kernel-desktop.md) for desktops and laptops. The four conflict with each other, so a system has one of them.

The installer installs the one that is asked, from the live ISO; an existing system switches when its admin installs `hd-kernel` or one of the others. `hd-base` depends on `zfs-dkms` or `zfs-modules`, which the kernel meta package provides; a system without the HyprDebian kernel gets `zfs-dkms`, and the HyprDebian kernels conflict with it, so DKMS builds no ZFS module that the kernel does not trust, not even when their headers are installed.

## The packages
`make deb` builds three packages for each suite, `trixie` and `unstable`, each only for the repository of its suite:

| Package | |
| --- | --- |
| `linux-image-<release>` | The kernel package: the kernel and its modules, the ZFS module among them, `zfs.ko` and `spl.ko` in `/lib/modules/<release>/extra/zfs`. It has no module index, the files that `depmod` writes, as the kernels of Debian have none: its postinst writes the index from the modules on the disk, before the hooks build the initrd, and its postrm removes it. So a reinstall of the package, with `apt-get install --reinstall`, keeps the modules that DKMS built for the kernel in the index and in the initrd. |
| `linux-headers-<release>` | The headers of the kernel, for DKMS, which no package depends on: `sudo apt install linux-headers-$(uname -r)` installs those of the kernel that runs. |
| `hd-kernel` | The kernel meta package: depends on the exact version of the kernel package, so that the newest build is installed and upgraded with it, and provides `zfs-modules`, which `hd-base`, `zfs-initramfs` and `zfs-zed` take in place of `zfs-dkms`, see [Old kernels](#old-kernels). It conflicts with `hd-kernel-vm`, `hd-kernel-server`, `hd-kernel-desktop`, `linux-image-amd64`, `linux-headers-amd64`, `linux-base-amd64` and `zfs-dkms`, writes `/etc/zfs/zpool.cache` again when it is missing, see [Switching](#switching), and installs the man page `man hd-kernel`. |

The release is `<x.y.z>+debNN-hd-<id>-<key>-amd64`, such as `6.12.122+deb13-hd-6adb5f-7a6e-amd64` ([ADR 0014](../adr/0014-kernel-release-unique-per-build.md)). `debNN` is as in the release of the kernel of Debian, with its `.N` when it has one, such as `deb13.1`. The build part after it has three pieces:

| Piece | |
| --- | --- |
| `hd` | The TAG of the package: `hd`, `hdvm` for [hd-kernel-vm](hd-kernel-vm.md), `hdserver` for [hd-kernel-server](hd-kernel-server.md), `hddesktop` for [hd-kernel-desktop](hd-kernel-desktop.md), with `test` after it for [make test-build](#building-the-packages). |
| `<id>` | The input id: six hex digits of a sha256 of everything the packages are made of: the versions of `linux`, `zfs-linux` and `hd-kernel`, `build-kernel.sh`, the patches of HyprDebian that the build applies, and the files in `deb/` and `man/`. Two builds of the same sources have the same input id. |
| `<key>` | The first four hex digits, lower case, of the key identifier of the module signing key of the build, as `modinfo` shows it in `sig_key` (the serial of its certificate): `7A:6E:…` gives `7a6e`. |

Every build makes a new signing key, so every build has a release of its own, also two builds of the same sources, such as a local build on a live ISO and the build of the build server: they install side by side like any new kernel. The ZFS module is in the kernel package, signed with the key of the same build, so no kernel can be installed with the ZFS module of another build, which under Secure Boot would not boot. A new build also installs next to the kernel that runs, whose modules stay signed with the key it trusts.

The versions of `linux-image-<release>` and `linux-headers-<release>` are that of `linux` with `+hd` and the version of `hd-kernel`. `hd-kernel` itself also has the version of `zfs-linux`, so that it goes up with each of the three, and ends in `+b<YYYYMMDDHHMM>`, the UTC time of the build, so that of two builds of the same sources apt installs the newer one, such as `6.12.122-1+hd0.22+zfs2.3.9.0+deb13u1+b202612261430`.

The bootloader names the UKI of such a kernel after its build part, such as `HyprDebian-Kernel-6.12.122-hd-6adb5f-7a6e.efi`, so a new build does not replace the UKI of the one that runs and the menu tells them apart, see [hd-bootloader](hd-bootloader.md#the-way-back).

A kernel of before this change has a release of the old form, `<x.y.z>+debNN-hd<id>-amd64`, and keeps its UKI name, such as `HyprDebian-Kernel-6.12.122-hd6adb5f.efi`.

A kernel built before the ZFS module moved into the kernel package has its ZFS module in a package of its own, `zfs-modules-<release>`, which depends on its `linux-image-<release>`. It stays installed with that kernel, and goes when the kernel is purged; a new build installs next to it, and replaces no package. Such a kernel, and one of a build whose kernel package provides `zfs-modules` itself, is never autoremoved, see [Old kernels](#old-kernels).

## The keep list
`hd-kernel` keeps every module of the config of Debian. The other kernels keep only those of their `keep-modules`, a file in their package directory: the build turns every other module off with `make localmodconfig`. What the config of Debian builds into the kernel stays. A line is one of:

| Line | |
| --- | --- |
| `<dir>/` | Every module of the directory `<dir>` of the kernel tree and of those below it. |
| `!<dir>/` | None of the directory `<dir>` and of those below it, of a directory kept above. |
| `<module>` | The module of that name, as `lsmod` prints it. The build stops when the kernel has no module of that name, as a module or built in. |
| `<a>\|<b>` | The names of one module in different kernels, as in `trixie` and `unstable`. The build stops when the kernel has none of them. |

Comments start with `#`. The modules of a directory are those its Makefiles build.

## The patches of HyprDebian
The kernels carry a few patches of HyprDebian on top of those of Debian, for what Debian does not fix (yet):

| Patch | For | |
| --- | --- | --- |
| `0001-amdgpu-freesync-hdmi-without-vcp-code` | `linux` 7.2 and later | Keeps FreeSync over HDMI for a display whose EDID gives a FreeSync range but no FreeSync MCCS VCP code, as TVs with FreeSync do, such as the LG TVs with FreeSync Premium. Since 7.2, `amdgpu` reports such a display as not VRR-capable (`vrr_capable` 0), so Hyprland cannot turn on adaptive sync (`vrrCapable: no` in `hyprctl monitors`). The patch drops that check of the upstream commit "drm/amd/display: Restore FreeSync VCP code check for HDMI/PCON sinks": the FreeSync range of the EDID makes the display VRR-capable again, as in 6.12. A display that has a VCP code still has to answer the MCCS query. |

A patch is a file `patches/<source>/<name>.patch` in `packages/hd-kernel`, for the source package `<source>`, `linux` or `zfs-linux`. Every kernel of a suite gets the same patches, as all of them build from the same sources. `build-kernel.sh` applies them once `apt source` has unpacked the source with the patches of Debian, in the order of their names, with `patch -p1` and no fuzz: a patch that does not apply exactly, as when Debian or upstream changed the code around it, stops the build, and says which.

A patch is a unified diff with `a/` and `b/` in front of the paths, as `git diff` and `diff -u a b` write them, below a header in the form of [DEP-3](https://dep-team.pages.debian.net/deps/dep3/), the patch headers of Debian, which ends at the first line that starts with `---`. Two fields of the header say which versions of the source the patch is for:

| Field | |
| --- | --- |
| `Minimum-Version` | The oldest upstream version of the source that gets the patch. |
| `Maximum-Version` | The newest. |

Both are optional; without either, every version gets the patch. A field is compared with as many parts of the upstream version as it has, with `dpkg --compare-versions`, so `Minimum-Version: 7.2` takes in 7.2.15 and `Maximum-Version: 7.3` takes in 7.3.10. A suite whose source is of another version, such as the 6.12 of trixie for a patch of 7.2 and later, does not get the patch, and its release stays the same.

To add a patch:
1. Write the change in the unpacked source of the suite, `build/work/unstable/src/linux` in `packages/hd-kernel` after a build, in a copy of the file, and make the diff from the root of the source, with `a/` and `b/` in front of the paths.
2. Put it in `patches/linux/` with the next number in front of its name and the header above it: `Description`, with what it fixes and why, `Origin`, `Forwarded` and `Last-Update`, and `Minimum-Version` and `Maximum-Version` where it applies.
3. Add it to the table above, and to `PATCHES` in `man hd-kernel`.
4. Raise the version of every kernel package and of HyprDebian, as the kernels of all of them change, and build.

Once Debian has the fix, or the code changed so that the patch no longer applies, the build stops; remove the patch, or set its `Maximum-Version` to the last version that needs it.

The input id of a kernel has the patches that it got in its sha256, so a new or changed patch builds new kernels. The sources of the suite are unpacked anew when the patches that they get change, and the kernel tree of every package starts anew with them, as `src/linux.version` and the `linux.version` of the tree hold the version and a sum of the patches.

## Switching
On a system with `hd-base`:
```
sudo apt install hd-kernel
```

This installs the kernel, with its ZFS module, and removes `zfs-dkms`, and `linux-image-amd64`, `linux-headers-amd64` and `linux-base-amd64`, so the kernels of Debian get no more upgrades. The removal of `zfs-dkms` deletes `/etc/zfs/zpool.cache`, without which `zfs-import-cache.service` imports no pool at the next boot, and only the root pool, which the initramfs imports, would come up: a pool with `/boot`, such as `bpool`, or with data would stay out. So when the cache file is missing or empty, the postinst of `hd-kernel` writes it again, for every imported pool whose `cachefile` is the default, and says so; it fails when the kernel does not write it. A cache file that is there stays as it is, and in a chroot nothing is done, as the installer copies the cache file into the new system itself. The other HyprDebian kernels do the same.

The new kernel is at the top of the menu of the bootloader, with the kernel of Debian below it as the way back: it has no ZFS module any more, but its UKI on the ESP does, see [The way back](hd-bootloader.md#the-way-back). Once the new kernel boots, the kernels of Debian can go:
```
sudo apt purge linux-image-<version>-amd64 linux-headers-<version>-amd64
sudo apt autoremove --purge
```

The second command removes the packages that those two pulled in, such as `linux-base-<version>-amd64`, `linux-binary-<version>-amd64` and `linux-modules-<version>-amd64` of the kernels of Debian since forky.

To switch back to the kernel of Debian, which gets its ZFS module from `zfs-dkms` again:
```
sudo apt install linux-image-amd64 linux-headers-amd64 zfs-dkms
```

This removes `hd-kernel`; the HyprDebian kernels then go as [old kernels](#old-kernels), all but the one that runs and the newest, with the ZFS module in them.

The one command is enough. DKMS builds the ZFS module of the kernel of Debian only after the postinst of the kernel built its initrd, so that initrd has no module, and `hd-bootloader-update` writes no UKI of it. At the end of the apt run the apt hook of hd-bootloader rebuilds the initrd with the module, which writes the UKI, see [The ZFS module in the initrd](hd-bootloader.md#the-zfs-module-in-the-initrd); the kernel of Debian is then at the top of the menu, and boots.

## Old kernels
The kernel meta package depends on the newest kernel package only, and provides `zfs-modules`, which `hd-base`, `zfs-initramfs` and `zfs-zed` depend on, or on `zfs-dkms`. The kernel packages are installed as its dependencies, so a kernel that it no longer depends on is one that `apt autoremove` removes, and [hd-up](hd-base.md#old-kernels) purges it after an upgrade. apt keeps the kernel that runs and the newest ones, two in all (`APT::NeverAutoRemove::KernelCount` of `apt.conf`): after an upgrade with a new kernel the one that runs and the new one, after the reboot into it the new one and the one before. A kernel installed by hand, as with `apt install linux-image-<release>`, stays; `sudo apt-mark auto linux-image-<release>` lets it go with the others.

The kernel package does not provide `zfs-modules` itself: apt counts every installed package that provides a virtual package as needed, so with the kernel package as the provider every kernel that was ever installed would stay. The meta packages conflict with each other, so a system has one provider, which depends on one kernel.

Kernels built before the meta package provided `zfs-modules`, whose `linux-image-<release>` or `zfs-modules-<release>` provides it, are never autoremoved. Once a kernel built after it runs, purge them by name, with their headers; the purge of a `linux-image-<release>` also removes its `zfs-modules-<release>`:
```
dpkg -l 'linux-image-*' 'zfs-modules-*'
sudo apt purge linux-image-<release> linux-headers-<release>
```

## Building the packages
The packages are built from `packages/hd-kernel` in this repository:
```
cd packages/hd-kernel
make deb
```

This builds the packages of both suites, into `build/trixie` and `build/unstable`; `make deb-trixie` or `make deb-unstable` builds one.

In the root of the repository, `make kernel` does the same and puts them in `build/<suite>` there too; `make all` leaves the kernels out, as they take long to build. The Makefile in the root takes them from `make deb-path`, which prints each as `<suite>:build/<suite>/<package>.deb`, and removes the kernels of an older release from its `build/<suite>`. `make update-repo` and `make list-debs` then also give the kernels that `make kernel` built, each only for its suite, but do not build them: run `make kernel` first for new ones. `make iso` builds them too and puts them in the local repository of the live ISO, but the headers, which the installer does not install.

Raise the version in `version.json` for every change of the packages.

A suite is only built when it has to be. `make deb` starts a container of each suite, which looks up the versions of `linux` and `zfs-linux` and works out the input id; when `build/<suite>` already has the three packages of a build of that input id, by the `build-id` next to them, which holds the input id, the release and the names of the packages, it stops there, which takes a few seconds. So a second `make deb` or `make kernel` builds no kernel, until Debian has a new `linux` or `zfs-linux`, `build-kernel.sh`, the patches it applies, the shared layer of `buildenv/Dockerfile`, `deb/`, `man/` or the version changes, or `make clean` removes the packages. The packages and their `build-id` only get to `build/<suite>` at the end of a build that went through, so a build that stops halfway is done again.

`build-kernel.sh` does the work, in a container of the build image of the suite, `hd-build:trixie` or `hd-build:unstable`: an image of `debian:trixie` or `debian:unstable` from `buildenv/Dockerfile` in the root of the repository, whose shared first layer has the build dependencies of the kernel, see [ADR 0002](../adr/0002-one-build-image-per-suite.md). `make deb` builds it before every build, pulling the image of the suite first, with `buildenv/buildenv.mk`; docker only installs the build dependencies again when that image or the Dockerfile has changed, and removes the build images that a new one replaced. The input id has the shared layer of the Dockerfile in its sha256, without its comments, so a change to it builds new kernels; a change to the layer of a suite, with the packages of the other builds, does not.
1. It takes the most recent versions of the source packages `linux` and `zfs-linux` of the suite, also of `trixie-security`, and gets them with `apt source`, with the patches of Debian, adds the [patches of HyprDebian](#the-patches-of-hyprdebian) for them, and gets the config of Debian for amd64 from `linux-config-<x.y>` of the same version. When that `linux` is newer than the `Linux-Maximum` in the `META` of that `zfs-linux`, it takes the newest `linux` of the suite that `zfs-linux` supports from snapshot.debian.org instead, or stops there when there is none, see [A kernel newer than ZFS](#a-kernel-newer-than-zfs).
2. It changes the config only where it has to: the kernel trusts no keys of Debian (`SYSTEM_TRUSTED_KEYS`), signs every module with a key that the build makes in `certs/signing_key.pem` and `certs/signing_key.x509` (`MODULE_SIG_ALL`), with `make certs/` before it sets the release, as the release has the identifier of the key, has the release above (`LOCALVERSION`), and builds in the support for the ESP (`FAT_FS`, `VFAT_FS`, `NLS_CODEPAGE_437` and `NLS_ASCII`), and stops when one of those four is not `=y` in the final config, or when the default code page and character set of FAT in it are not 437 and `ascii`, those of Debian. It also stops when an option that Debian has on is off in the config of the build, as `olddefconfig` silently turns off what the tools in the container cannot build, such as Rust.
3. It builds the kernel and its headers with `make bindeb-pkg`, but not the package of the debug info, `linux-image-<release>-dbg` (the build profile `pkg.linux-upstream.nokerneldbg`), with the ccache of the compiler, and prints the statistics of the ccache of the build at the end.
4. It builds the ZFS module against that kernel tree, as DKMS would, and signs `zfs.ko` and `spl.ko` with the key of the build, which it then removes, and checks that both are signed with it.
5. It unpacks the kernel package that `make bindeb-pkg` made, adds `zfs.ko` and `spl.ko` in `extra/zfs` and the copyright of `zfs-linux`, takes out the module index, adds the parts of its postinst and postrm in `deb/linux-image`, and packs it again; then it packages `hd-kernel`, with the control file and the postinst in `deb/`.

### A kernel newer than ZFS
Debian may have a `linux` in a suite before its `zfs-linux` supports it, as `linux` 7.3 in unstable with `zfs-linux` 2.4.4, whose `Linux-Maximum` is 7.2. ZFS does not build against such a kernel, so `build-kernel.sh` builds the newest `linux` that Debian uploaded to that suite and that `zfs-linux` does support instead, such as 7.2.15-1 for unstable, and says so, with both versions:
```
--> zfs-linux 2.4.4-1 supports linux up to 7.2, not 7.3.6-1 of unstable.
--> Building linux 7.2.15-1 instead of 7.3.6-1: the newest of unstable that
    zfs-linux 2.4.4-1 supports, from the snapshot archive of 20261102T023035Z.
```

It takes that version from [snapshot.debian.org](https://snapshot.debian.org), where every upload stays:

1. Of the versions of `linux` there, only those of the form `<x.y.z>-<n>` count, uploads of Debian to its own suites, so no backports (`~bpo`), stable updates (`+debNNuN`), experimental (`~exp`) or ports; and of those only the ones whose series is not newer than the `Linux-Maximum`.
2. For the newest of them, it takes the time that its `.dsc` and its `linux-config-<x.y>` of amd64 were first seen in the archive, and adds the suite of the snapshot archive of that time to apt in the container, in `/etc/apt/sources.list.d/snapshot.sources`, with `Check-Valid-Until: no` and the `Signed-By` of the suite. So apt checks the sources and the config from there with the Debian archive keys of the build image, as it does those of the suite; the API of snapshot.debian.org only gives the version and the time.
3. When that version is not in the suite at that time, as a version that went only to trixie, it tries the next older one, up to five.

That version is built as the newest would be: the patches and the config of Debian for it, the changes of HyprDebian to the config, and the `zfs-linux` of the suite. The release has the version of `linux` in it, as always. Once the suite has a `linux` that `zfs-linux` supports, the next build builds the newest `linux` of the suite again, without any change. `make sources` prints the version that the build uses, the fallback one too, so `hd-buildserver` builds when it changes and when the fallback ends.

The fallback series gets no security fixes from Debian once Debian moved to the next series: a fallback build is only as patched as the last upload of that series to the suite.

When no such version is found, or snapshot.debian.org cannot be reached, `build-kernel.sh` does not build that suite: it says so and stops without an error, before it touches the kernel tree, and `build/<suite>` keeps what it has. The other suite and the other packages still build, and systems keep the last kernel of the suite, which has ZFS. `make sources` then prints the newest version of the suite. Once Debian has a `zfs-linux` that supports the kernel, or another `linux`, the next build builds the suite again.

`build-kernel.sh` reads the `Linux-Maximum` from `zfs-linux` unpacked in the work of the suite, so `make sources` unpacks it too, and waits for a build of the suite that runs, as it shares the sources.

ZFS is not copied into the kernel tree with `copy-builtin`: then the `configure` of ZFS takes it to be built into the kernel and skips its checks for the symbols that only GPL modules may use, so a `zfs.ko` built that way does not link.

The kernels of every package, also of `hd-kernel-vm`, `hd-kernel-server` and `hd-kernel-desktop`, work in `HD_KERNEL_WORK`, `packages/hd-kernel/build/work` by default, in a directory per suite: `src/linux` and `src/zfs-linux`, the sources of the suite as `apt source` unpacks them, with the patches of HyprDebian, which every package shares, a directory per package with its kernel tree, built out of tree with `make O=`; and `ccache`, the ccache of the compiler of every suite and package, of at most 64 GB. The ccache hashes neither the directory of the build nor the paths below the directory of the suite, and those paths stay the same with every version, so a new version of `linux` compiles from it the files that it did not change. A new version of `linux` or `zfs-linux` is unpacked once for every package, and a build of the same versions only compiles what changed; the kernel tree of a package starts anew with a new version of `linux` or other patches, and after a build of it that did not finish, as that may have cut off a file of the tree: a build makes `linux.building` next to the tree before it changes it and removes it once its packages are made. One build of a suite runs at a time; a second waits. `make clean` in `packages/hd-kernel` removes the work, when `HD_KERNEL_WORK` is not set. A kernel build takes about half an hour per suite on a recent computer and about 30 GB of disk. Each container gets at most 5/8 GB of memory per core (`MEMORY`), so that when its compilers need more, the kernel kills the build and not other programs; `make deb JOBS=8` builds with fewer jobs and less memory.

With `HD_KERNEL_CACHE` set to a directory, a suite whose input id is already built there is copied from it instead of built, with the release and the build time of the build it copies, and every new build is stored there in place of the one before, in `<package>/<suite>/<id>` with its `build-id`. [hd-buildserver](hd-buildserver.md) passes its cache, so a commit that does not touch the kernel does not build it again.

`make sources` prints the versions `make deb` would build, a line per suite, which `hd-buildserver` uses to build when Debian has a new kernel or ZFS:
```
make -s sources
```

`make test-build` builds the packages of unstable quicker, into `build/test`: with only the modules of `local-testvm/lsmod-test.txt`, the output of `lsmod` on the test vm, and without debug info, so without BTF. Its release has `hdtest-<id>-<key>`, with the module list in the sha256 of the input id too, and it is skipped in the same way. It is only for trying out on the test vm, never for a repository.

The files involved are:
```
packages/hd-kernel/Makefile
packages/hd-kernel/version.json
packages/hd-kernel/deploy.json
packages/hd-kernel/build-kernel.sh
packages/hd-kernel/patches/linux/*.patch
buildenv/Dockerfile
buildenv/buildenv.mk
packages/hd-kernel/deb/hd-kernel/control
packages/hd-kernel/deb/meta/postinst
packages/hd-kernel/deb/linux-image/postinst
packages/hd-kernel/deb/linux-image/postrm
packages/hd-kernel/man/hd-kernel.7
local-testvm/lsmod-test.txt
```

## Copyright
The kernel is under the GPL version 2, with the licenses of its parts; OpenZFS, `zfs.ko` and `spl.ko`, is under the CDDL. A package has one copyright file, so the kernel package has the copyright file of `zfs-linux` below that of the kernel, under the header `--- OpenZFS (zfs.ko, spl.ko), CDDL-1.0 ---`, in `/usr/share/doc/linux-image-<release>/copyright`.

## Files
| Path | Purpose |
| --- | --- |
| `/boot/vmlinuz-<release>` | The kernel. |
| `/lib/modules/<release>` | Its modules. |
| `/lib/modules/<release>/extra/zfs` | The ZFS module, `zfs.ko` and `spl.ko`. |
| `/usr/share/man/man7/hd-kernel.7.gz` | The man page. |
