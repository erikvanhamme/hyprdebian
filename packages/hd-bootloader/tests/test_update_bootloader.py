# Tests for update-bootloader.py, hd-bootloader-update: the names of the UKIs, the check that
# the ZFS module of a kernel of hd-kernel is signed with the key of the kernel, on modules that
# the tests make and sign with openssl as sign-file does, the check that no initrd holds a pool
# key, and which kernels count as ones with ZFS, by their initrd, with lsinitramfs and zfs replaced
# by scripts of the test. The check of the keys of the modules needs openssl and modinfo of kmod,
# and is skipped without them.

import importlib.machinery
import importlib.util
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "update-bootloader.py"


def load_update_bootloader():
    # update-bootloader.py has a - in its name, so the loader is given explicitly.
    loader = importlib.machinery.SourceFileLoader("update_bootloader", str(SCRIPT))
    spec = importlib.util.spec_from_loader("update_bootloader", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


ub = load_update_bootloader()

HAS_TOOLS = shutil.which("openssl") is not None and (
    shutil.which("modinfo") or shutil.which("modinfo", path="/usr/sbin:/sbin")) is not None


def elf(modinfo):
    """A small ELF64 relocatable file with a .modinfo section, which modinfo reads as a module."""
    shstrtab = b"\0.modinfo\0.shstrtab\0"
    modinfo_offset = 64
    shstrtab_offset = modinfo_offset + len(modinfo)
    headers_offset = (shstrtab_offset + len(shstrtab) + 7) & ~7
    data = b"\x7fELF" + bytes([2, 1, 1, 0]) + bytes(8)
    data += struct.pack("<HHIQQQIHHHHHH", 1, 62, 1, 0, 0, headers_offset, 0, 64, 0, 0, 64, 3, 2)
    data += modinfo + shstrtab
    data += bytes(headers_offset - len(data))

    def header(name, kind, offset, size):
        return struct.pack("<IIQQQQIIQQ", name, kind, 2 if kind == 1 else 0, 0, offset, size, 0, 0, 1, 0)

    return data + bytes(64) + header(1, 1, modinfo_offset, len(modinfo)) + header(10, 3, shstrtab_offset, len(shstrtab))


class Key:
    """A key and certificate made with openssl, as the build of a kernel makes them."""

    def __init__(self, directory, name):
        self.key = directory / f"{name}.key"
        self.cert = directory / f"{name}.crt"
        subprocess.run(["openssl", "req", "-new", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", self.key,
                        "-out", self.cert, "-subj", f"/CN={name}", "-days", "1"], check=True, capture_output=True)
        serial = subprocess.run(["openssl", "x509", "-in", self.cert, "-noout", "-serial"], check=True,
                                capture_output=True, text=True).stdout.strip().removeprefix("serial=")
        # As modinfo shows it in sig_key.
        self.sig_key = ":".join(serial[i:i + 2] for i in range(0, len(serial), 2))

    def sign(self, path):
        """Appends a signature to the module path as sign-file does: by the issuer and serial."""
        signature = subprocess.run(
            ["openssl", "cms", "-sign", "-binary", "-noattr", "-nocerts", "-outform", "DER", "-md", "sha256",
             "-signer", self.cert, "-inkey", self.key, "-in", path], check=True, capture_output=True).stdout
        # struct module_signature: algo, hash, id_type (2, PKCS#7), signer_len, key_id_len, pad, sig_len.
        trailer = struct.pack(">BBBBB3xI", 0, 0, 2, 0, 0, len(signature)) + b"~Module signature appended~\n"
        with open(path, "ab") as f:
            f.write(signature + trailer)


def make_module(path, key=None):
    """Writes a module to path, signed with key unless it is None."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(elf(f"license=GPL\0name={path.name.split('.')[0]}\0".encode()))
    if key is not None:
        key.sign(path)


def write_list(dpkg_info, package, paths):
    """Writes the file list of dpkg of the package, with its directories, as dpkg does."""
    dpkg_info.mkdir(parents=True, exist_ok=True)
    lines = ["/."]
    for path in paths:
        lines.append(str(path.parent))
        lines.append(str(path))
    (dpkg_info / f"{package}.list").write_text("\n".join(lines) + "\n")


class TestUkiName(unittest.TestCase):
    def test_new_release(self):
        self.assertEqual(ub.uki_name("6.12.122+deb13-hdvm-6adb5f-7a6e-amd64"),
                         "HyprDebian-Kernel-6.12.122-hdvm-6adb5f-7a6e.efi")
        self.assertEqual(ub.uki_name("7.3.10+deb14.1-hddesktop-058e50-0a1b-amd64"),
                         "HyprDebian-Kernel-7.3.10-hddesktop-058e50-0a1b.efi")

    def test_two_builds_of_one_release_differ(self):
        self.assertNotEqual(ub.uki_name("6.12.122+deb13-hdvm-6adb5f-7a6e-amd64"),
                            ub.uki_name("6.12.122+deb13-hdvm-6adb5f-771f-amd64"))

    def test_old_release(self):
        self.assertEqual(ub.uki_name("6.12.122+deb13-hdvm6adb5f-amd64"), "HyprDebian-Kernel-6.12.122-hdvm6adb5f.efi")
        self.assertEqual(ub.uki_name("7.2.12+deb14-hdtest1a2b3c-amd64"), "HyprDebian-Kernel-7.2.12-hdtest1a2b3c.efi")

    def test_kernel_of_debian(self):
        self.assertEqual(ub.uki_name("6.12.43+deb13-amd64"), "HyprDebian-Kernel-6.12.43.efi")
        self.assertEqual(ub.uki_name("6.12.43+deb13-cloud-amd64"), "HyprDebian-Kernel-6.12.43.efi")


@unittest.skipUnless(HAS_TOOLS, "needs openssl and modinfo")
class TestKeyMismatch(unittest.TestCase):
    RELEASE = "6.12.122+deb13-hdvm-6adb5f-7a6e-amd64"

    @classmethod
    def setUpClass(cls):
        cls.keys = tempfile.TemporaryDirectory()
        cls.server = Key(Path(cls.keys.name), "server")
        cls.local = Key(Path(cls.keys.name), "local")

    @classmethod
    def tearDownClass(cls):
        cls.keys.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.dpkg_info = self.root / "dpkg-info"
        self.moddir = self.root / "lib" / "modules" / self.RELEASE

    def tearDown(self):
        self.tmp.cleanup()

    def install_kernel(self, key):
        """The kernel package of RELEASE, with modules signed with key."""
        modules = [self.moddir / "kernel" / "fs" / "fat" / "msdos.ko.xz",
                   self.moddir / "kernel" / "net" / "tun.ko"]
        # The first is not there, as when a module of the list is missing: the next one counts.
        make_module(modules[1], key)
        write_list(self.dpkg_info, f"linux-image-{self.RELEASE}", modules)

    def install_zfs(self, spl_key, zfs_key):
        modules = [self.moddir / "extra" / "zfs" / "spl.ko", self.moddir / "extra" / "zfs" / "zfs.ko"]
        make_module(modules[0], spl_key)
        make_module(modules[1], zfs_key)
        write_list(self.dpkg_info, f"zfs-modules-{self.RELEASE}", modules)

    def test_same_key(self):
        self.install_kernel(self.server)
        self.install_zfs(self.server, self.server)
        self.assertIsNone(ub.key_mismatch(self.RELEASE, self.dpkg_info))

    def test_zfs_module_of_another_build(self):
        self.install_kernel(self.server)
        self.install_zfs(self.local, self.local)
        problem = ub.key_mismatch(self.RELEASE, self.dpkg_info)
        self.assertIsNotNone(problem)
        self.assertIn(self.RELEASE, problem)
        self.assertIn(f"spl.ko with {self.local.sig_key}", problem)
        self.assertIn(f"zfs.ko with {self.local.sig_key}", problem)
        self.assertIn(f"linux-image-{self.RELEASE} with {self.server.sig_key}", problem)

    def test_one_module_of_another_build(self):
        self.install_kernel(self.server)
        self.install_zfs(self.server, self.local)
        problem = ub.key_mismatch(self.RELEASE, self.dpkg_info)
        self.assertIn(f"zfs.ko with {self.local.sig_key}", problem)
        self.assertNotIn("spl.ko", problem)

    def test_unsigned_zfs_module(self):
        self.install_kernel(self.server)
        self.install_zfs(None, None)
        self.assertIn("zfs.ko with no key", ub.key_mismatch(self.RELEASE, self.dpkg_info))

    def test_kernel_without_signed_modules(self):
        self.install_kernel(None)
        self.install_zfs(self.server, self.server)
        self.assertIn("no module", ub.key_mismatch(self.RELEASE, self.dpkg_info))

    def test_kernel_of_debian_with_dkms(self):
        # The kernel of Debian is signed by Debian, the ZFS module of DKMS with the MOK, and there is
        # no package zfs-modules-<release>.
        release = "6.12.43+deb13-amd64"
        moddir = self.root / "lib" / "modules" / release
        own = moddir / "kernel" / "net" / "tun.ko"
        make_module(own, self.server)
        write_list(self.dpkg_info, f"linux-image-{release}", [own])
        make_module(moddir / "updates" / "dkms" / "zfs.ko", self.local)
        make_module(moddir / "updates" / "dkms" / "spl.ko", self.local)
        self.assertIsNone(ub.key_mismatch(release, self.dpkg_info))


class TestRefusedKernel(unittest.TestCase):
    """build_ukis writes no UKI of a kernel whose ZFS module is signed with another key."""

    RELEASE = "6.12.122+deb13-hdvm-6adb5f-7a6e-amd64"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.esp = Path(self.tmp.name) / "esp"
        self.config = {"cmdline": {"root": "ZFS=rpool/hyprdebian", "quiet": True, "splash": True, "extra": []}}
        self.frontend = type("Frontend", (), {"cmdline": staticmethod(lambda config: [])})
        self.kernels = [(self.RELEASE, Path("/nonexistent/vmlinuz"), Path("/nonexistent/initrd"))]
        self.refused = {self.RELEASE: "signed with another key"}

    def tearDown(self):
        self.tmp.cleanup()

    def build_ukis(self):
        esp = ub.Esp(self.esp)
        with mock.patch("sys.stdout"):
            return ub.build_ukis(self.config, self.frontend, [esp], self.kernels, None, self.refused,
                                 Path(self.tmp.name))[esp]

    def test_no_uki_without_an_old_one(self):
        self.assertEqual(self.build_ukis(), [])
        self.assertFalse((self.esp / "EFI" / "Linux").exists())

    def test_old_uki_stays(self):
        uki = self.esp / "EFI" / "Linux" / ub.uki_name(self.RELEASE)
        uki.parent.mkdir(parents=True)
        uki.write_bytes(b"the old UKI")
        self.assertEqual(self.build_ukis(), [uki.name])
        self.assertEqual(uki.read_bytes(), b"the old UKI")


# The fake lsinitramfs: logs the initrd it lists, and prints the file, which holds the listing.
FAKE_LSINITRAMFS = """#!/bin/sh
printf '%s\\n' "$1" >> "$FAKE_LOG"
exec /bin/cat "$1"
"""

# The fake zfs: logs its arguments, and prints FAKE_ZFS_OUT, or fails without it.
FAKE_ZFS = """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_LOG"
if [ -f "$FAKE_ZFS_OUT" ]; then /bin/cat "$FAKE_ZFS_OUT"; else echo "The ZFS modules are not loaded." >&2; exit 1; fi
"""

ROOTS = (
    "rpool\trpool\tprompt\n"
    "rpool/hyprdebian\trpool\tnone\n"
    "bpool\t-\tnone\n"
    "tank\ttank\tfile:///etc/hyprdebian/hd-base/pool-keys/tank.key\n"
    "tank/vmdk\ttank\tnone\n"
)

INITRD_FILES = ".\nkernel\nkernel/x86/microcode/AuthenticAMD.bin\netc\netc/zfs\netc/zfs/zpool.cache\nusr/sbin/zfs\n"


class PoolKeys(unittest.TestCase):
    """The commands lsinitramfs and zfs are scripts of the test, in a folder that is all of PATH, so
    the zfs of the computer is never found; the scripts call cat by its path."""

    RELEASE = "6.12.122+deb13-hdvm-6adb5f-7a6e-amd64"
    DEBIAN = "6.12.122+deb13-amd64"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self.log = self.dir / "log"
        self.log.touch()
        self.zfs_out = self.dir / "zfs.out"
        self.dpkg_info = self.dir / "dpkg-info"
        self.dpkg_info.mkdir()
        self.tool("lsinitramfs", FAKE_LSINITRAMFS)
        self.tool("zfs", FAKE_ZFS)
        environment = {"PATH": str(self.bin), "FAKE_LOG": str(self.log), "FAKE_ZFS_OUT": str(self.zfs_out)}
        for patcher in (
            mock.patch.dict(os.environ, environment),
            mock.patch.object(ub, "SBIN", str(self.bin)),
            mock.patch.object(ub, "DEV_ZFS", self.dir / "dev-zfs"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        ub.initrd_files.cache_clear()
        self.addCleanup(ub.initrd_files.cache_clear)

    def tearDown(self):
        self.tmp.cleanup()

    def tool(self, name, script):
        path = self.bin / name
        path.write_text(script)
        path.chmod(0o755)

    def datasets(self, text):
        self.zfs_out.write_text(text)

    def initrd(self, version, extra=""):
        path = self.dir / f"initrd.img-{version}"
        path.write_text(INITRD_FILES + extra)
        return path

    def kernel(self, version, extra=""):
        return (version, self.dir / f"vmlinuz-{version}", self.initrd(version, extra))

    def calls(self):
        return self.log.read_text().splitlines()


class TestPoolKeyFiles(PoolKeys):
    def test_file_keylocations_of_encryption_roots(self):
        self.datasets(
            ROOTS
            + "data\tdata\tfile:///etc/zfs/data.key\n"
            + "data/secret\tdata/secret\tfile:///root/./secret.key\n"
            + "data/vm\tdata\tfile:///etc/zfs/not-a-root.key\n"
            + "vault\tvault\tprompt\n"
        )
        self.assertEqual(
            ub.pool_key_files(),
            {
                "etc/hyprdebian/hd-base/pool-keys/tank.key": "tank",
                "etc/zfs/data.key": "data",
                "root/secret.key": "data/secret",
            },
        )
        self.assertEqual(self.calls(), ["list -H -t filesystem,volume -o name,encryptionroot,keylocation"])

    def test_no_pool(self):
        self.datasets("")
        self.assertEqual(ub.pool_key_files(), {})

    def test_no_zfs(self):
        (self.bin / "zfs").unlink()
        self.assertEqual(ub.pool_key_files(), {})

    def test_zfs_not_loaded(self):
        self.assertEqual(ub.pool_key_files(), {})

    def test_zfs_fails_with_the_module_loaded(self):
        (self.dir / "dev-zfs").touch()
        with self.assertRaises(SystemExit) as raised:
            ub.pool_key_files()
        self.assertIn("The ZFS modules are not loaded.", str(raised.exception))


class TestInitrdFiles(PoolKeys):
    def test_paths_without_a_leading_dot_or_slash(self):
        initrd = self.initrd(self.RELEASE, "./etc/zfs/keys\n/etc/zfs/keys/tank.key\n")
        files = ub.initrd_files(initrd)
        self.assertIn("kernel/x86/microcode/AuthenticAMD.bin", files)
        self.assertIn("etc/zfs/keys", files)
        self.assertIn("etc/zfs/keys/tank.key", files)

    def test_listing_fails(self):
        with self.assertRaises(SystemExit) as raised:
            ub.initrd_files(self.dir / "missing")
        self.assertIn("lsinitramfs cannot list it", str(raised.exception))

    def test_no_lsinitramfs(self):
        (self.bin / "lsinitramfs").unlink()
        with self.assertRaises(SystemExit) as raised:
            ub.initrd_files(self.initrd(self.RELEASE))
        self.assertIn("initramfs-tools-core", str(raised.exception))


class TestCheckKernels(PoolKeys):
    def test_initrd_with_a_pool_key_is_refused(self):
        self.datasets(ROOTS)
        bad = self.kernel(self.RELEASE, "etc/hyprdebian\netc/hyprdebian/hd-base/pool-keys/tank.key\n")
        good = self.kernel(self.DEBIAN)
        refused = ub.check_kernels([bad, good], self.dpkg_info)
        self.assertEqual(list(refused), [self.RELEASE])
        [problem] = refused[self.RELEASE]
        self.assertIn(self.RELEASE, problem)
        self.assertIn("holds the pool key /etc/hyprdebian/hd-base/pool-keys/tank.key of tank", problem)

        message = ub.not_written(refused)
        self.assertIn(self.RELEASE, message)
        self.assertIn("/etc/hyprdebian/hd-base/pool-keys/tank.key", message)
        self.assertNotIn(self.DEBIAN, message)

    def test_two_pool_keys(self):
        self.datasets(ROOTS + "data\tdata\tfile:///etc/zfs/data.key\n")
        kernel = self.kernel(self.RELEASE, "etc/zfs/data.key\netc/hyprdebian/hd-base/pool-keys/tank.key\n")
        [problem] = ub.check_kernels([kernel], self.dpkg_info)[self.RELEASE]
        self.assertIn("holds the pool keys /etc/hyprdebian/hd-base/pool-keys/tank.key of tank, "
                      "/etc/zfs/data.key of data", problem)

    def test_initrd_without_a_pool_key(self):
        self.datasets(ROOTS + "data\tdata\tfile:///etc/zfs/data.key\n")
        self.assertEqual(ub.check_kernels([self.kernel(self.RELEASE, "etc/zfs/other.key\n")], self.dpkg_info), {})

    def test_keylocation_prompt_or_of_a_dataset_that_is_no_root(self):
        self.datasets(
            "rpool\trpool\tprompt\n"
            "tank\ttank\tprompt\n"
            "tank/vm\ttank\tfile:///etc/zfs/zpool.cache\n"
        )
        self.assertEqual(ub.check_kernels([self.kernel(self.RELEASE)], self.dpkg_info), {})

    def test_no_zfs_or_no_pool_lists_no_initrd(self):
        kernels = [self.kernel(self.RELEASE, "etc/zfs/keys/tank.key\n")]
        self.datasets("")
        self.assertEqual(ub.check_kernels(kernels, self.dpkg_info), {})
        (self.bin / "zfs").unlink()
        self.assertEqual(ub.check_kernels(kernels, self.dpkg_info), {})
        self.assertNotIn(str(kernels[0][2]), self.calls())

    def test_each_initrd_is_listed_once(self):
        self.datasets(ROOTS)
        kernels = [self.kernel(self.RELEASE), self.kernel(self.DEBIAN)]
        ub.check_kernels(kernels, self.dpkg_info)
        ub.check_kernels(kernels, self.dpkg_info)
        listed = [call for call in self.calls() if not call.startswith("list ")]
        self.assertEqual(sorted(listed), sorted(str(initrd) for _, _, initrd in kernels))

    def test_refused_kernel_gets_no_uki_and_the_old_one_stays(self):
        self.datasets(ROOTS)
        kernels = [self.kernel(self.RELEASE, "etc/hyprdebian/hd-base/pool-keys/tank.key\n")]
        refused = ub.check_kernels(kernels, self.dpkg_info)
        esp = self.dir / "esp"
        uki = esp / "EFI" / "Linux" / ub.uki_name(self.RELEASE)
        uki.parent.mkdir(parents=True)
        uki.write_bytes(b"the old UKI")
        config = {"cmdline": {"root": "ZFS=rpool/hyprdebian", "quiet": True, "splash": True, "extra": []}}
        frontend = type("Frontend", (), {"cmdline": staticmethod(lambda config: [])})
        with mock.patch("sys.stdout"):
            names = ub.build_ukis(config, frontend, [ub.Esp(esp)], kernels, None, refused, self.dir)
        self.assertEqual(list(names.values()), [[uki.name]])
        self.assertEqual(uki.read_bytes(), b"the old UKI")
        self.assertEqual(list(uki.parent.iterdir()), [uki])


class TestZfsInInitrd(PoolKeys):
    """A kernel counts as one with ZFS by its initrd, or by ZFS built in, not by /lib/modules."""

    OTHER = "6.12.130+deb13-amd64"

    def setUp(self):
        super().setUp()
        self.boot = self.dir
        self.modules = self.dir / "modules"
        self.esp = self.dir / "esp"

    def install(self, version, initrd_extra="", module=True):
        """vmlinuz and initrd of version in boot, its initrd with initrd_extra, and zfs.ko of DKMS in
        /lib/modules unless module is False. Each install is newer than the one before."""
        (self.boot / f"vmlinuz-{version}").touch()
        self.initrd(version, initrd_extra)
        if module:
            dkms = self.modules / version / "updates" / "dkms"
            dkms.mkdir(parents=True, exist_ok=True)
            (dkms / "zfs.ko.xz").touch()

    def old_uki(self, version):
        uki = self.esp / "EFI" / "Linux" / ub.uki_name(version)
        uki.parent.mkdir(parents=True, exist_ok=True)
        uki.write_bytes(b"the old UKI")
        return uki

    def test_module_in_lib_modules_but_not_in_initrd(self):
        self.install(self.DEBIAN)
        with mock.patch("sys.stdout") as stdout:
            self.assertEqual(ub.find_kernels(self.boot, self.modules), [])
        printed = "".join(call.args[0] for call in stdout.write.call_args_list)
        self.assertIn(f"Skipping {self.DEBIAN}: no ZFS module in {self.boot / f'initrd.img-{self.DEBIAN}'}", printed)

    def test_its_old_uki_stays(self):
        self.install(self.DEBIAN)
        uki = self.old_uki(self.DEBIAN)
        with mock.patch("sys.stdout"):
            kept = ub.keep_ukis(ub.Esp(self.esp), self.boot, self.modules, [], None)
        self.assertEqual(kept, [uki.name])
        self.assertEqual(uki.read_bytes(), b"the old UKI")

    def test_compressed_module_in_initrd(self):
        for suffix in ("", ".xz", ".zst"):
            with self.subTest(suffix=suffix):
                ub.initrd_files.cache_clear()
                self.install(self.DEBIAN, f"usr/lib/modules/{self.DEBIAN}/updates/dkms/zfs.ko{suffix}\n")
                [(version, vmlinuz, initrd)] = ub.find_kernels(self.boot, self.modules)
                self.assertEqual(version, self.DEBIAN)
                self.assertEqual(initrd, self.boot / f"initrd.img-{self.DEBIAN}")

    def test_only_zfs_ko_counts(self):
        self.install(self.DEBIAN, "usr/lib/modules/x/updates/dkms/zfs.ko.bak~\nusr/lib/modules/x/kernel/zfs\n")
        with mock.patch("sys.stdout"):
            self.assertEqual(ub.find_kernels(self.boot, self.modules), [])

    def test_built_in(self):
        self.install(self.RELEASE, module=False)
        (self.modules / self.RELEASE).mkdir(parents=True)
        (self.modules / self.RELEASE / "modules.builtin").write_text("kernel/fs/fat/vfat.ko\nkernel/fs/zfs/zfs.ko\n")
        self.assertEqual([version for version, _, _ in ub.find_kernels(self.boot, self.modules)], [self.RELEASE])
        self.assertNotIn(str(self.boot / f"initrd.img-{self.RELEASE}"), self.calls())

    def test_kernel_with_zfs_in_initrd_is_not_kept(self):
        self.install(self.DEBIAN, "usr/lib/modules/x/updates/dkms/zfs.ko\n")
        self.old_uki(self.DEBIAN)
        self.assertEqual(ub.keep_ukis(ub.Esp(self.esp), self.boot, self.modules, [], None), [])

    def test_newest_first_and_no_more_listed_than_needed(self):
        versions = [f"6.12.{n}+deb13-amd64" for n in range(120, 126)]
        for version in versions:
            self.install(version, "usr/lib/modules/x/updates/dkms/zfs.ko\n")
        found = ub.find_kernels(self.boot, self.modules)
        self.assertEqual([version for version, _, _ in found], versions[::-1][:ub.KERNEL_COUNT])
        listed = self.calls()
        self.assertEqual(len(listed), ub.KERNEL_COUNT)
        self.assertNotIn(str(self.boot / f"initrd.img-{versions[0]}"), listed)

    def test_newer_kernel_without_zfs_leaves_its_slot(self):
        self.install(self.OTHER, "usr/lib/modules/x/updates/dkms/zfs.ko\n")
        self.install(self.DEBIAN)
        with mock.patch("sys.stdout"):
            found = ub.find_kernels(self.boot, self.modules)
        self.assertEqual([version for version, _, _ in found], [self.OTHER])


if __name__ == "__main__":
    unittest.main()
