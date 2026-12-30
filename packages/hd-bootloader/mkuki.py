#!/usr/bin/env python3
"""Builds a multi-profile unified kernel image (UKI) for hyprdebian with ukify.

The UKI holds the kernel, the initrd and two profiles:

    profile 0  the default boot:
               root=ZFS=rpool/hyprdebian ro panic=0 quiet splash
               vt.global_cursor_default=0
    profile 1  the ZFS recovery entry, which opens the BusyBox shell of the
               initramfs before the root file system is mounted, after the
               recovery password when one is set:
               root=ZFS=rpool/hyprdebian ro panic=0 quiet splash
               vt.global_cursor_default=0 hd.recovery
               vt.global_cursor_default=1

panic=0 keeps initramfs-tools from opening its shell when the boot fails, as
after wrong passphrases of an encrypted pool: it shows why and halts. Only
hd.recovery opens the shell: the script hd-recovery that hd-base puts in the
initrd asks for the recovery password first, when the initrd has one. The
command line cannot be changed at the menu, as the bootloader only passes the
profile.

With splash, vt.global_cursor_default=0 hides the cursor of the text console,
which would otherwise blink on the screen before the splash shows; an
argument vt.global_cursor_default= in the extra arguments comes after it and
wins. The recovery entry shows it again for its shell.

The systemd stub boots profile 0 unless the bootloader passes "@1" as the
first word of the command line.

The menu labels of the profiles are not in the UKI: update-bootloader.py puts
them in assets.efi, with a label suffix per profile from PROFILE_SUFFIXES.

The version of the kernel goes into the .uname section: --uname, by default
what follows vmlinuz- in the name of the kernel image. ukify then does not
look for it in the kernel image, which it says it does with "Kernel version
not specified, starting autodetection".

The extra profiles are UKIs of their own, which ukify joins to the UKI. They
hold no kernel, so they are the same for every kernel with the same command
line. With --profile-dir they are kept in that folder: built when they are not
there, and taken from it when they are, so update-bootloader.py, which builds
the UKIs of several kernels in one run with the same command line, builds them
once in the run. The folder is for one command line only.

update-bootloader.py imports this module and calls build(); it computes the
fingerprint of a UKI with command_lines() and the sha256 of this file.

Needs the packages systemd-ukify and systemd-boot-efi.

Example:
    mkuki.py /boot/vmlinuz-$(uname -r) /boot/initrd.img-$(uname -r) \\
        --output HyprDebian-Kernel-7.2.10.efi --no-splash --extra video=1920x1080
"""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_ROOT = "ZFS=rpool/hyprdebian"

# Profile 0. ukify puts the profile of the base UKI first, and the base holds
# the command line that the extra profiles replace.
DEFAULT_PROFILE = "ID=default\nTITLE=hyprdebian"

# Profiles 1 and up: (profile section text, extra command line arguments,
# suffix of the menu label).
EXTRA_PROFILES = [
    ("ID=recovery\nTITLE=ZFS recovery (BusyBox shell)", ["hd.recovery", "vt.global_cursor_default=1"],
     " (recovery)"),
]

# The suffix of the menu label of each profile, by profile number.
PROFILE_SUFFIXES = [""] + [suffix for _, _, suffix in EXTRA_PROFILES]


def command_lines(root=DEFAULT_ROOT, quiet=True, splash=True, extra=()):
    """The command line of each profile, by profile number: the base, then that of each extra profile."""
    base = [f"root={root}", "ro", "panic=0"]
    if quiet:
        base.append("quiet")
    if splash:
        base += ["splash", "vt.global_cursor_default=0"]
    base.extend(extra)
    return [" ".join(base)] + [" ".join(base + words) for _, words, _ in EXTRA_PROFILES]


def ukify(command, *options):
    command = [command, "build", *options]
    print(" ".join(command), flush=True)
    subprocess.run(command, check=True)


def build_profiles(cmdlines, directory, ukify_command="ukify"):
    """The extra profiles in directory, profile<N>.efi, built with the command lines of cmdlines
    (from command_lines) when they are not there yet. Returns their paths."""
    files = []
    for number, (profile, _, _) in enumerate(EXTRA_PROFILES, start=1):
        path = Path(directory) / f"profile{number}.efi"
        if not path.is_file():
            temporary = path.with_name(f".{path.name}.tmp")
            ukify(ukify_command, f"--profile={profile}", f"--cmdline={cmdlines[number]}", f"--output={temporary}")
            os.replace(temporary, path)
        files.append(path)
    return files


def build(kernel, initrd, output, uname, cmdlines, profile_dir, ukify_command="ukify"):
    """Builds the UKI output of kernel and initrd, with the version uname in .uname, the command lines
    of cmdlines (from command_lines) and the extra profiles kept in profile_dir."""
    profile_files = build_profiles(cmdlines, profile_dir, ukify_command)
    ukify(
        ukify_command,
        f"--linux={kernel}",
        f"--initrd={initrd}",
        f"--uname={uname}",
        f"--profile={DEFAULT_PROFILE}",
        f"--cmdline={cmdlines[0]}",
        *(f"--join-profile={path}" for path in profile_files),
        f"--output={output}",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kernel", type=Path, help="kernel image, e.g. /boot/vmlinuz-VERSION")
    parser.add_argument("initrd", type=Path, help="initrd, e.g. /boot/initrd.img-VERSION")
    parser.add_argument("-o", "--output", type=Path, required=True, help="UKI to write")
    parser.add_argument("--uname", help="version of the kernel (default: what follows vmlinuz- in the name of the kernel)")
    parser.add_argument("--root", default=DEFAULT_ROOT, help=f"value of root= (default: {DEFAULT_ROOT})")
    parser.add_argument("--no-quiet", dest="quiet", action="store_false", help="leave quiet off the command lines")
    parser.add_argument("--no-splash", dest="splash", action="store_false", help="leave splash and vt.global_cursor_default=0 off the command lines")
    parser.add_argument(
        "--extra",
        action="append",
        default=[],
        metavar="ARG",
        help="extra kernel argument for all profiles; can be given more than once",
    )
    parser.add_argument(
        "--profile-dir",
        type=Path,
        help="folder that keeps the extra profiles between runs with the same command line "
        "(default: a temporary folder)",
    )
    parser.add_argument("--ukify", default="ukify", help="ukify command (default: ukify)")
    args = parser.parse_args()

    for path in (args.kernel, args.initrd):
        if not path.is_file():
            sys.exit(f"{path}: not a file")
    uname = args.uname
    if uname is None:
        if not args.kernel.name.startswith("vmlinuz-"):
            sys.exit(f"{args.kernel}: the name does not start with vmlinuz-; give the version with --uname")
        uname = args.kernel.name.removeprefix("vmlinuz-")

    cmdlines = command_lines(args.root, args.quiet, args.splash, args.extra)
    if args.profile_dir is not None:
        args.profile_dir.mkdir(parents=True, exist_ok=True)
        build(args.kernel, args.initrd, args.output, uname, cmdlines, args.profile_dir, args.ukify)
        return
    with tempfile.TemporaryDirectory() as tmp:
        build(args.kernel, args.initrd, args.output, uname, cmdlines, tmp, args.ukify)


if __name__ == "__main__":
    main()
