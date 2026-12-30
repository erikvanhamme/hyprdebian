# Tests for update-initrds: which initrds it rebuilds, by the ctime of the ZFS module of a kernel
# and the mtime of its initrd, with update-initramfs replaced by a script of the test, in a folder
# that is all of PATH, so the update-initramfs of the computer is never found.

import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "update-initrds"


def load_update_initrds():
    loader = importlib.machinery.SourceFileLoader("update_initrds", str(SCRIPT))
    spec = importlib.util.spec_from_loader("update_initrds", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


ui = load_update_initrds()

# The fake update-initramfs: logs its arguments, touches the initrd as update-initramfs writes it,
# and fails for the version in FAKE_FAIL.
FAKE_UPDATE_INITRAMFS = """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_LOG"
if [ "$3" = "$FAKE_FAIL" ]; then echo "update-initramfs: failed for $3" >&2; exit 1; fi
/usr/bin/touch "$FAKE_BOOT/initrd.img-$3"
"""

DEBIAN = "6.12.122+deb13-amd64"
BACKPORTS = "6.17.13+deb13-amd64"
HDVM = "6.12.122+deb13-hdvm-6adb5f-7a6e-amd64"

# A time well before the tests run, for files that are older than what the test does next.
LONG_AGO = 1_000_000_000


class TestUpdateInitrds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.boot = self.dir / "boot"
        self.boot.mkdir()
        self.modules = self.dir / "modules"
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self.log = self.dir / "log"
        self.log.touch()
        tool = self.bin / "update-initramfs"
        tool.write_text(FAKE_UPDATE_INITRAMFS)
        tool.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def kernel(self, version, initrd=True):
        (self.boot / f"vmlinuz-{version}").touch()
        if initrd:
            (self.boot / f"initrd.img-{version}").touch()

    def module(self, version, path="updates/dkms/zfs.ko.xz", mtime=None):
        """A ZFS module of version, installed now: its ctime is now, its mtime mtime when given."""
        module = self.modules / version / path
        module.parent.mkdir(parents=True, exist_ok=True)
        module.touch()
        if mtime is not None:
            os.utime(module, (mtime, mtime))

    def initrd_built_after(self, version):
        """The initrd of version, written after the modules."""
        time.sleep(0.01)
        (self.boot / f"initrd.img-{version}").touch()

    def run_script(self, fail=""):
        environment = {
            "PATH": str(self.bin),
            "FAKE_LOG": str(self.log),
            "FAKE_BOOT": str(self.boot),
            "FAKE_FAIL": fail,
        }
        return subprocess.run(
            [sys.executable, SCRIPT, "--boot-dir", self.boot, "--modules-dir", self.modules],
            env=environment,
            capture_output=True,
            text=True,
        )

    def calls(self):
        return self.log.read_text().splitlines()

    def test_module_newer_than_initrd(self):
        self.kernel(DEBIAN)
        time.sleep(0.01)
        self.module(DEBIAN)
        self.assertEqual(ui.stale_kernels(self.boot, self.modules), [DEBIAN])
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [f"-u -k {DEBIAN}"])
        self.assertIn(f"the ZFS module of {DEBIAN} is newer than its initrd", result.stdout)
        # Rebuilt, the initrd is newer than the module.
        self.assertEqual(ui.stale_kernels(self.boot, self.modules), [])

    def test_packaged_module_with_an_old_mtime(self):
        # dpkg gives the module the mtime of its build, before the initrd; its ctime is now.
        self.kernel(HDVM)
        time.sleep(0.01)
        self.module(HDVM, "extra/zfs/zfs.ko", mtime=LONG_AGO)
        self.assertEqual(ui.stale_kernels(self.boot, self.modules), [HDVM])

    def test_initrd_newer_than_module(self):
        self.kernel(DEBIAN)
        self.module(DEBIAN)
        self.initrd_built_after(DEBIAN)
        self.assertEqual(ui.stale_kernels(self.boot, self.modules), [])
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(result.stdout, "")

    def test_only_the_stale_kernels(self):
        self.kernel(DEBIAN)
        self.kernel(BACKPORTS)
        self.kernel(HDVM)
        self.module(HDVM, "extra/zfs/zfs.ko")
        self.initrd_built_after(HDVM)
        time.sleep(0.01)
        self.module(DEBIAN)
        self.module(BACKPORTS)
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [f"-u -k {DEBIAN}", f"-u -k {BACKPORTS}"])

    def test_newest_of_several_modules_counts(self):
        self.kernel(DEBIAN)
        self.module(DEBIAN, "kernel/fs/zfs/zfs.ko")
        self.initrd_built_after(DEBIAN)
        time.sleep(0.01)
        self.module(DEBIAN, "updates/dkms/zfs.ko.zst")
        self.assertEqual(ui.stale_kernels(self.boot, self.modules), [DEBIAN])

    def test_other_modules_do_not_count(self):
        self.kernel(DEBIAN)
        time.sleep(0.01)
        self.module(DEBIAN, "updates/dkms/spl.ko.xz")
        self.module(DEBIAN, "updates/dkms/zfs.ko.xz.bak~")
        self.assertEqual(ui.stale_kernels(self.boot, self.modules), [])

    def test_kernel_without_an_initrd_is_left_alone(self):
        self.kernel(DEBIAN, initrd=False)
        self.module(DEBIAN)
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [])
        self.assertFalse((self.boot / f"initrd.img-{DEBIAN}").exists())

    def test_kernel_without_modules(self):
        self.kernel(DEBIAN)
        self.assertEqual(ui.stale_kernels(self.boot, self.modules), [])

    def test_links_to_directories_are_not_followed(self):
        self.kernel(DEBIAN)
        time.sleep(0.01)
        self.module("elsewhere")
        (self.modules / DEBIAN).mkdir(parents=True)
        (self.modules / DEBIAN / "build").symlink_to(self.modules / "elsewhere")
        self.assertEqual(ui.stale_kernels(self.boot, self.modules), [])

    def test_failure_fails_after_trying_the_others(self):
        self.kernel(DEBIAN)
        self.kernel(BACKPORTS)
        time.sleep(0.01)
        self.module(DEBIAN)
        self.module(BACKPORTS)
        result = self.run_script(fail=BACKPORTS)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.calls(), [f"-u -k {DEBIAN}", f"-u -k {BACKPORTS}"])
        self.assertIn(f"update-initramfs failed for {BACKPORTS}", result.stderr)
        # The next run tries the failed one again.
        self.assertEqual(ui.stale_kernels(self.boot, self.modules), [BACKPORTS])

    def test_no_update_initramfs(self):
        # In this process, with the sbin directories, which the script also searches, replaced, so
        # the update-initramfs of the computer is never found.
        (self.bin / "update-initramfs").unlink()
        self.kernel(DEBIAN)
        time.sleep(0.01)
        self.module(DEBIAN)
        argv = ["update-initrds", "--boot-dir", str(self.boot), "--modules-dir", str(self.modules)]
        with (
            mock.patch.dict(os.environ, {"PATH": str(self.bin)}),
            mock.patch.object(ui, "SBIN", str(self.bin)),
            mock.patch.object(sys, "argv", argv),
            self.assertRaises(SystemExit) as raised,
        ):
            ui.main()
        self.assertIn(f"update-initramfs is missing, to rebuild the initrd of {DEBIAN}", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
