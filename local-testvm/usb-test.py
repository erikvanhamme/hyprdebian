#!/usr/bin/python3
"""Attaches a small disk image to the running test vm as a USB stick, and detaches it again.

A tool of the test vm, see .claude/skills/hyprdebian-test-vm. The image has an MBR with one
partition from 1 MiB, with a filesystem labelled HDTEST, and goes on the USB bus of the vm as a
usb-storage device, which the test system sees as /dev/sdX with TRAN=usb and RM=1. lsblk shows
HOTPLUG=0 for it: that is 1 only when the firmware says that the USB port is removable, which QEMU
never does, also not for the ports of a USB hub. It is made as the user, without root: the filesystem in a file of its own, copied into the partition. ext4 also gets a copy
of /usr/bin/id as /suid-id, owned by root with the setuid bit, made with debugfs, so a test can show
that the mount ignores setuid: /run/media/<user>/<UUID>/suid-id -u prints the uid of the user, not
0. vfat gets a file hello.txt; exfat stays empty, as nothing writes into it without a mount.

    usb-test.py attach vfat|exfat|ext4   make the image in local-testvm/usb/ and attach it; a stick
                                         that is attached already is detached first
    usb-test.py detach                   pull the stick, as without an unmount
    usb-test.py status                   whether a stick is attached, and its image

The images are in local-testvm/usb/, which is in .gitignore; libvirt gives each to libvirt-qemu
while it is attached. The vm must run.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

import testvm

USB_DIR = os.path.join(testvm.HERE, "usb")
FILESYSTEMS = ("vfat", "exfat", "ext4")
LABEL = "HDTEST"
FS_MIB = 64
OFFSET_MIB = 1
# The target of the stick in the domain; a usb disk is named sdX by libvirt.
TARGET = "sdz"
SBIN = "/usr/sbin"


def run(*args, cwd=None):
    """Runs a command and exits with its error when it fails."""
    result = subprocess.run(args, capture_output=True, text=True, cwd=cwd)
    if result.returncode != 0:
        sys.exit(f"Error: {' '.join(args)} failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def make_filesystem(fstype, path):
    """Makes the filesystem in the file path, and puts the test files on it."""
    with open(path, "wb") as f:
        f.truncate(FS_MIB * 1024 * 1024)
    if fstype == "vfat":
        run(f"{SBIN}/mkfs.vfat", "-n", LABEL, path)
        with tempfile.TemporaryDirectory() as tmp:
            hello = os.path.join(tmp, "hello.txt")
            with open(hello, "w") as f:
                f.write("hello from usb-test.py\n")
            run("mcopy", "-i", path, hello, "::hello.txt")
    elif fstype == "exfat":
        run(f"{SBIN}/mkfs.exfat", "-L", LABEL, path)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy("/usr/bin/id", os.path.join(tmp, "suid-id"))
            run(f"{SBIN}/mkfs.ext4", "-q", "-L", LABEL, "-d", tmp, path)
        for request in ("sif /suid-id uid 0", "sif /suid-id gid 0", "sif /suid-id mode 0104755",
                        "sif / uid 0", "sif / gid 0"):
            run(f"{SBIN}/debugfs", "-w", "-R", request, path)


def make_image(fstype):
    """Makes the image of the stick with the filesystem, and returns its path."""
    os.makedirs(USB_DIR, exist_ok=True)
    image = os.path.join(USB_DIR, f"stick-{fstype}.img")
    filesystem = image + ".fs"
    make_filesystem(fstype, filesystem)
    with open(image, "wb") as f:
        f.truncate((OFFSET_MIB + FS_MIB + 1) * 1024 * 1024)
    partition_type = {"vfat": "c", "exfat": "7", "ext4": "83"}[fstype]
    subprocess.run([f"{SBIN}/sfdisk", "--quiet", image], check=True, capture_output=True,
                   text=True, input=f"label: dos\nstart={OFFSET_MIB}MiB, size={FS_MIB}MiB, "
                                    f"type={partition_type}\n")
    run("dd", f"if={filesystem}", f"of={image}", "bs=1M", f"seek={OFFSET_MIB}", "conv=notrunc",
        "status=none")
    os.remove(filesystem)
    os.chmod(image, 0o644)
    return image


def disk_xml(image):
    return (f"<disk type='file' device='disk'><driver name='qemu' type='raw'/>"
            f"<source file='{image}'/><target dev='{TARGET}' bus='usb' removable='on'/></disk>")


def attached():
    """The image of the stick that is attached, or None."""
    for line in testvm.virsh("domblklist", testvm.DOMAIN).splitlines():
        fields = line.split(None, 1)
        if len(fields) == 2 and fields[0] == TARGET:
            return fields[1].strip()
    return None


def detach():
    image = attached()
    if image is None:
        print("No stick is attached.")
        return
    testvm.virsh("detach-device", testvm.DOMAIN, "/dev/stdin", "--live", stdin=disk_xml(image))
    print(f"Detached {os.path.basename(image)}.")


def attach(fstype):
    if attached() is not None:
        detach()
    image = make_image(fstype)
    testvm.virsh("attach-device", testvm.DOMAIN, "/dev/stdin", "--live", stdin=disk_xml(image))
    print(f"Attached {os.path.basename(image)}: {fstype} labelled {LABEL} as a USB stick.")


def main():
    parser = argparse.ArgumentParser(
        description="Attaches a disk image to the test vm as a USB stick, and detaches it.")
    actions = parser.add_subparsers(dest="action", required=True)
    attach_parser = actions.add_parser("attach", help="make an image and attach it")
    attach_parser.add_argument("fstype", choices=FILESYSTEMS, help="the filesystem of the stick")
    actions.add_parser("detach", help="pull the stick")
    actions.add_parser("status", help="whether a stick is attached")
    args = parser.parse_args()

    if not testvm.running():
        sys.exit(f"Error: {testvm.DOMAIN} does not run.")
    if args.action == "attach":
        attach(args.fstype)
    elif args.action == "detach":
        detach()
    else:
        image = attached()
        print(f"Attached: {image}." if image else "No stick is attached.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
