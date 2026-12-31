## Introduction
The hyprdebian bootloader is a small UEFI bootloader that shows a menu of the unified kernel images (UKIs) of the four kernels installed last, each in a normal and a ZFS recovery profile, and boots the chosen one. It comes in two packages, of which only one can be installed:

| Package | Frontend |
| --- | --- |
| `hd-bootloader-gfx` | The graphical frontend: the menu on the background of the theme of the system of `hd-desktop`, in its colours and font, as [hd-menu](hd-menu.md) shows a menu. |
| `hd-bootloader-txt` | The text frontend: the menu on the text console of the firmware. |

`hd-bootloader-update` builds the UKIs and writes them, the bootloader and `assets.efi` to an EFI system partition (ESP). `assets.efi` holds the settings, the menu and the DKMS MOK, which the bootloader hands to the kernel so that it loads the DKMS-built ZFS module under Secure Boot. A system with only the kernels of [hd-kernel](hd-kernel.md) needs no DKMS MOK: their ZFS module is signed with the key the kernel was built with. Once `/var/lib/dkms/mok.pub` is gone, `assets.efi` has no MOK. A system that switched from the kernel of Debian keeps it until it is removed, see [The way back](#the-way-back).

`/usr/lib/hd-bootloader/update-esps` runs `hd-bootloader-update` once for `/boot/efi` and, when it exists, `/boot/efi2`, which builds and signs each file that changed once and copies it to both. The kernel and initramfs hooks of the package run it when a kernel or an initrd is installed or removed. All ESPs are checked before any is written; a missing one makes the hook, and with it the kernel package or apt, fail: a system with a missing drive should not be upgraded. A file whose inputs did not change is not built again, see [The manifest](#the-manifest), so `update-initramfs -u -k all`, whose hook runs once for every initrd, costs little more than one run.

`/usr/lib/hd-bootloader/update-initrds` rebuilds the initrd of every kernel whose ZFS module is newer than it; the apt hook `/etc/apt/apt.conf.d/90hd-bootloader` runs it after every dpkg run of apt, see [The ZFS module in the initrd](#the-zfs-module-in-the-initrd).

The settings are the key `hd-bootloader` in the hyprdebian configuration, `/etc/hyprdebian/config.json` (see [hd-config](hd-config.md)). Both packages depend on `hd-base`.

The packages come with three man pages: `man hd-bootloader` describes the bootloader and its settings, `man hd-bootloader-update` the command that writes it to an ESP, and `man update-initrds` the one that rebuilds the initrds.

## Building the packages
The packages are built from `packages/hd-bootloader` in this repository:
```
cd packages/hd-bootloader
make deb
```

This builds `build/hd-bootloader-gfx_<version>_amd64.deb` and `build/hd-bootloader-txt_<version>_amd64.deb`, with the version from `version.json`. Raise the version there for every package that is handed out. `hd-bootloader-gfx` goes only to the repository of `unstable`, as `hd-desktop` that it depends on; `hd-bootloader-txt` goes to `trixie` and `unstable`. The bootloader is compiled with `clang`, `lld` and the headers of `gnu-efi` in a container of `hd-build:trixie`, the build image of trixie from `buildenv/Dockerfile`, which `make deb` builds first; building needs `docker` and a user that may run it. `make esp` and `make image` also need `systemd-ukify`.

| Package | Depends on |
| --- | --- |
| `hd-bootloader-gfx` | `python3`, `python3-pil`, `systemd-ukify`, `systemd-boot-efi`, `kmod`, `initramfs-tools-core`, `fontconfig`, `hd-base`, `hd-desktop` |
| `hd-bootloader-txt` | `python3`, `systemd-ukify`, `systemd-boot-efi`, `kmod`, `initramfs-tools-core`, `hd-base` |

Install one of them with:
```
sudo apt install ./build/hd-bootloader-gfx_<version>_amd64.deb
```

`make test` runs the tests in `tests/`, compiled in a container of `hd-build:trixie`: `test_table.cpp` checks how the bootloader reads the tables of `assets.efi`, also one that `table.py` wrote, and `test_inflate.cpp` how it inflates the compressed images, also one that `png2bin.py` compressed as the graphical frontend does. They run on the computer itself and need only `python3` and the C library. `test_update_bootloader.py` then checks `update-bootloader.py`: the names of the UKIs, the check of the keys of the ZFS module on modules that it signs with `openssl` as `sign-file` does, which needs `openssl` and `modinfo` (kmod) and is skipped without them, the check of the initrds for pool keys, with `lsinitramfs` and `zfs` replaced by scripts of the test: which keylocations count, that an initrd with a key file gets no UKI and leaves the old one, the message, and that each initrd is listed once; and which kernels count as ones with ZFS: a kernel with `zfs.ko` in `/lib/modules` but not in its initrd gets no UKI and keeps its old one, one with `zfs.ko`, `zfs.ko.xz` or `zfs.ko.zst` in its initrd gets one, ZFS built in counts without listing the initrd, and only as many initrds are listed as it takes. `test_passes.py` runs `update-bootloader.py` as a whole, with the text frontend and with `ukify`, `sbsign`, `sbverify` and `lsinitramfs` replaced by the scripts of `tests/fakes.py`, on two ESPs: that the first run builds and signs each file once and writes it to both, that a second run builds, verifies and writes nothing, that a change of each input of a fingerprint (the initrd, the kernel, the command line, the stub, the os-release file, ukify and its config, the db certificate, the settings of the menu, the menu rows, the bootloader, the assets stub) builds exactly the files it goes into, that a missing or unreadable manifest builds everything and rewrites nothing, that an interrupted run, a replaced file and a missing file are built again, that a kept UKI is verified only once, that an initrd is listed once while it does not change, that the checks run on the kept listing and that the listing of a removed initrd goes; and that `update-esps` passes both ESPs to one call, and fails on a missing one before any is written. `test_mkuki.py` checks, with the `ukify` of the computer, skipped without it, that a UKI has the version of its kernel in `.uname`, without the autodetection of `ukify`, and that the extra profiles are built once in a folder. `test_graphical.py` checks, with `python3-pil`, that the images of the graphical frontend are the same bytes as when they went through a PNG, for the background and, with the font of the theme default, the banner and a label, and that its fingerprint follows the theme, the background image and the font file. `test_update_initrds.py` checks `update-initrds`, with `update-initramfs` replaced by a script of the test: which kernels it rebuilds, by the ctime of the module and the mtime of the initrd, also a packaged module with an old mtime; that a kernel without an initrd is left alone, that nothing is rebuilt when no initrd is older than its module, and that a failing `update-initramfs` makes it exit with 1, after it tried the other kernels.

For development, `make esp` writes the bootloader and the UKIs of the kernels in `/boot` to `build/esp/` with the defaults of `deb/gfx/defaults.json`, and `make image` makes `build/esp.img`, a FAT32 image to boot in QEMU. `make esp ESP_PACKAGE=txt` uses the text frontend.

The files involved are:
```
packages/hd-bootloader/Makefile
packages/hd-bootloader/version.json
packages/hd-bootloader/bootloader.cpp
packages/hd-bootloader/bootloader.hpp
packages/hd-bootloader/bytes.cpp
packages/hd-bootloader/bytes.hpp
packages/hd-bootloader/graphical.cpp
packages/hd-bootloader/text.cpp
packages/hd-bootloader/assets.cpp
packages/hd-bootloader/update-bootloader.py
packages/hd-bootloader/mkuki.py
packages/hd-bootloader/table.py
packages/hd-bootloader/graphical.py
packages/hd-bootloader/text2png.py
packages/hd-bootloader/png2bin.py
packages/hd-bootloader/menubox.py
packages/hd-bootloader/text.py
packages/hd-bootloader/update-esps
packages/hd-bootloader/update-initrds
packages/hd-bootloader/tinf/tinflate.c
packages/hd-bootloader/tinf/tinf.h
packages/hd-bootloader/tinf/LICENSE
packages/hd-bootloader/freestanding/assert.h
packages/hd-bootloader/tests/test_table.cpp
packages/hd-bootloader/tests/pack_table.py
packages/hd-bootloader/tests/test_inflate.cpp
packages/hd-bootloader/tests/pack_image.py
packages/hd-bootloader/tests/test_update_bootloader.py
packages/hd-bootloader/tests/test_update_initrds.py
packages/hd-bootloader/tests/test_passes.py
packages/hd-bootloader/tests/test_mkuki.py
packages/hd-bootloader/tests/test_graphical.py
packages/hd-bootloader/tests/fakes.py
packages/hd-bootloader/deb/postinst
packages/hd-bootloader/deb/postrm
packages/hd-bootloader/deb/copyright
packages/hd-bootloader/deb/gfx/control
packages/hd-bootloader/deb/gfx/defaults.json
packages/hd-bootloader/deb/txt/control
packages/hd-bootloader/deb/txt/defaults.json
packages/hd-bootloader/deb/etc/kernel/postinst.d/zz-hd-bootloader
packages/hd-bootloader/deb/etc/kernel/postrm.d/zz-hd-bootloader
packages/hd-bootloader/deb/etc/initramfs/post-update.d/zz-hd-bootloader
packages/hd-bootloader/deb/etc/apt/apt.conf.d/90hd-bootloader
packages/hd-bootloader/man/hd-bootloader.7
packages/hd-bootloader/man/hd-bootloader-update.8
packages/hd-bootloader/man/update-initrds.8
```

## Installation
The postinst stores the default settings of the package, `/usr/share/hd-bootloader/defaults.json`, in the key `hd-bootloader` with `hd-config-update`:
- when there are no settings yet, the defaults of the package;
- when the settings are those of the other frontend, as when switching from `hd-bootloader-gfx` to `hd-bootloader-txt`, the defaults of the package, keeping `timeout`, `banner_text` and `cmdline`;
- otherwise, the settings are left as they are.

The postinst does not write the ESPs. That happens with the next kernel or initrd, or by running:
```
sudo /usr/lib/hd-bootloader/update-esps
```

After a switch of frontend it happens at once: the postinst activates the trigger `update-initramfs` of `initramfs-tools`, which rebuilds the initrd once dpkg is done, and the hook of the package then writes the ESPs. Until the postinst has run, the settings are those of the package that is gone, so `update-esps` does nothing; this lets a switch be installed together with packages that rebuild an initrd, as `hd-desktop` with `hd-bootloader-gfx`. Settings of the other frontend with the package configured stay an error.

## Settings
The key `hd-bootloader` holds a JSON object, as `hd-bootloader-gfx` stores it:
```
{
    "hd-bootloader": {
        "frontend": "graphical",
        "res_x": 1920,
        "res_y": 1080,
        "timeout": 5,
        "banner_text": "HyprDebian Bootloader",
        "work_area_size": 50,
        "x_center": 50,
        "y_center": 50,
        "cmdline": {
            "root": "ZFS=rpool/hyprdebian",
            "quiet": true,
            "splash": true,
            "extra": []
        }
    }
}
```

All fields are optional; a missing field gets its default. A field of the other frontend is an error. The fields `wallpaper`, `font`, `color`, `selected_color` and `border_width` of versions before 0.10 are ignored with a warning; the upgrade removes them, as the graphical frontend now takes its look from the theme, see [The look](#the-look).

| Field | Frontend | Default | Meaning |
| --- | --- | --- | --- |
| `frontend` | both | `graphical` | `graphical` or `text`, the frontend of the installed package. |
| `timeout` | both | `5` | Seconds before the default entry boots. |
| `banner_text` | both | `HyprDebian Bootloader` | The text above the menu. |
| `cmdline` | both | see above | The kernel command line of the UKIs: `root` (the value of `root=`), `quiet`, `splash`, and `extra`, a list of more arguments. Every profile also gets `panic=0` after `ro`, and the recovery profile `hd.recovery`, see [The recovery rows](#the-recovery-rows). With `splash`, the UKIs also get `vt.global_cursor_default=0`, which hides the cursor of the text console, so it does not blink before the splash shows; the recovery entry shows it again for its shell, and `vt.global_cursor_default=` in `extra` comes after it and wins. The graphical frontend adds `video=<res_x>x<res_y>` before those of `extra`, which can override it. |
| `res_x`, `res_y` | graphical | `1920`, `1080` | The display resolution of the bootloader, also passed to the kernel as `video=<res_x>x<res_y>`, so that the plymouth boot splash and the desktop start with the same resolution. |
| `work_area_size` | graphical | `50` | The width and height of the menu box in percent of the screen; the texts scale with it. |
| `x_center`, `y_center` | graphical | `50`, `50` | The centre of the menu box in percent of the screen. |

To change the settings, write the whole key with `hd-config-update`, then update the ESPs:
```
sudo hd-config-update hd-bootloader < bootloader.json
sudo /usr/lib/hd-bootloader/update-esps
```

## The look
The graphical frontend shows the menu as [hd-menu](hd-menu.md) does, in the theme of the system: the key `hd-theme` of `/etc/hyprdebian/config.json`, which `sudo hd-theme --select <name>` sets, see [hd-theme](hd-theme.md). The themes of the users are not used. A member that is missing or not valid takes the value of the theme default, which is also used without a theme.

| Member | Use |
| --- | --- |
| `background` | The background: of the images of the family in `/usr/share/backgrounds/hyprdebian`, the smallest that covers `res_x` x `res_y`, else the largest, scaled and cropped to it. Without one, the screen is `dark`. |
| `dark`, `opacity` | The menu box, `dark` at `opacity`. |
| `highlight` | The border of the menu box. |
| `border`, `radius` | The width of that border and the radius of its corners; the box and the bar of the selected label have the inner radius, `radius` minus `border`. |
| `light` | The banner and the labels. |
| `normal` | The divider under the banner, and the bar behind the selected label. |
| `font` | The font of the texts. |

The sizes of the theme are pixels at a height of 1080: they are scaled with `res_y`, so the menu looks the same at every resolution. The texts take 80% of the height of a row, a tenth of the menu box; the labels take less when the longest does not fit in the menu box, all of them alike.

The menu is in `assets.efi`, so a new theme reaches the bootloader when the ESPs are written again. `sudo hd-theme --select` does that, unless it is given `--no-initramfs`; otherwise the next kernel or initrd does, or run `sudo /usr/lib/hd-bootloader/update-esps`.

## hd-bootloader-update
```
hd-bootloader-update [options]
```

`hd-bootloader-update` reads the settings and writes, below each ESP given with `--esp` (`/boot/efi` by default):

| File | Content |
| --- | --- |
| `EFI/BOOT/BOOTX64.EFI` | The bootloader of the frontend of the installed package. |
| `EFI/BOOT/assets.efi` | The settings, the menu rows, the DKMS MOK when there is one and the assets of the frontend, as sections of a PE image that the bootloader loads with LoadImage, so the firmware checks its signature under Secure Boot. The UKIs of all rows are in one section, and so are the labels: assets.efi has the same number of sections whatever the number of kernels, as the firmware of a Dell laptop refused it under Secure Boot with 31. The images of the graphical frontend are compressed with deflate, which the bootloader inflates with [tinf](https://github.com/jibsen/tinf), so assets.efi stays below 2 MB with 4 kernels, where it was 11.7 MB. |
| `EFI/Linux/HyprDebian-Kernel-x.y.z.efi` | Multi-profile UKIs of the four kernels installed last in `/boot` with a ZFS module in their initrd, the one installed last on top of the menu, with a normal and a ZFS recovery profile; `HyprDebian-Kernel-x.y.z-<build>.efi` for a kernel of [hd-kernel](hd-kernel.md), with the build part of its release, everything between `+debNN-` and `-amd64`: `hdvm-6adb5f-7a6e` for `6.12.122+deb13-hdvm-6adb5f-7a6e-amd64`, or `hdvm6adb5f` for a release of the old form, `6.12.122+deb13-hdvm6adb5f-amd64`. A kernel whose initrd holds no ZFS module, and that has no ZFS built in, cannot mount the root and gets no UKI, see [The ZFS module in the initrd](#the-zfs-module-in-the-initrd) and [The way back](#the-way-back). The version of the kernel is in `.uname`. |
| `EFI/hyprdebian/manifest.json` | The fingerprint, size and signature of each of these files, see [The manifest](#the-manifest). |

The files are written in an order that leaves a bootable ESP when it is interrupted: first the UKIs, then `assets.efi` and `BOOTX64.EFI`, and only then are the UKIs of older kernels removed; with more than one ESP, each step on every ESP before the next.

Before it writes a UKI it checks the keys of the ZFS module, see [The keys of the ZFS module](#the-keys-of-the-zfs-module).

| Option | Meaning |
| --- | --- |
| `--esp <dir>` | The root of an ESP to write to; `/boot/efi` by default. It can be given more than once: each file is built and signed once, and copied to every ESP that needs it. |
| `--config <file>` | Read the settings from the JSON object in the file instead of the key `hd-bootloader`. |
| `--boot-dir <dir>` | Where the kernels are; `/boot` by default. |
| `--modules-dir <dir>` | Where the modules of the kernels are, to find ZFS built in; `/lib/modules` by default. |
| `--dpkg-info <dir>` | Where the file lists of dpkg of the installed packages are, to find the modules of a kernel and of its ZFS module for the check of their keys; `/var/lib/dpkg/info` by default. |
| `--mok <file>` | The certificate of the DKMS MOK, DER or PEM; `/var/lib/dkms/mok.pub` by default. The kernel of Debian needs it to load the ZFS module that DKMS builds under Secure Boot. Without the file, `assets.efi` gets no MOK. |
| `--db-key <file>`, `--db-cert <file>` | The Secure Boot db key and its PEM certificate; `/etc/hyprdebian/secboot/db.key` and `db.crt` by default. |
| `--bootloader-dir <dir>`, `--assets-stub <file>` | Where the compiled bootloaders and the assets stub are; `/usr/lib/hd-bootloader` by default. |
| `--cache-dir <dir>` | Where the listings of the initrds are kept; `/var/cache/hd-bootloader` by default. When it cannot be written, the listings are not kept. |

Run it as root.

## The manifest
Each ESP holds `EFI/hyprdebian/manifest.json`: for each file of `hd-bootloader-update` on it, by its path below the ESP, the fingerprint of the file, its size, and what it is signed with. The fingerprint is a sha256 over everything that goes into the file:

| File | Its fingerprint |
| --- | --- |
| A UKI | The sha256 of the kernel image and of the initrd, the version of the kernel, the command line of each profile, the sha256 of the systemd stub, the `os-release` file that `ukify` reads, `ukify` itself and its `ukify.conf`, the sha256 of `mkuki.py`, and how it is signed: the sha256 of the db certificate, or unsigned. |
| `assets.efi` | The settings but `cmdline`, the menu rows, the DKMS MOK, the assets stub, the scripts that build it, `ukify` and how it is signed; for the graphical frontend also the theme of the system, and the background image and the font file that it picks, by their path, size and modification time. |
| `BOOTX64.EFI` | The bootloader of the frontend, its SBAT, `ukify` and how it is signed. |

A file whose entry holds its fingerprint and its size is left alone: it is not built, compared or verified. A run in which nothing changed writes nothing, and runs neither `ukify` nor `sbverify`. `hd-harden --recpwd`, the trigger of the initrds of hd-base and `hd-plymouth-render` run `update-initramfs -u -k all`, whose hook runs `update-esps` once for every initrd; each of those runs builds only the UKI of the initrd that was just written, and the assets only once, in the first run after a change of the theme.

A file whose fingerprint differs on any ESP is built and signed once, in a temporary folder in `/var/tmp`, and copied to each ESP where it differs. Where the ESP has no entry for it, or one with another fingerprint, it is first compared with the file on the ESP, and a file whose contents would not change is not rewritten, but gets its entry. So a missing or unreadable manifest costs one run that builds every file, and rewrites only those that change. An entry is written after its file: a run that is interrupted in between leaves an entry that no longer matches, and the next run builds the file again. The entries of removed files go with them. A UKI that stays as it is, as [the way back](#the-way-back) or of a kernel whose UKI is not written, is not built, and is checked with `sbverify` only when its entry does not say that it is signed with the db certificate of now.

The UKIs and `BOOTX64.EFI` are the same on every ESP. Which UKIs stay as the way back is decided per ESP, from what is on it, so the menu rows, and with them `assets.efi`, can differ; it is built once for each set of rows that an ESP needs. The extra profile of the UKIs, the recovery profile, holds no kernel, and is built once in a run for all of them.

A changed manifest gains an attacker nothing: one who can write the ESP can already copy an older signed UKI onto it.

## The keys of the ZFS module
Under Secure Boot the kernel loads only modules signed with its own key, and an initrd whose `zfs.ko` is signed with another key stops with `Failed to load ZFS modules.` So before it writes the UKI of a kernel of [hd-kernel](hd-kernel.md), one whose ZFS module comes from the package `zfs-modules-<release>`, `hd-bootloader-update` compares the key that `spl.ko` and `zfs.ko` of that package are signed with, the `sig_key` that `modinfo` shows, with that of a module of `linux-image-<release>`, by the file lists of dpkg. Every build of hd-kernel has a release of its own, so apt cannot pair the kernel of one build with the ZFS module of another; the check catches a pair that came some other way (ADR 0014).

When the keys differ, the UKI of that kernel is not written: a UKI of it already on the ESP stays as it is, in its place in the menu, and everything else is written. Then `hd-bootloader-update` fails with a message that names the release and the keys, so the apt run that called it fails, before a reboot into a system that does not boot. The ZFS module of DKMS for the kernel of Debian is signed with the DKMS MOK on purpose, and is not checked.

`apt install --reinstall` of the `linux-image-<release>` and `zfs-modules-<release>` of the same build puts the pair together again; the initrd that the postinst of the kernel then builds, or that of `zfs-modules` when the initrd is older than the module, writes the UKI.

## No pool key in a UKI
A UKI holds its initrd, and the ESPs are FAT, not encrypted, so a pool key of a data pool in an initrd would open that pool to whoever has a drive with an ESP (STOR-6 of [Security](../Requirements/Security.md#21-data-pools)). The `zdev` hook of Debian's `zfs-initramfs` copies all of `/etc/zfs` into every initrd, which is why hd-base keeps the pool keys in `/etc/hyprdebian/hd-base/pool-keys`, see [Pool keys](hd-base.md#pool-keys); any other hook could copy a key as well, and no hook can be sure to run after all the others, so the check is here.

Before it writes the UKI of a kernel, `hd-bootloader-update` lists its initrd with `lsinitramfs` of `initramfs-tools-core`, the early microcode archive and the compressed main archive, and compares the paths with the key files of the imported pools: the path of every `file://` keylocation of an encryption root, from one `zfs list -o name,encryptionroot,keylocation`. A keylocation `prompt`, and that of a dataset that is not an encryption root, do not count. The check goes by path, not by the contents of the files. Without `zfs`, without the ZFS module or with no pool imported there are no key files to look for. This check and that of [the ZFS module](#the-zfs-module-in-the-initrd) run on the listing of the initrd, which is kept in `/var/cache/hd-bootloader/initrd.img-<version>.json` with the sha256 of the initrd: an initrd is listed again only when it changed, and the checks run on the kept listing in every run, so a changed keylocation is still checked. The listings of initrds that are gone are removed, and the purge of the package removes the folder.

An initrd that holds a key file is refused in the same way as a ZFS module signed with another key: its UKI is not written, a UKI of it already on the ESP stays as it is, everything else is written, and `hd-bootloader-update` fails with a message that names the kernel and the key files, so the apt run or the `update-initramfs` that called it fails too. Taking the key out of the initrd, by moving its file out of what the hooks copy and setting the keylocation to the new place, and then `sudo update-initramfs -u -k all`, writes the UKI.

## The ZFS module in the initrd
A UKI holds its initrd, and the initrd loads the ZFS module to mount the root. So `hd-bootloader-update` writes the UKI of a kernel only when its initrd holds `zfs.ko`, compressed or not (`zfs.ko.xz`, `zfs.ko.zst`), as `lsinitramfs` lists it, or the kernel has ZFS built in, by `/lib/modules/<version>/modules.builtin`. A kernel whose initrd has none is skipped with `Skipping <version>: no ZFS module in /boot/initrd.img-<version>`; a UKI of it already on the ESP stays, see [The way back](#the-way-back). The initrds are listed newest kernel first, and only as many as it takes to find four kernels, and those of the kernels with such a UKI.

The initrd counts, not `/lib/modules`, as the module may come after the initrd. DKMS builds the ZFS module of the kernel of Debian outside the postinst of the kernel, which builds the initrd:

- when `zfs-dkms` is configured after the kernel, as when both are installed in one apt run, in the switch back to the kernel of Debian of [hd-kernel](hd-kernel.md#switching) or in the installer;
- when a newer `zfs-dkms` supports a kernel that waited for it;
- when an upgrade of `zfs-dkms` builds the new module for every kernel.

The trigger of `initramfs-tools` at the end of the dpkg run rebuilds the initrd of one kernel only. The others keep an initrd without the module, which would get a UKI that stops with `Failed to load ZFS modules.`, or with the old module, which boots with a module older than the tools of ZFS.

So after every dpkg run of apt, the apt hook `/etc/apt/apt.conf.d/90hd-bootloader`, a `DPkg::Post-Invoke`, runs `/usr/lib/hd-bootloader/update-initrds`. For every kernel in `/boot` with an initrd, not only those of the menu, it compares the change time (ctime) of every `zfs.ko*` below `/lib/modules/<version>` with the modification time (mtime) of `initrd.img-<version>`, and when the module is newer it runs `update-initramfs -u -k <version>`, whose post-update hook writes the UKIs. The ctime counts, not the mtime, as dpkg gives a file the mtime it has in its package: a packaged module, as that of `zfs-modules-<release>` of [hd-kernel](hd-kernel.md), has the time of its build, but its ctime is the time it was installed. When no initrd is older than its module, the hook only reads the times of the modules.

When `update-initramfs` fails for a kernel, as with a missing ESP or an initrd that holds a pool key, `update-initrds` still rebuilds the others, and exits with 1, so apt fails, after the packages are installed. The module is still newer than the initrd, so the next apt run tries again. The hook does nothing once the package is removed and before it is purged.

```
/usr/lib/hd-bootloader/update-initrds [--boot-dir <dir>] [--modules-dir <dir>]
```

`--boot-dir` is `/boot` and `--modules-dir` `/lib/modules` by default. Run it as root.

## The way back
Every build of a kernel of [hd-kernel](hd-kernel.md) has a UKI of its own, so a new build or another kind of kernel does not replace the UKI of the one that runs, as long as it is one of the four installed last.

Switching from the kernel of Debian to one of `hd-kernel` removes `zfs-dkms`, and with it the ZFS module of the kernel of Debian. Once its initrd is built again without the module, the kernel gets no new UKI, but the UKI of that kernel on the ESP still has the module, in the initrd it holds, so it stays as it is, as long as the kernel is in `/boot` and `/var/lib/dkms/mok.pub` is there, which signed the module. Its rows come below those of the other kernels, in the slots that they leave; it goes when the kernel is purged.

Such a UKI is the way back when the new kernel does not boot, and not a kernel to stay on. It is not built again, so it keeps the command line it has and gets no new settings; the module in it does not follow the upgrades of ZFS, so it may not import a pool after `zpool upgrade`. On a system booted from it, `zfs-load-module.service` fails, as `modprobe zfs` finds no module in `/lib/modules`, although the module is loaded; the rest of ZFS runs. To stay on the kernel of Debian, switch back as [hd-kernel](hd-kernel.md#switching) describes.

Once the new kernel boots and the kernels of Debian are purged, as [hd-kernel](hd-kernel.md#switching) describes, the way back is gone, and the DKMS MOK can go too, so that the kernel no longer trusts modules signed with `/var/lib/dkms/mok.key`, a key that lies on disk, readable by root:
```
sudo rm /var/lib/dkms/mok.key /var/lib/dkms/mok.pub
sudo /usr/lib/hd-bootloader/update-esps
```
After that, `assets.efi` on every ESP has no MOK, and `hd-bootloader-update` prints `No DKMS MOK: /var/lib/dkms/mok.pub is missing`. `sudo apt autoremove --purge` removes `dkms`, but not the compiler that it pulled in: apt also keeps what an installed package suggests (`APT::AutoRemove::SuggestsImportant`, true by default), and `perl` suggests `make`, `apt` suggests `dpkg-dev` and `libfile-fcntllock-perl` suggests `gcc`. Removing the compiler takes a purge of its packages by name; turning `SuggestsImportant` off removes more than the compiler: on a server of the estate, also `git`, `nfs-common`, `apparmor` and `xz-utils`.

## The recovery rows
Each kernel has two rows in the menu: the normal one, and a `(recovery)` row that opens the BusyBox shell of the initrd before the root is mounted, in which [hd-rollback](hd-base.md#hd-rollback) undoes an upgrade. The command line of each is in the UKI and cannot be changed at the menu: the bootloader only passes the profile, `@1` for the recovery row, to the signed UKI. So the recovery row is the only way into a shell before the system runs.

- The recovery profile has `hd.recovery` on its command line, which starts the script `hd-recovery` of hd-base in the initrd. When a recovery password is set, with `hd-harden --recpwd`, it asks for it before it opens the shell, and reboots after 3 wrong ones; without one, it opens the shell without a question. See [The recovery password](hd-base.md#the-recovery-password).
- Every profile has `panic=0`, so a boot that fails in the initrd, as after 3 wrong passphrases of an encrypted pool, shows why and waits, without a shell.

The shell is root, and with the pool it can destroy datasets and snapshots and change the properties of the datasets, also on an encrypted pool. The recovery password guards it only with Secure Boot on, a password on the setup menu of the firmware and drives that cannot be taken out: whoever can turn Secure Boot off can boot other media or another command line, and whoever can put the drive in another computer can change the pool there.

A UKI that is kept as [the way back](#the-way-back) is not built again, so it keeps the command line it was built with, which may be that of an older version.

## Secure Boot
`hd-base` generates the Secure Boot keys of the owner in `/etc/hyprdebian/secboot` (see [hd-secboot](hd-secboot.md)). When the keys are there, `hd-bootloader-update` signs the bootloader, `assets.efi` and the UKIs with the db key, using `sbsign`; a file that would not change is signed again when it does not verify with the db certificate, as after the keys were generated. A new db certificate changes the fingerprint of every file, so every file is built and signed again. Without the keys, the files are written unsigned, with a message saying so. The message of each file written says whether it is signed or unsigned.

## Files
| Path | Purpose |
| --- | --- |
| `/etc/hyprdebian/config.json` | The configuration, with the settings under the key `hd-bootloader`. |
| `/usr/share/hd-bootloader/defaults.json` | The default settings of the installed package. |
| `/usr/lib/hd-bootloader` | The bootloader, the assets stub and the scripts. |
| `/usr/lib/hd-bootloader/update-esps` | Updates every ESP. |
| `/usr/lib/hd-bootloader/update-initrds` | Rebuilds the initrds that are older than the ZFS module of their kernel. |
| `/etc/apt/apt.conf.d/90hd-bootloader` | The apt hook that runs `update-initrds` after every dpkg run of apt, a conffile. |
| `/usr/sbin/hd-bootloader-update` | A link to `/usr/lib/hd-bootloader/update-bootloader.py`. |
| `/etc/kernel/postinst.d/zz-hd-bootloader`, `/etc/kernel/postrm.d/zz-hd-bootloader`, `/etc/initramfs/post-update.d/zz-hd-bootloader` | The hooks that run `update-esps` when a kernel or initrd changes, conffiles. |
| `/var/lib/dkms/mok.pub` | The DKMS MOK, while the kernel of Debian with `zfs-dkms` is installed or its UKI is the way back. After a switch to a kernel of hd-kernel and the purge of the kernels of Debian, remove it, with `mok.key`, and run `update-esps`, see [The way back](#the-way-back). |
| `EFI/hyprdebian/manifest.json` on each ESP | The fingerprints of the files of the bootloader on that ESP, see [The manifest](#the-manifest). |
| `/var/cache/hd-bootloader` | The listings of the initrds, by their sha256. |
| `/etc/hyprdebian/secboot/db.key`, `/etc/hyprdebian/secboot/db.crt` | The Secure Boot db key and its certificate, when they are there. |
