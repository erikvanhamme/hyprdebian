#!/usr/bin/env python3
"""Produces all the files the hyprdebian bootloader uses, in an EFI system partition.

Reads the settings from the key hd-bootloader in the hyprdebian configuration,
/etc/hyprdebian/config.json, or from the JSON file given with --config, and
writes, below each directory given with --esp (default: /boot/efi), which
can be given more than once:

    EFI/BOOT/BOOTX64.EFI      the compiled bootloader of the frontend,
                              bootx64-<frontend>.efi in --bootloader-dir,
                              with an SBAT section; rewritten only when it
                              changes
    EFI/BOOT/assets.efi       the assets stub (--assets-stub) with the assets
                              added as PE sections:
                                .config   the bootloader config: the timeout
                                .slots    a table of table.py with an
                                          entry per menu row (at most 8,
                                          top to bottom): the UKI file name
                                          in EFI/Linux and the profile to
                                          boot, such as
                                          "HyprDebian-Kernel-7.2.10.efi 1"
                                .mok      the DKMS MOK (--mok) as an
                                          EFI_SIGNATURE_LIST, which the
                                          bootloader hands to the kernel;
                                          only when there is one
                              and the sections of the frontend, which shows
                              the menu, built by <frontend>.py:
                                graphical the background, the banner and
                                          the label images of the rows; see
                                          graphical.py
                                text      the banner and the label texts of
                                          the rows; see text.py
                              The labels of all rows are in one section,
                              .labels, a table like .slots, so assets.efi
                              has the same number of sections whatever the
                              number of kernels: the firmware of a Dell
                              laptop refused it under Secure Boot with 31.
    EFI/hyprdebian/manifest.json
                              the fingerprint of each of these files, see
                              below
    EFI/Linux/HyprDebian-Kernel-x.y.z.efi
                              multi-profile UKIs (mkuki.py) of the 4 most
                              recent kernels in /boot with a ZFS module
                              in their initrd;
                              HyprDebian-Kernel-x.y.z-<build>.efi for a
                              kernel of hd-kernel, with the build part of
                              its release, such as hdvm-6adb5f-7a6e of
                              6.12.122+deb13-hdvm-6adb5f-7a6e-amd64, or
                              hdvm6adb5f of a release of the old form

The menu has a row per profile of each of those kernels, newest kernel
first. With the labels and the file names in assets.efi, Secure Boot covers
everything the menu shows and which UKI each row boots; the UKI itself is
checked when the bootloader starts it.

With the kernel of Debian, the ZFS module is built by DKMS and signed with
the DKMS MOK, the key pair in /var/lib/dkms/mok.key and mok.pub. Under
Secure Boot the kernel loads it only if it trusts that key. With shim, shim
hands its MOKs to the kernel; here the bootloader does that with the MOK in
assets.efi, so Secure Boot covers it too. The kernels of hd-kernel come with
a ZFS module signed with the key they trust, so a system with only those
has no DKMS MOK, and assets.efi then has no .mok. Without a usable
assets.efi the bootloader shows an error and does not boot.

With the assets in a file of their own, a change of the config, the
theme or the texts leaves BOOTX64.EFI alone; a change of the frontend
replaces it. assets.efi is a PE image
that is never started: the bootloader loads it with LoadImage, so that with
Secure Boot on the firmware checks its signature as it does for BOOTX64.EFI,
and reads the sections from the loaded image. As assets.efi names the UKIs,
it changes with every new kernel, and is signed again with it, see below.
ukify adds the sections, so that they are loaded into memory, and an SBAT
entry to each file.

Each ESP holds a manifest, EFI/hyprdebian/manifest.json: for each of the
files above on that ESP, by its path below the ESP, the fingerprint of the
file, its size, and what it is signed with. The fingerprint is a sha256
over everything that goes into the file:

    a UKI         the sha256 of the kernel image and of the initrd, the
                  version of the kernel, the command line of each profile,
                  the sha256 of the systemd stub, the os-release file that
                  ukify reads, ukify (the sha256 of the program and its
                  config file ukify.conf, if any), the sha256 of mkuki.py,
                  and how it is signed: the sha256 of the db certificate,
                  or unsigned
    assets.efi    the settings but cmdline, the menu rows, the DKMS MOK,
                  the sha256 of the assets stub, what the frontend takes
                  from elsewhere (fingerprint() of its module: for the
                  graphical one the theme of the system, and the background
                  image and the font file that it picks, by path, size and
                  mtime), the sha256 of this script, of the module of the
                  frontend and of the modules that it uses (MODULES of its
                  module), ukify and how it is signed
    BOOTX64.EFI   the sha256 of the bootloader of the frontend, its SBAT
                  text, ukify and how it is signed

A file whose entry holds its fingerprint and its size is left alone: it is
not built, compared or verified, so a run in which nothing changed writes
nothing and runs neither ukify nor sbverify. A file whose fingerprint
differs on any ESP is built and signed once, in a temporary folder in
/var/tmp, and copied to each ESP where it differs. When the manifest has no
entry for it, or one with another fingerprint, the file is first compared
with the one on the ESP: a file whose contents would not change is not
rewritten, but its entry is. A missing or unreadable manifest therefore
costs one run that builds every file, and rewrites only those that change.
An entry is written after its file, so a run that is interrupted in between
leaves an entry that no longer matches, and the next run builds the file
again. The entries of removed files go with them; a UKI that is kept (see
below) is not built, and its entry stays as it is.

The UKIs of a kernel are the same on every ESP, as is BOOTX64.EFI.
Which UKIs are kept is decided per ESP, from what is on it, so the menu
rows, and with them assets.efi, can differ between ESPs: assets.efi is
built once for each set of rows that an ESP needs.

The files are written in an order that leaves a bootable ESP if the script
is interrupted: first the UKIs, then assets.efi and BOOTX64.EFI, and only
then are the UKIs of older kernels removed, so assets.efi never names a UKI
that is gone. With more than one ESP, each step is done on every ESP before
the next one.

The most recent kernels are those installed last: their /boot/vmlinuz-* has the
latest change time, as its modification time is that of the build of the kernel,
which can be older than the build of the kernel that runs.
A kernel whose initrd holds no ZFS module, zfs.ko, compressed or not, as
lsinitramfs lists it, and that has no ZFS built in (modules.builtin in
/lib/modules/<version>), cannot mount the root and gets no UKI. The initrd
counts, not /lib/modules: when DKMS builds the module after the postinst of
the kernel built its initrd, /lib/modules has it and the initrd does not,
until update-initrds rebuilds it at the end of the apt run. And a kernel of
Debian whose DKMS module is gone has an initrd without it once that is
rebuilt. When the ESP already has a UKI of such a kernel, it stays as it is,
as long as the kernel is in /boot and there is a DKMS MOK: its initrd holds
the ZFS module that the kernel lost, so it is the way back when the kernel
that replaced it does not boot. It is not built again while the initrd has
no module, and its rows come below those of the other kernels, in the slots
that they leave. Other HyprDebian-Kernel-*.efi files in EFI/Linux are
removed.

The kernel refuses a module that is not signed with its own key under
Secure Boot, and then the initrd cannot load ZFS. So before it writes the
UKI of a kernel of hd-kernel, one whose ZFS module comes from the package
zfs-modules-<release>, the key that spl.ko and zfs.ko of that package are
signed with, as modinfo shows it in sig_key, is compared with that of a
module of linux-image-<release>, by the file lists of dpkg in --dpkg-info.
When they differ, the UKI of that kernel is not written: a UKI of it already
on the ESP stays as it is, in its place in the menu, everything else is
written, and the script fails with a message that names the release and
the keys, so the apt run that called it fails too. The ZFS module of DKMS,
signed with the DKMS MOK, is not checked: its key differs on purpose.

A UKI holds its initrd, and the ESP is not encrypted, so no pool key of a
data pool may be in an initrd (STOR-6 of Security in the docs): the zdev
hook of zfs-initramfs copies all of /etc/zfs into every initrd, and any
other hook could copy a key as well. So before it writes the UKI of a
kernel, the files of its initrd, as lsinitramfs lists them, are compared
with the key files of the imported pools: the path of every file://
keylocation of an encryption root, from zfs list. An initrd that holds one
is refused in the same way: its UKI is not written, a UKI of it already on
the ESP stays as it is, and the script fails with a message that names the
kernel and the key files. The check goes by path, not by content, and
without zfs or an imported pool there are no key files to look for.

Both checks of an initrd, whether it holds the ZFS module and whether it
holds a pool key, run on its listing. The listing is kept in
/var/cache/hd-bootloader (--cache-dir), initrd.img-<version>.json, with the
sha256 of the initrd, so an initrd is listed with lsinitramfs only when it
is new or changed, and at most once in a run; the checks themselves run in
every run, so a changed keylocation is checked too. The listings of initrds
that are no longer in --boot-dir are removed. When the folder cannot be
written, the listings are not kept.

Config keys of every frontend:

    frontend        what shows the menu: graphical, or text for the text
                    console of the firmware
    timeout         seconds before the default entry boots
    cmdline         root, quiet, splash and extra (a list) for the kernel
                    command lines, see mkuki.py, which adds panic=0, and
                    vt.global_cursor_default=0 with splash; the frontend may add
                    arguments before those of extra, as the graphical one
                    adds video=<res_x>x<res_y>
    banner_text     text of the banner

and those of the frontend, in DEFAULTS of its module (graphical.py,
text.py). The postinst of the package of each frontend stores its keys and
their defaults, deb/<package>/defaults.json, in the key hd-bootloader. All
keys are optional: a key that is missing from the config gets the default
here or in the module of the frontend, which should match. A key of another
frontend is an error; a key that the frontend no longer uses, in OBSOLETE of
its module, is ignored with a warning.

When the Secure Boot keys of the system are in /etc/hyprdebian/secboot, as
the package hd-base generates them, BOOTX64.EFI, assets.efi and the UKIs
are signed with the db key (--db-key and --db-cert) by sbsign, before they
replace the files on the ESP. A file whose contents would not change is
still signed again when it does not verify with the db certificate, as after
the keys were generated or replaced. That check, with sbverify, is only
made for a file whose entry in the manifest does not say that it is signed
with the db certificate of now. Without the keys the files are written
unsigned, with a message saying so.

Needs systemd-ukify, and for the UKIs systemd-boot-efi; modinfo of kmod
for the check of the keys, and lsinitramfs of initramfs-tools-core for the
checks of the initrds. Signing needs sbsigntool. The graphical frontend
needs python3-pil and fontconfig.

The packages hd-bootloader-gfx (graphical) and hd-bootloader-txt (text) install
this script and its helpers in /usr/lib/hd-bootloader, with the module and
the compiled bootloader of their frontend and the assets stub that
--bootloader-dir and --assets-stub default to, and link it as
/usr/sbin/hd-bootloader-update. Only one of them can be installed. From the
source tree, make esp passes the files in build/ and the defaults of a
package in deb/ instead.

Example:
    hd-bootloader-update
"""

import argparse
import contextlib
import functools
import hashlib
import importlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

# mkuki.py and the frontend modules with their helpers live next to this script,
# also when it is started through the /usr/sbin/hd-bootloader-update link.
# Installed, that is a directory of the package: importing them must not
# leave __pycache__ directories there that dpkg does not know about.
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True

import mkuki  # noqa: E402
import table  # noqa: E402

CONFIG_FILE = Path("/etc/hyprdebian/config.json")
CONFIG_KEY = "hd-bootloader"

# The frontends, by the name in the config. Each has a module <frontend>.py
# next to this script, with:
#   DEFAULTS                  its config keys with their defaults
#   PATH_KEYS                 those of its keys that are file paths, which
#                             may be relative to the config file
#   MODULES                   the modules that build its sections, besides
#                             itself, whose code goes into the fingerprint
#                             of assets.efi
#   sections(config, labels)  builds its sections, the labels of the rows
#                             in .labels, a table of table.py
#   fingerprint(config)       what its sections take from outside the
#                             config and the labels, as a JSON value, for
#                             the fingerprint of assets.efi
#   cmdline(config)           the arguments it adds to the kernel command
#                             lines, before those of extra
# A package installs only the module of its own frontend, so a module is only
# imported when the config names it.
FRONTENDS = ["graphical", "text"]
# The package of each frontend.
PACKAGES = {"graphical": "hd-bootloader-gfx", "text": "hd-bootloader-txt"}

# The config keys of every frontend, with their defaults.
DEFAULTS = {
    "frontend": "graphical",
    "timeout": 5,
    "banner_text": "HyprDebian Bootloader",
    "cmdline": {"root": "ZFS=rpool/hyprdebian", "quiet": True, "splash": True, "extra": []},
}

# The bootloader menu has this many rows (slot_count in bootloader.hpp), a
# row per profile of the KERNEL_COUNT most recent kernels.
SLOT_COUNT = 8
KERNEL_COUNT = SLOT_COUNT // len(mkuki.PROFILE_SUFFIXES)
UKI_PREFIX = "HyprDebian-Kernel-"

# The SBAT sections of the bootloader and of assets.efi: the standard header
# line, then our entry. Raise the generation of an entry (its second field)
# when a security fix must make older files revocable.
SBAT_HEADER = "sbat,1,SBAT Version,sbat,1,https://github.com/rhboot/shim/blob/main/SBAT.md\n"
SBAT = SBAT_HEADER + "hyprdebian-boot,1,HyprDebian,hyprdebian-boot,1,HyprDebian bootloader\n"
ASSETS_SBAT = SBAT_HEADER + "hyprdebian-assets,1,HyprDebian,hyprdebian-assets,1,HyprDebian bootloader assets\n"

# EFI_CERT_X509_GUID: the type of an EFI_SIGNATURE_LIST of X.509 certificates.
CERT_X509_GUID = uuid.UUID("a5c059a1-94e4-4aa7-87b5-ab155c2bf072")
# The owner of the MOK in the signature list: SHIM_LOCK_GUID, as shim and
# mokutil use for MOKs.
MOK_OWNER_GUID = uuid.UUID("605dab50-e046-4300-abb6-3dd810dd8b23")

# Where the commands of the sbin directories are, when PATH does not have them.
SBIN = "/usr/sbin:/sbin"
# The device of ZFS: without it the module is not loaded, and no pool is imported.
DEV_ZFS = Path("/dev/zfs")
# The start of a keylocation that is a file.
KEY_FILE_PREFIX = "file://"
# The file name of the ZFS module, uncompressed or compressed (zfs.ko.xz, zfs.ko.zst).
ZFS_MODULE = re.compile(r"^zfs\.ko(\.[a-z0-9]+)?$")

# Assets that earlier versions of this script wrote as loose files.
OLD_ASSETS = ["EFI/BOOT/hyprdebian.conf", "EFI/background.bin", "EFI/banner.bin", "EFI/BOOT/tux.bin"]

# The files of this script on an ESP, by their path below it, and the manifest with their
# fingerprints.
LINUX_DIR = "EFI/Linux"
ASSETS = "EFI/BOOT/assets.efi"
BOOTLOADER = "EFI/BOOT/BOOTX64.EFI"
MANIFEST = "EFI/hyprdebian/manifest.json"

# What ukify reads without being asked, for the fingerprint of a UKI: the stub, the first
# os-release file that is there, and the first config file of ukify that is there.
UKI_STUB = Path("/usr/lib/systemd/boot/efi/linuxx64.efi.stub")
OS_RELEASE = [Path("/etc/os-release"), Path("/usr/lib/os-release")]
UKIFY_CONFIGS = [Path(folder) / "ukify.conf"
                 for folder in ("/etc/systemd", "/run/systemd", "/usr/local/lib/systemd", "/usr/lib/systemd")]

# Where the files are built before they are copied to the ESPs: off the ESP, and on a disk, as a
# UKI holds a whole initrd.
WORK_PARENT = Path("/var/tmp")
# Where the listings of the initrds are kept; None keeps none. main sets it from --cache-dir.
listing_cache = None


def read_config(path):
    """Returns the settings: the JSON object in path, or the key hd-bootloader in CONFIG_FILE without it.

    Also returns where they come from, for the messages, and the file that
    relative paths in them are relative to.
    """
    file = path if path is not None else CONFIG_FILE
    try:
        with open(file) as f:
            data = json.load(f)
    except (OSError, ValueError) as error:
        sys.exit(f"{file}: cannot read the settings: {error}")
    if path is None:
        if not isinstance(data, dict) or CONFIG_KEY not in data:
            sys.exit(
                f"{file}: the key {CONFIG_KEY} is missing; dpkg-reconfigure the package of the "
                "bootloader to store its defaults"
            )
        data = data[CONFIG_KEY]
        where = f"{file}: {CONFIG_KEY}"
    else:
        where = str(file)
    if not isinstance(data, dict):
        sys.exit(f"{where}: not a JSON object")
    return data, where, file


def load_config(path):
    """Returns the config, completed with the defaults, and the module of its frontend.

    The config is in the JSON file path, or with path None in the key
    hd-bootloader of CONFIG_FILE.
    """
    config, where, file = read_config(path)

    name = config.get("frontend", DEFAULTS["frontend"])
    if name not in FRONTENDS:
        sys.exit(f"{where}: unknown frontend {name!r}; known: {', '.join(FRONTENDS)}")
    if not (SCRIPTS / f"{name}.py").is_file():
        sys.exit(f"{where}: the {name} frontend is not installed; it is in the package {PACKAGES[name]}")
    frontend = importlib.import_module(name)

    # Settings that a frontend no longer uses are left out with a warning,
    # so that a config of an earlier version still works.
    for key in sorted(set(config) & set(getattr(frontend, "OBSOLETE", []))):
        print(f"{where}: the setting {key} is no longer used by the {name} frontend; ignoring it",
              file=sys.stderr)
        del config[key]

    defaults = {**DEFAULTS, **frontend.DEFAULTS}
    unknown = set(config) - set(defaults)
    if unknown:
        sys.exit(f"{where}: unknown settings for the {name} frontend: {', '.join(sorted(unknown))}")
    cmdline = {**DEFAULTS["cmdline"], **config.get("cmdline", {})}
    config = {**defaults, **config, "cmdline": cmdline}

    for key in frontend.PATH_KEYS:
        value = Path(config[key])
        if not value.is_absolute():
            value = Path(file).resolve().parent / value
        config[key] = value
    return config, frontend


def zfs_built_in(modules_dir, version):
    """True if the kernel version has ZFS built in, by modules.builtin in modules_dir/version."""
    builtin = modules_dir / version / "modules.builtin"
    return builtin.is_file() and any(line.endswith("/zfs.ko") for line in builtin.read_text().split())


def has_zfs(modules_dir, version, initrd):
    """True if the kernel version can mount the root: ZFS built in, or zfs.ko, compressed or not, in its initrd.

    The initrd counts, not modules_dir: the module may have come after the
    initrd was built, as when DKMS builds it after the postinst of the
    kernel, and then the UKI of that initrd cannot load ZFS.
    """
    if zfs_built_in(modules_dir, version):
        return True
    if not initrd.is_file():
        return False
    return any(ZFS_MODULE.match(os.path.basename(path)) for path in initrd_files(initrd))


def find_kernels(boot_dir, modules_dir):
    """Returns (version, vmlinuz, initrd) of the KERNEL_COUNT most recent kernels, newest first.

    Kernels without an initrd or without a ZFS module in their initrd are
    skipped. Of kernels with the same UKI name, only the most recent is used.
    The initrds are listed newest first, and only until KERNEL_COUNT kernels
    are found.
    """
    kernels = sorted(((vmlinuz.stat().st_ctime, vmlinuz) for vmlinuz in boot_dir.glob("vmlinuz-*")), reverse=True)

    found = []
    names = set()
    for _, vmlinuz in kernels:
        if len(found) == KERNEL_COUNT:
            break
        version = vmlinuz.name.removeprefix("vmlinuz-")
        initrd = boot_dir / f"initrd.img-{version}"
        if not initrd.is_file():
            continue
        name = uki_name(version)
        if name in names:
            continue
        if not has_zfs(modules_dir, version, initrd):
            print(f"Skipping {version}: no ZFS module in {initrd}", flush=True)
            continue
        names.add(name)
        found.append((version, vmlinuz, initrd))
    return found


def uki_name(version):
    """The UKI file name of a kernel version.

    HyprDebian-Kernel-x.y.z.efi for a kernel of Debian, such as
    7.2.10+deb14-amd64, and HyprDebian-Kernel-x.y.z-<build>.efi for one of
    hd-kernel, <build> everything between +debNN- and -amd64: such as
    HyprDebian-Kernel-6.12.122-hdvm-6adb5f-7a6e.efi for
    6.12.122+deb13-hdvm-6adb5f-7a6e-amd64, and for a release of the old
    form, HyprDebian-Kernel-6.12.122-hdvm6adb5f.efi for
    6.12.122+deb13-hdvm6adb5f-amd64. Every build has its own name, so a new
    build or another kind of kernel does not replace the UKI of the one that
    runs, and the menu tells them apart.
    """
    short = version.split("+")[0].split("-")[0]
    build = re.search(r"-(hd.*?)(?:-amd64)?$", version)
    if build:
        return f"{UKI_PREFIX}{short}-{build.group(1)}.efi"
    return f"{UKI_PREFIX}{short}.efi"


def tool(name):
    """The path of the command name, also when PATH does not have the sbin directories; None when it is missing."""
    return shutil.which(name) or shutil.which(name, path=SBIN)


def modinfo():
    """The path of modinfo."""
    found = tool("modinfo")
    if found is None:
        sys.exit("modinfo is missing; install kmod to check the keys of the ZFS modules")
    return found


def sig_key(module):
    """The identifier of the key that the module file is signed with, as modinfo shows it; "" when unsigned."""
    result = subprocess.run([modinfo(), "-F", "sig_key", module], capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"{module}: modinfo cannot read it: {result.stderr.strip()}")
    return result.stdout.strip()


def package_modules(dpkg_info, package):
    """The modules, *.ko and compressed ones, in the file list of the installed package; None when it has none."""
    listing = dpkg_info / f"{package}.list"
    if not listing.is_file():
        return None
    return [Path(line) for line in listing.read_text().splitlines() if re.search(r"\.ko(\.[a-z]+)?$", line)]


def key_mismatch(version, dpkg_info):
    """Why the UKI of the kernel version must not be written, or None when it may.

    Only a kernel of hd-kernel is checked, whose spl.ko and zfs.ko come from
    the package zfs-modules-<version>: they must be signed with the key of the
    modules of linux-image-<version>, or the kernel refuses them under Secure
    Boot. A ZFS module of DKMS is signed with the DKMS MOK on purpose.
    """
    zfs = package_modules(dpkg_info, f"zfs-modules-{version}")
    if zfs is None:
        return None
    zfs = [module for module in zfs if module.name.split(".")[0] in ("spl", "zfs")]
    own = None
    for module in package_modules(dpkg_info, f"linux-image-{version}") or []:
        if module.is_file():
            own = sig_key(module)
            if own:
                break
    if not own:
        return f"{version}: no module of linux-image-{version} is signed, to compare the ZFS module with"
    wrong = []
    for module in zfs:
        key = sig_key(module)
        if key != own:
            wrong.append(f"{module.name} with {key or 'no key'}")
    if not wrong:
        return None
    return (
        f"{version}: the ZFS module of zfs-modules-{version} is signed with another key than the "
        f"kernel: {', '.join(wrong)}, the modules of linux-image-{version} with {own}; under Secure "
        "Boot the kernel does not load it"
    )


def pool_key_files():
    """The key files of the pool keys: {path without its leading /: encryption root}.

    Every file:// keylocation of an encryption root of an imported pool, from
    one zfs list. Empty when zfs is missing or no pool is imported.
    """
    zfs = tool("zfs")
    if zfs is None:
        return {}
    result = subprocess.run(
        [zfs, "list", "-H", "-t", "filesystem,volume", "-o", "name,encryptionroot,keylocation"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        if not DEV_ZFS.exists():
            return {}
        sys.exit(f"zfs cannot list the datasets, to find the pool keys: {result.stderr.strip()}")
    files = {}
    for line in result.stdout.splitlines():
        fields = line.split("\t")
        if len(fields) != 3:
            continue
        name, root, location = fields
        if name != root or not location.startswith(KEY_FILE_PREFIX):
            continue
        files[os.path.normpath(location.removeprefix(KEY_FILE_PREFIX)).lstrip("/")] = name
    return files


@functools.cache
def file_sha256(path):
    """The sha256 of the file path, in hex; None when it is not there. Each file is hashed once in a run."""
    try:
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    except FileNotFoundError:
        return None


def listing_file(initrd):
    """The file in listing_cache that keeps the listing of initrd."""
    return listing_cache / f"{initrd.name}.json"


def kept_listing(initrd, digest):
    """The kept listing of initrd when it is that of the initrd with the sha256 digest; else None."""
    if listing_cache is None or digest is None:
        return None
    try:
        data = json.loads(listing_file(initrd).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("sha256") != digest or not isinstance(data.get("files"), list):
        return None
    return frozenset(data["files"])


def keep_listing(initrd, digest, files):
    """Keeps the listing files of initrd, whose sha256 is digest, in listing_cache. When it cannot be
    written, it is not kept."""
    if listing_cache is None or digest is None:
        return
    target = listing_file(initrd)
    temporary = target.with_name(f".{target.name}.tmp")
    try:
        listing_cache.mkdir(parents=True, exist_ok=True)
        # Paths that are not UTF-8 are kept as the surrogates that the listing has, which JSON
        # escapes.
        temporary.write_text(json.dumps({"sha256": digest, "files": sorted(files)}), encoding="utf-8")
        os.replace(temporary, target)
    except OSError as error:
        with contextlib.suppress(OSError):
            temporary.unlink(missing_ok=True)
        print(f"Not keeping the listing of {initrd}: {error}", flush=True)


def remove_listings(boot_dir):
    """Removes the kept listings of the initrds that are no longer in boot_dir."""
    if listing_cache is None:
        return
    try:
        for kept in listing_cache.glob("initrd.img-*.json"):
            if not (boot_dir / kept.name.removesuffix(".json")).is_file():
                kept.unlink()
    except OSError as error:
        print(f"Cannot remove the old listings in {listing_cache}: {error}", flush=True)


@functools.cache
def initrd_files(initrd):
    """The paths in the initrd, without a leading / or ./: those of the early microcode archive and those
    of the compressed main archive, as lsinitramfs lists them. The listing is kept in listing_cache by
    the sha256 of the initrd, so an initrd is listed only when it is new or changed, and at most once in a
    run."""
    digest = file_sha256(initrd)
    kept = kept_listing(initrd, digest)
    if kept is not None:
        return kept
    lsinitramfs = tool("lsinitramfs")
    if lsinitramfs is None:
        sys.exit("lsinitramfs is missing; install initramfs-tools-core to check the initrds")
    result = subprocess.run(
        [lsinitramfs, initrd], capture_output=True, text=True, encoding="utf-8", errors="surrogateescape"
    )
    if result.returncode != 0:
        sys.exit(f"{initrd}: lsinitramfs cannot list it: {result.stderr.strip()}")
    files = frozenset(os.path.normpath(line).lstrip("/") for line in result.stdout.splitlines() if line)
    keep_listing(initrd, digest, files)
    return files


def pool_keys_in(version, initrd, key_files):
    """Why the UKI of the kernel version must not be written, as its initrd holds a file of key_files
    (from pool_key_files), or None when it may. Without key files the initrd is not listed."""
    if not key_files:
        return None
    files = initrd_files(initrd)
    found = sorted(path for path in key_files if path in files)
    if not found:
        return None
    keys = ", ".join(f"/{path} of {key_files[path]}" for path in found)
    what = "the pool key" if len(found) == 1 else "the pool keys"
    return f"{version}: its initrd {initrd} holds {what} {keys}; its UKI would put {'it' if len(found) == 1 else 'them'} on the ESP"


def check_kernels(kernels, dpkg_info):
    """Returns {version: [why]} of the kernels whose UKI must not be written: those whose ZFS module
    is signed with another key than the kernel, and those whose initrd holds a pool key."""
    key_files = pool_key_files()
    refused = {}
    for version, _, initrd in kernels:
        problems = [key_mismatch(version, dpkg_info), pool_keys_in(version, initrd, key_files)]
        problems = [problem for problem in problems if problem is not None]
        if problems:
            refused[version] = problems
    return refused


def not_written(refused):
    """The message that ends a run with refused kernels (from check_kernels): every reason."""
    lines = [f"Not written: the UKI of {', '.join(refused)}:"]
    lines += [f"  {problem}" for problems in refused.values() for problem in problems]
    return "\n".join(lines)


def same_efi(a, b):
    """True if the PE files a and b are the same, apart from an Authenticode signature."""
    return without_signature(a.read_bytes()) == without_signature(b.read_bytes())


def secure_boot_signing(key, cert):
    """Returns (key, cert) of the db key to sign with, or None to write the files unsigned.

    Missing or unreadable keys are not an error: the files are written
    unsigned, with a message saying why. With the keys there, sbsign and
    sbverify of sbsigntool are needed.
    """
    for path in (key, cert):
        if not path.is_file():
            print(f"Not signing for Secure Boot: {path} is missing", flush=True)
            return None
        if not os.access(path, os.R_OK):
            print(f"Not signing for Secure Boot: {path} cannot be read", flush=True)
            return None
    for tool in ("sbsign", "sbverify"):
        if shutil.which(tool) is None:
            sys.exit(f"{tool} is missing; install sbsigntool to sign with {key}")
    print(f"Signing for Secure Boot with {key}", flush=True)
    return key, cert


def signed_with(path, signing):
    """True if the PE file path has a signature that verifies with the certificate of signing."""
    _, cert = signing
    result = subprocess.run(["sbverify", "--cert", cert, path], capture_output=True)
    return result.returncode == 0


def unchanged(target, temporary, signing):
    """True if target can stay: it holds what temporary does and, when signing, is signed with the db key."""
    if not target.is_file() or not same_efi(target, temporary):
        return False
    if signing is None:
        return True
    return signed_with(target, signing)


def sign(path, signing):
    """Signs the PE file path in place with the db key of signing, if any."""
    if signing is None:
        return
    key, cert = signing
    signed = path.with_name(f"{path.name}.signed")
    try:
        subprocess.run(
            ["sbsign", "--key", key, "--cert", cert, "--output", signed, path], check=True, capture_output=True
        )
        os.replace(signed, path)
    finally:
        signed.unlink(missing_ok=True)


def written(signing):
    """What a file written with signing is, for the messages: signed or unsigned."""
    return "unsigned" if signing is None else "signed"


def signing_id(signing):
    """How a file written with signing is signed, for the fingerprints and the manifest: the sha256 of
    the db certificate, or unsigned."""
    if signing is None:
        return "unsigned"
    return f"db {file_sha256(signing[1])}"


def first_text(paths):
    """The text of the first file of paths that is there; None when there is none."""
    for path in paths:
        if path.exists():
            return path.read_text(encoding="utf-8", errors="surrogateescape")
    return None


@functools.cache
def ukify():
    """The path of ukify."""
    found = tool("ukify")
    if found is None:
        sys.exit("ukify is missing; install systemd-ukify")
    return found


def ukify_inputs():
    """What goes into every file that ukify builds: the program and its config file."""
    return {"ukify": file_sha256(ukify()), "ukify.conf": first_text(UKIFY_CONFIGS)}


def fingerprint(inputs):
    """The fingerprint of a file: the sha256 of its inputs, a JSON value; paths count as their text."""
    return hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()


def uki_fingerprint(version, vmlinuz, initrd, cmdlines, signing):
    """The fingerprint of the UKI of a kernel, with the command lines of its profiles."""
    return fingerprint({
        "file": "uki",
        "vmlinuz": file_sha256(vmlinuz),
        "initrd": file_sha256(initrd),
        "uname": version,
        "cmdlines": cmdlines,
        "stub": file_sha256(UKI_STUB),
        "os-release": first_text(OS_RELEASE),
        **ukify_inputs(),
        "mkuki": file_sha256(Path(mkuki.__file__)),
        "signing": signing_id(signing),
    })


def assets_fingerprint(stub, config, rows, mok, frontend, signing):
    """The fingerprint of assets.efi with the menu rows (from menu_rows) and the sections mok."""
    modules = [frontend, *frontend.MODULES]
    return fingerprint({
        "file": "assets",
        "stub": file_sha256(stub),
        "sbat": ASSETS_SBAT,
        # The command lines are in the UKIs, not in assets.efi.
        "config": {key: value for key, value in config.items() if key != "cmdline"},
        "rows": rows,
        "mok": {name: hashlib.sha256(data).hexdigest() for name, data in mok.items()},
        "frontend": frontend.fingerprint(config),
        "scripts": {
            "update-bootloader.py": file_sha256(Path(__file__)),
            **{Path(module.__file__).name: file_sha256(Path(module.__file__)) for module in modules},
        },
        **ukify_inputs(),
        "signing": signing_id(signing),
    })


def bootloader_fingerprint(bootloader, signing):
    """The fingerprint of BOOTX64.EFI, built from the bootloader of the frontend."""
    return fingerprint({
        "file": "bootloader",
        "bootloader": file_sha256(bootloader),
        "sbat": SBAT,
        **ukify_inputs(),
        "signing": signing_id(signing),
    })


class Esp:
    """An ESP to write to, with its manifest, EFI/hyprdebian/manifest.json: {"files": {path: entry}},
    an entry for each file of this script on the ESP, by its path below the ESP, of the form
    {"fingerprint": ..., "size": ..., "signed": ...}: the fingerprint of what it was built from, the
    size of the file, and how it is signed (signing_id)."""

    def __init__(self, root):
        self.root = root
        self.manifest = root / MANIFEST
        self.files = self.load()

    def __str__(self):
        return str(self.root)

    def load(self):
        try:
            data = json.loads(self.manifest.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            print(f"Cannot read {self.manifest}: {error}; every file is built", flush=True)
            return {}
        files = data.get("files") if isinstance(data, dict) else None
        if not isinstance(files, dict):
            print(f"{self.manifest} is not a manifest; every file is built", flush=True)
            return {}
        return {name: entry for name, entry in files.items() if isinstance(entry, dict)}

    def size(self, name):
        """The size of the file name; None when it is not there."""
        try:
            return (self.root / name).stat().st_size
        except OSError:
            return None

    def current(self, name, fingerprint):
        """True when the entry of name holds fingerprint and the size of the file."""
        entry = self.files.get(name)
        if entry is None or entry.get("fingerprint") != fingerprint:
            return False
        size = self.size(name)
        return size is not None and entry.get("size") == size

    def signed_as(self, name, signing):
        """True when the entry of name says that the file is signed as signing, and has its size."""
        entry = self.files.get(name)
        if entry is None or entry.get("signed") != signing_id(signing):
            return False
        size = self.size(name)
        return size is not None and entry.get("size") == size

    def record(self, name, fingerprint, signing):
        """Writes the entry of name: the file holds what fingerprint says, signed as signing."""
        self.files[name] = {"fingerprint": fingerprint, "size": self.size(name), "signed": signing_id(signing)}
        self.save()

    def record_signed(self, name, signing):
        """Writes in the entry of name that the file is signed as signing, keeping its fingerprint."""
        entry = dict(self.files.get(name, {"fingerprint": None}))
        entry.update(size=self.size(name), signed=signing_id(signing))
        self.files[name] = entry
        self.save()

    def forget(self, name):
        """Removes the entry of name, of a file that was removed."""
        if self.files.pop(name, None) is not None:
            self.save()

    def save(self):
        self.manifest.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"files": self.files}, indent=2, sort_keys=True) + "\n"
        write_file(self.manifest, lambda temporary: temporary.write_text(text, encoding="utf-8"))


def write_file(target, write):
    """Writes target through a temporary file next to it, which write(path) writes, flushed to the
    disk before it replaces target."""
    temporary = target.with_name(f".{target.name}.tmp")
    try:
        write(temporary)
        fd = os.open(temporary, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def put(name, wanted, builders, signing, work):
    """Writes the file name, a path below the ESP, to each ESP of wanted, {esp: fingerprint}, whose
    manifest does not hold that fingerprint for it. builders holds for each fingerprint the function
    that builds the file, unsigned, to the path it is given. Each fingerprint that an ESP needs is
    built and signed once, in work."""
    for fingerprint_ in dict.fromkeys(wanted.values()):
        esps = []
        for esp, wanted_fingerprint in wanted.items():
            if wanted_fingerprint != fingerprint_:
                continue
            if esp.current(name, fingerprint_):
                print(f"Unchanged {esp.root / name}", flush=True)
            else:
                esps.append(esp)
        if not esps:
            continue
        built = work / Path(name).name
        try:
            builders[fingerprint_](built)
            signed = False
            for esp in esps:
                target = esp.root / name
                if unchanged(target, built, signing):
                    print(f"Unchanged {target}", flush=True)
                else:
                    if not signed:
                        sign(built, signing)
                        signed = True
                    target.parent.mkdir(parents=True, exist_ok=True)
                    write_file(target, lambda temporary: shutil.copyfile(built, temporary))
                    print(f"Wrote {written(signing)} {target}", flush=True)
                esp.record(name, fingerprint_, signing)
        finally:
            built.unlink(missing_ok=True)


def keep_signed(esp, name, signing):
    """Signs the file name on esp again when it does not verify with the db key, as after the keys were
    generated or replaced; checked only when its entry does not say it is signed as signing."""
    if signing is None or esp.signed_as(name, signing):
        return
    target = esp.root / name
    if not signed_with(target, signing):
        sign(target, signing)
        print(f"Signed {target}", flush=True)
    esp.record_signed(name, signing)


def command_lines(config, frontend):
    """The command line of each profile of the UKIs. The arguments that the frontend adds come before
    those of extra, so that extra can override them."""
    cmdline = config["cmdline"]
    return mkuki.command_lines(
        cmdline["root"], cmdline["quiet"], cmdline["splash"], frontend.cmdline(config) + cmdline["extra"]
    )


def build_ukis(config, frontend, esps, kernels, signing, refused, work):
    """Writes the UKIs of the kernels whose fingerprint differs to the ESPs, signed if signing. Returns
    {esp: their file names}, newest first.

    A kernel in refused gets no UKI: the one on an ESP, if any, stays as it is, signed again as in
    keep_ukis when it does not verify with the db key. The extra profiles are built once, in work.
    """
    cmdlines = command_lines(config, frontend)
    profiles = work / "profiles"
    names = {esp: [] for esp in esps}
    for version, vmlinuz, initrd in kernels:
        name = uki_name(version)
        path = f"{LINUX_DIR}/{name}"
        if version in refused:
            for esp in esps:
                target = esp.root / path
                if target.is_file():
                    keep_signed(esp, path, signing)
                    print(f"Keeping {target} as it is: the UKI of {version} is not written", flush=True)
                    names[esp].append(name)
                else:
                    print(f"No UKI of {version} in {esp}", flush=True)
            continue

        def build(output, vmlinuz=vmlinuz, initrd=initrd, version=version):
            profiles.mkdir(exist_ok=True)
            mkuki.build(vmlinuz, initrd, output, version, cmdlines, profiles, ukify())

        fingerprint_ = uki_fingerprint(version, vmlinuz, initrd, cmdlines, signing)
        put(path, {esp: fingerprint_ for esp in esps}, {fingerprint_: build}, signing, work)
        for esp in esps:
            names[esp].append(name)
    return names


def keep_ukis(esp, boot_dir, modules_dir, names, signing):
    """Returns the names of the UKIs on the ESP to keep, newest first, of the kernels in boot_dir
    without a ZFS module in their initrd, in the slots that the UKIs in names leave.

    Only the initrds of the kernels with such a UKI on the ESP are listed. A UKI
    that does not verify with the db key is signed again, as in build_ukis.
    """
    kernels = sorted(((vmlinuz.stat().st_ctime, vmlinuz) for vmlinuz in boot_dir.glob("vmlinuz-*")), reverse=True)

    kept = []
    for _, vmlinuz in kernels:
        if len(names) + len(kept) == KERNEL_COUNT:
            break
        version = vmlinuz.name.removeprefix("vmlinuz-")
        name = uki_name(version)
        path = f"{LINUX_DIR}/{name}"
        uki = esp.root / path
        if name in names or name in kept or not uki.is_file():
            continue
        if has_zfs(modules_dir, version, boot_dir / f"initrd.img-{version}"):
            continue
        keep_signed(esp, path, signing)
        print(f"Keeping {uki}: the ZFS module of its kernel is only in this UKI", flush=True)
        kept.append(name)
    return kept


def mok_signature_list(path):
    """Returns the certificate in path, DER or PEM, as an EFI_SIGNATURE_LIST with that one certificate.

    The list is the header (type, list size, signature header size 0,
    signature size) and one signature: the owner GUID and the DER certificate.
    """
    data = path.read_bytes()
    if data.startswith(b"-----BEGIN"):
        result = subprocess.run(
            ["openssl", "x509", "-in", path, "-outform", "DER"], check=True, capture_output=True
        )
        data = result.stdout
    if not data.startswith(b"\x30"):
        sys.exit(f"{path}: not an X.509 certificate in DER or PEM")
    signature = MOK_OWNER_GUID.bytes_le + data
    header = CERT_X509_GUID.bytes_le + struct.pack("<III", 28 + len(signature), 0, len(signature))
    return header + signature


def remove_old_ukis(esp, keep):
    """Removes the HyprDebian-Kernel-*.efi files in EFI/Linux of esp whose names are not in keep, with
    their entries."""
    for old in (esp.root / LINUX_DIR).glob(f"{UKI_PREFIX}*.efi"):
        if old.name not in keep:
            old.unlink()
            esp.forget(f"{LINUX_DIR}/{old.name}")
            print(f"Removed {old}", flush=True)


def menu_rows(uki_names):
    """Returns (UKI file name, profile, label) of the menu rows, at most SLOT_COUNT.

    A row per profile of each UKI, newest UKI first. The label is the UKI
    file name without .efi, followed by the suffix of the profile.
    """
    rows = []
    for name in uki_names:
        for profile, suffix in enumerate(mkuki.PROFILE_SUFFIXES):
            rows.append((name, profile, name.removesuffix(".efi") + suffix))
    return rows[:SLOT_COUNT]


def without_signature(data):
    """Returns PE file data without its Authenticode signature, as it was before signing.

    sbsign appends the signature (the certificate table) to the end of the
    file, points the security entry of the data directories at it, pads the
    file to 8 bytes before it and sets the checksum. This drops the table,
    clears the entry and the checksum, and strips the trailing padding.
    Returns data unchanged if it is not a PE32+ file.
    """
    if len(data) < 64 or data[:2] != b"MZ":
        return data
    (pe_offset,) = struct.unpack_from("<I", data, 0x3C)
    optional_header = pe_offset + 24
    if data[pe_offset : pe_offset + 4] != b"PE\0\0" or len(data) < optional_header + 152:
        return data
    (magic,) = struct.unpack_from("<H", data, optional_header)
    if magic != 0x20B:
        return data

    checksum = optional_header + 64
    # The security entry is the fifth of the data directories, which start at
    # offset 112 of a PE32+ optional header.
    security = optional_header + 112 + 4 * 8
    table_offset, _ = struct.unpack_from("<II", data, security)
    result = bytearray(data[:table_offset] if table_offset else data)
    result[checksum : checksum + 4] = bytes(4)
    result[security : security + 8] = bytes(8)
    return bytes(result).rstrip(b"\0")


def build_efi(stub, output, sbat, sections):
    """Builds output: the PE file stub with an SBAT section and the given {name: data} sections added."""
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        options = []
        for name, data in sections.items():
            path = Path(tmp) / name.lstrip(".")
            path.write_bytes(data)
            options.append(f"--section={name}:@{path}")
        subprocess.run([ukify(), "build", f"--stub={stub}", *options, f"--sbat={sbat}", f"--output={output}"],
                       check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--esp",
        type=Path,
        action="append",
        help="root of an EFI system partition to write to; can be given more than once, and each file is "
        "built once for all of them (default: /boot/efi)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        help=f"JSON file with the settings (default: the key {CONFIG_KEY} in {CONFIG_FILE})",
    )
    parser.add_argument(
        "--bootloader-dir",
        type=Path,
        default=SCRIPTS,
        help="where the compiled bootloaders, bootx64-<frontend>.efi, are (default: next to this script)",
    )
    parser.add_argument(
        "--assets-stub",
        type=Path,
        default=SCRIPTS / "assets.efi",
        help="the compiled assets stub (default: assets.efi next to this script)",
    )
    parser.add_argument("--boot-dir", type=Path, default=Path("/boot"), help="where the kernels are (default: /boot)")
    parser.add_argument(
        "--modules-dir",
        type=Path,
        default=Path("/lib/modules"),
        help="where the modules of the kernels are, to find a ZFS module built in (default: /lib/modules)",
    )
    parser.add_argument(
        "--mok",
        type=Path,
        default=Path("/var/lib/dkms/mok.pub"),
        help="certificate of the DKMS MOK, DER or PEM, when there is one (default: /var/lib/dkms/mok.pub)",
    )
    parser.add_argument(
        "--db-key",
        type=Path,
        default=Path("/etc/hyprdebian/secboot/db.key"),
        help="Secure Boot db key to sign the files with (default: /etc/hyprdebian/secboot/db.key)",
    )
    parser.add_argument(
        "--db-cert",
        type=Path,
        default=Path("/etc/hyprdebian/secboot/db.crt"),
        help="PEM certificate of the db key (default: /etc/hyprdebian/secboot/db.crt)",
    )
    parser.add_argument(
        "--dpkg-info",
        type=Path,
        default=Path("/var/lib/dpkg/info"),
        help="where the file lists of the installed packages are, to compare the keys of the modules "
        "(default: /var/lib/dpkg/info)",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("/var/cache/hd-bootloader"),
        help="where the listings of the initrds are kept (default: /var/cache/hd-bootloader)",
    )
    args = parser.parse_args()
    global listing_cache
    listing_cache = args.cache_dir
    esps = [Esp(root) for root in dict.fromkeys(args.esp or [Path("/boot/efi")])]

    config, frontend = load_config(args.config)
    bootloader = args.bootloader_dir / f"bootx64-{config['frontend']}.efi"

    for path in (bootloader, args.assets_stub):
        if not path.is_file():
            sys.exit(f"{path}: not a file; build the bootloader first")
    # Without DKMS there is no MOK, and assets.efi gets no .mok.
    mok = {}
    if args.mok.is_file():
        mok = {".mok": mok_signature_list(args.mok)}
    else:
        print(f"No DKMS MOK: {args.mok} is missing", flush=True)
    signing = secure_boot_signing(args.db_key, args.db_cert)

    WORK_PARENT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK_PARENT, prefix="hd-bootloader-") as tmp:
        refused = update(args, esps, config, frontend, bootloader, mok, signing, Path(tmp))
    remove_listings(args.boot_dir)
    if refused:
        sys.exit(not_written(refused))


def update(args, esps, config, frontend, bootloader, mok, signing, work):
    """Writes the files to the ESPs, building them in work. Returns the refused kernels (check_kernels)."""
    # 1. The UKIs.
    kernels = find_kernels(args.boot_dir, args.modules_dir)
    if not kernels:
        sys.exit(f"no kernels with an initrd that holds a ZFS module found in {args.boot_dir}")
    # Why each refused kernel gets no UKI is in the message at the end of the run.
    refused = check_kernels(kernels, args.dpkg_info)
    uki_names = build_ukis(config, frontend, esps, kernels, signing, refused, work)
    for esp in esps:
        # The module in a kept UKI is signed with the DKMS MOK.
        if mok:
            uki_names[esp] += keep_ukis(esp, args.boot_dir, args.modules_dir, uki_names[esp], signing)
        if not uki_names[esp]:
            sys.exit(f"no UKI to put in the menu of {esp}; it is left as it is")

    # 2. The assets: the config, the menu rows, the DKMS MOK when there is
    # one and the sections of the frontend. The rows can differ per ESP, by
    # the UKIs that it keeps; the frontend draws them only for an ESP that
    # needs them.
    config_text = f"timeout {config['timeout']}\n".encode()
    wanted = {}
    builders = {}
    for esp in esps:
        rows = menu_rows(uki_names[esp])
        fingerprint_ = assets_fingerprint(args.assets_stub, config, rows, mok, frontend, signing)
        wanted[esp] = fingerprint_

        def build(output, rows=rows):
            sections = {
                ".config": config_text,
                ".slots": table.pack([f"{name} {profile}".encode() for name, profile, _ in rows]),
                **mok,
                **frontend.sections(config, [label for _, _, label in rows]),
            }
            build_efi(args.assets_stub, output, ASSETS_SBAT, sections)

        builders[fingerprint_] = build
    put(ASSETS, wanted, builders, signing, work)

    # 3. The bootloader.
    fingerprint_ = bootloader_fingerprint(bootloader, signing)
    put(BOOTLOADER, {esp: fingerprint_ for esp in esps},
        {fingerprint_: lambda output: build_efi(bootloader, output, SBAT, {})}, signing, work)

    # 4. Only now that assets.efi no longer names them, the UKIs of older kernels.
    for esp in esps:
        remove_old_ukis(esp, set(uki_names[esp]))
        for old in OLD_ASSETS:
            path = esp.root / old
            if path.exists():
                path.unlink()
                print(f"Removed {path}", flush=True)
    return refused


if __name__ == "__main__":
    main()
