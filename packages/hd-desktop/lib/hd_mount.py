"""The checks of the mount menus, shared by hd-mount, hd-unmount and hd-mount-helper.

The package hd-desktop installs this as /usr/lib/hd-desktop/hd_mount.py.

hd-mount-helper, run as root with sudo, mounts a drive that is plugged in on a mount point it picks
itself, /run/media/<user>/<UUID>, with nosuid,nodev, and unmounts what it mounted; the user is
always SUDO_USER. It keeps no state: what it mounted is what findmnt shows under /run/media/<user>/.
hd-mount offers only the drives that the helper accepts, with the same checks.

The checks are functions of the output of lsblk and findmnt, so the tests can give them made-up
output. Each one raises Refused with the reason when it refuses.
"""

import json
import os
import re
import subprocess

# The drives that are offered: a partition or a whole disk that the kernel marks as hotplug, or on
# a disk that is attached by USB, with one of these filesystems on it. Internal disks, zvols, card
# readers that are not on USB and every other filesystem belong in /etc/fstab.
TYPES = ("part", "disk")
FILESYSTEMS = ("vfat", "exfat", "ext4")
# The filesystems without Unix owners, which are given to the user who mounts them.
OWNERLESS = ("vfat", "exfat")
MEDIA = "/run/media"
# The UUID of a filesystem names its mount point, so it must be a safe file name. blkid prints
# those of vfat and exfat as XXXX-XXXX and those of ext4 as a standard UUID.
UUID_PATTERN = re.compile(r"^[0-9A-Fa-f][0-9A-Fa-f-]{0,63}$")
# The options of an /etc/fstab entry that a user may mount and unmount with mount(8) itself.
USER_OPTIONS = ("user", "users")

LSBLK = ["lsblk", "--json", "--bytes", "--output",
         "NAME,PATH,TYPE,SIZE,FSTYPE,LABEL,UUID,PARTUUID,PARTLABEL,HOTPLUG,TRAN,MOUNTPOINTS"]
FINDMNT_FSTAB = ["findmnt", "--fstab", "--json", "--output", "SOURCE,TARGET,FSTYPE,OPTIONS"]
FINDMNT = ["findmnt", "--json", "--list", "--output", "TARGET,SOURCE,FSTYPE"]


class Refused(Exception):
    """A device or a mount point that the helper does not accept, with the reason."""


def run(args):
    """Runs a command without a shell, and returns its CompletedProcess, with the output as
    text."""
    return subprocess.run(args, capture_output=True, text=True)


def parse_json(text, key):
    """The list under key of the JSON output of lsblk or findmnt; empty for no output, as findmnt
    prints nothing when it finds nothing."""
    if not text.strip():
        return []
    return json.loads(text).get(key) or []


def devices(lsblk_json):
    """The block devices of the output of lsblk, children and all, as one flat list. lsblk shows
    the transport only for a whole disk; each device gets that of its disk as disk_tran."""
    flat = []

    def walk(items, tran):
        for item in items:
            item["disk_tran"] = item.get("tran") or tran
            flat.append(item)
            walk(item.get("children") or [], item["disk_tran"])

    walk(parse_json(lsblk_json, "blockdevices"), None)
    return flat


def fstab(findmnt_json):
    """The entries of /etc/fstab, from the output of findmnt --fstab."""
    return parse_json(findmnt_json, "filesystems")


def mounts(findmnt_json):
    """The mounts of the system, from the output of findmnt --list."""
    return parse_json(findmnt_json, "filesystems")


def is_hotplug(device):
    """Whether lsblk shows HOTPLUG=1, or the disk of the device is attached by USB. lsblk prints
    HOTPLUG as true or false, older versions as "1" or "0". It is 1 only when the firmware says that
    the USB port is removable, which QEMU and some boards never do; TRAN=usb covers those."""
    return device.get("hotplug") in (True, "1", 1) or device.get("disk_tran") == "usb"


def is_mounted(device):
    return any(mountpoint for mountpoint in device.get("mountpoints") or [])


def in_fstab(device, entries, realpath=os.path.realpath):
    """Whether an /etc/fstab entry names the device: by its path, a link to it, or a tag."""
    tags = {"UUID": device.get("uuid"), "LABEL": device.get("label"),
            "PARTUUID": device.get("partuuid"), "PARTLABEL": device.get("partlabel")}
    for entry in entries:
        source = entry.get("source") or ""
        tag, _, value = source.partition("=")
        if tag in tags:
            if tags[tag] and value.strip('"') == tags[tag]:
                return True
        elif source.startswith("/dev/") and realpath(source) == device.get("path"):
            return True
    return False


def check_device(device, all_devices, entries, realpath=os.path.realpath):
    """Raises Refused when the helper does not mount the device, one of all_devices, the flat list
    of lsblk; entries is /etc/fstab."""
    path = device.get("path") or ""
    name = device.get("name") or path
    if device.get("type") not in TYPES:
        raise Refused(f"{name} is a {device.get('type')}, not a partition or a disk")
    if name.startswith("zd"):
        raise Refused(f"{name} is a zvol")
    if not is_hotplug(device):
        raise Refused(f"{name} is not a drive that is plugged in")
    fstype = device.get("fstype")
    if fstype not in FILESYSTEMS:
        raise Refused(f"{name} has {fstype or 'no filesystem'}, not one of "
                      f"{', '.join(FILESYSTEMS)}")
    uuid = device.get("uuid")
    if not uuid:
        raise Refused(f"{name} has no UUID")
    if not UUID_PATTERN.match(uuid):
        raise Refused(f"{name} has the UUID {uuid!r}, which is not a safe name")
    if sum(1 for other in all_devices if other.get("uuid") == uuid) != 1:
        raise Refused(f"another block device has the UUID {uuid} of {name}")
    if is_mounted(device):
        raise Refused(f"{name} is mounted already")
    if in_fstab(device, entries, realpath):
        raise Refused(f"{name} is in /etc/fstab")


def find_device(argument, all_devices, entries, realpath=os.path.realpath):
    """The device of lsblk that the argument of mount names, or raises Refused. The argument is a
    path under /dev, or a link to one, such as /dev/disk/by-uuid/..., and never an option."""
    if argument.startswith("-"):
        raise Refused(f"{argument} is an option, not a device")
    if not argument.startswith("/"):
        raise Refused(f"{argument} is not an absolute path")
    path = realpath(argument)
    if not path.startswith("/dev/"):
        raise Refused(f"{argument} is not a device under /dev")
    for device in all_devices:
        if device.get("path") == path:
            check_device(device, all_devices, entries, realpath)
            return device
    raise Refused(f"{argument} is not a block device")


def accepted(all_devices, entries, realpath=os.path.realpath):
    """The devices that the helper mounts, for the menu of hd-mount."""
    result = []
    for device in all_devices:
        try:
            check_device(device, all_devices, entries, realpath)
        except Refused:
            continue
        result.append(device)
    return result


def user_dir(user):
    return os.path.join(MEDIA, user)


def mount_point(user, device):
    """Where the helper mounts the device: /run/media/<user>/<UUID>."""
    return os.path.join(user_dir(user), device["uuid"])


def mount_command(device, user, uid, gid):
    """The mount command for an accepted device. Every mount has nosuid,nodev; a filesystem
    without Unix owners belongs to the user, with nobody else let in; ext4 keeps its own
    owners."""
    options = ["nosuid", "nodev"]
    if device["fstype"] in OWNERLESS:
        options += [f"uid={uid}", f"gid={gid}", "umask=077"]
    return ["mount", "-t", device["fstype"], "-o", ",".join(options), "--", device["path"],
            mount_point(user, device)]


def check_unmount(argument, user, all_mounts):
    """The mount point that unmount unmounts, or raises Refused: a directory directly under
    /run/media/<user>/ that findmnt shows with a block device as its source."""
    directory = user_dir(user)
    if argument.startswith("-"):
        raise Refused(f"{argument} is an option, not a mount point")
    if argument != os.path.normpath(argument) or os.path.dirname(argument) != directory:
        raise Refused(f"{argument} is not directly under {directory}/")
    if os.path.basename(argument) in ("", ".", ".."):
        raise Refused(f"{argument} is not directly under {directory}/")
    for mount in all_mounts:
        if mount.get("target") == argument:
            source = mount.get("source") or ""
            if not source.startswith("/dev/"):
                raise Refused(f"{argument} is not mounted from a block device but {source}")
            return argument
    raise Refused(f"nothing is mounted on {argument}")


def user_mounts(user, all_mounts, exists=os.path.exists):
    """The mounts that the helper made for the user, for the menu of hd-unmount: directly under
    /run/media/<user>/ with a block device as their source, which is still there."""
    return [mount for mount in helper_mounts(user, all_mounts) if exists(mount["source"])]


def pulled(user, all_mounts, exists=os.path.exists):
    """The mount points of the drives that the helper mounted for the user and that were pulled
    without an unmount: the kernel keeps the mount, and systemd does not unmount it, but its device
    is gone. The helper unmounts them on its next run."""
    return [mount["target"] for mount in helper_mounts(user, all_mounts)
            if not exists(mount["source"])]


def helper_mounts(user, all_mounts):
    """The mounts directly under /run/media/<user>/ with a block device as their source."""
    result = []
    for mount in all_mounts:
        try:
            check_unmount(mount.get("target") or "", user, all_mounts)
        except Refused:
            continue
        result.append(mount)
    return result


def is_user_entry(entry):
    """Whether an /etc/fstab entry has user or users, so that a user mounts and unmounts it with
    mount(8) and umount(8) themselves, without sudo."""
    options = (entry.get("options") or "").split(",")
    return any(option in USER_OPTIONS for option in options)


def mounted_targets(all_mounts):
    return {mount.get("target") for mount in all_mounts}


def user_entries(entries, all_mounts, mounted):
    """The /etc/fstab entries with user or users that are mounted, when mounted is true, or not
    mounted."""
    targets = mounted_targets(all_mounts)
    return [entry for entry in entries
            if is_user_entry(entry) and (entry.get("target") in targets) == mounted]
