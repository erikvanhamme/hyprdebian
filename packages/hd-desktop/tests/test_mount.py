# Tests for the checks of the mount menus in lib/hd_mount.py, which hd-mount-helper runs as root,
# with made-up output of lsblk and findmnt.

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
import hd_mount  # noqa: E402

UID = 1000
GID = 1000
USER = "rsq"


def part(name, fstype="vfat", uuid="1A2B-3C4D", hotplug=True, mountpoints=None, label="STICK",
         type="part", partuuid=None, partlabel=None, tran=None):
    return {"name": name, "path": f"/dev/{name}", "type": type, "size": 16000000000,
            "fstype": fstype, "label": label, "uuid": uuid, "partuuid": partuuid,
            "partlabel": partlabel, "hotplug": hotplug, "tran": tran,
            "mountpoints": mountpoints or [None]}


def disk(name, children, hotplug=True, tran=None):
    device = part(name, fstype=None, uuid=None, hotplug=hotplug, type="disk", label=None,
                  tran=tran)
    device["children"] = children
    return device


def lsblk(*items):
    return json.dumps({"blockdevices": list(items)})


def fstab_json(*sources_targets):
    return json.dumps({"filesystems": [
        {"source": source, "target": target, "fstype": "auto", "options": options}
        for source, target, options in sources_targets]})


def mounts_json(*targets_sources):
    return json.dumps({"filesystems": [{"target": target, "source": source, "fstype": "auto"}
                                       for target, source in targets_sources]})


# The host as it is: an NVMe disk with ZFS, a zvol of a vm with an ext4 root and swap, a SATA disk
# that is not hotplug, a card reader with a card, and a USB stick.
HOST = lsblk(
    disk("nvme0n1", [part("nvme0n1p1", "vfat", "AAAA-0001", hotplug=False, mountpoints=["/boot/efi"]),
                     part("nvme0n1p2", "zfs_member", "5011734375443350139", hotplug=False)],
         hotplug=False),
    disk("zd16", [part("zd16p1", "vfat", "60B7-7A56", hotplug=False),
                  part("zd16p2", "ext4", "4bab53b8-bfef-43d5-b997-2905464493cc", hotplug=False),
                  part("zd16p3", "swap", "c0ffee00-0000-0000-0000-000000000001", hotplug=False)],
         hotplug=False),
    disk("sda", [part("sda1", "ext4", "11111111-2222-3333-4444-555555555555", hotplug=False)],
         hotplug=False),
    disk("sdb", [part("sdb1", "vfat", "1A2B-3C4D")]),
    {"name": "sr0", "path": "/dev/sr0", "type": "rom", "fstype": "iso9660", "uuid": "2026-01-01",
     "hotplug": True, "mountpoints": [None]},
)


def links(mapping):
    """A realpath that resolves the links of mapping and leaves every other path as it is."""
    return lambda path: mapping.get(path, path)


class Base(unittest.TestCase):
    def find(self, argument, lsblk_json=HOST, fstab="", realpath=links({})):
        devices = hd_mount.devices(lsblk_json)
        return hd_mount.find_device(argument, devices, hd_mount.fstab(fstab), realpath)

    def refused(self, argument, *args, **kwargs):
        with self.assertRaises(hd_mount.Refused) as caught:
            self.find(argument, *args, **kwargs)
        return str(caught.exception)


class TestMountRefuses(Base):
    def test_zvol(self):
        self.assertIn("zvol", self.refused("/dev/zd16p2"))

    def test_zvol_even_marked_hotplug(self):
        devices = lsblk(disk("zd0", [part("zd0p1", "ext4", "4bab53b8-0000-0000-0000-000000000000")]))
        self.assertIn("zvol", self.refused("/dev/zd0p1", devices))

    def test_option(self):
        self.assertIn("option", self.refused("--bind"))
        self.assertIn("option", self.refused("-oremount"))

    def test_relative_path(self):
        self.assertIn("absolute", self.refused("sdb1"))

    def test_path_outside_dev(self):
        self.assertIn("under /dev", self.refused("/home/rsq/evil.img"))
        self.assertIn("under /dev", self.refused("/etc"))

    def test_symlink_out_of_dev(self):
        realpath = links({"/dev/disk/by-label/EVIL": "/home/rsq/evil.img"})
        self.assertIn("under /dev", self.refused("/dev/disk/by-label/EVIL", realpath=realpath))

    def test_dotdot_out_of_dev(self):
        self.assertIn("under /dev", self.refused("/dev/../etc",
                                                 realpath=links({"/dev/../etc": "/etc"})))

    def test_device_not_in_lsblk(self):
        self.assertIn("not a block device", self.refused("/dev/null"))

    def test_zfs_member(self):
        devices = lsblk(disk("sdc", [part("sdc1", "zfs_member", "5011734375443350139")]))
        self.assertIn("zfs_member", self.refused("/dev/sdc1", devices))

    def test_swap(self):
        devices = lsblk(disk("sdc", [part("sdc1", "swap", "c0ffee00-0000-0000-0000-000000000002")]))
        self.assertIn("swap", self.refused("/dev/sdc1", devices))

    def test_crypto(self):
        devices = lsblk(disk("sdc", [part("sdc1", "crypto_LUKS",
                                          "c0ffee00-0000-0000-0000-000000000003")]))
        self.assertIn("crypto_LUKS", self.refused("/dev/sdc1", devices))

    def test_crypt_mapping(self):
        devices = lsblk(disk("sdc", [part("luks-1", "ext4", "c0ffee00-0000-0000-0000-000000000004",
                                          type="crypt")]))
        self.assertIn("crypt", self.refused("/dev/luks-1", devices))

    def test_unlisted_filesystem(self):
        for fstype in ("ntfs", "btrfs", "xfs", "iso9660", "squashfs"):
            devices = lsblk(disk("sdc", [part("sdc1", fstype, "c0ffee00")]))
            self.assertIn(fstype, self.refused("/dev/sdc1", devices))

    def test_no_filesystem(self):
        self.assertIn("no filesystem", self.refused("/dev/sdb"))

    def test_rom(self):
        self.assertIn("rom", self.refused("/dev/sr0"))

    def test_mounted(self):
        devices = lsblk(disk("sdc", [part("sdc1", mountpoints=["/media/x"])]))
        self.assertIn("mounted", self.refused("/dev/sdc1", devices))

    def test_mounted_twice(self):
        devices = lsblk(disk("sdc", [part("sdc1", mountpoints=[None, "/media/x"])]))
        self.assertIn("mounted", self.refused("/dev/sdc1", devices))

    def test_in_fstab_by_uuid(self):
        fstab = fstab_json(("UUID=1A2B-3C4D", "/data", "defaults"))
        self.assertIn("fstab", self.refused("/dev/sdb1", fstab=fstab))

    def test_in_fstab_by_label(self):
        fstab = fstab_json(("LABEL=STICK", "/data", "defaults"))
        self.assertIn("fstab", self.refused("/dev/sdb1", fstab=fstab))

    def test_in_fstab_by_partuuid(self):
        devices = lsblk(disk("sdc", [part("sdc1", partuuid="abcd-01")]))
        fstab = fstab_json(("PARTUUID=abcd-01", "/data", "defaults"))
        self.assertIn("fstab", self.refused("/dev/sdc1", devices, fstab=fstab))

    def test_in_fstab_by_path(self):
        fstab = fstab_json(("/dev/sdb1", "/data", "defaults"))
        self.assertIn("fstab", self.refused("/dev/sdb1", fstab=fstab))

    def test_in_fstab_by_link(self):
        fstab = fstab_json(("/dev/disk/by-id/usb-stick-part1", "/data", "defaults"))
        realpath = links({"/dev/disk/by-id/usb-stick-part1": "/dev/sdb1"})
        self.assertIn("fstab", self.refused("/dev/sdb1", fstab=fstab, realpath=realpath))

    def test_not_hotplug(self):
        self.assertIn("plugged in", self.refused("/dev/sda1"))

    def test_not_hotplug_on_other_transports(self):
        for tran in ("sata", "nvme", "virtio", "mmc", None):
            devices = lsblk(disk("sdc", [part("sdc1", hotplug=False)], hotplug=False, tran=tran))
            self.assertIn("plugged in", self.refused("/dev/sdc1", devices))

    def test_hotplug_as_old_lsblk_prints_it(self):
        devices = lsblk(disk("sdc", [part("sdc1", hotplug="0")], hotplug="0"))
        self.assertIn("plugged in", self.refused("/dev/sdc1", devices))

    def test_no_uuid(self):
        devices = lsblk(disk("sdc", [part("sdc1", uuid=None)]))
        self.assertIn("no UUID", self.refused("/dev/sdc1", devices))

    def test_uuid_not_a_safe_name(self):
        for uuid in ("../../etc", "a/b", ".", "-x"):
            devices = lsblk(disk("sdc", [part("sdc1", uuid=uuid)]))
            self.assertIn("safe name", self.refused("/dev/sdc1", devices))

    def test_same_uuid_twice(self):
        devices = lsblk(disk("sdc", [part("sdc1", uuid="1A2B-3C4D")]),
                        disk("sdd", [part("sdd1", uuid="1A2B-3C4D")]))
        self.assertIn("another block device", self.refused("/dev/sdc1", devices))
        self.assertIn("another block device", self.refused("/dev/sdd1", devices))

    def test_same_uuid_as_internal_disk(self):
        devices = lsblk(disk("sda", [part("sda1", "ext4", "11111111-2222-3333-4444-555555555555",
                                          hotplug=False)], hotplug=False),
                        disk("sdc", [part("sdc1", "ext4", "11111111-2222-3333-4444-555555555555")]))
        self.assertIn("another block device", self.refused("/dev/sdc1", devices))


class TestMountAccepts(Base):
    def check(self, fstype, uuid, options):
        devices = lsblk(disk("sdc", [part("sdc1", fstype, uuid)]))
        device = self.find("/dev/sdc1", devices)
        point = f"/run/media/{USER}/{uuid}"
        self.assertEqual(hd_mount.mount_point(USER, device), point)
        self.assertEqual(hd_mount.mount_command(device, USER, UID, GID),
                         ["mount", "-t", fstype, "-o", options, "--", "/dev/sdc1", point])

    def test_vfat(self):
        self.check("vfat", "1A2B-3C4D", "nosuid,nodev,uid=1000,gid=1000,umask=077")

    def test_exfat(self):
        self.check("exfat", "5E6F-7A8B", "nosuid,nodev,uid=1000,gid=1000,umask=077")

    def test_ext4(self):
        self.check("ext4", "0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0", "nosuid,nodev")

    def test_usb_disk_without_hotplug(self):
        # A stick on a port of which the firmware does not say that it is removable, as in QEMU.
        devices = lsblk(disk("sda", [part("sda1", hotplug=False)], hotplug=False, tran="usb"))
        self.assertEqual(self.find("/dev/sda1", devices)["path"], "/dev/sda1")

    def test_whole_usb_disk_without_hotplug(self):
        devices = lsblk(part("sda", "exfat", "5E6F-7A8B", type="disk", hotplug=False, tran="usb"))
        self.assertEqual(self.find("/dev/sda", devices)["path"], "/dev/sda")

    def test_whole_disk(self):
        devices = lsblk(part("sdc", "exfat", "5E6F-7A8B", type="disk"))
        self.assertEqual(self.find("/dev/sdc", devices)["path"], "/dev/sdc")

    def test_link_in_dev(self):
        realpath = links({"/dev/disk/by-uuid/1A2B-3C4D": "/dev/sdb1"})
        self.assertEqual(self.find("/dev/disk/by-uuid/1A2B-3C4D", realpath=realpath)["path"],
                         "/dev/sdb1")

    def test_unrelated_fstab(self):
        fstab = fstab_json(("technogea:/dpool", "/stor", "noauto,x-systemd.automount"),
                           ("UUID=FFFF-FFFF", "/boot/efi", "defaults"),
                           ("LABEL=", "/x", "defaults"))
        self.assertEqual(self.find("/dev/sdb1", fstab=fstab)["path"], "/dev/sdb1")

    def test_menu_offers_only_the_stick(self):
        devices = hd_mount.devices(HOST)
        accepted = hd_mount.accepted(devices, [], links({}))
        self.assertEqual([device["path"] for device in accepted], ["/dev/sdb1"])


class TestUnmount(unittest.TestCase):
    MOUNTS = mounts_json(
        ("/", "rpool/hyprdebian"),
        ("/etc", "rpool/hyprdebian"),
        ("/run/media/rsq/1A2B-3C4D", "/dev/sdb1"),
        ("/run/media/rsq/tmp", "tmpfs"),
        ("/run/media/rsq/1A2B-3C4D/inner", "/dev/sdc1"),
        ("/run/media/other/5E6F-7A8B", "/dev/sdd1"),
        ("/run/media/rsq", "/dev/sde1"),
    )

    def check(self, argument):
        return hd_mount.check_unmount(argument, USER, hd_mount.mounts(self.MOUNTS))

    def refused(self, argument):
        with self.assertRaises(hd_mount.Refused) as caught:
            self.check(argument)
        return str(caught.exception)

    def test_accepts_drive_of_user(self):
        self.assertEqual(self.check("/run/media/rsq/1A2B-3C4D"), "/run/media/rsq/1A2B-3C4D")

    def test_refuses_outside(self):
        self.assertIn("directly under", self.refused("/etc"))
        self.assertIn("directly under", self.refused("/"))
        self.assertIn("directly under", self.refused("/run/media/rsq"))
        self.assertIn("directly under", self.refused("/run/media/rsq/"))

    def test_refuses_other_user(self):
        self.assertIn("directly under", self.refused("/run/media/other/5E6F-7A8B"))

    def test_refuses_deeper(self):
        self.assertIn("directly under", self.refused("/run/media/rsq/1A2B-3C4D/inner"))

    def test_refuses_dotdot(self):
        self.assertIn("directly under", self.refused("/run/media/rsq/../../../etc"))
        self.assertIn("directly under", self.refused("/run/media/rsq/.."))
        self.assertIn("directly under", self.refused("/run/media/rsq/./1A2B-3C4D"))

    def test_refuses_relative_and_option(self):
        self.assertIn("directly under", self.refused("1A2B-3C4D"))
        self.assertIn("option", self.refused("--all"))
        self.assertIn("option", self.refused("-a"))

    def test_refuses_not_block_device(self):
        self.assertIn("block device", self.refused("/run/media/rsq/tmp"))

    def test_refuses_not_mounted(self):
        self.assertIn("nothing is mounted", self.refused("/run/media/rsq/0000-0000"))

    def test_menu_lists_only_drives_of_user(self):
        mounts = hd_mount.user_mounts(USER, hd_mount.mounts(self.MOUNTS), lambda path: True)
        self.assertEqual([mount["target"] for mount in mounts], ["/run/media/rsq/1A2B-3C4D"])

    def test_pulled_drive(self):
        # The kernel keeps the mount of a drive that is pulled, but /dev/sdb1 is gone.
        mounts = hd_mount.mounts(self.MOUNTS)
        gone = lambda path: path != "/dev/sdb1"  # noqa: E731
        self.assertEqual(hd_mount.user_mounts(USER, mounts, gone), [])
        self.assertEqual(hd_mount.pulled(USER, mounts, gone), ["/run/media/rsq/1A2B-3C4D"])
        self.assertEqual(hd_mount.pulled(USER, mounts, lambda path: True), [])


class TestFstabEntries(unittest.TestCase):
    FSTAB = fstab_json(
        ("technogea:/dpool", "/stor", "noatime,noauto,x-systemd.automount"),
        ("//nas/music", "/music", "noauto,user,credentials=/etc/cifs-music"),
        ("nas:/photos", "/photos", "noauto,users"),
        ("UUID=FFFF-FFFF", "/boot/efi", "umask=0077"),
        ("nas:/x", "/x", "noauto,usersfoo"),
    )

    def entries(self, mounted, *mounted_targets):
        mounts = hd_mount.mounts(mounts_json(*[(target, "x") for target in mounted_targets]))
        return [entry["target"] for entry in
                hd_mount.user_entries(hd_mount.fstab(self.FSTAB), mounts, mounted)]

    def test_unmounted_user_entries(self):
        self.assertEqual(self.entries(False), ["/music", "/photos"])
        self.assertEqual(self.entries(False, "/music"), ["/photos"])

    def test_mounted_user_entries(self):
        self.assertEqual(self.entries(True), [])
        self.assertEqual(self.entries(True, "/photos", "/stor", "/boot/efi"), ["/photos"])


class TestParsing(unittest.TestCase):
    def test_empty_output(self):
        self.assertEqual(hd_mount.fstab(""), [])
        self.assertEqual(hd_mount.mounts("\n"), [])
        self.assertEqual(hd_mount.devices(""), [])

    def test_flattens_children(self):
        names = [device["name"] for device in hd_mount.devices(HOST)]
        self.assertIn("zd16p2", names)
        self.assertIn("sdb1", names)


if __name__ == "__main__":
    unittest.main()
